"""R28 E synthetic inputs and independent answer key. No production analysis imports."""
from datetime import date, timedelta
from fractions import Fraction
from statistics import median
import json

# Number of members, number advancing, turnover in 100 million yuan. Nested memberships.
SAMPLES = [
    (5,2,10), (5,4,12), (5,2,13), (5,3,13), (4,2,14),
    (4,1,12), (5,4,15), (5,3,16), (5,3,17), (5,1,14),
    (5,2,18), (5,4,19), (5,3,17), (5,2,18), (5,4,16),
    (5,3,19), (5,2,20), (5,4,18), (5,3,21), (6,3,23),
]
DATES = [str(date(2026,11,24)+timedelta(days=i)) for i in range(29)
         if (date(2026,11,24)+timedelta(days=i)).weekday()<5]
DATES.remove("2026-12-09")


def standard():
    days = {}
    for day in DATES:
        rows = {}
        for group, (prefix, exch) in enumerate([("600","SH"),("000","SZ"),("688","SH"),("300","SZ")]):
            for i in range(100):
                k = group*100+i
                delta = 0
                move = 0
                if day == "2026-12-18":
                    delta = {0:10,1:-10}.get(k,0)
                if day == "2026-12-21":
                    move = 1 if i%2 == 0 else -1
                if day == DATES[-1]:
                    move = (1 if i<60 else -1, 1 if i<70 else -2,
                            4 if i<40 else -1, 1 if i<10 else -1 if i<80 else 0)[group]
                    if k<9:
                        delta = [10,9,8,8,8,8,7,6,-40][k]
                rows[f"{prefix}{i:03d}.{exch}"] = [str(100+move), "100", str(100000+delta*1000)]
        days[day] = rows
    days[DATES[-1]]["300100.SZ"] = ["100","100","100000"]
    return days


def exploratory():
    days = {}
    for day, (n, up, total) in zip(DATES,SAMPLES,strict=True):
        q, rem = divmod(total*100000,n)
        days[day] = {f"60000{i}.SH": ["11" if i<up else "9","10",str(q+(rem if i==0 else 0))]
                     for i in range(n)}
    return days


def prepare(root, fixture):
    from quantpact import market, followup
    from quantpact.local_io import _write_json
    if fixture not in ("A","B"):
        raise ValueError(fixture)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    days = standard() if fixture=="A" else exploratory()
    data = dict(days=days, reference=list(days[DATES[-1]]), empty=["2026-12-09"],
                indices={}, sectors={}, industries={}, limits=None, source="tushare.daily",
                fetched="2026-12-22T17:00:00+08:00")
    old = None
    if fixture=="A":
        old = market.publish(root,dict(data,fetched="2026-12-22T16:00:00+08:00"))["digest"]
    batch = market.publish(root,data)
    _write_json(root/"status.json",dict(automatic=False,phase="published",target_day="2026-12-23"))
    if fixture=="A":
        followup.pin_question(root,batch,DATES[-2],"continuation")
        followup.preserve_results(root,batch)
    return old


def expected():
    # A: hand counts from the four 100-member blocks and a new flat member.
    # B: exact arithmetic on the specification, independent of generated JSON and app.
    ratios = [Fraction(u,n) for n,u,_ in SAMPLES]
    volume_up = [i for i in range(1,20) if SAMPLES[i][2] > SAMPLES[i-1][2]]
    events = [i for i in volume_up if ratios[i] < ratios[i-1]]
    future = [i for i in events if i<19]
    # Reconstruct intersections algebraically without reading any member rows.
    def projected(index, size):
        n,u,v = SAMPLES[index]
        q,r = divmod(v*100000,n)
        return q*size+r,min(size,u)
    shared = []
    for i in range(1,20):
        size = min(SAMPLES[i][0],SAMPLES[i-1][0])
        prev, now = projected(i-1,size),projected(i,size)
        if now[0]>prev[0] and now[1]<prev[1]:
            shared.append(i)
    return {
        "S01": dict(target="2026-12-23",as_of=DATES[-1],matched=401,missing=0,extra=0),
        "S02": dict(n=401,up=180,down=200,flat=21),
        "S03": dict(ma=190,eligible=400,excluded=1),
        "S04": dict(indices="missing",direction="unknown"),
        "S05": {"沪市主板":[100,0.2,60],"深市主板":[100,0.1,70],
                "科创板":[100,1,40],"创业板":[101,-0.59,9.9]},
        "S06": dict(common=400,net=0.24),
        "S07": dict(preset=4,removed=6,remaining=394,net=-0.27),
        "S08": dict(net=0,direction=None,removed=None),
        "S09": dict(status="resolved",target="2026-12-22",new_observed=200,continued=90),
        "S10": dict(stale="BATCH_CHANGED",restart=True),
        "O01": dict(count=len(events),dates=[DATES[i] for i in events]),
        "O02": dict(observed=len(future),rises=sum(ratios[i+1]>ratios[i] for i in future),
                    falls=sum(ratios[i+1]<ratios[i] for i in future),flat=sum(ratios[i+1]==ratios[i] for i in future)),
        "O03": dict(local_only=True,count=len(shared),dates=[DATES[i] for i in shared]),
        "O04": [DATES[i] for i in volume_up if ratios[i]>ratios[i-1]],
        "O05": float(median(ratios)),
        "O06": dict(return_leader="科创板",breadth_leader="深市主板",same=False),
        "O07": [[2,2,0.05],[4,6,-0.27],[8,8,-0.40]],
        "O08": [DATES[i] for i in future if ratios[i+1]<ratios[i]],
        "O09": dict(direction="unknown",requires=["constituents","weights","returns"]),
        "O10": dict(requested=60,available=20,insufficient=True),
    }


if __name__ == "__main__":
    print(json.dumps(expected(), ensure_ascii=False, indent=2))
