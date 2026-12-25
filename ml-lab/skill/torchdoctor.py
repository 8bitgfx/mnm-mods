"""Finds what is wrong with a PyTorch training. Runs in the project's own Python: it needs torch there and installs nothing.

  python torchdoctor.py check adapter.py [--device cuda] [--steps 150] [--json] [--evidence <project>]
  python torchdoctor.py template        prints an adapter to fill in
  python torchdoctor.py selftest        planted bugs it must find, and sound trainings it must leave alone

Or inside a training loop, next to optimizer.step():
  from torchdoctor import Probe
  probe = Probe(model, optimizer, every=50, total=5000)
  ... after optimizer.step():  probe.log(step, loss=loss, val_loss=None)

Exit codes: 0 nothing found, 2 something found, 1 it couldn't look.
"""
import argparse, copy, hashlib, importlib.util, inspect, json, math, os, sys, time

try:
    import torch
except ImportError:
    torch = None

TEMPLATE = '''# Tells the doctor how this training is put together. It is called several times and must give a fresh start each time.
import torch, torch.nn.functional as F

def make(seed, device):
    torch.manual_seed(seed)
    from my_project import build_model, train_loader, val_loader   # your own code, exactly as the training uses it
    model = build_model().to(device)
    return {
        "model": model,
        "optimizer": torch.optim.AdamW(model.parameters(), lr=3e-4),
        "train": train_loader(),                                    # a DataLoader, or any list of batches
        "loss": lambda model, batch: F.cross_entropy(model(batch[0]), batch[1]),
        # Each of these is optional and lets the doctor see more:
        "forward": lambda model, batch: model(batch[0]),            # the raw outputs: logits, before any softmax
        "labels": lambda batch: batch[1],
        "val": val_loader(),
        "task": "classify",                                         # classify, regress or lm (a causal language model)
        # "step": lambda model, batch, optimizer: train_step(...),  # your own step with backward, clipping and zero_grad
        # "frozen": ["backbone."],                                  # parameters that are frozen on purpose
    }
'''


# ---- small helpers

def move(x, device):
    if torch.is_tensor(x):
        return x.to(device)
    if isinstance(x, dict):
        return {k: move(v, device) for k, v in x.items()}
    if isinstance(x, tuple) and hasattr(x, "_fields"):
        return type(x)(*(move(v, device) for v in x))
    if isinstance(x, (list, tuple)):
        return type(x)(move(v, device) for v in x)
    return x


