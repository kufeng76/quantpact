"""Fixed, fictional history profiles. No external data, loader, credentials or real calendar."""
from datetime import date, timedelta
from random import Random

PROFILES = {"quick": (48, 12), "standard": (252, 80), "deep": (756, 200)}
SEED = 32


def calendar(periods, size, seed=SEED):
    """Stable prefixes, explicit non-trading dates, corporate actions and point-in-time flags."""
    prices = [1000+2*j for j in range(size)]
    rng = Random(seed)
    rows = []
    day, t = date(2020, 1, 1), 0
    while t < periods:
        assets = []
        if day.weekday() < 5:
            for j, prev in enumerate(prices):
                state = "trade"
                if j == 0 and t >= 9:
                    state = "exit" if t == 9 else "gone"
                elif j == 7 and t < 12:
                    state = "pre"
                elif (j == 1 and t in (11,12)) or (j >= 9 and (t+17*j) % 293 == 45 and t):
                    state = "halt"
                member = not (j == 8 and 14 <= t <= 29 or j >= 10 and (j+t)//60 % 5 == 4)
                if state != "trade":
                    assets.append([state, state == "halt" and member, None, None, False, False,
                                   1, 0, 300 if state == "exit" else None])
                    continue
                split = 2 if (j == 1 and t == 8 or j >= 10 and t == 120+j) else 1
                dividend = 13 if (j == 1 and t == 7 or j >= 10 and t == 130+j) else 0
                base = (prev-dividend)//split
                opening = max(150, base+rng.randint(-5,5))
                close = max(150, opening+rng.randint(-20,20))
                if t <= 5 and j < 3:
                    close = prev+100-10*j
                prices[j] = close
                buy = not (j == 2 and t == 6 or j >= 9 and (j+t) % 41 == 0)
                sell = not (j == 1 and t == 13 or j >= 9 and (j+t) % 59 == 0)
                assets.append([state, member, close, opening, buy, sell, split, dividend, None])
            t += 1
        rows.append(dict(date=day.isoformat(), session="open" if assets else "closed", assets=assets))
        day += timedelta(days=1)
    return rows


def snapshot(tier):
    periods, size = PROFILES[tier]
    rows = calendar(periods, size)
    return dict(manifest=dict(synthetic=True, schema=1, tier=tier, seed=SEED, periods=periods,
                              slots=size, as_of=rows[-1]["date"]), rows=rows)
