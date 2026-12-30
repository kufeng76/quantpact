"""Opening fills on explicit synthetic execution evidence only. No connection to a broker."""
from fractions import Fraction
from random import Random

if __name__ != "__main__":
    from .history_panel import eligible, sessions, wealth


def selections(panel, values, *, seed, size=3, lookback=5, interval=10):
    """Issue both decisions at close, including decisions awaiting the next open."""
    for i in range(lookback, len(panel), interval):
        pool = eligible(panel, values, i, lookback)
        n = min(size, len(pool))
        leaders = sorted(pool, key=lambda j: (-Fraction(values[i][j], values[i-lookback][j]), j))
        draw = Random(seed+i).sample(pool, n)
        yield i, (tuple(leaders[:n]), tuple(draw))


def account(panel, signals, *, fee_bp, slip, holding=5, initial=1_000_000):
    cash = initial
    paid = slippage = fills = blocked_buy = blocked_sell = exits = dividends = 0
    positions = {}
    log = []
    for i, (day, bars) in enumerate(panel):
        for j in sorted(positions):
            qty, due, last = positions[j]
            b = bars[j]
            if b.state == "exit":
                cash += qty*b.settlement
                exits += 1
                del positions[j]
                log.append((day, j, "exit", qty, b.settlement, 0))
                continue
            if b.dividend or b.split != 1:
                cash += qty*b.dividend
                dividends += qty*b.dividend
                log.append((day, j, "action", qty, b.dividend, b.split))
                qty *= b.split
            positions[j] = (qty, due, b.mark if b.mark is not None else last)
            if due <= i:
                if not b.sell:
                    blocked_sell += 1
                    log.append((day, j, "wait", qty, 0, 0))
                    continue
                price = b.opening-slip
                fee = (qty*price*fee_bp+9999)//10000
                cash += qty*price-fee
                paid += fee
                slippage += qty*slip
                fills += 1
                del positions[j]
                log.append((day, j, "sell", qty, price, fee))
        for j in signals.get(i-1, ()):
            b = bars[j]
            qty = 10
            if b.buy and b.member and j not in positions:
                price = b.opening+slip
                fee = (qty*price*fee_bp+9999)//10000
                if cash >= qty*price+fee:
                    cash -= qty*price+fee
                    paid += fee
                    slippage += qty*slip
                    fills += 1
                    positions[j] = (qty, i+holding, b.mark)
                    log.append((day, j, "buy", qty, price, fee))
                    continue
            blocked_buy += 1
            log.append((day, j, "miss", qty, 0, 0))
    mark = sum(qty*price for qty, _, price in positions.values())
    stale = sum(panel[-1][1][j].state == "halt" for j in positions)
    return dict(initial=initial, cash=cash, marked=mark, ending=cash+mark, held=len(positions),
                stale=stale, pending=len(signals.get(len(panel)-1, ())), fills=fills, fees=paid,
                slippage=slippage, blocked_buy=blocked_buy, blocked_sell=blocked_sell,
                settlements=exits, dividends=dividends), log


def compare(rows, *, seed=32, fee_bp=10, slip=1):
    if (type(seed) is not int or type(fee_bp) is not int or not 0 <= fee_bp <= 10000
            or type(slip) is not int or not 0 <= slip <= 1):
        raise ValueError("invalid simulation assumptions")
    panel = list(sessions(rows, execution=True))
    signals = dict(selections(panel, wealth(panel), seed=seed))
    result, audit = {}, {"signals": list(signals.items())}
    for k, label in enumerate(("leaders", "random")):
        result[label], audit[label] = account(panel, {i: pair[k] for i, pair in signals.items()},
                                              fee_bp=fee_bp, slip=slip)
    return result, audit
