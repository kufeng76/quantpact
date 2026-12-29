"""Local market questions and review-only editorial workflow."""

from datetime import datetime
from decimal import Decimal

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import (
    checkpoints,
    cross_stories,
    drafts,
    editions,
    followup,
    interaction_stats,
    market,
    market_boards,
    market_refresh,
    market_revisions,
    observations,
    research_context,
    research_questions,
    update_health,
    update_result,
)
from . import history_stories as hs
from .common import ZONE, checksum
from .cross_article import build_feature
from .draft_format import adapt_request
from .history_article import build_issue
from .lead_article import alternate_group, build_lead, flow_chart
from .local_io import LockBusy, _write_json, refresh_lock
from .market_editorial import compose, compose_series
from .model_settings import mount_models
from .outline import suggest
from .research_questions import answer as answer
from .research_questions import classify as classify
from .research_questions import topics as topics
from .stories import QUESTIONS, describe, rank_updates, turnover_answer


def legacy_topics(s):
    top = s["boards"][0]
    return {
        "breadth": f"上涨占比 {s['ratio']:.2f}%，有多少股票涨幅达到 5%？",
        "board": f"{top['name']}样本均值居前，板块内部表现如何？",
        "volume": "成交额与上涨面同步了吗？",
    }


def legacy_article(s, key, title, notes):
    top = s["boards"][0]
    focus = {
        "breadth": (
            f"涨幅达到 5% 的有 {s['bins'][6][1]} 只，涨幅不足 2% 的有 {s['bins'][4][1]} 只。"
            f"另有 {s['bins'][0][1]} 只跌幅达到 5%。涨跌家数体现方向，分布还能说明变动的幅度。"
        ),
        "board": f"{top['name']}共有 {top['up']} 只上涨，占板块样本的 {top['ratio']:.1f}%。等权均值会受少数大幅波动的股票影响，需结合上涨家数阅读。",
        "volume": "成交额反映成交规模，上涨占比反映价格上涨覆盖了多少股票。两者一起看，可以避免把成交活跃直接解释成资金净流入。",
    }[key]
    if key == "volume" and s["previous"]:
        prior = s["previous"]
        diff = Decimal(s["amount"]) - Decimal(prior["amount"])
        move = s["ratio"] - prior["ratio"]
        direction = (
            "两者同向变化"
            if float(diff) * move > 0
            else "两者反向变化"
            if float(diff) * move < 0
            else "至少一项持平"
        )
        focus = f"按展示精度，成交额较上一期变动 {diff:+.2f} 亿元，{direction}。" + focus
    heading = title.strip() or legacy_topics(s)[key]
    lines = [
        "# " + heading,
        "仅供本机审校 · 未核实公开传播权 · 不构成投资建议",
        f"每日市场观察｜{s['day']} · 沪深 A 股实际返回样本",
        answer(s, "overview"),
        "## 从数字看分化",
        focus,
        answer(s, "amount"),
        answer(s, "boards"),
        answer(s, "ma20"),
    ]
    if s["sectors"]:
        lines.append(answer(s, "industry"))
    if s["indices"]:
        lines += [
            "## 指数和样本各自说了什么",
            answer(s, "indices") + "。",
            "样本上涨占比给每只股票相同的一票。不同指数采用各自的成分和权重，指数涨跌与样本中多数股票的方向可能不同。",
        ]
    if len(s["history"]) >= 2:
        spark = "".join("▁▂▃▄▅▆▇█"[round(row["ratio"] * 7 / 100)] for row in s["history"])
        lines += [
            "## 上涨占比走势",
            f"{s['history'][0]['day']}  {spark}  {s['day']}（从左至右，低到高对应 0% 至 100%）",
        ]
    lines += [
        "## 近期上涨面",
        "| 日期 | 上涨 / 样本 | 上涨占比 | 成交额（亿元） |\n|---|---:|---:|---:|\n"
        + "\n".join(
            f"| {r['day']} | {r['up']} / {r['n']} | {r['ratio']:.2f}% | {r['amount']} |"
            for r in s["history"][-5:]
        ),
        "## 作者观察（人工填写，未作事实核验）",
        notes.strip() or "待补充。下一期继续观察上涨面与成交规模的变化。",
        "## 数据范围与复核",
        answer(s, "quality"),
        "来源为 Tushare Pro daily，指数如有则来自中证指数官网。按收盘与参考昨收比较，不含北交所。未独立核验交易日历和停复牌，不代表全部上市股票。均线按最近 20 个观测日收盘价计算。",
        f"批次生成于 {s['fetched']} 北京时间 · 批次摘要 {s['digest']}",
    ]
    return "\n\n".join(lines) + "\n"


def article(s, key, title, notes):
    story = describe(s, key)
    if not story:
        raise ValueError("缺少必要对照")
    return compose(story, s["facts"], dict(title=title, notes=notes))["text"]


