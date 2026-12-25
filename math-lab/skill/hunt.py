# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = []
# ///
"""Counterexample hunter: tries to break a claim, and says exactly what it covered. It never says "true" of an endless domain."""
import sys
sys.dont_write_bytecode = True  # a mod's files have to stay as the user approved them
import ast, multiprocessing as mp, random, time
from fractions import Fraction
import mlab, things
from mlab import FAIL, OPEN, PASS, Problem, result
from things import Domain, Skip

ABOUT = """Looks for a counterexample to a claim: every small case first, then random ones, then climbing towards trouble (with --margin), then it shrinks what it found."""
EPILOG = """examples:
  hunt.py claim "is_prime(n*n+n+41)" --var "n=ints(0)"
  hunt.py claim "gcd(a,b)*lcm(a,b)==a*b" --var "a=ints(1)" --var "b=ints(1)"
  hunt.py claim "g.clique()>=3 or g.independent()>=3" --var "g=graphs(6,6)"
  hunt.py claim "x*x+1>=2*x" --var "x=rationals()" --margin "x*x+1-2*x"
  hunt.py file claim.py --seconds 60

domains: ints(lo,hi) rationals(lo,hi) bools() choice(a,b,..) tuples(domain,n) lists(domain,lo,hi) strings("ab",lo,hi)
         perms(lo,hi) subsets(n) graphs(lo,hi,iso=True) matrices(rows,columns,domain). Leave hi out for no limit.
helpers: """ + " ".join(k for k in things.HELPERS) + """
         graph g: g.n g.edges g.degree(v) g.degrees g.has(a,b) g.connected() g.clique() g.independent() g.triangles() g.chromatic()
         g.bipartite() g.diameter() g.girth() g.hamiltonian() g.complement()
claim file: Python with VARS = {"n": ints(0)}, def claim(n), and if you like def given(n) and def margin(n). It may import the standard library.
A claim runs as ordinary Python on this computer, so give it only claims that you or your team wrote."""


def load(req):
    """Domains, and the claim, condition and margin as functions."""
    space = {**things.HELPERS, **things.DOMAINS, "__name__": "claim"}
    try:
        if req["cmd"] == "file":
            text = req["path"]["text"]
            trees = [ast.parse(text)]
            exec(compile(trees[0], "claim.py", "exec"), space)
            doms, fns = space.get("VARS"), {k: space.get(k) for k in ("claim", "given", "margin")}
            if not isinstance(doms, dict) or not callable(fns["claim"]):
                raise Problem("the file needs VARS = {name: domain} and def claim(...)")
            said = (ast.get_docstring(trees[0]) or req["path"]["file"]).strip()
        else:
            doms = {}
            for v in req["var"] or []:
                name, eq, how = v.partition("=")
                if not eq or not name.strip().isidentifier():
                    raise Problem(f'--var "{v}": write it as "n=ints(0)"')
                doms[name.strip()] = eval(how, space)
            args, trees, fns = ", ".join(doms), [], {}
            for k in ("claim", "given", "margin"):
                t = req.get(k)
                if t:
                    trees.append(ast.parse(t.strip(), mode="eval"))
                fns[k] = eval(f"lambda {args}: ({t})", space) if t else None
            said = req["claim"]
    except Problem:
        raise
    except Exception as e:
        raise Problem(f"can't read the claim: {e.__class__.__name__}: {mlab.cut(e, 200)}")
    if not doms or not all(isinstance(d, Domain) for d in doms.values()):
        raise Problem("the claim needs at least one variable with a domain, such as n=ints(0)")
    return doms, fns, said, rounds(trees, doms)


def numbers(d):
    """What a domain gives: "exact" fractions, "whole" numbers (and all that isn't a number), "rounded" ones."""
    if isinstance(d, things.rationals):
        return {"exact"}
    if isinstance(d, things.matrices):
        return numbers(d.flat)
    if isinstance(d, things.lists):
        return numbers(d.of)
    if isinstance(d, (things.tuples, things.choice, list, tuple)):
        return set().union(*map(numbers, d.of if isinstance(d, things.choice) else d.doms if isinstance(d, things.tuples) else d))
    return {"exact" if isinstance(d, Fraction) else "rounded" if isinstance(d, (float, complex)) else "whole"}


