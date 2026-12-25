"""Causal graphs: which paths are open, what to hold fixed and what not to (Pearl's backdoor criterion). Knows no data."""
import re
from itertools import combinations
from .common import Trouble


class Graph:
    """`text` is "z -> x, z -> y, x -> y"; a <-> b means something unmeasured moves both."""

    def __init__(self, text):
        self.children, self.hidden = {}, set()
        for part in re.split(r"[,;\n]+", text):
            part = part.strip()
            if not part:
                continue
            steps = re.split(r"\s*(<->|->|<-)\s*", part)
            if len(steps) < 3 or not all(steps[::2]):
                raise Trouble(f"Can't read {part!r}. Write arrows: \"age -> dose, age -> health, dose -> health\"")
            for a, arrow, b in zip(steps[::2], steps[1::2], steps[2::2]):
                if arrow == "<->":
                    u = f"unmeasured({a},{b})"
                    self.hidden.add(u)
                    self._edge(u, a), self._edge(u, b)
                else:
                    self._edge(*((a, b) if arrow == "->" else (b, a)))
        self.nodes = list(self.children)
        for n in self.nodes:
            if n in self.descendants(n):
                raise Trouble(f"The graph goes round in a circle through {n}. A cause can't be its own result; split it by time (x_before, x_after)")

    def _edge(self, a, b):
        if a == b:
            raise Trouble(f"{a} can't cause itself")
        self.children.setdefault(a, set()).add(b)
        self.children.setdefault(b, set())

    def parents(self, n):
        return {a for a, c in self.children.items() if n in c}

    def descendants(self, n):
        out, todo = set(), list(self.children[n])
        while todo:
            x = todo.pop()
            if x not in out:
                out.add(x)
                todo += self.children[x]
        return out

    def ancestors(self, n):
        return {a for a in self.nodes if n in self.descendants(a)}

    def separated(self, a, b, given, cut_from=None):
        """Is a cut off from b once `given` is known? (d-separation, by the reachable-trail method.) cut_from: without that node's outgoing arrows."""
        kids = {n: (set() if n == cut_from else c) for n, c in self.children.items()}
        folks = {n: {p for p, c in kids.items() if n in c} for n in self.nodes}
        given = set(given)
        opened, todo = set(), list(given)  # nodes that are given, or have something given below them
        while todo:
            n = todo.pop()
            if n not in opened:
                opened.add(n)
                todo += folks[n]
        seen, todo = set(), [(a, "up")]
        while todo:
            n, way = todo.pop()
            if (n, way) in seen:
                continue
            seen.add((n, way))
            if n == b:
                return False
            if way == "up" and n not in given:
                todo += [(p, "up") for p in folks[n]] + [(c, "down") for c in kids[n]]
            elif way == "down":
                if n not in given:
                    todo += [(c, "down") for c in kids[n]]
                if n in opened:
                    todo += [(p, "up") for p in folks[n]]
        return True

    def works(self, x, y, given):
        return not (set(given) & (self.descendants(x) | {x, y})) and self.separated(x, y, given, cut_from=x)

    def adjust(self, x, y, seen):
        """The smallest set of measured columns that closes every back door, or None if there is none.
        If any set works, the measured ancestors of x and y do, so nothing has to be searched to know that there is none."""
        free = [n for n in self.nodes if n in seen and n not in self.hidden and n not in self.descendants(x) and n not in (x, y)]
        full = [n for n in free if n in self.ancestors(x) | self.ancestors(y)]
        if not self.works(x, y, full):
            return None
        for size in range(min(len(full), 4)):
            for s in combinations(full, size):
                if self.works(x, y, s):
                    return list(s)
        best = list(full)
        for n in full:
            rest = [m for m in best if m != n]
            if self.works(x, y, rest):
                best = rest
        return best

    def why_not(self, x, y, use):
        """For every other column: what it is, and what holding it fixed would do."""
        out, below, on = {}, self.descendants(x), self.descendants(x) & self.ancestors(y)
        for n in self.nodes:
            if n in (x, y) or n in use or n in self.hidden:
                continue
            if n in on:
                out[n] = "mediator: part of how it works; holding it fixed hides that part of the effect"
            elif n in self.descendants(y):
                out[n] = "result of the outcome: holding it fixed makes a link out of nothing"
            elif n in below:
                out[n] = "result of the treatment: holding it fixed can bias the effect"
            elif not self.works(x, y, [*use, n]):
                out[n] = "collider: two arrows meet there; holding it fixed opens a false path"
            elif n in self.ancestors(x) and y in self.descendants(n) and not self.separated(n, x, [*use]) and self.separated(n, y, [*use, x]):
                out[n] = "moves only the treatment: not needed, and it makes the estimate less certain"
            else:
                out[n] = "not needed; harmless if it helps to predict the outcome"
        return out

    def claims(self, seen):
        """What the graph says must NOT be linked, so the data can contradict it."""
        out = []
        real = [n for n in self.nodes if n in seen and n not in self.hidden]
        for a, b in combinations(real, 2):
            if b in self.children[a] or a in self.children[b]:
                continue
            for given in ((), tuple(sorted((self.parents(a) | self.parents(b)) - {a, b}))):
                if set(given) <= set(real) and self.separated(a, b, given):
                    out.append((a, b, given))
                    break
        return out
