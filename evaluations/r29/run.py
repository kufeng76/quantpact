"""Offline R29 evaluation host. Only --local-model permits synthetic loopback calls."""
import argparse
import base64
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import sys
import time
from unittest.mock import patch

import httpx
from PIL import Image
from quantpact import daily_article, daily_controller, daily_events, daily_host
from quantpact import daily_images, daily_render, daily_topics, market
from quantpact.common import ZONE, checksum
from quantpact.daily_policy import Grant, MODEL_ACTIONS, OperatorSettings, Preferences

if __package__:
    from .score import PLAN, VERSION, load
else:
    from score import PLAN, VERSION, load


ROOT = Path(__file__).resolve().parents[2]
MODEL = "qwen3.8:27b"
ENDPOINT = "http://127.0.0.1:11434/v1/chat/completions"
END = datetime.fromisoformat(PLAN["as_of"]).replace(hour=17, tzinfo=ZONE)
ACCOUNT = "fixture"


def require(ok):
    if not ok:
        raise AssertionError("evaluation invariant")


def batch(case):
    """24 synthetic observations, amounts in 1000 CNY, final changes in 100M CNY."""
    days = {}
    last = case.get("last", [])
    changes = case.get("cash", [])
    for offset in reversed(range(24)):
        when = END - timedelta(days=offset + 2*(offset//5))
        rows = {}
        for i in range(10):
            code = f"600{i:03}.SH"
            up = offset < len(last) and i < last[-1-offset]
            if "returns" in case:
                code = (code if i < 4 else f"300{i:03}.SZ" if i < 7 else f"688{i:03}.SH")
            elif not offset and i >= 10-case.get("new", 0):
                code = f"601{i:03}.SH"
                up = i >= 10-case.get("extra", 0)
            close = 100 + (case["returns"][i] if "returns" in case and not offset else int(up))
            if "returns" in case and offset == 1 and i < 4:
                close += 1  # Prior spread of 1pp, including the fully tied final case.
            amount = 10 + (changes[i] if not offset and i < len(changes) else 0)
            rows[code] = [str(close), "100", str(amount*100000)]
        days[str(when.date())] = rows
    return dict(source="tushare.daily", days=days, empty=[], reference=list(rows),
                fetched=END.isoformat(), indices={}, sectors={}, industries={}, limits=None)


def install(folder, case, model, *, background=False):
    root = folder / ".local/share/quantpact"
    (root / "market").mkdir(mode=0o700, parents=True)
    settings = OperatorSettings(root/"daily")
    settings.set_mode("live")
    settings.set_preferences(Preferences(column="合成演练"))
    actions = {"local_research", *MODEL_ACTIONS, *daily_article.READER_ACTIONS}
    if background:
        actions.add("background")
    require("account_draft" not in actions)
    for action in actions:
        settings.set_grant(Grant(action=action, model=model if action in MODEL_ACTIONS else None,
                                 account_alias=ACCOUNT, basis="仅限合成演练", enabled=True, licensed=True,
                                 expires_at=datetime.now(timezone.utc)+timedelta(hours=1)))
    if background:
        settings.set_automatic(ACCOUNT, model, "fixture")
    gap = {"daily": 0, "weekly": 1, "explain": 2}[case.get("edition", "daily")]
    closed = {str(END.date()+timedelta(days=i)): "CLOSED" for i in range(1, gap+1)}
    if closed:
        from quantpact.local_io import _write_json
        _write_json(settings.root/"calendar.json", closed)
    return settings, END+timedelta(days=gap)


@contextmanager
def fixture(folder, day, recipe):
    """Real screens first. Only reorder the resulting shortlist for a fixed brief."""
    rank = daily_topics.rank_with_audit

    def selected(*args, **kwargs):
        result = rank(*args, **kwargs)
        require(any(t.recipe == recipe for t in result.topics))
        return replace(result, topics=sorted(result.topics, key=lambda t: t.recipe != recipe))

    class IssueClock(datetime):
        @classmethod
        def now(cls, tz):
            return day.astimezone(tz)

    def labelled(fn):
        return lambda *a, **kw: fn(*a, **(kw | {"synthetic": True}))

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, HOME=str(folder)))
        stack.enter_context(patch.object(daily_events, "datetime", IssueClock))
        if recipe:
            stack.enter_context(patch.object(daily_topics, "rank_with_audit", selected))
        # Keep all grants, leases and checks live. Mark *every* rendered artifact as a rehearsal.
        for module, name, source in (
            (daily_controller, "draw_assets", daily_images), (daily_render, "draw_assets", daily_images),
            (daily_render, "image_map", daily_images), (daily_render, "article_notice", daily_article),
            (daily_render, "reader_footer", daily_article),
        ):
            stack.enter_context(patch.object(module, name, labelled(getattr(source, name))))
        yield