def rounds(trees, doms):
    """Whether the claim calculates with rounded numbers. Then a hit, or a pass, can be a rounding error."""
    why = set()
    kinds = {name: numbers(d) for name, d in doms.items()}
    if any("rounded" in k for k in kinds.values()):
        why.add("decimal numbers in choice")
    fractions = all(k == {"exact"} for k in kinds.values())  # then a name made inside the claim is taken for one too

    def exact(t):
        """Whether a fraction takes part, which keeps / and negative powers exact."""
        return any(isinstance(x, ast.Name) and (x.id == "Fraction" or (kinds[x.id] == {"exact"} if x.id in kinds else fractions)) for x in ast.walk(t))

    def below(t):
        """Whether an exponent can be negative, as far as its text shows."""
        return any(isinstance(x, ast.USub) for x in ast.walk(t)) or isinstance(t, ast.Name) and isinstance(doms.get(t.id), things.ints) and (doms[t.id].lo is None or doms[t.id].lo < 0)

    for t in trees:
        for n in ast.walk(t):
            if isinstance(n, ast.Constant) and isinstance(n.value, float):
                why.add(f"the decimal number {n.value}")
            elif isinstance(n, ast.Name) and n.id in things.ROUNDED:
                why.add(n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("math", "cmath") and n.attr in things.ROUNDED | {"cbrt", "asin", "acos", "sinh", "cosh", "tanh", "hypot", "gamma", "lgamma", "inf", "nan"}:
                why.add(f"math.{n.attr}")
            elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) and not exact(n):
                why.add("/ between whole numbers (use Fraction, or multiply it out)")
            elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) and below(n.right) and not exact(n.left):
                why.add("a negative power of a whole number (use Fraction)")
    return sorted(why)


class Found(Exception):
    pass


def work(req, tell):
    """Runs in its own process, so that a claim that never ends can be stopped. Tells what it did as it goes."""
    doms, fns, _, _ = load(req)
    claim, given, margin = fns["claim"], fns["given"], fns["margin"]
    ds, names = list(doms.values()), list(doms)
    all_of = things.tuples(ds)
    iso = [i for i, d in enumerate(ds) if d.exact_note]
    rng = random.Random(req["seed"])
    seconds = req["seconds"]
    n = {"tried": 0, "met": 0}

    def holds(x):
        """None: the case doesn't meet the conditions."""
        try:
            if given and not given(*x):
                return None
            ok = claim(*x)
        except Skip:
            return None
        if ok is None or ok is NotImplemented:
            raise TypeError("the claim returned nothing; it has to return True or False")
        return bool(ok)

    def test(x, how):
        n["tried"] += 1
        try:
            ok = holds(x)
        except Exception as e:
            tell(("error", dict(at=show(names, x), why=f"{e.__class__.__name__}: {mlab.cut(e, 160)}")))
            raise Found
        if ok is None:
            return
        n["met"] += 1
        if not ok:
            shrink(x, how)
            raise Found

    def shrink(x, how):
        first, stop, steps = x, time.perf_counter() + 5, 0
        tell(("hit", dict(first=show(names, first), found=show(names, x), how=how, steps=0)))
        moved = how != "every small case"
        while moved and time.perf_counter() < stop:
            moved = False
            for y in all_of.shrink(x):
                try:
                    if holds(y) is False:
                        x, moved, steps = y, True, steps + 1
                        break
                except Exception:
                    pass
                if time.perf_counter() > stop:
                    break
        again = holds(x) is False  # a claim that answers differently each time proves nothing
        tell(("hit", dict(first=show(names, first), found=show(names, x), how=how, steps=steps, again=again)))

    start = time.perf_counter()
    try:
        # 1. every case, by size
        end, k, full = start + seconds * (0.55 if not req["only_small"] else 1), 0, -1
        spoke = start
        single = ds[0] if len(ds) == 1 else None
        while all_of.top is None or k <= all_of.top:
            i = 0
            for i, x in enumerate(((v,) for v in single.layer(k)) if single else all_of.layer(k)):
                if i % 256 == 255 and time.perf_counter() > end:
                    break
                test(x, "every small case")
                for j in iso:  # a claim that looks at names would make "each shape once" worthless
                    g = x[j]
                    p = list(range(g.n))
                    rng.shuffle(p)
                    if holds((*x[:j], g.renamed(p), *x[j + 1:])) is False:
                        test((*x[:j], g.renamed(p), *x[j + 1:]), "another naming of the vertices")
            else:
                full = k
                k += 1
                if k % 64 == 0 or i > 64:
                    t = time.perf_counter()
                    if t > spoke + 0.2:
                        spoke = t
                        tell(("layer", dict(full=full, in_layer=k, **n)))
                    if t > end:
                        break
                continue
            break
        tell(("layer", dict(full=full, in_layer=k, **n)))
        if all_of.top is not None and full >= all_of.top:
            tell(("complete", dict(full=full, **n)))
            return
        if req["only_small"]:
            return
        # 2. random ones, bigger as long as the claim stays quick
        here, size, most = n["tried"], 6, 4
        end = start + seconds * (0.75 if margin else 0.97)
        while time.perf_counter() < end:
            t = time.perf_counter()
            for _ in range(40):
                test(tuple(d.rand(rng, size) for d in ds), "random cases")
                if time.perf_counter() - t > 0.5:
                    break
            took = time.perf_counter() - t
            most = max(most, size)
            size = min(200, size + 2) if took < 0.05 else max(4, size - 4) if took > 0.4 else size
            tell(("random", dict(random=n["tried"] - here, bits=most, met=n["met"])))
        # 3. climbing: from random starts to where the margin is smallest
        if margin:
            end, here, best = start + seconds * 0.97, n["tried"], None

            def height(x):
                try:
                    return margin(*x) if (not given or given(*x)) else None
                except (Skip, ArithmeticError, ValueError):
                    return None

            while time.perf_counter() < end:
                x = tuple(d.rand(rng, rng.choice((4, 8, 16, 32))) for d in ds)
                h = height(x)
                stale = 0
                while h is not None and stale < 60 and time.perf_counter() < end:
                    i = rng.randrange(len(ds))
                    y = (*x[:i], ds[i].near(x[i], rng), *x[i + 1:])
                    test(y, "climbing towards the smallest margin")
                    g = height(y)
                    if g is not None and g < h:
                        x, h, stale = y, g, 0
                    else:
                        stale += 1
                if h is not None and (best is None or h < best[0]):
                    best = (h, show(names, x))
                    tell(("climb", dict(climbed=n["tried"] - here, margin=str(h) if not isinstance(h, float) else f"{h:.6g}", at=best[1])))
            tell(("climb", dict(climbed=n["tried"] - here, met=n["met"])))
    except Found:
        tell(("counts", dict(n)))


