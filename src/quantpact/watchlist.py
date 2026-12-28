"""Single-user watchlist. Membership and quotes commit together under the job lock."""

from datetime import datetime
import re
from uuid import uuid4

from . import observations, quote_data, stock_names, watch_refresh
from .common import ZONE, checksum, verified_record
from .update_state import begin, finish, note, target
from .local_io import LockBusy, TOKEN, _write_json, private_bytes, read_token, refresh_lock
from .providers.pro import ProClient, ProviderError

ROOT = stock_names.ROOT
SLOTS = (1630, 1730, 1930)
MAX_CODES = 100


def parse(text):
    result = []
    for item in re.split(r"[\s,;，；、]+", text.strip().upper()):
        if not item:
            continue
        match = re.fullmatch(r"(?:(SH|SZ)\.?)?([0-9]{6})(?:\.?(SH|SZ))?", item)
        if not match or (match[1] and match[3]):
            raise ProviderError("请输入六位沪深 A 股代码，例如 600519 或 000001.SZ")
        number = match[2]
        exchange = stock_names.exchange(number)
        if not exchange or (match[1] or match[3] or exchange) != exchange:
            raise ProviderError(f"{number} 的市场或代码范围有误，请检查沪深 A 股代码")
        code = number + "." + exchange
        if code not in result:
            result.append(code)
        if len(result) > MAX_CODES:
            raise ProviderError(f"本机自选股最多支持 {MAX_CODES} 只")
    return result


def _write(root, state):
    _write_json(root / "watch.json", dict(state, digest=checksum(state)))
    return state


def read(root=ROOT):
    path = root / "watch.json"
    try:
        if not path.is_symlink() and not path.exists():
            return dict(
                codes=[],
                revision="empty",
                record=None,
                status="empty",
                automatic=True,
                attempted=None,
                message="",
                slot=None,
            )
        state = verified_record(private_bytes(path))
        if type(state.get("automatic")) is not bool or state.get("status") not in (
            "empty",
            "cached",
            "pending",
            "running",
            "interrupted",
            "ok",
            "waiting",
            "failed",
        ):
            raise ValueError
        codes = state["codes"]
        if parse(" ".join(codes)) != codes:
            raise ValueError
        record = state["record"]
        if record:
            start = datetime.fromisoformat(record["start"]).date()
            end = datetime.fromisoformat(record["end"]).date()
            if end > datetime.now(ZONE).date():
                raise ValueError
            quote_data.validate_cache(record, codes, start, end)
        missing = state.get("missing_days", [])
        if (
            not isinstance(missing, list)
            or missing != sorted(set(missing))
            or missing
            and (not record or not set(missing) <= record["days"].keys())
        ):
            raise ValueError
        return state
    except (KeyError, ValueError, TypeError, OSError, ArithmeticError, AttributeError):
        raise ProviderError("自选股文件校验失败，已停止覆盖，请检查本机备份") from None


def subset(record, codes):
    if not record or not codes:
        return None
    data = {}
    for d, rows in record["days"].items():
        index = {row[0]: row for row in rows}
        if not index.keys() >= set(codes):
            return None
        data[d] = [index[code] for code in codes]
    return dict(record, days=data)


def save(root, codes, revision, *, automatic=None, sample=None):
    if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
        raise ProviderError("自选股名单无效")
    codes = parse(" ".join(codes))
    with refresh_lock(root):
        state = read(root)
        if state["revision"] != revision:
            raise ProviderError("名单已在其他页面修改，请刷新后再操作")
        changed = codes != state["codes"] and bool(state.get("missing_days"))
        if state["status"] == "running":
            state.pop("attempt_id", None)
            state.update(status="cached" if state["record"] else "pending", message="")
        if codes != state["codes"]:
            for key in (
                "finished_at",
                "last_success_at",
                "target_day",
                "stage",
                "retry_count",
                "http_retry_count",
                "lock_busy_count",
            ):
                state.pop(key, None)
            record = subset(state["record"], codes)
            if not record:
                state.pop("missing_days", None)
                record = subset(sample, codes)
            if state.get("missing_days"):
                state["gap_projected"] = True
            else:
                state.pop("gap_projected",None)
            state.update(
                codes=codes,
                record=record,
                slot=None,
                attempted=None,
                status="cached" if record else "pending" if codes else "empty",
                message="",
            )
        if automatic is not None:
            state["automatic"] = automatic
        state["revision"] = uuid4().hex
        saved = _write(root, state)
    if changed:
        observations.emit("history","changed")
    return saved


