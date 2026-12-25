"""Long the strongest third of the symbols, short the weakest, each sized by its own volatility. Money chases winners with a delay."""
import numpy as np

PARAMS = {"look": 60, "hold": 10}
GRID = {"look": [20, 40, 60, 120], "hold": [5, 10, 20]}


def signal(d, look, hold):
    r = d.close.pct_change(fill_method=None)
    rank = d.close.pct_change(look, fill_method=None).rank(axis=1, pct=True)
    side = (rank > 2 / 3) * 1.0 - (rank <= 1 / 3) * 1.0
    w = side / r.rolling(look).std().replace(0, np.nan)
    w = w.div(w.abs().sum(axis=1), axis=0)
    # New weights every `hold` bars, counted from the first bar: they don't move when later bars come.
    keep = np.arange(len(w)) % hold == 0
    return w[keep].reindex(w.index).ffill()