def show(names, x):
    return {k: mlab.cut(v if not isinstance(v, things.Fraction) else str(v), 2000) if not isinstance(v, str) else repr(v) for k, v in zip(names, x)}


def child(req, pipe):
    def tell(m):
        pipe.send(m)
    try:
        work(req, tell)
        tell(("end", {}))
    except (Problem, Exception) as e:
        tell(("error", dict(at={}, why=f"{e.__class__.__name__}: {mlab.cut(e, 200)}")))
    pipe.close()


def run(req):
    if not 1 <= req["seconds"] <= 7200:
        raise Problem("--seconds: from 1 to 7200")
    doms, fns, said, rough = load(req)
    said = req.get("say") or said
    mine, theirs = mp.Pipe(False)
    p = mp.Process(target=child, args=(req, theirs), daemon=True)
    p.start()
    theirs.close()
    saw, hang, last = {}, False, time.perf_counter() + req["seconds"] * 1.2 + 15
    while True:
        if not mine.poll(max(0, last - time.perf_counter())):
            hang = True
            break
        try:
            kind, data = mine.recv()
        except EOFError:
            break
        saw.setdefault(kind, {}).update(data)
        if kind == "end":
            break
    p.terminate()
    p.join(5)
    return judge(doms, saw, said, rough, hang, req)


