"""What a claim can be about: the domains a hunt walks through, and exact helpers for numbers and graphs to use inside a claim."""
import itertools, math
from fractions import Fraction
from functools import lru_cache


class Skip(Exception):
    pass


def assume(ok):
    """Inside a claim: leave this case out, because it doesn't meet the conditions."""
    if not ok:
        raise Skip


# ---------- numbers, all exact ----------

_SMALL = [p for p in range(2, 1000) if all(p % q for q in range(2, int(p**0.5) + 1))]


def is_prime(n):
    """Miller-Rabin with the first 13 primes as bases: proven right below 3.3e24, past that a composite can slip through."""
    if n < 2:
        return False
    for p in _SMALL[:60]:
        if n % p == 0:
            return n == p
    if n < 281 * 283:
        return True
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in _SMALL[:13]:
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def is_square(n):
    return n >= 0 and math.isqrt(n) ** 2 == n


def _rho(n):
    if n % 2 == 0:
        return 2
    for c in range(1, 100):
        x = y = 2
        d = 1
        while d == 1:
            x = (x * x + c) % n
            y = (y * y + c) % n
            y = (y * y + c) % n
            d = math.gcd(abs(x - y), n)
        if d != n:
            return d
    raise ValueError(n)


def factor(n):
    """{prime: power}."""
    if n < 1:
        raise ValueError("factor needs a positive number")
    out = {}
    for p in _SMALL:
        while n % p == 0:
            out[p] = out.get(p, 0) + 1
            n //= p
    todo = [n] if n > 1 else []
    while todo:
        m = todo.pop()
        if is_prime(m):
            out[m] = out.get(m, 0) + 1
        else:
            d = _rho(m)
            todo += [d, m // d]
    return out


def divisors(n):
    out = [1]
    for p, e in factor(n).items():
        out = [d * p**i for d in out for i in range(e + 1)]
    return sorted(out)


def sigma(n):
    return math.prod((p ** (e + 1) - 1) // (p - 1) for p, e in factor(n).items())


def phi(n):
    return math.prod(p ** (e - 1) * (p - 1) for p, e in factor(n).items())


def mobius(n):
    f = factor(n)
    return 0 if any(e > 1 for e in f.values()) else (-1) ** len(f)


def primes_to(n):
    s = bytearray([1]) * (n + 1)
    s[:2] = b"\0\0"[: n + 1]
    for p in range(2, math.isqrt(max(n, 0)) + 1):
        if s[p]:
            s[p * p:: p] = bytes(len(range(p * p, n + 1, p)))
    return [i for i in range(n + 1) if s[i]]


def digits(n, base=10):
    out = []
    n = abs(n)
    while n:
        n, d = divmod(n, base)
        out.append(d)
    return out[::-1] or [0]


# ---------- graphs ----------

class Graph:
    """A simple graph on 0..n-1. `edges` is a sorted tuple of pairs, `adj[v]` the neighbours of v as bits."""

    __slots__ = ("n", "edges", "adj")

    def __init__(self, n, edges):
        self.n, self.edges = n, tuple(sorted((min(e), max(e)) for e in edges))
        self.adj = [0] * n
        for a, b in self.edges:
            self.adj[a] |= 1 << b
            self.adj[b] |= 1 << a

    def __repr__(self):
        return f"Graph({self.n}, {list(self.edges)})"

    def degree(self, v):
        return self.adj[v].bit_count()

    @property
    def degrees(self):
        return sorted((a.bit_count() for a in self.adj), reverse=True)

    def has(self, a, b):
        return bool(self.adj[a] >> b & 1)

    def complement(self):
        return Graph(self.n, [e for e in itertools.combinations(range(self.n), 2) if not self.has(*e)])

    def component(self, v=0):
        seen = todo = 1 << v
        while todo:
            new = 0
            for u in bits(todo):
                new |= self.adj[u]
            todo = new & ~seen
            seen |= new
        return seen

    def connected(self):
        return self.n == 0 or self.component() == (1 << self.n) - 1

    def clique(self):
        """Size of the biggest clique."""
        best = 0

        def grow(size, left):
            nonlocal best
            best = max(best, size)
            while left and size + left.bit_count() > best:
                v = left.bit_length() - 1
                left &= ~(1 << v)
                grow(size + 1, left & self.adj[v])

        grow(0, (1 << self.n) - 1)
        return best

    def independent(self):
        return self.complement().clique()

    def triangles(self):
        return sum((self.adj[a] & self.adj[b]).bit_count() for a, b in self.edges) // 3

    def colourable(self, k):
        order, colour = sorted(range(self.n), key=lambda v: -self.degree(v)), {}

        def go(i, used):
            if i == self.n:
                return True
            v = order[i]
            taken = {colour[u] for u in bits(self.adj[v]) if u in colour}
            for c in range(min(used + 1, k)):
                if c not in taken:
                    colour[v] = c
                    if go(i + 1, max(used, c + 1)):
                        return True
                    del colour[v]
            return False

        return go(0, 0)

    def chromatic(self):
        return next(k for k in range(self.n + 1) if self.colourable(k))

    def bipartite(self):
        return self.colourable(2)

    def distances(self, v):
        dist, layer, d = {v: 0}, [v], 0
        while layer:
            d += 1
            layer = [u for u in {u for w in layer for u in bits(self.adj[w])} if u not in dist]
            dist.update((u, d) for u in layer)
        return dist

    def diameter(self):
        """None when it isn't connected."""
        return max((max(self.distances(v).values()) for v in range(self.n)), default=0) if self.connected() else None

    def girth(self):
        """Length of the shortest cycle, None without one."""
        best = None
        for a, b in self.edges:
            d = Graph(self.n, [e for e in self.edges if e != (a, b)]).distances(a).get(b)
            if d is not None and (best is None or d + 1 < best):
                best = d + 1
        return best

    def hamiltonian(self):
        if self.n < 3:
            return False
        full = (1 << self.n) - 1
        reach = {(1, 0)}
        for _ in range(self.n - 1):
            reach = {(s | 1 << u, u) for s, v in reach for u in bits(self.adj[v] & ~s)}
        return any(s == full and self.has(v, 0) for s, v in reach)

    def renamed(self, p):
        return Graph(self.n, [(p[a], p[b]) for a, b in self.edges])


def bits(m):
    while m:
        low = m & -m
        yield low.bit_length() - 1
        m ^= low


def _canon(g):
    """The smallest name of a graph among orders that keep a colouring by degrees. Only for few vertices."""
    c = [g.degree(v) for v in range(g.n)]
    for _ in range(g.n):
        new = [(c[v], tuple(sorted(c[u] for u in bits(g.adj[v])))) for v in range(g.n)]
        rank = {k: i for i, k in enumerate(sorted(set(new)))}
        new = [rank[k] for k in new]
        if len(rank) == len(set(c)):
            break
        c = new
    groups = [[v for v in range(g.n) if c[v] == k] for k in sorted(set(c))]
    best = None
    for parts in itertools.product(*(itertools.permutations(x) for x in groups)):
        p = [0] * g.n
        for i, v in enumerate(itertools.chain(*parts)):
            p[v] = i
        code = 0
        for a, b in g.edges:
            x, y = sorted((p[a], p[b]))
            code |= 1 << (y * (y - 1) // 2 + x)
        if best is None or code < best:
            best = code
    return tuple(sorted(c)), best


@lru_cache(None)
def shapes(n):
    """Every graph with n vertices once, whatever the vertices are called."""
    if n == 0:
        return (Graph(0, []),)
    seen = {}
    for g in shapes(n - 1):
        for near in range(1 << (n - 1)):
            h = Graph(n, [*g.edges, *((v, n - 1) for v in bits(near))])
            seen.setdefault(_canon(h), h)
    return tuple(seen.values())


# ---------- domains ----------

class Domain:
    """layer(k): all elements of size exactly k. top: the last layer, None when it never ends."""

    top = None
    exact_note = None  # something the claim has to fulfil for the coverage to count

    def upto(self, k):
        return [x for i in range(k + 1) for x in self.layer(i)]

    def shrink(self, x):
        return ()


def _int_shrink(x, floor):
    seen = set()
    for c in (floor, x - (x - floor) // 2, x - (x - floor) // 4, x - (x - floor) // 16, x - (x - floor) // 256, *(x - i if x > floor else x + i for i in (4, 3, 2, 1))):
        c = int(c)
        if abs(c - floor) < abs(x - floor) and c not in seen:
            seen.add(c)
            yield c
    if x < 0 <= -x and floor == 0:
        yield -x


class ints(Domain):
    """ints(lo, hi) with both ends in it. Leave an end out for no limit: ints(1), ints()."""

    def __init__(self, lo=None, hi=None):
        if lo is not None and hi is not None and hi < lo:
            raise ValueError("ints: the end is before the start")
        self.lo, self.hi = lo, hi
        if lo is not None or hi is not None:
            self.top = None if lo is None or hi is None else hi - lo
        self.home = lo if lo is not None and lo > 0 else hi if hi is not None and hi < 0 else 0

    def layer(self, k):
        if self.lo is not None:
            return (self.lo + k,)
        if self.hi is not None:
            return (self.hi - k,)
        return (0,) if k == 0 else (k, -k)

    def fits(self, x):
        return (self.lo is None or x >= self.lo) and (self.hi is None or x <= self.hi)

    def rand(self, rng, size):
        if self.top is not None and (self.top < 1 << size or rng.random() < 0.3):
            return rng.randint(self.lo, self.hi)
        x = rng.getrandbits(rng.randint(1, size))
        x = self.lo + x if self.lo is not None else self.hi - x if self.hi is not None else x * rng.choice((1, -1))
        return x if self.fits(x) else rng.randint(self.lo, self.hi)

    def near(self, x, rng):
        for _ in range(20):
            y = x + rng.choice((1, -1)) * rng.choice((1, 1, 1, 2, 3, 5, 10, max(1, abs(x) // 10), max(1, abs(x) // 3)))
            if self.fits(y):
                return y
        return x

    def shrink(self, x):
        return (y for y in _int_shrink(x, self.home) if self.fits(y))

    def said(self, k):
        if self.top is not None and k >= self.top:
            return f"{self.lo} to {self.hi}, all of them"
        return f"{self.lo} to {self.lo + k}" if self.lo is not None else f"{self.hi - k} to {self.hi}" if self.hi is not None else f"{-k} to {k}"


class rationals(Domain):
    """Fractions, exact. rationals(lo, hi) keeps them between two bounds; they still never end."""

    def __init__(self, lo=None, hi=None):
        self.lo, self.hi = (None if v is None else Fraction(v) for v in (lo, hi))

    def fits(self, x):
        return (self.lo is None or x >= self.lo) and (self.hi is None or x <= self.hi)

    def layer(self, k):
        k += 1
        out = [Fraction(k, d) for d in range(1, k + 1) if math.gcd(k, d) == 1] + [Fraction(n, k) for n in range(1, k) if math.gcd(k, n) == 1]
        out = ([Fraction(0)] if k == 1 else []) + [s * x for x in out for s in (1, -1)]
        return [x for x in out if self.fits(x)]

    def rand(self, rng, size):
        for _ in range(50):
            d = rng.getrandbits(rng.randint(1, min(size, 40))) + 1
            if self.lo is not None and self.hi is not None:
                x = self.lo + (self.hi - self.lo) * Fraction(rng.randint(0, d), d)
            else:
                n = rng.getrandbits(rng.randint(1, min(size, 40)))
                x = Fraction(n, d)
                x = self.lo + x if self.lo is not None else self.hi - x if self.hi is not None else x * rng.choice((1, -1))
            if self.fits(x):
                return x
        return self.lo if self.lo is not None else self.hi

    def near(self, x, rng):
        for _ in range(20):
            y = x * Fraction(rng.randint(8, 12), 10) + rng.choice((0, 0, 1, -1)) * Fraction(1, rng.randint(1, 50))
            y = y if y.denominator < 10**12 else y.limit_denominator(10**9)
            if self.fits(y):
                return y
        return x

    def shrink(self, x):
        seen = {x}
        for y in (Fraction(0), Fraction(1), Fraction(round(x)), *(x.limit_denominator(d) for d in (2, 3, 5, 10, 30, 100, 1000, 10**6)), *(Fraction(n, x.denominator) for n in _int_shrink(x.numerator, 0)),
                  *(Fraction(x.numerator, d) for d in _int_shrink(x.denominator, 1))):
            if y not in seen and self.fits(y) and abs(y.numerator) + y.denominator < abs(x.numerator) + x.denominator:
                seen.add(y)
                yield y

    def said(self, k):
        return f"fractions with top and bottom up to {k + 1}" + ("" if self.lo is None and self.hi is None else f", from {self.lo if self.lo is not None else 'any'} to {self.hi if self.hi is not None else 'any'}")


class choice(Domain):
    """One of a few given values."""

    def __init__(self, *of):
        self.of = list(of[0]) if len(of) == 1 and isinstance(of[0], (list, tuple, set, range, str)) else list(of)
        if not self.of:
            raise ValueError("choice needs something to choose from")
        self.top = len(self.of) - 1

    def layer(self, k):
        return (self.of[k],)

    def rand(self, rng, size):
        return rng.choice(self.of)

    def near(self, x, rng):
        return rng.choice(self.of)

    def shrink(self, x):
        return self.of[: self.of.index(x)]

    def said(self, k):
        return f"all {len(self.of)} values" if k >= self.top else f"the first {k + 1} of {len(self.of)} values"


def bools():
    return choice([False, True])


def product_layer(doms, k):
    """Every way to pick one of each with the biggest layer exactly k."""
    tops = [d.top for d in doms]
    for i, d in enumerate(doms):
        if tops[i] is not None and k > tops[i]:
            continue
        parts = [doms[j].upto(min(k - 1, tops[j]) if tops[j] is not None else k - 1) for j in range(i)] + [list(d.layer(k))]
        parts += [doms[j].upto(min(k, tops[j]) if tops[j] is not None else k) for j in range(i + 1, len(doms))]
        yield from itertools.product(*parts)


class tuples(Domain):
    """tuples(domain, n): n values of one domain. tuples([d1, d2]): one of each."""

    make = tuple

    def __init__(self, of, n=None):
        self.doms = list(of) if isinstance(of, (list, tuple)) else [of] * n
        self.top = None if any(d.top is None for d in self.doms) else max((d.top for d in self.doms), default=0)

    def layer(self, k):
        return (self.make(x) for x in product_layer(self.doms, k)) if self.doms else ([self.make(())] if k == 0 else [])

    def rand(self, rng, size):
        return self.make(d.rand(rng, size) for d in self.doms)

    def near(self, x, rng):
        x = list(x)
        if x:
            i = rng.randrange(len(x))
            x[i] = self.doms[i].near(x[i], rng)
        return self.make(x)

    def shrink(self, x):
        for i, d in enumerate(self.doms):
            for y in d.shrink(x[i]):
                yield self.make((*x[:i], y, *x[i + 1:]))

    def said(self, k):
        each = [d.said(k if d.top is None else min(k, d.top)) for d in self.doms]
        return "the empty tuple" if not each else f"{len(each)} values, each {each[0]}" if len(set(each)) == 1 else "(" + "; ".join(each) + ")"


class lists(Domain):
    """lists(domain, shortest, longest). Leave longest out for no limit."""

    def __init__(self, of, lo=0, hi=None):
        self.of, self.lo, self.hi = of, lo, hi
        self.top = None if hi is None or of.top is None else max(hi - lo, of.top)

    def layer(self, k):
        most = self.lo + k if self.hi is None else min(self.lo + k, self.hi)
        for n in range(self.lo, most + 1):
            t = tuples(self.of, n)
            if n == self.lo + k:
                for i in range(k + 1 if self.of.top is None else min(k, self.of.top) + 1):
                    yield from t.layer(i)
            elif n:
                yield from t.layer(k)

    def rand(self, rng, size):
        n = rng.randint(self.lo, self.hi if self.hi is not None else self.lo + min(size, 12))
        return tuple(self.of.rand(rng, size) for _ in range(n))

    def near(self, x, rng):
        x, how = list(x), rng.random()
        if how < 0.2 and len(x) > self.lo:
            del x[rng.randrange(len(x))]
        elif how < 0.4 and (self.hi is None or len(x) < self.hi):
            x.insert(rng.randint(0, len(x)), self.of.rand(rng, 4))
        elif x:
            i = rng.randrange(len(x))
            x[i] = self.of.near(x[i], rng)
        return tuple(x)

    def shrink(self, x):
        if len(x) > self.lo:
            for i in range(len(x)):
                yield x[:i] + x[i + 1:]
        for i in range(len(x)):
            for y in self.of.shrink(x[i]):
                yield (*x[:i], y, *x[i + 1:])

    def said(self, k):
        n = self.lo + k if self.hi is None else min(self.lo + k, self.hi)
        return f"lists of length {self.lo} to {n}, values {self.of.said(k if self.of.top is None else min(k, self.of.top))}"


class strings(Domain):
    """strings("ab", shortest, longest)."""

    def __init__(self, letters="ab", lo=0, hi=None):
        self.letters, self.lo, self.hi = letters, lo, hi
        self.top = None if hi is None else hi - lo

    def layer(self, k):
        return ("".join(t) for t in itertools.product(self.letters, repeat=self.lo + k))

    def rand(self, rng, size):
        return "".join(rng.choice(self.letters) for _ in range(rng.randint(self.lo, self.hi if self.hi is not None else self.lo + 2 * size)))

    def near(self, x, rng):
        i = rng.randint(0, len(x))
        y = rng.choice((x[:i] + rng.choice(self.letters) + x[i:], x[:i] + x[i + 1:], x[:i] + rng.choice(self.letters) + x[i + 1:]))
        return y if len(y) >= self.lo and (self.hi is None or len(y) <= self.hi) else x

    def shrink(self, x):
        if len(x) > self.lo:
            if len(x) // 2 >= self.lo:
                yield x[: len(x) // 2]
                yield x[len(x) - len(x) // 2:]
            for i in range(len(x)):
                yield x[:i] + x[i + 1:]
        for i, c in enumerate(x):
            for d in self.letters[: self.letters.index(c)]:
                yield x[:i] + d + x[i + 1:]

    def said(self, k):
        return f"strings over {self.letters!r} of length {self.lo} to {self.lo + k}"


class perms(Domain):
    """Permutations of 0..n-1 for n from lo to hi."""

    def __init__(self, lo=0, hi=None):
        self.lo, self.top = lo, None if hi is None else hi - lo

    def layer(self, k):
        return itertools.permutations(range(self.lo + k))

    def rand(self, rng, size):
        n = rng.randint(self.lo, self.lo + (min(size, 30) if self.top is None else self.top))
        return tuple(rng.sample(range(n), n))

    def near(self, x, rng):
        x = list(x)
        if len(x) > 1:
            i, j = rng.sample(range(len(x)), 2)
            x[i], x[j] = x[j], x[i]
        return tuple(x)

    def shrink(self, x):
        if len(x) > self.lo:
            for i in range(len(x)):
                yield tuple(v - (v > x[i]) for v in x[:i] + x[i + 1:])

    def said(self, k):
        return f"permutations of {self.lo} to {self.lo + k} things"


class subsets(Domain):
    """Subsets of 0..n-1 (or of start..n-1+start), as sorted tuples: the layer is the biggest element."""

    def __init__(self, hi=None, start=0):
        self.start, self.top = start, hi

    def layer(self, k):
        if k == 0:
            return [()]
        big = self.start + k - 1
        return (tuple(self.start + i for i in bits(m)) + (big,) for m in range(1 << (k - 1)))

    def rand(self, rng, size):
        n = min(size * 2, 40) if self.top is None else self.top
        p = rng.random()
        return tuple(self.start + i for i in range(n) if rng.random() < p)

    def near(self, x, rng):
        i = self.start + rng.randrange(max(1, self.top if self.top is not None else max(x, default=0) - self.start + 2))
        return tuple(sorted(set(x) ^ {i}))

    def shrink(self, x):
        return (x[:i] + x[i + 1:] for i in range(len(x)))

    def said(self, k):
        return f"subsets of {self.start}..{self.start + k - 1}" if k else "the empty set"


class graphs(Domain):
    """Simple graphs with lo to hi vertices. iso=True takes each shape once (to 7 vertices), for claims that don't look at the names of vertices."""

    def __init__(self, lo=1, hi=None, iso=False):
        self.lo, self.top, self.iso = lo, None if hi is None else hi - lo, iso
        if iso:
            self.exact_note = "the claim doesn't depend on what the vertices are called (tried on one renaming of each graph)"

    def layer(self, k):
        n = self.lo + k
        if self.iso and n <= 7:
            return shapes(n)
        pairs = list(itertools.combinations(range(n), 2))
        return (Graph(n, [pairs[i] for i in bits(m)]) for m in range(1 << len(pairs)))

    def rand(self, rng, size):
        n = rng.randint(self.lo, self.lo + (min(size // 2, 14) if self.top is None else self.top))
        p = rng.random()
        return Graph(n, [e for e in itertools.combinations(range(n), 2) if rng.random() < p])

    def near(self, g, rng):
        if g.n < 2:
            return g
        e = tuple(sorted(rng.sample(range(g.n), 2)))
        return Graph(g.n, set(g.edges) ^ {e})

    def shrink(self, g):
        if g.n > self.lo:
            for v in range(g.n):
                yield Graph(g.n - 1, [(a - (a > v), b - (b > v)) for a, b in g.edges if v not in (a, b)])
        for e in g.edges:
            yield Graph(g.n, [x for x in g.edges if x != e])

    def said(self, k):
        return f"graphs with {self.lo} to {self.lo + k} vertices" + (", each shape once" if self.iso else ", every labelling")


class matrices(Domain):
    """matrices(rows, columns, domain), as a tuple of rows."""

    def __init__(self, rows, cols, of):
        self.r, self.c, self.flat = rows, cols, tuples(of, rows * cols)
        self.top = self.flat.top

    def fold(self, x):
        return tuple(tuple(x[i * self.c: (i + 1) * self.c]) for i in range(self.r))

    def layer(self, k):
        return (self.fold(x) for x in self.flat.layer(k))

    def rand(self, rng, size):
        return self.fold(self.flat.rand(rng, size))

    def near(self, x, rng):
        return self.fold(self.flat.near(tuple(itertools.chain(*x)), rng))

    def shrink(self, x):
        return (self.fold(y) for y in self.flat.shrink(tuple(itertools.chain(*x))))

    def said(self, k):
        d = self.flat.doms[0]
        return f"{self.r} by {self.c} matrices, entries {d.said(k if d.top is None else min(k, d.top))}"


def det(m):
    """Exact, by fractions."""
    m, out = [[Fraction(x) for x in r] for r in m], Fraction(1)
    for i in range(len(m)):
        p = next((r for r in range(i, len(m)) if m[r][i]), None)
        if p is None:
            return Fraction(0)
        if p != i:
            m[i], m[p], out = m[p], m[i], -out
        out *= m[i][i]
        for r in range(i + 1, len(m)):
            f = m[r][i] / m[i][i]
            m[r] = [a - f * b for a, b in zip(m[r], m[i])]
    return out


def matmul(a, b):
    return tuple(tuple(sum(x * y for x, y in zip(r, c)) for c in zip(*b)) for r in a)


DOMAINS = dict(ints=ints, rationals=rationals, choice=choice, bools=bools, tuples=tuples, lists=lists, strings=strings, perms=perms, subsets=subsets, graphs=graphs, matrices=matrices)
HELPERS = dict(assume=assume, is_prime=is_prime, is_square=is_square, factor=factor, divisors=divisors, sigma=sigma, phi=phi, mobius=mobius, primes_to=primes_to, digits=digits, Graph=Graph, det=det, matmul=matmul,
               Fraction=Fraction, gcd=math.gcd, lcm=math.lcm, isqrt=math.isqrt, comb=math.comb, perm=math.perm, factorial=math.factorial, prod=math.prod, combinations=itertools.combinations,
               permutations=itertools.permutations, product=itertools.product, sqrt=math.sqrt, log=math.log, exp=math.exp, sin=math.sin, cos=math.cos, floor=math.floor, ceil=math.ceil, pi=math.pi)
ROUNDED = {"sqrt", "log", "exp", "sin", "cos", "pi", "float", "tan", "atan", "log2", "log10", "e"}