class BatchChanged(HTTPException):
    def __init__(self):
        super().__init__(409, "行情批次已变化，请刷新页面重新核对。")


def _mount_updates(app, root, authorize, failure):
    @app.post("/api/market/pin")
    def pin(request: Request, body: dict):
        authorize(request)
        try:
            with refresh_lock(root):
                data = market.load(root)
                if not data or data["digest"] != body.get("digest"):
                    raise HTTPException(409, "批次已更新，请刷新重试")
                if not isinstance(body.get("day"), str):
                    raise ValueError
                qid = followup.pin_question(root, data, body["day"], body.get("question"), body.get("group"))
                return dict(id=qid)
        except (ValueError, OSError):
            raise HTTPException(409, "无法记录，请核对日期和批次后重试") from None

    @app.post("/api/market/update")
    def update(request: Request):
        authorize(request)
        try:
            return update_result.manual_market(root)
        except OSError:
            return failure("UPDATE_UNCONFIRMED", "更新状态未确认，请先核对数据中心。")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/market/schedule")
    def schedule(request: Request, body: dict):
        authorize(request)
        changes = {k: body[k] for k in ("automatic", "recheck") if k in body}
        if not changes or any(type(v) is not bool for v in changes.values()):
            raise HTTPException(422, "请选择自动更新状态")
        try:
            with refresh_lock(root):
                st = market_refresh.read_status(root)
                st.update(changes)
                _write_json(root / "status.json", st)
                return st
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None


def _home_stories(root, data, s):
    tracked = followup.tracked(root, data, s["day"]) if s else []
    stories = rank_updates(s, s["depth"]["prior"], tracked) if s else []
    decision = None
    if s:
        s = cross_stories.precise_view(s)
        s["tracked"] = tracked
        decision = cross_stories.choose_focus(s, s["cross"]["prior"], tracked)
        decision = hs.choose_history(s, decision, tracked)
        if s["history_groups"]["ready"]:
            stories.append(hs.history_item(s))
        stories.sort(key=lambda i: i["key"] != decision["primary"])
    for item in stories:
        _present_story(s, item, decision)
    return s, tracked, stories, decision


def _present_story(s, item, decision):
    key = item["key"]
    result = (
        build_issue(s, decision, dict(topic=key))
        if decision["primary"] or key == "history"
        else compose_series(item, s["facts"], {})
    )
    if decision["primary"]:
        item.update(
            trigger=decision["reasons"][key],
            signal=decision["primary"] == key and decision["mode"] == "deep",
            title=result["titles"][0],
            record=decision["record"] if key == decision["primary"] else item["record"],
        )
    item["alternative"] = item["deep"] and (
        key == "board" or key == "breadth" and not s["facts"]["cohort.previous"].reason
    )
    if key == "volume" and s["turnover"]["ready"] and "na" not in s["turnover"]["pattern"]["states"]:
        item["alternative"] = bool(alternate_group(s))
        item["keys"] = list(dict.fromkeys(s["turnover"]["keys"] + item["keys"] + s["cross"].get("keys", [])))
        item.update(
            ask="tail",
            question=result["titles"][1],
            summary=turnover_answer(s, "tail"),
            chart=flow_chart(s),
            gap="剔除范围会影响结论。各期按自己的共同样本重新排名。",
        )
    if result.get("claim"):
        item.update(
            summary=result["claim"],
            question=result["titles"][1],
            chart=result["chart"],
            gap=result["counter"],
        )
    if key == "breadth" and item["deep"]:
        item["keys"] = item["keys"] + ["previous.gap"]
    # Keep the legacy editor's accepted keys unchanged.
    extra = [k for card in s["breadth_insights"] for k in card["keys"]] if key == "breadth" else []
    item["study_keys"] = list(dict.fromkeys(item["keys"] + extra))
    item["refs"] = [
        (k, f"{fact.dates[-1]} · {fact.scope} · {fact.formula} {fact.display}")
        for k in item["keys"] + item.get("optional", [])
        if not (fact := s["facts"][k]).reason
    ]
    item.update(titles=result["titles"])
    item.setdefault("chart", result["chart"])


def _compose_preview(body, s, story, values):
    writer = compose_series if "updates" in s else compose
    if body.get("issue15") is True:
        return build_issue(s, s["decision"], dict(values, topic=story["key"]))
    elif body.get("feature") is True:
        return build_feature(s, s["decision"], dict(values, topic=story["key"]))
    elif "decision" in s:
        return build_lead(s, s["decision"], dict(values, topic=story["key"]))
    else:
        return writer(story, s["facts"], values)