def judge(doms, saw, said, rough, hang, req):
    all_of, layer = things.tuples(list(doms.values())), saw.get("layer", {})
    full = saw.get("complete", layer).get("full", -1)
    tops = {k: d.said(full if d.top is None else min(full, d.top)) for k, d in doms.items()} if full >= 0 else {}
    small = "; ".join(f"{k}: {v}" for k, v in tops.items()) if tops else "not even the smallest size in full"
    rest = []
    if saw.get("random", {}).get("random"):
        rest.append(f"{saw['random']['random']} random cases, numbers up to {saw['random']['bits']} bits")
    if saw.get("climb", {}).get("climbed"):
        rest.append(f"{saw['climb']['climbed']} cases while climbing, smallest margin {saw['climb'].get('margin', 'none')} at {pretty(saw['climb'].get('at', {}))}")
    tried = max((saw.get(k, {}).get("tried", 0) for k in ("layer", "complete", "counts")), default=0)
    met = max((saw.get(k, {}).get("met", 0) for k in ("layer", "complete", "random", "climb", "counts")), default=0)
    notes = sorted({d.exact_note for d in doms.values() if d.exact_note})
    covers = f"every case with {small}" + ("" if not rest else ", then " + ", ".join(rest))
    details = dict(checked=met, tried=tried, rounded=rough, domains=req.get("var") or list(doms))
    where = ", ".join(req.get("var") or [f"{k}: {d.__class__.__name__}" for k, d in doms.items()])
    title = f"{mlab.cut(said, 400)}   for {where}"

    if "hit" in saw:
        h = saw["hit"]
        first = h["how"] == "every small case"
        at = pretty(h["found"])
        details |= dict(counterexample=h["found"], first=h["first"], how=h["how"], shrunk=h["steps"])
        lines = [f"found by: {h['how']}"]
        if first:
            lines.append("cases are tried smallest first, so nothing smaller breaks it" if len(doms) == 1 and isinstance(all_of.doms[0], things.ints) else "cases are tried by size, so no case of a smaller size breaks it")
        elif h["steps"]:
            lines.append(f"first hit {pretty(h['first'])}, made simpler in {h['steps']} steps; a smaller one can still exist beyond what was covered")
        if not h.get("again", True):
            return result(OPEN, "none", f"The claim gives different answers for the same case, {at}.", lines, "Take the chance or the changing state out of the claim.", covers, claim=title, details=details)
        rec = ("found", dict(claim=mlab.cut(said, 200), where=mlab.cut(where, 120), at=mlab.cut(at, 200), how=h["how"], exact=not rough, smallest=first))
        if rough:
            return result(OPEN, "test", f"Maybe broken at {at}, but the claim uses rounded numbers ({', '.join(rough)}).", lines, "Write the claim with whole numbers or Fraction, or check this one case with certify.py. Rounding can fake a counterexample.",
                          covers, claim=title, details=details, records=[rec], key=[OPEN, "test", "suspect"])
        return result(FAIL, "refutation", f"Broken. Counterexample: {at}", lines, "Check the case by hand, then change the claim: add the condition it breaks, or set the lemma to broken with this evidence.",
                      covers, claim=title, details=details, records=[rec], key=[FAIL, "refutation"])
    if "error" in saw:
        e = saw["error"]
        return result(OPEN, "none", f"The claim itself failed{' at ' + pretty(e['at']) if e['at'] else ''}: {e['why']}", [], "Fix the claim, or leave such cases out with --given.", covers, claim=title, details=details)
    stuck = ["one case took so long that the hunt was stopped; see which with a smaller domain"] if hang else []
    if not met:
        return result(OPEN, "none", "No case met the conditions, so nothing was tested.", stuck, "Look at --given or assume(): they leave out everything that was tried.", covers, claim=title, details=details)
    lines = [f"{met} cases met the conditions and held"] + stuck
    if "complete" in saw:
        if rough:
            return result(OPEN, "test", "It held in every case of the domain, but the claim uses rounded numbers.", lines + [f"rounded: {', '.join(rough)}"], "Write it exactly, then the same run is a proof for this finite domain.", covers, notes, details, claim=title)
        return result(PASS, "proof", f"Holds in every case of this finite domain ({met} cases). That proves it for this domain and for nothing outside it.", lines, "Use it for a lemma that says exactly this domain.", covers, notes, details, claim=title)
    return result(OPEN, "test", "No counterexample found. That is no proof: the domain goes on.", lines, "Aim for a proof, or hunt where trouble is likely: a tighter --given, a --margin to climb, more --seconds.", covers, notes, details, claim=title)


def pretty(at):
    return ", ".join(f"{k} = {mlab.cut(v, 200)}" for k, v in at.items())


# ---------- planted cases ----------