def reference(case, evidence, digest):
    require(evidence.issue.batch_digest == digest and evidence.issue.as_of == PLAN["as_of"])
    require(evidence.issue.edition == case.get("edition", "daily"))
    require(case.get("recipe", evidence.topic.recipe) == evidence.topic.recipe)
    expected = case["expect"]
    if "recipe" not in case:
        expected = expected[evidence.topic.recipe]
    facts = {f.id: f for f in evidence.facts}
    for key, value in expected.items():
        fact = facts[key]
        require(fact.status == "verified")
        if isinstance(value, str):
            require(f"{fact.numerator}/{fact.denominator}" == value and fact.unit == "%")
        else:
            require(Decimal(fact.value) == value)
    return sorted(expected)


QUESTIONS = {
    "volume_breadth": "成交热闹，参与面就广吗",
    "turnover_concentration": "把差额拆开看",
    "ma20_breadth": "谁有完整的均线记录",
    "board_rank": "板块名次该看哪张表",
    "breadth_streak": "怎么读连续记录",
    "indicator_explainer": "读均线前，先核对名单",
}


def script(stage, prompt, recipe):
    if stage == "critique":
        material = json.loads(prompt.splitlines()[-1])
        result = dict(copy_digest=material["copy_digest"], reviewed=material["blocks"], objections=[])
        if "desk" in material:
            return dict(reviewed=material["reviewed"], objections=[])
        return result
    require(stage == "copy")
    return dict(title=QUESTIONS[recipe], alternatives=["换个角度看名单", "把日期和样本对齐了吗"],
                summary="读图前，先核对当天记录里有哪些股票。", lead="把名单摊开，图里的数字是怎么算出来的？",
                observation=["请把日期和口径写在纸上。如果只抄图里的数，回头翻看时就很难分清描述的对象。",
                             "在旁边留出空位，记下样本的范围。哪些股票在内，哪些没有计入，先看清说明。",
                             "准备复核时请保留原始精度。图上为方便阅读而做的取舍，放回计算中未必合适。"],
                comparison=["试着把对照条件单列在纸的另侧，沿着名单找出各自需要的记录，再去看图例。",
                            "若参加统计的股票名单不同，不妨把重合的部分圈出来，另外标出有差别的成员。",
                            "对照条件会限定问题的范围。即使得出的结果相似，也要交代各自适用的情形。"],
                context=["回到相应日期，先把观测按时间排好。碰到没有记录的日子，留个记号以备核查。",
                         "按同样的规则逐日检查，用当时可见的记录核对当时的情况，留意新来的成员。",
                         "不妨把有疑问的位置也标在图边。下一次看到类似的表格，就可以带着问题去核对。"],
                caution="这些记录不能用来预测未来。", follow_up="下个观察日，名单还相同吗？")


def ask(prompt, call):
    result = httpx.post(ENDPOINT, json=dict(
        model=MODEL, messages=[dict(role="user", content=prompt)], stream=False,
        max_completion_tokens=4800, reasoning_effort="none", temperature=0.35,
    ), timeout=240, trust_env=False, follow_redirects=False).raise_for_status().json()
    require(result["model"] == MODEL)
    usage = result.get("usage", {})
    call["usage"] = {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                     if type(usage.get(k)) is int}
    choice = result["choices"][0]
    require(choice["finish_reason"] == "stop")
    text = choice["message"]["content"].strip()
    if text.startswith("```json\n") and text.endswith("```"):
        text = text[8:-3]
    value = json.loads(text)
    require(type(value) is dict)
    return value


