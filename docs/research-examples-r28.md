# 阶段 C · 五道开放题的原始程序

2026-12-24，隔离 DSH 会话，Ollama qwen3.8:27b。仅用[合成批次](../tools/research_fixture.py)。下列代码为模型交给容器的原文，代码块结束前的换行按 Markdown 排版。核对值见[阶段记录](phase-acceptance-r28.md)。仅可在研究容器内复验。

- run_id `b440e30c0b6284b29b03ca2f`
- batch_digest `13f1ed127bc316f52be828fa37a8d2616467359590c341925d16ce6fd5d1beb1`
- dataset_id `ab37e559fa109a6dc17318ccd32248a1928f3611d789bf08a59a778c9ab1ddf1`
- image `sha256:b9461f31628ac64f4cd470656d8e13adcb5f0c030c816a03a57e837f2a966afd`

## 尝试 1 · 放量、上涨占比下降与下一期表现

原文 SHA-256 `e5bb608368bd4c8ccaff5d1aadd928f60e1257a25c73714babd37b40432783dd`

```python
events = []
for i in range(1, len(rows)):
    cur = rows[i]
    prev = rows[i-1]
    to_up = cur["turnover"] > prev["turnover"]
    up_down = (cur["up_count"] * prev["stock_count"]) < (prev["up_count"] * cur["stock_count"])
    if to_up and up_down:
        events.append(i)

rises = 0
falls = 0
flat = 0
observed = 0
for i in events:
    if i + 1 < len(rows):
        observed += 1
        cur = rows[i]
        nxt = rows[i+1]
        c = cur["up_count"] * nxt["stock_count"]
        n = nxt["up_count"] * cur["stock_count"]
        if n > c:
            rises += 1
        elif n < c:
            falls += 1
        else:
            flat += 1

increased = 0
decreased = 0
unchanged = 0
pairs = 0
for i in range(1, len(rows)):
    pairs += 1
    if rows[i]["stock_count"] > rows[i-1]["stock_count"]:
        increased += 1
    elif rows[i]["stock_count"] < rows[i-1]["stock_count"]:
        decreased += 1
    else:
        unchanged += 1

result = {
    "metrics": {
        "count": len(events),
        "observed": observed,
        "rises": rises,
        "falls": falls,
        "flat": flat,
        "pairs": pairs,
        "increased": increased,
        "decreased": decreased,
        "unchanged": unchanged,
    },
    "dates": [rows[i]["date"] for i in events],
}
```

```json
{"metrics": {"count": 8, "observed": 7, "rises": 2, "falls": 3, "flat": 2, "pairs": 19, "increased": 2, "decreased": 1, "unchanged": 16}, "dates": ["2026-11-25", "2026-11-30", "2026-12-03", "2026-12-08", "2026-12-14", "2026-12-15", "2026-12-21", "2026-12-22"]}
```

## 尝试 2 · 上涨家数过半的期数与最长持续期

原文 SHA-256 `25b52a69bff425b4566a55888eceea4bd147f139cc19ea635f3a59c53142c70c`

```python
more = []
for r in rows:
    more.append(2 * r["up_count"] > r["stock_count"])
count = sum(more)
maxlen = 0
cur = 0
for m in more:
    if m:
        cur += 1
        if cur > maxlen:
            maxlen = cur
    else:
        cur = 0
result = {"metrics": {"count": count, "max": maxlen}}
```

```json
{"metrics": {"count": 11, "max": 4}}
```

## 尝试 3 · 成交额与上涨占比同增

原文 SHA-256 `68eb2d497652599461486691eb273de802c51252b0ca74d6304e60b43f4cd291`

```python
dates = []
for i in range(1, len(rows)):
    cur = rows[i]
    prev = rows[i-1]
    to_up = cur["turnover"] > prev["turnover"]
    up_up = (cur["up_count"] * prev["stock_count"]) > (prev["up_count"] * cur["stock_count"])
    if to_up and up_up:
        dates.append(cur["date"])
result = {"metrics": {"count": len(dates)}, "dates": dates}
```

```json
{"metrics": {"count": 4}, "dates": ["2026-11-26", "2026-12-02", "2026-12-07", "2026-12-16"]}
```

## 尝试 4 · 上涨占比的两个极值与最低日期

原文 SHA-256 `202744b1635819ab77ac739bf0c9475500e825859496474f2e6bbb3cee260660`

```python
from fractions import Fraction
ratios = []
for r in rows:
    ratios.append((Fraction(r["up_count"], r["stock_count"]), r["date"]))
mn = min(x[0] for x in ratios)
mx = max(x[0] for x in ratios)
mindates = [d for f, d in ratios if f == mn]
result = {
    "metrics": {"min": float(mn), "max": float(mx)},
    "dates": mindates,
}
```

```json
{"metrics": {"min": 0.2, "max": 0.8}, "dates": ["2026-12-04"]}
```

## 尝试 5 · 成交额超过中位数的日期

原文 SHA-256 `b7a55cc42ea109783e35ef8e4f3f9f87e47abbad74127f0679018571031c3d86`

```python
from statistics import median
turnovers = [r["turnover"] for r in rows]
med = median(turnovers)
dates = [r["date"] for r in rows if r["turnover"] > med]
result = {
    "metrics": {"median": float(med), "count": len(dates)},
    "dates": dates,
}
```

```json
{"metrics": {"median": 15.5, "count": 10}, "dates": ["2026-12-07", "2026-12-08", "2026-12-10", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"]}
```