def _slot(now):
    slot = max((t for t in SLOTS if t <= now.hour * 100 + now.minute), default=0)
    return f"{now.date()}-{slot}" if slot and now.weekday() < 5 else None


def due(state, now):
    now = now.astimezone(ZONE)
    slot = _slot(now)
    latest = max(state["record"]["days"]) if state["record"] else ""
    return bool(
        state["automatic"]
        and state["codes"]
        and slot
        and slot != state["slot"]
        and latest < now.date().isoformat()
    )


def update(root=ROOT, *, now=None, client=None, scheduled=False, revision=None):
    now = (now or datetime.now(ZONE)).astimezone(ZONE)
    try:
        with watch_refresh.collection_lock(root):
            with refresh_lock(root):
                state, attempt = _claim(root, now, scheduled, revision)
            if attempt is None:
                return state
            events = []
            result = _collect(root, now, client, state, attempt, events)
        for outcome in events:
            observations.record("history",dict(status=outcome),now=now)
        return result
    except LockBusy:
        if not scheduled:
            raise
        note(busy=1, stage="lock")
        return read(root)


def _claim(root, now, scheduled, revision):
    state = read(root)
    if state["status"] == "running":
        state.update(status="interrupted", message="上次更新中断")
        _write(root, state)
    if not state["codes"] or (scheduled and not due(state, now)):
        reason = (
            "empty"
            if not state["codes"]
            else "disabled"
            if not state["automatic"]
            else "outside_slot"
            if not _slot(now)
            else "already_attempted"
            if _slot(now) == state["slot"]
            else "current"
        )
        note(skip=reason)
        return state, None
    if revision is not None and state["revision"] != revision:
        return state, None
    # A manual refresh before the vendor's daily close window ends uses yesterday.
    end = target(now)
    begin(state, now, end)
    state.update(status="running", attempted=now.isoformat(), message="", slot=_slot(now))
    state["attempt_id"] = uuid4().hex
    _write(root, state)
    return state, watch_refresh.Attempt.from_state(state)


def _collect(root, now, client, state, attempt, events):
    end = target(now)
    stage = "daily"
    api = client
    try:
        if client is None:
            with ProClient(read_token(TOKEN), live=True) as api:
                stage = "directory"
                stock_names.refresh(root, now.date())
                stage = "daily"
                record = quote_data.fetch(api, state["codes"], end, now)
        else:
            record = quote_data.fetch(client, state["codes"], end, now)
    except ProviderError:
        record = None
        message = "自选更新失败，请核对数据和网络"
    except Exception:
        record = None
        message = "行情更新中断，请检查网络和本机存储后重试"
    with watch_refresh.commit_lock(root):
        current = read(root)
        if not watch_refresh.owns(current, attempt):
            events.append("superseded")
            note(skip="superseded")
            return current
        if record is None:
            current.update(status="failed", message=message)
        else:
            stage = "validation"
            prior = current.get("missing_days")
            _accept(current, record, end)
            outcome = observations.history(prior,record,current)
            if current.get("gap_projected") and outcome:
                outcome = "unknown"
                current.pop("gap_projected",None)
            if outcome:
                events.append(outcome)
        current["http_retry_count"] = getattr(api, "retry_count", 0)
        finish(
            current,
            success=current["status"] == "ok",
            stage=stage if current["status"] == "failed" else "status",
        )
        current.pop("attempt_id", None)
        note(stage=current["stage"])
        return _write(root, current)


def _accept(state, record, end):
    try:
        latest = max(record["days"])
        prior = max(state["record"]["days"]) if state["record"] else ""
        if latest < prior:
            raise ProviderError("上游最新日期早于本地快照，已停止替换")
        missing = quote_data.missing_observations(state["record"], record)
        if missing:
            state.update(
                status="failed",
                missing_days=list(missing),
                message="自选历史待核，缺少 " + "、".join(missing) + "。可重新更新",
            )
        elif latest < end.isoformat():
            if latest > prior:
                state["record"] = record
            state.update(status="waiting", message=f"{end} 暂无完整日线，可能休市或尚未入库")
        else:
            state.update(status="ok", message="", record=record)
        if not missing:
            state.pop("missing_days", None)
    except (ProviderError, KeyError, ValueError, TypeError):
        state.update(status="failed", message="自选更新失败，请核对数据和网络")