def tensors(x):
    if torch.is_tensor(x):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from tensors(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from tensors(v)


def swap(x, old, new):
    """The same batch with one tensor in another's place."""
    if x is old:
        return new
    if isinstance(x, dict):
        return {k: swap(v, old, new) for k, v in x.items()}
    if isinstance(x, tuple) and hasattr(x, "_fields"):
        return type(x)(*(swap(v, old, new) for v in x))
    if isinstance(x, (list, tuple)):
        return type(x)(swap(v, old, new) for v in x)
    return x


def digest(batch):
    h = hashlib.sha256()
    for t in tensors(batch):
        h.update(t.detach().cpu().contiguous().flatten().float().numpy().tobytes())
    return h.hexdigest()


def norm(all_):
    all_ = [g.detach().float().norm() for g in all_]
    return float(torch.stack(all_).norm()) if all_ else 0.0


def g3(x):
    return f"{x:.3g}"


class Report:
    def __init__(self):
        self.found = []

    def add(self, id_, level, text, evidence="", fix=""):
        self.found.append({"id": id_, "level": level, "text": text, "evidence": evidence, "fix": fix})

    def guard(self, id_, work):
        """A check that can't run says so and doesn't hide the others."""
        try:
            work()
        except Exception as e:  # noqa: BLE001 - the user's own code runs in here
            self.add(id_, "skip", f"couldn't be checked: {type(e).__name__}: {str(e).splitlines()[0][:160] if str(e) else ''}")


RELU = ("ReLU", "ReLU6")


def examine(make, device="cpu", steps=150, seconds=60):
    """Every check. `make(seed, device)` gives a fresh model, optimizer and data each time."""
    r = Report()

    def fresh(seed=0):
        kit = make(seed, device)
        missing = [k for k in ("model", "loss", "train") if k not in kit]
        if missing:
            raise SystemExit(f"make() has to return {', '.join(missing)}")
        kit.setdefault("optimizer", torch.optim.Adam(kit["model"].parameters(), lr=1e-3))
        return kit

    kit = fresh()
    model, loss_of, train = kit["model"], kit["loss"], kit["train"]
    task, frozen_ok = kit.get("task"), tuple(kit.get("frozen", ()))
    batches, waits, it, t = [], [], iter(train), time.perf_counter()
    for _ in range(8):
        try:
            b = next(it)
        except StopIteration:
            break
        waits.append(time.perf_counter() - t)
        batches.append(b)
        t = time.perf_counter()
    if not batches:
        raise SystemExit("The training data has no batches")
    batch = move(batches[0], device)
    was_training = model.training
    labels_of = kit.get("labels")

    # ---- the data
    def data():
        for i, x in enumerate(tensors(batches[0])):
            if x.is_floating_point():
                if not torch.isfinite(x).all():
                    r.add("inputs", "bad", f"tensor {i} of the first batch holds nan or infinite numbers", f"{int((~torch.isfinite(x)).sum())} of them", "Clean them, or find the preprocessing step that makes them")
                elif x.numel() > 16 and x.dim() > 1 and (abs(float(x.mean())) > 20 or float(x.std()) > 20):
                    r.add("inputs", "warn", "the inputs aren't normalised", f"mean {g3(float(x.mean()))}, spread {g3(float(x.std()))}", "Scale them to mean 0 and spread 1 with numbers from the training set only")
                elif x.numel() > 64 and x.dim() > 1 and float(x.std()) == 0:
                    r.add("inputs", "bad", f"tensor {i} of the batch is the same number everywhere", g3(float(x.flatten()[0])), "Look at what the dataset returns")
    r.guard("inputs", data)

    def labels():
        if not labels_of:
            return
        ys = [labels_of(b) for b in batches]
        y = torch.cat([v.flatten() for v in ys])
        if task == "regress":
            if float(y.float().std()) == 0:
                r.add("labels", "bad", "every target is the same number", g3(float(y[0])), "Look at how the targets are read")
            return
        if y.is_floating_point():
            return
        real = y[y != -100]
        if len(real) == 0:
            r.add("labels", "bad", "every label is masked out (-100)", "", "Check the masking: nothing is learned")
            return
        if len(real) >= 16 and len(real.unique()) == 1:
            r.add("labels", "bad", f"all {len(real)} labels in {len(batches)} batches are {int(real[0])}", "", "Look at how the labels are read")
        elif task == "classify":
            # Sorted data: inside each batch far fewer classes than over all batches.
            inside = sum(len(v.unique()) for v in ys) / len(ys)
            overall, size = len(real.unique()), len(ys[0].flatten())
            p = torch.bincount(real - real.min()).float() / len(real)
            expected = float((1 - (1 - p) ** size).sum())
            if len(ys) >= 3 and expected >= 1.8 and inside < 0.6 * expected:
                r.add("order", "bad", "each batch holds only a few of the classes, so the data comes in order", f"{inside:.1f} classes in a batch, {expected:.1f} expected from {overall} when shuffled", "shuffle=True for the training loader")
        if kit.get("forward"):
            with torch.no_grad():
                out = kit["forward"](model, batch)
            if torch.is_tensor(out) and out.dim() >= 2 and task in ("classify", "lm"):
                wide = out.shape[-1] if task == "lm" or out.dim() == 2 else out.shape[1]
                if int(real.max()) >= wide or int(real.min()) < 0:
                    r.add("labels", "bad", f"labels go from {int(real.min())} to {int(real.max())}, but the model has {wide} outputs", "", "Labels have to be 0 to outputs - 1")
    r.guard("labels", labels)

    def conflicts():
        if not labels_of or task != "classify":
            return
        seen, total, clash, twice = {}, 0, 0, 0
        for b in batches:
            x = next((v for v in tensors(b) if v.dim() > 1), None)
            y = labels_of(b).flatten()
            if x is None or len(x) != len(y):
                return
            for row, label in zip(x, y.tolist()):
                k = hashlib.md5(row.detach().cpu().contiguous().flatten().float().numpy().tobytes()).digest()
                total += 1
                if k in seen:
                    twice += 1
                    clash += seen[k] != label
                seen.setdefault(k, label)
        if clash > 0.02 * total and clash >= 3:
            r.add("labels", "bad", "the same input comes with different labels", f"{clash} of {total} examples", "Inputs and labels don't belong together: check sorting, joining and shuffling of the two")
    r.guard("conflicts", conflicts)

    def shuffling():
        again = [digest(b) for _, b in zip(range(3), iter(train))]
        first = [digest(b) for b in batches[:3]]
        if len(first) >= 3 and again == first and hasattr(train, "dataset"):
            r.add("shuffle", "warn", "two passes over the training data give the same batches in the same order", "", "shuffle=True, or a sampler that is reseeded for each epoch. Fine if you do it on purpose")
    r.guard("shuffle", shuffling)

    # ---- the model at the start
    def modes():
        if not was_training:
            r.add("mode", "bad", "the model comes in eval mode, so dropout and batch norm don't train", "model.training is False", "model.train() before the training and after each evaluation")
        off = [n for n, m in model.named_modules() if n and not m.training and any(True for _ in m.parameters())]
        if was_training and off and not all(any(n.startswith(f.rstrip(".")) for f in frozen_ok) for n in off):
            r.add("mode", "warn", f"{len(off)} parts are in eval mode while the model trains", ", ".join(off[:4]), "Fine for a frozen backbone (name it in \"frozen\"), else call model.train()")
    r.guard("mode", modes)
    model.train()

    def outputs():
        if not kit.get("forward") or task not in ("classify", "lm"):
            return
        with torch.no_grad():
            out = kit["forward"](model, batch)
        if torch.is_tensor(out) and out.dim() >= 2 and out.shape[-1] > 1:
            o = out.float()
            if bool((o >= 0).all()) and bool(((o.sum(-1) - 1).abs() < 1e-3).all()):
                r.add("softmax", "bad", "the outputs are already probabilities: a softmax sits before the loss", "every row sums to 1", "Return the raw logits. cross_entropy does the softmax itself, and twice makes the gradients tiny")
            elif bool((o <= 1e-6).all()) and bool(((o.exp().sum(-1) - 1).abs() < 1e-3).all()) and "nll" not in inspect.getsource(loss_of):
                r.add("softmax", "warn", "the outputs are already log-probabilities", "", "Right for nll_loss, harmless but useless before cross_entropy")
    r.guard("softmax", outputs)

    def start():
        # On several batches, because one alone swings.
        with torch.no_grad():
            got = [float(loss_of(model, move(b, device))) for b in batches[:4]]
        l0 = sum(got) / len(got)
        if not math.isfinite(l0):
            r.add("start", "bad", f"the very first loss is {l0}", "", "Look for a log of 0, a division by 0 or inputs that aren't numbers")
            return
        if task in ("classify", "lm") and kit.get("forward"):
            with torch.no_grad():
                out = kit["forward"](model, batch)
            classes = out.shape[-1] if task == "lm" or out.dim() == 2 else out.shape[1]
            if classes > 1:
                want = math.log(classes)
                if l0 > 1.7 * want + 0.3:
                    r.add("start", "warn", f"the first loss is {g3(l0)}, and guessing gives {g3(want)}", f"ln({classes})", "The last layer starts too large or the inputs aren't scaled. Smaller init for the head")
                elif l0 < 0.5 * want and not kit.get("pretrained"):
                    r.add("start", "bad", f"the first loss is {g3(l0)}, far under the {g3(want)} of guessing", f"ln({classes})", "An untrained model can't know that: the label is in the input, or the loss is averaged over masked parts. For a pretrained model say \"pretrained\": True")
    r.guard("start", start)

    # ---- which parameters learn
    def parameters():
        ps = dict(model.named_parameters())
        held = {id(p) for g in kit["optimizer"].param_groups for p in g["params"]}
        still = [n for n, p in ps.items() if not p.requires_grad and not n.startswith(frozen_ok or ("\0",))]
        if still:
            r.add("frozen", "bad" if len(still) == len(ps) else "warn", f"{len(still)} of {len(ps)} parameters are frozen", ", ".join(still[:4]), "requires_grad = True, or name them in \"frozen\" when that is meant")
        out = [n for n, p in ps.items() if p.requires_grad and id(p) not in held]
        if out:
            r.add("optimizer", "bad", f"{len(out)} trainable parameters aren't in the optimizer, so they never change", ", ".join(out[:4]), "Build the optimizer after the whole model, from model.parameters()")
        lost = len(held - {id(p) for p in ps.values()})
        if lost and not out:
            r.add("optimizer", "warn", f"the optimizer holds {lost} parameters that aren't in this model", "", "Was the model replaced after the optimizer was made?")
        model.zero_grad(set_to_none=True)
        loss_of(model, batch).backward()
        none = [n for n, p in ps.items() if p.requires_grad and p.grad is None]
        if none:
            r.add("unused", "warn" if len(none) < 0.5 * len(ps) else "bad", f"{len(none)} parameters get no gradient: nothing in the loss uses them", ", ".join(none[:4]), "A layer that isn't called, a detach(), or .data and .item() in between")
        norms = {n: float(p.grad.float().norm()) for n, p in ps.items() if p.grad is not None}
        bad = [n for n, v in norms.items() if not math.isfinite(v)]
        if bad:
            r.add("gradients", "bad", f"{len(bad)} gradients are nan or infinite in the first step", ", ".join(bad[:4]), "torch.autograd.set_detect_anomaly(True) names the operation")
            return
        total = norm([p.grad for p in ps.values() if p.grad is not None])
        if total == 0:
            r.add("gradients", "bad", "every gradient is exactly 0", "", "The loss doesn't depend on the weights, or every unit is dead")
        elif total > 100:
            r.add("gradients", "warn", f"the gradients are large at the start: norm {g3(total)}", "", "Clip them (torch.nn.utils.clip_grad_norm_), scale the inputs, or lower the learning rate")
        weights = [(n, norms[n] / max(1e-12, ps[n].numel() ** 0.5)) for n in norms if ps[n].dim() > 1]
        if len(weights) >= 4 and total > 0:
            half = len(weights) // 2
            first, last = sorted(v for _, v in weights[:half])[half // 2], sorted(v for _, v in weights[half:])[(len(weights) - half) // 2]
            if last > 0 and first / last < 1e-3:
                r.add("vanishing", "bad", "the gradients die out on the way to the first layers", f"the first half gets {g3(first / last)} of what the last half gets", "Residual connections, normalisation, ReLU or GELU instead of sigmoid or tanh, and a fitting init")
            elif last > 0 and first / last > 1e3:
                r.add("exploding", "bad", "the gradients grow on the way to the first layers", f"{g3(first / last)} times", "Normalisation, a smaller init, clipping")
    r.guard("parameters", parameters)

    # ---- what flows between the examples of a batch
    def mixing():
        if not kit.get("forward"):
            return
        x = next((v for v in tensors(batch) if v.is_floating_point() and v.dim() > 1 and len(v) > 1), None)
        model.eval()
        try:
            if x is not None:
                probe = x.detach().clone().requires_grad_(True)
                out = kit["forward"](model, swap(batch, x, probe))
                if torch.is_tensor(out) and out.shape[0] == x.shape[0]:
                    out[0].float().sum().backward()
                    g = probe.grad.abs().flatten(1).sum(1)
                    if float(g[1:].max()) > 1e-6 * max(float(g[0]), 1e-12):
                        r.add("mixing", "bad", "the output for one example depends on the other examples in the batch", "gradient of output 0 with regard to input 1 isn't 0", "Look for view or reshape where a transpose was meant, and for a softmax or mean over dimension 0")
            elif task == "lm":
                x = next((v for v in tensors(batch) if not v.is_floating_point() and v.dim() == 2 and v.shape[1] > 4), None)
                if x is not None:
                    other = x.clone()
                    cut = x.shape[1] // 2
                    other[:, cut:] = torch.roll(other[:, cut:], 1, 1).flip(1)
                    with torch.no_grad():
                        a, b = kit["forward"](model, batch), kit["forward"](model, swap(batch, x, other))
                    if not torch.equal(other, x) and x.shape[1] - a.shape[1] in (0, 1) and float((a[:, :cut].float() - b[:, :cut].float()).abs().max()) > 1e-3 * float(a.float().abs().max()):
                        r.add("future", "bad", "the outputs for early tokens change with later tokens: the model sees the future", f"tokens before {cut} changed", "The causal mask is missing or shifted")
        finally:
            model.train()
            model.zero_grad(set_to_none=True)
    r.guard("mixing", mixing)

    def dead():
        quiet, hooks = {}, []

        def hook(name):
            def f(_, __, out):
                o = out.detach()
                if o.dim() < 2:
                    return
                o = o.transpose(1, -1) if o.dim() == 4 else o
                alive = (o.reshape(-1, o.shape[-1]) > 0).any(0)
                quiet[name] = quiet.get(name, torch.zeros_like(alive)) | alive
            return f
        for n, m in model.named_modules():
            if type(m).__name__ in RELU:
                hooks.append(m.register_forward_hook(hook(n)))
        try:
            with torch.no_grad():
                for b in batches[:4]:
                    loss_of(model, move(b, device))
        finally:
            for h in hooks:
                h.remove()
        bad = {n: 1 - float(a.float().mean()) for n, a in quiet.items()}
        worst = max(bad.items(), key=lambda x: x[1], default=None)
        if worst and worst[1] > 0.4:
            r.add("dead", "bad" if worst[1] > 0.9 else "warn", f"{worst[1]:.0%} of the units after {worst[0]} are never on", f"over {min(4, len(batches))} batches", "Dead ReLU: a strongly negative bias, a learning rate that was too high, or a bad init. Try LeakyReLU or GELU")
    r.guard("dead", dead)

    # ---- one step, and one batch learned by heart
    def step_of(k):
        if k.get("step"):
            return lambda b: k["step"](k["model"], b, k["optimizer"])

        def f(b):
            k["optimizer"].zero_grad(set_to_none=True)
            k["loss"](k["model"], b).backward()
            k["optimizer"].step()
        return f

    def zero_grad():
        if not kit.get("step"):
            return
        k = fresh(1)
        m, go, b = k["model"], step_of(k), move(batches[0], device)
        m.train()
        ps = [p for p in m.parameters() if p.requires_grad]
        go(b)
        kept = [None if p.grad is None else p.grad.detach().clone() for p in ps]
        # What the second step's gradient should be, from the same weights and the same dropout.
        twin = copy.deepcopy(m)
        twin.zero_grad(set_to_none=True)
        state = torch.random.get_rng_state()
        k["loss"](twin, b).backward()
        torch.random.set_rng_state(state)
        caught = []
        hook = k["optimizer"].register_step_pre_hook(lambda *_: caught.append([None if p.grad is None else p.grad.detach().clone() for p in ps]))
        go(b)
        hook.remove()
        if not caught:
            r.add("step", "bad", "the training step never calls optimizer.step()", "", "Without it nothing learns")
            return
        clean = [p.grad for p in twin.parameters() if p.requires_grad]
        pairs = [(c, g, o) for c, g, o in zip(caught[0], clean, kept) if c is not None and g is not None and o is not None]
        if not pairs:
            return
        sure = sum(float((c - (g + o)).float().norm() ** 2) for c, g, o in pairs) ** 0.5
        right = sum(float((c - g).float().norm() ** 2) for c, g, o in pairs) ** 0.5
        if sure < 0.2 * right and right > 0:
            r.add("zero_grad", "bad", "gradients pile up from step to step", "the second step used the sum of both", "optimizer.zero_grad() in every step, unless you accumulate on purpose")
    r.guard("zero_grad", zero_grad)

    def learn(k, count, opt=None):
        if opt:
            k["optimizer"], k["step"] = opt(k["model"]), None
        m, go, b = k["model"], step_of(k), move(batches[0], device)
        m.train()
        with torch.no_grad():
            first = float(k["loss"](m, b))
        best, ratio, until = first, [], time.perf_counter() + seconds / 3
        for i in range(count):
            old = [p.detach().clone() for p in m.parameters() if p.requires_grad] if i in (0, 5, 20) else None
            go(b)
            if old:
                new = [p.detach() for p in m.parameters() if p.requires_grad]
                pairs = [(float((a - o).float().norm()), float(o.float().norm())) for a, o in zip(new, old) if a.dim() > 1]
                ratio += [d / w for d, w in pairs if w > 0]
            if i % 10 == 9 or i == count - 1:
                with torch.no_grad():
                    now = float(k["loss"](m, b))
                if not math.isfinite(now):
                    return first, now, ratio, i + 1
                best = min(best, now)
            if time.perf_counter() > until:
                break
        return first, best, ratio, i + 1

    def one_batch():
        floor = 0.0
        if task == "regress":
            floor = 0.0
        first, best, ratio, n = learn(fresh(2), steps)
        ratio.sort()
        mid = ratio[len(ratio) // 2] if ratio else 0
        if not math.isfinite(best):
            r.add("one_batch", "bad", f"the loss becomes {best} after {n} steps on a single batch", f"weights move by {g3(mid)} of themselves in a step", "Lower the learning rate by 10 times, and clip the gradients")
            return
        good = best < 0.2 * first + floor
        if mid > 0.1:
            r.add("updates", "bad" if not good else "warn", f"each step changes the weights by {mid:.0%}", "about 0.1% is usual", "The learning rate is far too high")
        elif 0 < mid < 3e-6 and not good:
            r.add("updates", "warn", f"each step changes the weights by only {g3(mid)} of themselves", "about 0.001 is usual", "The learning rate is far too low")
        elif mid == 0:
            r.add("updates", "bad", "a training step doesn't change the weights at all", "", "Learning rate 0, everything frozen, or the optimizer holds another model")
        if good:
            r.add("one_batch", "ok", f"it can learn one batch by heart: {g3(first)} to {g3(best)} in {n} steps")
            return
        f2, b2, _, n2 = learn(fresh(2), steps, lambda m: torch.optim.Adam([p for p in m.parameters() if p.requires_grad], lr=1e-3))
        if math.isfinite(b2) and b2 < 0.2 * f2:
            r.add("one_batch", "bad", f"it can't learn even one batch: {g3(first)} to {g3(best)} in {n} steps. With plain Adam at 0.001 it can ({g3(b2)})", "", "So the model is fine, and the optimizer, its learning rate or the training step is not")
        else:
            r.add("one_batch", "bad" if best > 0.6 * first else "warn", f"it can't learn even one batch: {g3(first)} to {g3(best)} in {n} steps, and plain Adam gets to {g3(b2)}", "", "The model, the loss or the labels are at fault, not the learning rate. Fix the other findings first. With heavy dropout or label smoothing some loss stays: try it without")
    r.guard("one_batch", one_batch)

    # ---- speed, and 16 bit
    def speed():
        k = fresh(3)
        go = step_of(k)
        k["model"].train()
        b = move(batches[0], device)
        go(b)
        if device.startswith("cuda"):
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        for _ in range(4):
            go(b)
        if device.startswith("cuda"):
            torch.cuda.synchronize()
        each, wait = (time.perf_counter() - t0) / 4, sorted(waits[1:])[len(waits[1:]) // 2] if len(waits) > 2 else 0
        if wait > 0.5 * each and wait > 0.005:
            r.add("loader", "warn", f"the GPU waits for data: {wait * 1000:.0f} ms to load a batch, {each * 1000:.0f} ms to train on it", "", "num_workers, pin_memory, or prepare the data once and keep it")
    r.guard("loader", speed)

    def mixed():
        if not device.startswith("cuda"):
            r.add("mixed", "skip", "16 bit was not tried, because this ran without a GPU")
            return
        k = fresh(4)
        m, b = k["model"], move(batches[0], device)
        if next(m.parameters()).dtype != torch.float32:
            return
        scaler = torch.amp.GradScaler("cuda", init_scale=2.0 ** 16)
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16):
            loss = float(k["loss"](m, b))
        with torch.no_grad():
            full = float(k["loss"](m, b))
        if not math.isfinite(loss) and math.isfinite(full):
            r.add("mixed", "warn", f"with fp16 the loss is {loss}, with fp32 {g3(full)}", "", "Numbers over 65504 come up. Use bf16, or compute that part in fp32")
            return
        skipped = 0
        for _ in range(12):
            k["optimizer"].zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.float16):
                loss = k["loss"](m, b)
            scaler.scale(loss).backward()
            before = scaler.get_scale()
            scaler.step(k["optimizer"])
            scaler.update()
            skipped += scaler.get_scale() < before
        if skipped > 8:
            r.add("mixed", "warn", f"with fp16 {skipped} of 12 steps overflow, even with a falling loss scale", "", "Use bf16")
    r.guard("mixed", mixed)
    return r.found


# ---- inside a running training

class Probe:
    """Prints one JSON line every `every` steps, which ML Lab's watch reads: loss, gradient norm, how far the weights move, peak memory. Warns once for each kind of trouble."""

    def __init__(self, model, optimizer, every=50, total=None):
        self.model, self.every, self.total = model, max(1, every), total
        self.count, self.old, self.grad, self.ratio, self.told, self.bad = 0, None, None, None, set(), 0
        optimizer.register_step_pre_hook(self._before)
        optimizer.register_step_post_hook(self._after)

    def _before(self, *_):
        self.count += 1
        self.old = None
        if self.count % self.every and self.count > 1:
            return
        ps = [p for p in self.model.parameters() if p.grad is not None]
        self.grad = norm([p.grad for p in ps])
        self.old = [(p, p.detach().clone()) for p in ps if p.dim() > 1]

    def _after(self, *_):
        if self.old:
            moved = norm([p.detach() - o for p, o in self.old])
            self.ratio = moved / max(1e-12, norm([o for _, o in self.old]))
            self.old = None

    def warn(self, id_, text):
        if id_ not in self.told:
            self.told.add(id_)
            print(f"[ml-lab] WARNING {text}", flush=True)

    def log(self, step, **numbers):
        if step % self.every and not any(k.startswith("val") and v is not None for k, v in numbers.items()):
            return
        line = {"step": int(step)}
        if self.total:
            line["total_steps"] = int(self.total)
        for k, v in numbers.items():
            if v is not None:
                line[k] = float(v)
        if self.grad is not None:
            line["grad_norm"] = self.grad
        if self.ratio is not None:
            line["update_ratio"] = self.ratio
        if torch.cuda.is_available() and torch.cuda.is_initialized():
            line["gpu_peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30 + 0.45, 3)  # with what CUDA itself takes
        print(json.dumps({k: (float(f"{v:.6g}") if isinstance(v, float) and math.isfinite(v) else v) for k, v in line.items()}), flush=True)
        if self.grad is not None and not math.isfinite(self.grad):
            self.bad += 1
            if self.bad >= 2:
                self.warn("grad", "the gradients are nan or infinite again and again")
        else:
            self.bad = 0
        if self.ratio is not None and self.ratio > 0.1:
            self.warn("ratio", f"one step moves the weights by {self.ratio:.0%}: the learning rate is far too high")
        if not self.model.training and not any(k.startswith("val") for k in numbers):
            self.warn("mode", "the model is in eval mode while it trains: call model.train() after each evaluation")


# ---- the command line

def load(file):
    path = os.path.abspath(file)
    if not os.path.isfile(path):
        raise SystemExit(f"There is no {file}")
    for p in (os.getcwd(), os.path.dirname(path)):
        if p not in sys.path:
            sys.path.insert(0, p)
    spec = importlib.util.spec_from_file_location("ml_lab_adapter", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    if not hasattr(m, "make"):
        raise SystemExit(f"{file} has no make(seed, device). See: torchdoctor.py template")
    return m.make


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["check", "template", "selftest"])
    p.add_argument("adapter", nargs="?")
    p.add_argument("--device")
    p.add_argument("--steps", type=int, default=150)
    p.add_argument("--json", action="store_true")
    p.add_argument("--evidence", metavar="PROJECT")
    a = p.parse_args()
    if a.what == "template":
        print(TEMPLATE)
        return 0
    if torch is None:
        print("This Python has no torch. Run the doctor with the Python of the project's own training; it installs nothing.", file=sys.stderr)
        return 1
    device = a.device or ("cuda" if torch.cuda.is_available() else "cpu")
    if a.what == "selftest":
        from torchdoctor_cases import selftest
        return selftest(examine, device, a.json)
    if not a.adapter:
        p.error("which adapter? Make one from: torchdoctor.py template")
    try:
        found = examine(load(a.adapter), device, a.steps)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"The training couldn't be set up: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    from mnm_evidence import save
    bad, warn = [f for f in found if f["level"] == "bad"], [f for f in found if f["level"] == "warn"]
    verdict = "sick" if bad else "doubtful" if warn else "healthy"
    file = save(a.evidence, "doctor", os.path.basename(a.adapter), verdict, not bad, " ".join(["torchdoctor.py", *sys.argv[1:]]), [a.adapter], found=found) if a.evidence else None
    if a.json:
        print(json.dumps({"verdict": verdict, "device": device, "found": found, "evidence": file}))
    else:
        head = {"sick": f"SICK: {len(bad)} thing{'s' if len(bad) != 1 else ''} to fix before any tuning", "doubtful": f"DOUBTFUL: {len(warn)} thing{'s' if len(warn) != 1 else ''} to look at", "healthy": "HEALTHY: none of the usual bugs. That doesn't mean that the idea is good"}
        print(f"{head[verdict]}. Looked on {device}.")
        for f in sorted(found, key=lambda f: ["bad", "warn", "ok", "skip"].index(f["level"])):
            print(f"\n{f['level'].upper():5} {f['id']}: {f['text']}" + (f" ({f['evidence']})" if f["evidence"] else ""))
            if f["fix"]:
                print(f"      Fix: {f['fix']}")
        if file:
            print(f"\nEvidence: {file}")
        print("\nNext: " + ("fix the first one, then run this again. One bug often causes several findings." if bad or warn else "train with seeds, and compare with a baseline."))
    return 2 if bad or warn else 0


if __name__ == "__main__":
    sys.exit(main())
