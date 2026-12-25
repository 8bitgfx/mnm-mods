# /// script
# requires-python = ">=3.11"
# dependencies = ["optuna==4.6.0"]
# ///
"""Searches settings with Optuna, stops weak runs early, keeps to a budget, and then proves the winner on fresh seeds.

  sweep.py run --name lr1 --metric val_loss --goal min --param lr=log:1e-5..1e-1 --param width=int:64..512 --param act=cat:relu,gelu
      --baseline lr=1e-3,width=128,act=relu --max-runs 40 --max-hours 3 [--max-usd 5 --usd-per-hour 0.4] [--workers 2] [--gb 4]
      [--confirm 5] [--useful 0.01] [--take last|best] [--grace 3] [--evidence <project>] -- python train.py --lr {lr} --width {width} --act {act} --seed {seed}
  sweep.py show --name lr1          sweep.py selftest

Kinds of settings: log:, float:, int:, intlog: with low..high, cat: with a,b,c. {seed} has to reach the training.
The training prints "val_loss: 0.3" or {"val_loss": 0.3} after each epoch: that is how weak runs are seen early.
The same command again goes on where it stopped. The budget is hard and counts everything, the confirmation too. A long sweep belongs in lab.mjs run.
Exit codes: 0 the winner is really better than the baseline, 2 it isn't or that isn't proven, 1 it didn't work.
"""
import argparse, json, math, os, re, shutil, signal, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
WIN = sys.platform == "win32"


def data(*parts):
    base = os.environ.get("MNM_MOD_DATA") or os.path.join(os.environ.get("MNM_HOME") or os.path.join(os.path.expanduser("~"), ".mnm"), "mods-data", "ml-lab")
    return os.path.join(base, *parts)


def write(path, value):
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f)
    for wait in range(40):  # on Windows a reader can hold the file for a moment
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.01 * (wait + 1))
    os.remove(tmp)


def lab(*args):
    """Leases and the ledger live in lab.mjs, so they work the same for everybody. Returns its JSON and exit code."""
    node = shutil.which("node") or sys.exit("The sweep needs node, for the lab's ledger and leases")
    r = subprocess.run([node, os.path.join(HERE, "lab.mjs"), *map(str, args), "--json"], capture_output=True, text=True, encoding="utf-8")
    try:
        said = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        said = {"error": (r.stderr or r.stdout).strip()[-300:]}
    return said, r.returncode


def space(texts):
    out = {}
    for t in texts:
        m = re.fullmatch(r"(\w+)=(log|float|int|intlog|cat):(.+)", t)
        if not m:
            sys.exit(f'"{t}" is no setting. Like lr=log:1e-5..1e-1, width=int:64..512, act=cat:relu,gelu')
        name, kind, rest = m.groups()
        if kind == "cat":
            out[name] = (kind, rest.split(","))
            continue
        ends = rest.split("..")
        try:
            low, high = (int(e) if kind.startswith("int") else float(e) for e in ends)
        except ValueError:
            sys.exit(f"{name}: a range looks like 0.1..0.5")
        if not low < high or (kind.endswith("log") and low <= 0):
            sys.exit(f"{name}: the low end has to be under the high end{', and over 0' if kind.endswith('log') else ''}")
        out[name] = (kind, low, high)
    return out


def suggest(trial, sp):
    out = {}
    for n, (kind, *r) in sp.items():
        out[n] = trial.suggest_categorical(n, r[0]) if kind == "cat" else trial.suggest_int(n, *r, log=kind == "intlog") if kind.startswith("int") else trial.suggest_float(n, *r, log=kind == "log")
    return out


def settings(text, sp):
    out = {}
    for part in filter(None, (text or "").split(",")):
        k, _, v = part.partition("=")
        if k not in sp:
            sys.exit(f'--baseline names "{k}", which isn\'t a --param')
        out[k] = v if sp[k][0] == "cat" else int(v) if sp[k][0].startswith("int") else float(v)
        if sp[k][0] == "cat" and v not in sp[k][1]:
            sys.exit(f"--baseline: {k} is one of {', '.join(sp[k][1])}")
    if out and set(out) != set(sp):
        sys.exit(f"--baseline has to name every setting: {', '.join(sp)}")
    return out