FALSE = [  # claim, domains, given, the first counterexample or None when any will do
    ("is_prime(n*n+n+41)", ["n=ints(0)"], None, "n = 40"),
    ("is_prime(n) == (pow(2,n,n)==2%n)", ["n=ints(2)"], None, "n = 341"),
    ("any(is_prime(n-2*k*k) for k in range(isqrt(n//2)+1))", ["n=ints(3)"], "n%2==1", "n = 5777"),
    ("gcd(n**5-5,(n+1)**5-5)==1", ["n=ints(1)"], None, "n = 1435390"),
    ("sigma(n)<=2*n", ["n=ints(1)"], "n%2==1", "n = 945"),
    ("a*b>=a", ["a=ints(0)", "b=ints(0)"], None, "a = 1, b = 0"),
    ("(x+y)**2==x*x+y*y", ["x=rationals()", "y=rationals()"], None, None),
    ("x*x>=x", ["x=rationals()"], None, None),
    ("g.clique()>=3 or g.independent()>=3", ["g=graphs(5,5)"], None, None),
    ("g.chromatic()<=g.clique()", ["g=graphs(1,6,iso=True)"], None, None),
    ("not g.has(0,1)", ["g=graphs(3,3,iso=True)"], None, None),
    ("matmul(a,b)==matmul(b,a)", ["a=matrices(2,2,ints(0,1))", "b=matrices(2,2,ints(0,1))"], None, None),
    ("s!=s[::-1] or len(s)%2==0", ['s=strings("ab",1)'], None, None),
    ("all(p[p[i]]==i for i in range(len(p)))", ["p=perms(1,4)"], None, "p = (1, 2, 0)"),
    ("n<10**15", ["n=ints(0)"], None, None),
]
TRUE = [
    ("(n**5-n)%30==0", ["n=ints()"], None, OPEN), ("gcd(a,b)*lcm(a,b)==a*b", ["a=ints(1)", "b=ints(1)"], None, OPEN), ("x*x+y*y>=2*x*y", ["x=rationals()", "y=rationals()"], None, OPEN),
    ("g.clique()>=3 or g.independent()>=3", ["g=graphs(6,6)"], None, PASS), ("sum(g.degrees)==2*len(g.edges)", ["g=graphs(1,6,iso=True)"], None, PASS), ("det(matmul(a,b))==det(a)*det(b)", ["a=matrices(2,2,ints(-1,1))", "b=matrices(2,2,ints(-1,1))"], None, PASS),
    ("sum(phi(d) for d in divisors(n))==n", ["n=ints(1)"], None, OPEN), ("len(set(p))==len(p)", ["p=perms(0,6)"], None, PASS), ("p*p%24==1", ["p=ints(5)"], "is_prime(p)", OPEN),
    ("sum(x)>=len(x)*min(x)", ["x=lists(ints(0),1)"], None, OPEN), ("gcd(n**17+9,(n+1)**17+9)==1", ["n=ints(1)"], None, OPEN),  # false in truth, first at a number of 52 digits: it has to say "not settled"
]