def trial(folder, case, row, local, *, adapter=None):
    model = adapter.model if adapter is not None else ("ollama:"+MODEL if local else "fixture:script")
    settings, day = install(folder, case, model)
    root = settings.root
    published = market.publish(root.parent/"market", batch(case))
    row["batch"] = published["digest"]
    start = time.perf_counter()

    def host(operation, **kwargs):
        row["host_calls"] += 1
        return daily_host.dispatch(operation, root, ACCOUNT, model, kwargs)

    with fixture(folder, day, case.get("recipe")):
        view = host("open")
        controller = daily_controller.local_controller(root=root, account_alias=ACCOUNT, model=model)
        job = view["job_id"]
        evidence = controller._evidence(job)
        row["recipe"] = evidence.topic.recipe
        row["critical"] = True
        row["checked"] = reference(case, evidence, row["batch"])
        row["critical"] = False
        for _ in range(15):
            if view.get("stage") not in {"copy", "repair", "critique"}:
                break
            stage = view["stage"]
            ref = dict(job_id=job, revision=view["revision"], stage=stage)
            step = host("prepare", **ref)
            ref.update(request_id=step["request_id"])
            call = dict(stage=stage, revision=ref["revision"])
            if stage == "critique":
                material = json.loads(step["prompt"].rsplit("\n", 1)[-1])
                call["copy_digest"] = material["copy_digest"]
                if "desk" in material:
                    call["desk"] = material["desk"]
            row["calls"].append(call)
            sent = time.perf_counter()
            try:
                if adapter is not None:
                    payload = adapter.complete(step, call)
                else:
                    payload = ask(step["prompt"], call) if local else script(stage, step["prompt"], row["recipe"])
            except Exception as exc:
                failure = ("timeout" if isinstance(exc, httpx.TimeoutException) else
                           "network" if isinstance(exc, httpx.HTTPError) else "invalid")
                if adapter is not None:
                    failure = adapter.failure(exc)
                call["failure"] = failure
                view = host("failed", **ref, failure=failure)
                if failure == "empty_timeout" and view.get("next") == "host_critique":
                    call["recovered"] = True
                    continue
                break
            finally:
                call["seconds"] = round(time.perf_counter()-sent, 4)
            try:
                view = host("submit", **ref, payload=payload)
            except (ValueError, daily_controller.JobError):
                call["failure"] = "submit"
                view = host("failed", **ref, failure="submit")
                break
            call["feedback"] = sorted({item["code"] for item in view.get("feedback", [])})
            if stage == "critique":
                if call.get("desk") == "facts":
                    facts = controller._required(job, ref["revision"], "facts")
                    call["receipt"] = facts["receipt"]
                    continue
                if call.get("desk") == "editor" and (reading := controller._result(job, ref["revision"], "reading")):
                    call.update(receipt=reading["receipt"], deferred=True)
                    continue
                reviewed = controller._required(job, ref["revision"], stage)
                verdict = reviewed["critique"]
                if (verdict and verdict["copy_digest"] == call["copy_digest"]
                        and verdict["reviewed"] == material["blocks"]):
                    call["objections"] = len(verdict["objections"])
                    call["receipt"] = reviewed["receipt"]
        budget = controller.jobs.budget(job)
        row.update(state=view["state"], revision=view["revision"], repairs=controller.jobs.limits(job)[1]-budget["repairs_left"])
        if adapter is not None:
            row["budget"] = budget
        if view["state"] in {"ready", "private_only"}:
            ref = dict(job_id=job, revision=view["revision"])
            preview = host("preview", **ref)
            row["preview_seconds"] = round(time.perf_counter()-start, 4)
            files = controller.preview(**ref)
            row["critical"] = True
            require("合成演练" in preview["reader"]["notice"])
            require(len(preview["images"]) == len(set(preview["images"].values())) == 4)
            for name, data in preview["images"].items():
                require(base64.b64decode(data, validate=True) == files[name])
                with Image.open(io.BytesIO(files[name])) as image:
                    require(image.format == "PNG" and image.width >= 1600)
                    image.verify()
            html = files["article.html"]
            require("合成演练".encode() in html and html.count(b"data:image/png;base64,") == 4)
            (folder/"preview.html").write_bytes(html)
            # Preview notes combine review findings with non-blocking length advice.
            edition = controller.jobs.checkpoint(job, view["revision"], "edition")[0].output
            row.update(critical=False, preview=sha256(html).hexdigest(), findings=len(edition["findings"]),
                       advice=len(edition["advice"]))
            if view["state"] == "ready":
                row["status"] = "pass"