def end(p):
    """The whole tree: a training often starts loaders of its own."""
    if WIN:
        subprocess.run([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe"), "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


class Sweep:
    def __init__(self, a, command):
        self.a, self.command, self.space = a, command, space(a.param)
        self.dir = data("sweeps", re.sub(r"[^\w.-]+", "-", a.name))
        os.makedirs(os.path.join(self.dir, "logs"), exist_ok=True)
        self.base, self.lock, self.live, self.over = settings(a.baseline, self.space), threading.Lock(), set(), threading.Event()
        old = self.read()
        plan = {"command": command, "param": a.param, "metric": a.metric, "goal": a.goal}
        if old and old.get("plan") != plan:
            sys.exit(f'There is a sweep "{a.name}" already with another command, setting or metric. Take another name')
        self.state = old or {"name": a.name, "plan": plan, "metric": a.metric, "goal": a.goal, "hours": 0, "usd": 0, "runs": 0, "trials": [], "confirm": {}, "done": 0, "pruned": 0, "failed": 0}
        self.state.update(max=a.max_runs, maxHours=a.max_hours, maxUsd=a.max_usd)
        self.before, self.began, self.times = self.state["hours"], time.time(), self.state.get("times", [])
        self.pattern = re.compile(rf"(?<![\w/]){re.escape(a.metric)}[\"']?\s*[:=]\s*(?:tensor\()?[\"']?([-+]?(?:nan|inf(?:inity)?\b|(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?))", re.I)

    def read(self):
        try:
            with open(os.path.join(self.dir, "state.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def save(self, **more):
        with self.lock:
            self.state.update(more)
            self.state["hours"] = self.before + (time.time() - self.began) / 3600
            self.state["usd"] = self.state["hours"] * (self.a.usd_per_hour or 0)
            self.state["updated"], self.state["times"] = time.time() * 1000, self.times[-50:]
            write(os.path.join(self.dir, "state.json"), self.state)

    def left(self):
        """Hours until the budget is used up."""
        h = self.before + (time.time() - self.began) / 3600
        return min(self.a.max_hours - h, (self.a.max_usd / self.a.usd_per_hour - h) if self.a.max_usd else math.inf)

    def reserve(self):
        """What the confirmation will take: runs, and hours by what a full run took so far."""
        runs = self.a.confirm * (2 if self.base else 1)
        full = sorted(self.times)[len(self.times) // 2] if self.times else 0
        return runs, full * math.ceil(runs / self.a.workers) * 1.2

    def train(self, params, seed, log, watch=None):
        """One training. `watch(i, value)` says whether to stop it. Returns (value, how): done, pruned, failed or budget."""
        lease = None
        if self.a.gb:
            lease, code = lab("lease", "take", "--gb", self.a.gb, "--who", f"sweep {self.a.name}"[:60], "--pid", os.getpid(), "--wait", max(1, math.ceil(self.left() * 60)))
            if code:
                return None, "failed" if self.left() > 0 else "budget"
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "MNM_LAB_SEED": str(seed)}
        if lease:
            env.update(CUDA_DEVICE_ORDER="PCI_BUS_ID", CUDA_VISIBLE_DEVICES=str(lease["gpu"]))
        filled = [re.sub(r"\{(\w+)\}", lambda m: str(seed if m[1] == "seed" else params.get(m[1], m[0])), c) for c in self.command]
        t, values, how = time.time(), [], "done"
        try:
            with open(log, "w", encoding="utf-8") as out:
                try:
                    p = subprocess.Popen(filled, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env, **({"creationflags": subprocess.CREATE_NO_WINDOW} if WIN else {"start_new_session": True}))
                except OSError as e:
                    out.write(str(e))
                    self.over.set()
                    return None, "failed"
                with self.lock:
                    self.live.add(p)
                # A silent training must not outlive the budget either.
                clock = threading.Timer(max(0, self.left() * 3600), end, [p])
                clock.start()
                try:
                    for line in p.stdout:
                        out.write(line)
                        for m in self.pattern.finditer(line):
                            v = float(m[1])
                            if not math.isfinite(v):
                                how = "failed"
                                break
                            values.append(v)
                            if watch and watch(len(values), v):
                                how = "pruned"
                                break
                        if how != "done":
                            end(p)
                            break
                    p.wait()
                finally:
                    clock.cancel()
                    if p.poll() is None:
                        end(p)
                    with self.lock:
                        self.live.discard(p)
        finally:
            if lease:
                lab("lease", "free", lease["id"])
        if how == "done":
            if self.left() <= 0 or self.over.is_set():
                return None, "budget"
            if p.returncode or not values:
                return None, "failed"
            with self.lock:
                self.times.append((time.time() - t) / 3600)
        if not values:
            return None, how
        return (values[-1] if self.a.take == "last" or how == "pruned" else (min if self.a.goal == "min" else max)(values)), how

    def search(self):
        import warnings
        import optuna
        warnings.simplefilter("ignore", optuna.exceptions.ExperimentalWarning)
        from optuna.storages import JournalStorage
        from optuna.storages.journal import JournalFileBackend, JournalFileOpenLock
        from optuna.trial import TrialState
        optuna.logging.set_verbosity(optuna.logging.ERROR)
        file = os.path.join(self.dir, "journal.log")
        # The lock with a plain file: the usual one makes a symlink, which Windows doesn't allow everybody.
        storage = JournalStorage(JournalFileBackend(file, lock_obj=JournalFileOpenLock(file)))
        study = optuna.create_study(study_name="sweep", storage=storage, load_if_exists=True, direction="minimize" if self.a.goal == "min" else "maximize",
                                    sampler=optuna.samplers.TPESampler(multivariate=True, constant_liar=True, seed=self.a.seed + len(self.state["trials"]), n_startup_trials=min(10, max(4, self.a.max_runs // 4))),
                                    pruner=optuna.pruners.SuccessiveHalvingPruner(min_resource=self.a.grace, reduction_factor=3))
        for t in study.get_trials(deepcopy=False, states=(TrialState.RUNNING,)):  # cut off by a crash: try those again
            study.tell(t.number, state=TrialState.FAIL)
            study.enqueue_trial(t.params)
        if self.base and not study.get_trials(deepcopy=False):
            study.enqueue_trial(self.base)
        self.save(phase="searching")

        def worker():
            while not self.over.is_set():
                runs, hours = self.reserve()
                typical = sorted(self.times)[len(self.times) // 2] if self.times else 0
                with self.lock:
                    if self.state["runs"] + runs >= self.a.max_runs or self.left() <= hours + typical * 0.5:
                        return
                    self.state["runs"] += 1
                    trial = study.ask()
                    params = suggest(trial, self.space)

                def watch(i, v):
                    trial.report(v, i)
                    if i == self.a.grace:
                        with self.lock:
                            self.state.setdefault("early", []).append([params, v])
                    return trial.should_prune()
                value, how = self.train(params, self.a.seed, os.path.join(self.dir, "logs", f"trial-{trial.number}.log"), watch)
                if how == "done":
                    study.tell(trial, value)
                else:
                    study.tell(trial, state=TrialState.PRUNED if how == "pruned" else TrialState.FAIL)
                if how == "budget":
                    return
                with self.lock:
                    self.state[{"done": "done", "pruned": "pruned"}.get(how, "failed")] += 1
                    if how == "done":
                        self.state["trials"].append([trial.number + 1, value])
                    if self.state["failed"] >= 5 and not self.state["done"]:
                        self.over.set()
                try:
                    self.save(best=study.best_value, params=study.best_params)
                except ValueError:
                    self.save()
                print(f"  run {trial.number + 1}: {how}" + (f", {self.a.metric} {value:.5g}" if value is not None else "") + f"  {brief(params)}", file=sys.stderr, flush=True)
        with ThreadPoolExecutor(self.a.workers) as pool:
            for f in [pool.submit(worker) for _ in range(self.a.workers)]:
                f.result()
        if self.state["failed"] >= 5 and not self.state["done"]:
            self.save(phase="failed")
            sys.exit(f"The first {self.state['failed']} runs all failed. Look at {os.path.join(self.dir, 'logs', 'trial-0.log')}")
        if not self.state["done"]:
            self.save(phase="stopped")
            sys.exit("The budget ended before one run was finished. Give more time, or make the runs shorter")
        importance = importance_of(self.state.get("early", []), self.space)
        self.save(best=study.best_value, params=study.best_params, importance=importance)

    def confirm(self):
        """The winner and the baseline again on seeds that the search never saw. This, and not the best of the search, is the result."""
        if not self.a.confirm:
            return self.save(phase="finished")
        self.save(phase="confirming")
        same = self.base == self.state["params"]
        sides = {"best": self.state["params"], **({"baseline": self.base} if self.base and not same else {})}
        done = self.state["confirm"]
        todo = [(side, self.a.seed + 1000 + i) for i in range(self.a.confirm) for side in sides if f"{side} {self.a.seed + 1000 + i}" not in done]

        def one(job):
            side, seed = job
            with self.lock:
                if self.state["runs"] >= self.a.max_runs or self.left() <= 0:
                    return
                self.state["runs"] += 1
            value, how = self.train(sides[side], seed, os.path.join(self.dir, "logs", f"{side}-{seed}.log"))
            if how == "budget":
                return
            with self.lock:
                done[f"{side} {seed}"] = value
            self.save()
            print(f"  {side}, fresh seed {seed}: {'failed' if value is None else f'{value:.5g}'}", file=sys.stderr, flush=True)
        with ThreadPoolExecutor(self.a.workers) as pool:
            list(pool.map(one, todo))
        self.ledger(sides, done)

    def ledger(self, sides, done):
        ids = self.state.get("ids") or {}
        for side in ("baseline", "best"):
            if side in sides and side not in ids:
                x, code = lab("exp", "new", "--name", f"{self.a.name} {side}"[:40], "--metric", self.a.metric, "--goal", self.a.goal, "--change", brief(sides[side]), "--hypothesis", "The settings before the sweep" if side == "baseline" else f"The best of {self.state['done'] + self.state['pruned']} runs of a sweep, tried again on fresh seeds", *(["--baseline", ids["baseline"]] if side == "best" and "baseline" in ids else []))
                if code:
                    sys.exit(f"The ledger said: {x.get('error')}")
                ids[side] = x["id"]
                self.save(ids=ids)  # a sweep that is cut off here must not make them twice
            if side in sides:
                for key, v in done.items():
                    if key.startswith(side + " "):
                        lab("exp", "add", ids[side], "--key", f"{self.a.name} {key}", "--seed", key.split()[1], *(["--value", repr(v)] if v is not None else ["--failed", "the training failed"]), "--hours", self.times[-1] if self.times else 0)
        got = [v for k, v in done.items() if k.startswith("best ") and v is not None]
        confirmed = None
        if "baseline" in ids and "best" in ids:
            # Fresh seeds, so nothing was picked by them: the many runs of the search don't count as variants here.
            c, _ = lab("compare", ids["baseline"], ids["best"], "--variants", 1, *(["--useful", self.a.useful] if self.a.useful is not None else []), *(["--evidence", self.a.evidence] if self.a.evidence else []))
            if c.get("b"):
                confirmed = {"mean": c["b"]["mean"], "lo": c["b"]["lo"], "hi": c["b"]["hi"], "n": c["b"]["n"], "verdict": c["verdict"], "text": c["text"], "evidence": c.get("evidence")}
        elif got:
            x, _ = lab("exp", "show", ids["best"])
            confirmed = {"mean": x.get("mean"), "lo": x.get("lo"), "hi": x.get("hi"), "n": x.get("n"), "verdict": "same" if self.base else "alone", "text": "The baseline itself is the best of the search" if self.base else "No --baseline was named, so nothing says whether this is a gain"}
        self.save(phase="finished", confirmed=confirmed, ids=ids)

    def stop(self, *_):
        self.over.set()
        for p in list(self.live):
            end(p)


def importance_of(early, sp):
    """How much of the order of the runs each setting explains by itself, 0 to 1. Counts every run by its value at the first check, also the ones stopped there:
    Optuna's own importance looks at finished runs only, which already have good settings, and named the wrong one in 5 of 8 tries."""
    n = len(early)
    if n < 12 or len(sp) < 2:
        return {}
    order = sorted(range(n), key=lambda i: early[i][1])
    rank = [0] * n
    for place, i in enumerate(order):
        rank[i] = place
    mid, whole, out = (n - 1) / 2, sum((x - (n - 1) / 2) ** 2 for x in range(n)), {}
    for name, (kind, *_) in sp.items():
        v = [e[0][name] for e in early]
        if kind == "cat":
            bins = {}
            for i, x in enumerate(v):
                bins.setdefault(x, []).append(rank[i])
        else:
            by, bins = sorted(range(n), key=lambda i: v[i]), {}
            for place, i in enumerate(by):
                bins.setdefault(place * 4 // n, []).append(rank[i])
        k = len(bins)
        between = sum(len(b) * (sum(b) / len(b) - mid) ** 2 for b in bins.values()) / whole
        out[name] = round(max(0.0, 1 - (1 - between) * (n - 1) / max(1, n - k)), 3)  # without what chance alone explains
    return dict(sorted(out.items(), key=lambda x: -x[1]))


def brief(params):
    return ", ".join(f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}" for k, v in (params or {}).items())


def tell(s, as_json):
    c = s.get("confirmed") or {}
    v = c.get("verdict")
    if as_json:
        print(json.dumps({k: s.get(k) for k in ("name", "phase", "best", "params", "importance", "confirmed", "done", "pruned", "failed", "runs", "hours", "usd", "ids")}))
        return 0 if v == "real" else 2
    head = {"real": "BETTER, and proven on fresh seeds", "small": "BETTER, but by too little to matter", "worse": "WORSE than the baseline on fresh seeds: the search found luck", "noise": "NO REAL GAIN on fresh seeds: the best of the search was luck", "more": "NOT PROVEN: more fresh seeds are needed", "same": "THE BASELINE WON", "alone": "FOUND, without a baseline to beat"}
    print(f"{head.get(v, 'NOT FINISHED' if s.get('phase') != 'finished' else 'NOT CONFIRMED')}. {c.get('text', '')}")
    print(f"Best settings: {brief(s.get('params'))}")
    if s.get("best") is not None:
        print(f"In the search it had {s['metric']} {s['best']:.5g}" + (f"; on {c['n']} fresh seeds {c['mean']:.5g}. Report the second one." if c.get("mean") is not None else ". Don't report that: the best of many is partly luck."))
    if s.get("importance"):
        print("What mattered, as the share of the order it explains: " + ", ".join(f"{k} {x:.0%}" for k, x in s["importance"].items()) + (". Nothing stands out" if max(s["importance"].values()) < 0.2 else ""))
    print(f"Used: {s['runs']} runs of {s['max']} ({s['pruned']} stopped early, {s['failed']} failed), {s['hours']:.2f} of {s['maxHours']} h" + (f", ${s['usd']:.2f}" if s.get("usd") else "") + ".")
    print("Next: " + {"real": "use them, and write the verdict in the ledger.", "more": "run this again with a higher --confirm and --max-runs.", "alone": "name a --baseline next time."}.get(v, "keep the baseline, or search somewhere else."))
    return 0 if v == "real" else 2


def selftest():
    """Trainings with a known answer: one where the settings matter, one where nothing does."""
    import tempfile
    toy = r"""
import sys, math, random, time
lr, w, seed, matters = float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == "1"
r = random.Random(f"{lr} {w} {seed}")
end = 0.3 + (0.25 * (math.log10(lr) + 3) ** 2 if matters else 0)
for e in range(1, 10):
    print(f"epoch {e}/9 val_loss: {end + 1.5 * math.exp(-e / 2) + r.gauss(0, 0.02):.5f}", flush=True)
"""
    ok = True

    def check(name, good, seen):
        nonlocal ok
        ok &= bool(good)
        print(f"{'ok   ' if good else 'WRONG'} {name}: {seen}")
    with tempfile.TemporaryDirectory() as d:
        os.environ["MNM_MOD_DATA"] = os.path.join(d, "data")
        script = os.path.join(d, "toy.py")
        with open(script, "w") as f:
            f.write(toy)

        def go(name, matters, *more):
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "run", "--name", name, "--metric", "val_loss", "--goal", "min", "--param", "lr=log:1e-5..1e-1", "--param", "w=int:8..64", "--baseline", "lr=0.03,w=16", "--workers", "4", "--useful", "0.02", "--json", *more, "--", sys.executable, script, "{lr}", "{w}", "{seed}", matters], capture_output=True, text=True, encoding="utf-8")
            try:
                return json.loads(r.stdout.strip().splitlines()[-1]), r.returncode
            except (ValueError, IndexError):
                return {"error": r.stderr[-600:]}, r.returncode
        s, code = go("half", "1", "--max-runs", "12", "--max-hours", "1", "--confirm", "2")
        first = s.get("runs")
        check("a small budget is kept, and 2 seeds prove nothing", first == 12 and code == 2, (first, s.get("confirmed", s)))
        s, code = go("real", "1", "--max-runs", "40", "--max-hours", "1", "--confirm", "4")
        lr = (s.get("params") or {}).get("lr", 0)
        check("finds the learning rate (0.001) and proves it", code == 0 and 2e-4 < lr < 5e-3, (f"{lr:.2g}", (s.get("confirmed") or s).get("verdict", s)))
        check("weak runs are stopped early", s.get("pruned", 0) >= 5, f"{s.get('pruned')} of {s.get('runs')}")
        i = s.get("importance") or {}
        check("the setting that matters is named", i.get("lr", 0) > 0.25 and i.get("lr", 0) > 2 * i.get("w", 9), i)
        n, code = go("nothing", "0", "--max-runs", "40", "--max-hours", "1", "--confirm", "4")
        c = n.get("confirmed") or {}
        check("settings without effect: the winner isn't believed", c.get("verdict") in ("noise", "more", "small", "worse", "same"), c.get("verdict"))
        check("settings without effect: none is named", max((n.get("importance") or {"": 9}).values()) < 0.35, n.get("importance"))
        check("the best of the search looked better than it is", c.get("mean", 0) > (n.get("best") or 9), f"{n.get('best', 0):.4f} in the search, {c.get('mean', 0):.4f} on fresh seeds")
        s, code = go("clock", "1", "--max-runs", "500", "--max-hours", str(4 / 3600), "--confirm", "2")
        check("the time budget is hard", s.get("hours", 9) * 3600 < 8, f"{s.get('hours', 9) * 3600:.1f} s of 4 s, with the time to stop")
    return 0 if ok else 1


def main():
    args = sys.argv[1:]
    command = args[args.index("--") + 1:] if "--" in args else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["run", "show", "selftest"])
    for o in ("--name", "--metric", "--baseline", "--evidence"):
        p.add_argument(o)
    p.add_argument("--goal", choices=["min", "max"])
    p.add_argument("--param", action="append", default=[])
    p.add_argument("--take", choices=["last", "best"], default="last")
    for o, d in (("--max-runs", None), ("--workers", 1), ("--confirm", 5), ("--grace", 2), ("--seed", 0)):
        p.add_argument(o, type=int, default=d)
    for o in ("--max-hours", "--max-usd", "--usd-per-hour", "--gb", "--useful"):
        p.add_argument(o, type=float)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(args[: args.index("--")] if "--" in args else args)
    if a.what == "selftest":
        return selftest()
    if not a.name or not re.search(r"\w", a.name) or len(a.name) > 30:
        p.error("--name, of at most 30 characters")
    if a.what == "show":
        s = Sweep.read(type("At", (), {"dir": data("sweeps", re.sub(r"[^\w.-]+", "-", a.name))}))
        return tell(s, a.json) if s else sys.exit(f'There is no sweep "{a.name}"')
    if not (a.metric and a.goal and a.param and a.max_runs and a.max_hours and command):
        p.error("run needs --metric, --goal, --param, --max-runs, --max-hours and a command after --")
    if a.max_usd and not a.usd_per_hour:
        p.error("--max-usd needs --usd-per-hour, the price of the machine")
    if a.workers < 1 or a.confirm < 0 or a.grace < 1:
        p.error("--workers and --grace are at least 1, --confirm at least 0")
    text = " ".join(command)
    for n in (*space(a.param), "seed"):
        if "{" + n + "}" not in text:
            sys.exit(f"The command has no {{{n}}}, so the training would never hear of it")
    if a.max_runs < a.confirm * (2 if a.baseline else 1) + 4:
        sys.exit(f"--max-runs {a.max_runs} leaves less than 4 runs to search, because the confirmation takes {a.confirm * (2 if a.baseline else 1)}")
    s = Sweep(a, command)
    signal.signal(signal.SIGTERM, s.stop)
    try:
        s.search()
        s.confirm()
    except KeyboardInterrupt:
        s.stop()
        s.save(phase="stopped")
        print("Stopped. The same command goes on from here.", file=sys.stderr)
        return 1
    return tell(s.state, a.json)


if __name__ == "__main__":
    sys.exit(main())
