"""Long while the fast average is above the slow one. People and funds move slowly, so trends go on; sideways markets eat it."""
PARAMS = {"fast": 20, "slow": 100}
GRID = {"fast": [5, 10, 20, 40], "slow": [60, 100, 150, 200]}


def signal(d, fast, slow):
    up = d.close.rolling(fast).mean() > d.close.rolling(slow).mean()
    return up * 1.0 / len(d.symbols)