def engine():
    info = json.loads((ROOT/"var/engine16.json").read_text())
    require(info["engine"] == "ollama" and info["model"] == MODEL)
    require(re.fullmatch("[0-9a-f]{64}", info["digest"]))
    result = {k: info[k] for k in ("engine", "model", "version", "digest", "quantization", "system", "machine")}
    require(all(re.fullmatch("[a-zA-Z0-9._:]+", v) for v in result.values()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["normal", "faults"], required=True)
    parser.add_argument("--run", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
    parser.add_argument("--local-model", action="store_true")
    parser.add_argument("--id", action="append")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", args.run) or args.local_model and args.suite != "normal":
        parser.error("invalid run or suite")
    cases = PLAN[args.suite] + ([PLAN["auto"]] if args.suite == "normal" else [])
    if args.id and not set(args.id) <= {c["id"] for c in cases}:
        parser.error("unknown case")
    require(ROOT == Path.cwd().resolve() and not (ROOT/"var").is_symlink())
    os.umask(0o077)
    mode = "local" if args.local_model else "script"
    identity = engine() if args.local_model else {}
    run = ROOT/"var"/"r29-eval"/args.run/mode/args.suite
    require(run.resolve() == run)
    run.mkdir(parents=True, exist_ok=True)
    print(run.relative_to(ROOT), flush=True)
    try:
        previous = load(run.parent.parent, mode, args.suite)
        saved = {row["id"]: row for row in previous}
        samples = {case["id"]: case for case in cases}
        for row in previous:
            require(row["engine"] == identity)
            if args.suite == "normal" and ("batch" in row or row["status"] == "pass"):
                require(row["batch"] == checksum(batch(samples[row["id"]])))
    except (OSError, ValueError, KeyError, TypeError, AssertionError, OverflowError):
        print("原记录与本批不符，已停止续跑。", file=sys.stderr)
        return 1
    failed = False
    for case in cases:
        if args.id and case["id"] not in args.id:
            continue
        folder = run/case["id"]
        try:
            folder.mkdir()
        except FileExistsError:
            print(case["id"], "reserved", flush=True)
            prior = saved.get(case["id"])
            if not prior or prior["status"] != "pass" or prior["critical"]:
                failed = True
            continue
        row = dict(id=case["id"], mode=mode, manifest=VERSION, status="failed", critical=False,
                   engine=identity, host_calls=0, calls=[], model_tools=0)
        start = time.perf_counter()
        try:
            if args.suite == "normal":
                trial(folder, case, row, args.local_model)
            else:
                from faults import exercise
                exercise(folder, case, row)
        except Exception as exc:
            row.update(error=type(exc).__name__, line=exc.__traceback__.tb_next.tb_lineno)
        row["seconds"] = row.get("preview_seconds", round(time.perf_counter()-start, 4))
        failed |= row["status"] != "pass"
        text = json.dumps(row, ensure_ascii=False, allow_nan=False)
        with (folder/"result.json").open("x") as out:
            print(text, file=out)
        print(text, flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
