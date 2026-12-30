"""Restricted, point-in-time projections of the current published batch."""
from decimal import Decimal
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile

from .local_io import private_bytes
from . import market_revisions
from .market_rules import rising
from .research_api import ResearchError, _check_source, checked_source

SUMMARY = "market_daily_summary"
EQUITY = "equity_daily"
FIELDS = {
    SUMMARY: dict(date="观测日 YYYY-MM-DD", stock_count="实际样本家数", up_count="上涨家数",
                  down_count="下跌家数", flat_count="平盘家数", turnover="成交额亿元 Decimal"),
    EQUITY: dict(date="观测日 YYYY-MM-DD", member="本研究内稳定代号", close="未复权收盘元 Decimal",
                 pre_close="参考昨收元 Decimal", amount="成交额千元 Decimal"),
}


def private_dir(path: Path, *, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o077:
        raise ResearchError("DATASET_DENIED")
    return path


def run_dir(root: Path, run_id: str, *, create=False):
    if not isinstance(run_id, str) or not re.fullmatch("[a-f0-9]{24}", run_id):
        raise ResearchError("DATASET_DENIED")
    base = private_dir(root.parent / "research", create=create)
    return private_dir(base / run_id, create=create)


def _metadata(data, name, dates):
    warning = market_revisions.warning(data, dates[-1])
    return dict(dataset=name, source=data["source"], batch_digest=data["digest"],
                as_of=dates[-1], dates=dates, observations=len(dates),
                missing_dates=sorted(d for d in data["empty"] if dates[0] <= d <= dates[-1]),
                scope="沪深逐日实际返回样本，空日不能推断休市，缺行不能推断停牌",
                warnings=[warning] if warning else [],
                usage="仅本机逐股计算" if name == EQUITY else "许可汇总")


def history_scope(info):
    """Current observation coverage, never a grant or an inference from synthetic trials."""
    return dict(first=info["dates"][0], through=info["dates"][-1],
                snapshot_ceiling=min(info["observations"], 24), verified_real_ranges=[],
                historical_events="unverified", simulated_execution="unavailable",
                missing=["长期覆盖及用途许可", "独立抽样复算", "完整交易日历", "时点成员、退市及停复牌",
                         "分红拆分及历史版本", "成交价、方向限制与退市结算"])


def describe_dataset(root, dataset, as_of=None):
    if not isinstance(dataset, str) or dataset not in FIELDS:
        raise ResearchError("DATASET_DENIED")
    data, raw = checked_source(root, as_of, None, discovery=True)
    dates = sorted(d for d in data["days"] if as_of is None or d <= as_of)
    result = dict(_metadata(data, dataset, dates), fields=FIELDS[dataset].copy())
    _check_source(root, raw)
    return result


def _rows(data, dataset, dates, fields, folder):
    if dataset == EQUITY:
        key = folder / "members.key"
        if not key.exists():
            try:
                with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400), "wb") as f:
                    f.write(secrets.token_bytes(32))
            except FileExistsError:
                pass
        secret = private_bytes(key)
        if len(secret) != 32:
            raise ResearchError("DATASET_DENIED")
        aliases = {}
    for day in dates:
        rows = data["days"][day]
        if dataset == SUMMARY:
            up = len(rising(rows))
            down = sum(Decimal(p) < Decimal(ref) for p, ref, _ in rows.values())
            total = sum(Decimal(a) for _, _, a in rows.values()) / 100000
            item = dict(date=day, stock_count=len(rows), up_count=up, down_count=down,
                        flat_count=len(rows)-up-down, turnover=str(total))
            yield {name: item[name] for name in fields}
        else:
            daily = []
            for code, (p, ref, amount) in rows.items():
                if code not in aliases:
                    aliases[code] = hmac.new(secret, code.encode(), "sha256").hexdigest()[:24]
                item = dict(date=day, member=aliases[code], close=p, pre_close=ref, amount=amount)
                daily.append((aliases[code], {name: item[name] for name in fields}))
            for _, item in sorted(daily):
                yield item


def prepare_dataset(root, *, run_id, dataset, as_of, batch_digest, observations,
                    fields=None, allow_equity=False):
    if not isinstance(dataset, str) or dataset not in FIELDS or (dataset == EQUITY and not allow_equity):
        raise ResearchError("DATASET_DENIED")
    if fields is None:
        fields = list(FIELDS[dataset])
    if (not isinstance(fields, list) or not fields or not all(isinstance(f, str) for f in fields)
            or len(set(fields)) != len(fields)
            or not set(fields) <= FIELDS[dataset].keys() or "date" not in fields
            or not batch_digest or not as_of):
        raise ResearchError("DATASET_DENIED")
    data, raw = checked_source(root, as_of=as_of, digest=batch_digest)
    dates = sorted(d for d in data["days"] if d <= as_of)
    if type(observations) is not int or not 1 <= observations <= min(len(dates), 24):
        raise ResearchError("DATASET_DENIED")
    dates = dates[-observations:]
    folder = run_dir(root, run_id, create=True)
    rows = list(_rows(data, dataset, dates, fields, folder))
    info = dict(_metadata(data, dataset, dates), fields={f: FIELDS[dataset][f] for f in fields},
                row_count=len(rows), run_id=run_id, schema_version=1)
    body = json.dumps(dict(manifest=info, rows=rows), sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(body).hexdigest()
    path = folder / (digest + ".json")
    _check_source(root, raw)
    with NamedTemporaryFile(dir=folder) as temp:
        temp.write(body)
        temp.flush()
        os.fchmod(temp.fileno(), 0o400)
        try:
            os.link(temp.name, path)
        except FileExistsError:
            if path.is_symlink() or private_bytes(path) != body:
                raise ResearchError("DATASET_DENIED")
    _check_source(root, raw)
    return dict(info, dataset_id=digest)


def load_dataset(root, run_id, dataset_id):
    if not isinstance(dataset_id, str) or not re.fullmatch("[a-f0-9]{64}", dataset_id):
        raise ResearchError("DATASET_DENIED")
    try:
        path = run_dir(root, run_id) / (dataset_id + ".json")
        body = private_bytes(path)
        if hashlib.sha256(body).hexdigest() != dataset_id:
            raise ResearchError("DATASET_DENIED")
        snapshot = json.loads(body)
        m = snapshot["manifest"]
        if m["run_id"] != run_id or m["dataset"] not in FIELDS or len(snapshot["rows"]) != m["row_count"]:
            raise ResearchError("DATASET_DENIED")
        checked_source(root, as_of=m["as_of"], digest=m["batch_digest"])
        return snapshot
    except (OSError, ValueError, KeyError, TypeError):
        raise ResearchError("DATASET_DENIED") from None