def selftest(req):
    bad, out = [], []
    base = dict(cmd="claim", margin=None, seed=1, only_small=False, say=None, given=None)
    # the helpers against published numbers
    checks = [(len(things.shapes(n)) for n in range(7)), [things.sigma(n) for n in range(1, 11)], [things.phi(n) for n in range(1, 11)], [things.mobius(n) for n in range(1, 11)], [len(things.primes_to(10**k)) for k in range(1, 6)]]
    known = [[1, 1, 2, 4, 11, 34, 156], [1, 3, 4, 7, 6, 12, 8, 15, 13, 18], [1, 1, 2, 2, 4, 2, 6, 4, 6, 4], [1, -1, -1, 0, -1, 1, -1, 0, 0, 1], [4, 25, 168, 1229, 9592]]
    for got, want in zip(checks, known):
        if list(got) != want:
            bad.append(f"helper: {want}")
    petersen = things.Graph(10, [(i, (i + 1) % 5) for i in range(5)] + [(i, i + 5) for i in range(5)] + [(5 + i, 5 + (i + 2) % 5) for i in range(5)])
    if (petersen.girth(), petersen.chromatic(), petersen.diameter(), petersen.hamiltonian(), petersen.clique(), petersen.independent()) != (5, 3, 2, False, 2, 4):
        bad.append("helper: the Petersen graph")
    if [is_p for is_p in (561, 3215031751, 2**61 - 1, 25326001) if things.is_prime(is_p)] != [2**61 - 1]:
        bad.append("helper: is_prime")
    for d in (things.ints(-3, 3), things.lists(things.ints(0, 2), 0, 3), things.subsets(4), things.perms(0, 4), things.strings("ab", 0, 3), things.graphs(0, 4), things.tuples([things.bools(), things.ints(1, 3)])):
        every = [repr(x) for k in range(d.top + 1) for x in d.layer(k)]
        want = {"ints": 7, "lists": 40, "subsets": 16, "perms": 34, "strings": 15, "graphs": 76, "tuples": 6}[d.__class__.__name__]
        if len(every) != want or len(set(every)) != want:
            bad.append(f"domain {d.__class__.__name__}: {len(every)} cases, {want} wanted")
    caught = 0
    for claim, var, given, at in FALSE:
        r = run({**base, "claim": claim, "var": var, "given": given, "seconds": 12 if at == "n = 1435390" else 3})
        ok = r["verdict"] == FAIL and (at is None or pretty(r["details"]["counterexample"]) == at)
        caught += ok
        if not ok:
            bad.append(f"not caught: {claim} -> {r['headline']}")
    alarms = 0
    for claim, var, given, want in TRUE:
        r = run({**base, "claim": claim, "var": var, "given": given, "seconds": 2 if want == OPEN else 20})
        alarms += r["verdict"] == FAIL
        if r["verdict"] != want:
            bad.append(f"wrong about: {claim} -> {r['headline']}")
    odd = [("sqrt(n)**2==n", ["n=ints(0)"], None, "Maybe broken"), ("n>5", ["n=ints(0)"], "n<0", "No case met"), ("1//n>=0", ["n=ints(0)"], None, "The claim itself failed"),
           ("x[0]/x[1]*x[1]==x[0]", ["x=lists(ints(1,60),2,2)"], None, "Maybe broken"), ("n*n**-1==1", ["n=ints(1,60)"], None, "Maybe broken"), ("x*3==y", ["x=choice(0.1)", "y=choice(0.3)"], None, "Maybe broken"), ("a/b*b==a+0*x", ["a=ints(1,60)", "b=ints(1,60)", "x=rationals()"], None, "Maybe broken")]
    for claim, var in (("x/y*y==x and x*x**-1==1", ["x=rationals(1)", "y=rationals(1)"]), ("sum(x)/3*3==sum(x)", ["x=tuples(rationals(),3)"]), ("n*(x/n)==x", ["x=rationals()", "n=ints(1)"]), ("2**n>n", ["n=ints(0)"])):
        if why := load({**base, "claim": claim, "var": var})[3]:
            bad.append(f"{claim}: called rounded because of {why}")
    for claim, var, given, start in odd:
        r = run({**base, "claim": claim, "var": var, "given": given, "seconds": 2})
        if not r["headline"].startswith(start):
            bad.append(f"{claim}: {r['headline']}")
    out = [f"false claims caught: {caught} of {len(FALSE)}, with the first counterexample where it is known", f"true claims called broken: {alarms} of {len(TRUE) - 1}", *bad]
    return result(FAIL if bad else PASS, "none", "hunt.py selftest: " + ("FAILED" if bad else "fine"), out)


if __name__ == "__main__":
    p = mlab.parser("hunt.py", ABOUT, EPILOG)
    sub = p.add_subparsers(dest="cmd")
    for name, what in (("claim", "a claim on the command line"), ("file", "a claim in a Python file")):
        s = mlab.common(sub.add_parser(name, help=what))
        if name == "claim":
            s.add_argument("claim", help="Python that is True or False")
            s.add_argument("--var", action="append", required=True, help='"n=ints(0)", once for each variable')
            s.add_argument("--given", help="only cases where this is so")
            s.add_argument("--margin", help="a number that gets smaller the nearer a case is to breaking the claim")
        else:
            s.add_argument("path")
        s.add_argument("--say", help="the claim in words, for the record")
        s.add_argument("--seconds", type=float, default=20)
        s.add_argument("--seed", type=int, default=1)
        s.add_argument("--only-small", action="store_true", help="only every small case: all the time goes into coverage")
    sub.add_parser("selftest", help="planted claims, false and true ones")
    raise SystemExit(mlab.main("hunt.py", p, dict(claim=run, file=run, selftest=selftest), files=["path"]))