def _reviewed(body, s, story, values, result):
    if notice := s["audit_warning"]:
        result["audit_warning"] = notice
        result["blocks"].append(notice)
        result["text"] = result["text"].rstrip() + "\n\n" + notice + "\n"
    proof = [story["key"], values, body.get("version"), result]
    if body.get("issue15") is True:
        decision = s["decision"]
        active = sorted(
            r["id"]
            for r in s["tracked"]
            if r.get("live") and r.get("status") == "resolved" and r.get("target") == s["day"]
        )
        proof.extend(
            [
                s["digest"],
                s["day"],
                decision["primary"],
                decision["alternatives"],
                [item["key"] for item in s["updates"]],
                active,
            ]
        )
        if s["tracked"]:
            proof.append([(item.get("id"), item.get("status"), item.get("target")) for item in s["tracked"]])
    return dict(**result, review=checksum(proof))


def mount(app, root, templates, token, authorize, headers):
    def failure(code, detail):
        return JSONResponse(dict(code=code, detail=detail), status_code=409, headers=headers)

    @app.exception_handler(BatchChanged)
    async def changed(request, exc):
        return failure("BATCH_CHANGED", exc.detail)

    interaction_stats.mount(app, authorize)
    models = mount_models(app, templates)
    from . import studio

    studio.mount(app, root, authorize, headers, models)

    @interaction_stats.measured("home")
    def home(request, day):
        try:
            data = market.load(root)
            s = market.analyze(data, str(day) if day else None) if data else None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        from .editorial import plans
        s, tracked, stories, decision = _home_stories(root, data, s)
        candidates = plans(s) if s else []
        return templates.TemplateResponse(
            request,
            "research.html",
            dict(
                observing=observations.enabled(),
                audit=(data or {}).get("day_audit", {}),
                revision=market_revisions.latest_event(root, data) if data else None,
                warning=market_revisions.warning(data, s["day"]) if data else "",
                bands=hs.BANDS,
                enumerate=enumerate,
                states=cross_stories.STATES,
                cuts=cross_stories.LABELS,
                tracked=tracked,
                decision=decision,
                llm=models.active,
                token=token,
                s=s,
                stories=stories,
                st=update_health.display_state(root),
                recommended=candidates[0]["topic"] if candidates else "",
                topics={x["key"]: x["titles"][0] for x in stories},
                dates=sorted(data["days"], reverse=True) if data else [],
            ),
            headers=headers,
        )

    app.state.research = home

    def draft_request(request: Request, body: dict):
        authorize(request)
        try:
            return adapt_request(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    def use(operation, body, *args):
        try:
            return operation(root, body, *args)
        except research_context.BatchChanged:
            raise BatchChanged() from None
        except research_context.Unavailable as exc:
            raise HTTPException(409, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    _mount_updates(app, root, authorize, failure)
    _mount_questions(app, models, draft_request, use)
    _mount_drafts(app, root, draft_request, use, failure)
    _mount_exports(app, root, draft_request, use, failure, headers)


def _mount_questions(app, models, draft_request, use):
    @app.post("/api/market/ask")
    @interaction_stats.question
    async def ask(body: dict = Depends(draft_request)):
        path = research_questions.route(body)
        if path != "full":
            data = await run_in_threadpool(use, research_context.checked_question, body)
            if path == "reject":
                raise HTTPException(422, research_questions.UNSUPPORTED)
            day = body["day"]
            groups = await run_in_threadpool(market_boards.rank_day, data["days"][day])
            s = dict(day=day, digest=data["digest"], boards=groups)
        else:
            s = await run_in_threadpool(use, research_context.current, body)
        key, route = body.get("preset"), "快捷问题"
        if not key:
            text = body.get("question")
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 160:
                raise HTTPException(422, "请输入 1 至 160 字的问题")
            model = models.active
            if models.changed(model, body.get("model_id")):
                raise HTTPException(409, "模型配置已变化，请刷新页面并确认当前模型后再提问。")
            key, route = await classify(text, s, model)
        if route == "日期不一致":
            raise HTTPException(422, f"当前研究日期是 {s['day']}，请先核对数据截止日，或改问「所选日」。")
        try:
            return research_questions.response(s, key, route, body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/market/suggest")
    async def suggest_order(body: dict = Depends(draft_request)):
        _, story = await run_in_threadpool(use, research_context.context, body)
        choice = await suggest(models.active, story["key"], story["signal"])
        return dict(choice=choice)


def _mount_drafts(app, root, draft_request, use, failure):
    @app.post("/api/market/restore")
    def restore(body: dict = Depends(draft_request)):
        use(research_context.current, body)
        if body.get("topic") not in tuple(QUESTIONS) and not (
            body.get("issue15") is True and body.get("topic") == "history"
        ):
            raise HTTPException(422, "无效选题")
        try:
            return drafts.restore(root, body)
        except (ValueError, OSError, KeyError):
            raise HTTPException(409, "无法安全读取草稿") from None

    validated_digest = None

    def check_save(body):
        nonlocal validated_digest
        if body.get("issue15") is not True:
            use(research_context.context, body)
            return
        data = use(research_context.checked_batch, body)
        if validated_digest != data["digest"]:
            try:
                drafts.validate_rows(data)
            except (TypeError, AttributeError, ValueError, ArithmeticError):
                raise HTTPException(409, "行情记录异常，请核对批次。") from None
            validated_digest = data["digest"]
        topic = body.get("topic")
        if not isinstance(topic, str) or topic not in drafts.eligible_topics(data, body["day"], issue15=True):
            raise HTTPException(422, "该选题缺少比较依据")

    @app.post("/api/market/checkpoints/{action}")
    def checkpoint(action: str, body: dict = Depends(draft_request)):
        if action not in ("list", "create", "restore", "compare"):
            raise HTTPException(404)
        try:
            with refresh_lock(root):
                check_save(body)
                result = checkpoints.operate(root, body, action, datetime.now(ZONE))
                if result is None:
                    return failure("VERSION_CHANGED", "另一页已修改，请先核对最新稿件。")
                return result
        except LockBusy:
            return failure("MARKET_BUSY", "工作区正在写入，请稍后重试。")
        except (OSError, KeyError, TypeError, AttributeError, ValueError):
            return failure("INVALID_POINT", "请核对稿件、版本和批次，操作结果未确认。")

    @app.post("/api/market/save")
    @interaction_stats.measured("save")
    def save(body: dict = Depends(draft_request)):
        try:
            with refresh_lock(root):
                check_save(body)
                try:
                    values = drafts.edits(body)
                    drafts.version(body)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
                record = drafts.save(root, body, values)
                if record["conflict"]:
                    return failure(
                        "DRAFT_CONFLICT", "另一页已修改。本次修改另存为冲突副本，请恢复最新版后核对。"
                    )
                protection = checkpoints.periodic(root, body, record, datetime.now(ZONE))
                return dict(version=record["version"], saved=record["saved"], protection=protection)
        except LockBusy:
            return failure("MARKET_BUSY", "工作区正在写入，文字已保留，请稍后重试。")
        except OSError:
            return failure("SAVE_UNCONFIRMED", "保存结果未确认，请核对已存稿。")
        except (ValueError, KeyError, TypeError):
            return failure("INVALID_DRAFT", "未能保存，请检查输入或草稿文件。")


def _mount_exports(app, root, draft_request, use, failure, headers):
    def preview(body, prepared=None):
        s, story = (
            use(research_context.context, body)
            if prepared is None
            else use(research_context.finish_export, body, prepared)
        )
        try:
            values = drafts.edits(body)
            if not drafts.verify(root, body, values):
                raise HTTPException(409, "草稿版本已改变，请保存或恢复后重新预览")
            result = _compose_preview(body, s, story, values)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc) if type(exc) is ValueError else "请检查草稿") from None
        return _reviewed(body, s, story, values, result)

    @app.post("/api/market/feature-options")
    def feature_options(body: dict = Depends(draft_request)):
        s, item = use(
            research_context.context,
            body if body.get("issue15") is True else dict(body, format="feature14", feature=True),
        )
        try:
            r = (build_issue if body.get("issue15") is True else build_feature)(
                s, s["decision"], dict(drafts.edits(body), topic=item["key"])
            )
            return dict(
                titles=r["titles"],
                summary=r["claim"],
                counter=r["counter"],
                comparison=r.get("comparison", ""),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/market/preview")
    @interaction_stats.measured("preview")
    def draft(body: dict = Depends(draft_request)):
        return preview(body)

    @app.post("/api/market/export")
    @interaction_stats.measured("export")
    def export(body: dict = Depends(draft_request)):
        try:
            prepared = use(research_context.prepare_export, body)
            with refresh_lock(root):
                result = preview(body, prepared)
                checks = body.get("checks")
                if (
                    result["pending"]
                    or body.get("review") != result["review"]
                    or not isinstance(checks, list)
                    or len(checks) != 3
                    or not all(v is True for v in checks)
                ):
                    raise HTTPException(409, "请重新预览并逐项审校当前稿件")
                record = dict(body, version=drafts.version(body), edits=drafts.edits(body), conflict=False)
                checkpoints.capture(root, body, record, reason="export", now=datetime.now(ZONE))
                name = editions.publish(root, body["day"], body["digest"], prepared.raw, result["text"])
                return Response(
                    result["text"],
                    media_type="text/markdown",
                    headers={**headers, "Content-Disposition": f'attachment; filename="{name}"'},
                )
        except (ValueError, OSError):
            return failure("EXPORT_UNCONFIRMED", "导出未确认，请核对本机归档后再预览")
