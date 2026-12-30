"""R26 editor. The browser edits text, the server binds evidence and owns final exports."""

import base64
import uuid
from datetime import datetime
from hashlib import sha256
from threading import Lock

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import drafts, editorial, figures, market, publication, story_art, writing_assistant
from . import research_context as rc
from .editorial_review import Journal, worksheet
from . import studio_document as article
from . import studio_store as store, research_memory
from .research_api import ResearchError
from .common import ZONE, checksum
from .local_io import LockBusy, refresh_lock


def checked(root, body):
    row = store.load(root, body["id"])
    if (
        not row
        or store.scope(row) != store.scope(body)
        or drafts.version(body) != row["version"]
    ):
        raise HTTPException(409, "草稿版本已改变，请核对最新版。")
    return row


def proof(row, s, item):
    seed = article.basis(s, item, row["doc"])
    result = article.render(row["doc"], seed, row["day"])
    result["audit"] += f"\n文章版本 {row['id']} · v{row['version']} · {row['saved']}\n"
    actions = {
        "rewrite": "改写",
        "shorten": "精简",
        "title": "标题",
        "intro": "导语",
        "ending": "结语",
    }
    applied = "、".join(actions[a] for a in row["doc"].get("assisted", []))
    result["audit"] += (
        "\n程序核验 · 行情批次、引用与图表。写作助手采纳记录 · "
        + (applied or "无")
        + "。逻辑检查仅供参考。作者逐项确认记录见归档包的引用依据文件。\n"
    )
    unchanged = {k: v for k, v in row["doc"].items() if k != "memo"} == seed["doc"]
    result["stage"] = "原生初稿" if unchanged else "调整稿"
    result["review"] = checksum([row, result])
    return result


def images_for(doc):
    return [figures.png(b["chart"], doc["day"], doc["theme"]) for b in doc["blocks"] if b["kind"] == "chart"]


def artwork(result):
    """Bind the review to the exact cover and numbered PNGs the author saw."""
    doc = result["doc"]
    images = images_for(doc)
    cover = story_art.cover(doc["cover"], doc["day"])
    hashes = [sha256(img).hexdigest() for img in [cover, *images]]
    return images, cover, checksum([result["review"], hashes])


def _token(rendered, history):
    return checksum([rendered, history]) if history else rendered


def _summary(row, result, journal, rendered):
    desk = journal.state(row, dict(result, review=rendered))
    history = journal.history(row["id"])
    report = worksheet(desk, result)
    audit = result["audit"] + ("\n" + report if history else "")
    return dict(desk=desk, review=_token(rendered, history), audit=audit, worksheet=report)


def _journal(root, body):
    journal = Journal(root)
    revision = body.get("revision")
    if type(revision) is not int or revision != len(journal.events):
        raise HTTPException(409, "审阅记录已更新，请重新打开核对。")
    return journal


def _record(root, body, action):
    row = checked(root, body)
    prepared = rc.prepare_export(root, body)
    result = proof(row, *rc.finish_export(root, body, prepared))
    rendered = result["review"] if result["pending"] else artwork(result)[2]
    with refresh_lock(root):
        latest = checked(root, body)
        journal = _journal(root, body)
        if (
            body.get("review") != _token(rendered, journal.history(row["id"]))
            or proof(latest, *rc.finish_export(root, body, prepared))["review"] != result["review"]
        ):
            raise HTTPException(409, "稿件或依据已改变，请重新审校。")
        journal.record(row, dict(result, review=rendered), action, body["payload"])
        return _summary(row, result, journal, rendered)


def mount(app, root, authorize, headers, models):
    # Display snapshots let old drafts remain readable. They never authorize export.
    display_cache = {}
    cache_lock = Lock()

    def request_data(request: Request, body: dict):
        authorize(request)
        return dict(
            body,
            format="issue15",
            issue15=True,
            feature=False,
            series=False,
            lead=False,
        )

    @app.post("/api/market/studio/choose")
    async def choose(body: dict = Depends(request_data)):
        model = models.active
        if (
            models.offline or model.cloud or not model.enabled
            or not body.get("model_id") or models.changed(model, body.get("model_id"))
        ):
            raise HTTPException(409, "请确认本机模型并刷新页面")
        try:
            summary = await run_in_threadpool(rc.current, root, body)
            if model is not models.active:
                raise rc.BatchChanged()
            chosen = await writing_assistant.choose_topic(model, editorial.plans(summary))
            await run_in_threadpool(rc.checked_batch, root, body)
            if model is not models.active:
                raise rc.BatchChanged()
        except (rc.BatchChanged, rc.Unavailable, market.ProviderError) as exc:
            raise HTTPException(409, "行情或模型已改变，请重新核对。") from exc
        except (KeyError, ValueError, TypeError, OSError) as exc:
            raise HTTPException(422, "本机选题未完成，可继续使用原有策划。") from exc
        return JSONResponse(dict(topic=chosen), headers=headers)

    @app.post("/api/market/studio/assist")
    async def assist(body: dict = Depends(request_data)):
        model = models.active
        if (
            models.offline
            or not body.get("model_id")
            or models.changed(model, body["model_id"])
        ):
            raise HTTPException(409, "请确认当前本机模型并刷新页面")
        try:
            result = await writing_assistant.suggest(
                model, body.get("action"), body.get("text")
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                422, str(exc) if type(exc) is ValueError else "请检查选中文本"
            ) from None
        if model is not models.active:
            raise HTTPException(409, "模型配置已变化，请重新选择")
        return JSONResponse(result, headers=headers)

    @app.post("/api/market/studio/{action}")
    def run(action: str, body: dict = Depends(request_data)):
        try:
            result = operate(action, body)
            if isinstance(result, Response):
                return result
            return JSONResponse(result, headers=headers)
        except LockBusy:
            raise HTTPException(
                409, "工作台正忙，请稍后重试", headers={"Retry-After": "1"}
            ) from None
        except rc.BatchChanged:
            raise HTTPException(
                409, "行情批次已变化，请先保留文字，刷新并重新核对"
            ) from None
        except (
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            IndexError,
            ArithmeticError,
            OSError,
        ) as e:
            message = (
                str(e)
                if type(e) is ValueError
                and 0 < len(str(e)) <= 90
                and not str(e).isascii()
                else "请检查文章、行情与归档文件，操作未确认"
            )
            raise HTTPException(422, message) from None

    def operate(action, body):
        if action == "meeting":
            from . import editorial_meeting
            try:
                return editorial_meeting.studio(root, body)
            except (ValueError, KeyError, ResearchError, OSError):
                raise HTTPException(409, "选题、证据或审校状态待核对，请重开选题会。") from None
        if action in ("research-library", "research-note"):
            try:
                if action == "research-library":
                    return {"items": research_memory.library(root)}
                return research_memory.operate(root, research_memory.Action.model_validate(body["request"]))
            except (ValueError, KeyError, ResearchError, OSError):
                raise HTTPException(409, "研究版本、接收方或权限已变，请重新打开核对。") from None
        if action == "preferences":
            return Journal(root).management()
        if action == "preference":
            with refresh_lock(root):
                journal = _journal(root,body)
                journal.transition(body["payload"])
                return journal.management()
        if action in ("assessment","facts","feedback","resolve"):
            return _record(root,body,action)
        if action == "library":
            data = market.load(root)
            return store.library(root, data["digest"])
        if action == "download":
            data, name, mime = store.download(
                root, body["archive"], body["kind"], body.get("number", 0)
            )
            return Response(
                data,
                media_type=mime,
                headers={
                    **headers,
                    "X-Content-Type-Options": "nosniff",
                    "Content-Disposition": f'attachment; filename="{name}"',
                },
            )
        if action == "version":
            return store.load(root, body["id"], body["version"])
        if action == "versions":
            return dict(
                versions=[
                    store.metadata(store.read(p))
                    for p in store.versions(root, body["id"])
                ]
            )
        if action == "save":
            with refresh_lock(root):
                batch = rc.checked_batch(root, body)
                topic = body["topic"]
                if topic not in drafts.eligible_topics(
                    batch, body["day"], issue15=True
                ):
                    raise ValueError("选题缺少比较依据")
                with cache_lock:
                    display = display_cache.get(body["doc"]["basis"], {})
                row = store.save(root, body, display)
                if row["reason"] == "conflict":
                    return JSONResponse(
                        dict(
                            copy=row["id"],
                            version=row["version"],
                            detail="另一页已修改。你的修改已另存为冲突副本。",
                        ),
                        status_code=409,
                        headers=headers,
                    )
                return store.metadata(row)
        if action == "open":
            s, item = rc.context(root, body)
            row = (
                checked(
                    root, {**body, "version": store.load(root, body["id"])["version"]}
                )
                if body.get("id")
                else None
            )
            prior = drafts.restore(root, body)["current"]
            if body.get("legacy") and (not prior or row):
                raise ValueError("没有同批旧稿可转换")
            settings = (
                row["doc"]
                if row
                else prior["edits"]
                if body.get("legacy")
                else drafts.edits(body)
            )
            seed = article.basis(s, item, settings, legacy=bool(body.get("legacy")))
            with cache_lock:
                display_cache[seed["doc"]["basis"]] = {
                    k: f["display"] for k, f in seed["refs"].items()
                }
                if len(display_cache) > 32:
                    del display_cache[next(iter(display_cache))]
            fresh = (
                article.convert(seed, settings) if body.get("legacy") else seed["doc"]
            )
            fresh, preferences = Journal(root).defaults(seed,fresh,not row and not body.get("legacy"))
            original = seed.pop("original")
            return dict(
                seed,
                **store.scope(body),
                id=row["id"] if row else uuid.uuid4().hex,
                version=row["version"] if row else 0,
                current=row["doc"] if row else fresh,
                preferences=preferences,
                legacy=bool(prior),
                summary=seed["plan"]["claim"] if seed["planned"] else original.get("claim", ""),
                modeLabel="编辑策划稿" if seed["planned"] else original["mode"],
            )
        if action == "preview":
            row = checked(root, body)
            result = proof(row, *rc.context(root, body))
            rendered = result["review"]
            if not result["pending"]:
                images, cover, rendered = artwork(result)
                result["cover"] = "data:image/png;base64," + base64.b64encode(cover).decode("ascii")
                result["html"] = publication.html(result["doc"], images)
            result.update(_summary(row,result,Journal(root),rendered))
            checked(root, body)
            return result
        if action == "export":
            return _export(root, body)
        raise HTTPException(404, "未知操作")


def _export(root, body):
    checks = body.get("checks")
    if (
        not isinstance(checks, list)
        or len(checks) != 3
        or any(x is not True for x in checks)
    ):
        raise HTTPException(409, "请逐项完成审校")
    row = checked(root, body)
    prepared = rc.prepare_export(root, body)
    result = proof(row, *rc.finish_export(root, body, prepared))
    if result["pending"]:
        raise HTTPException(409, "请重新生成预览并核对当前版本")
    doc = result["doc"]
    images, cover, rendered = artwork(result)
    journal=Journal(root)
    summary=_summary(row,result,journal,rendered)
    history=journal.history(row["id"])
    review=summary["review"]
    if summary["desk"]["blocked"]:
        raise HTTPException(409, "请重新预览，处理本版尚未通过的复核或主编决定。")
    if body.get("review") != review:
        raise HTTPException(409, "请重新生成预览并核对当前版本和图片")
    meta = dict(
        store.metadata(row),
        review=review,
        title=doc["title"],
        schema_id="article26",
        verified_at=datetime.now(ZONE).isoformat(),
        author_checks=checks,
        checks=["日期、范围和分母", "数字、来源与观点", "隐私和私人审校用途"],
        program_checks=[
            "行情批次一致",
            "引用可用",
            "图表来自同一分析",
            "封面与插图逐张匹配预览",
            "版本与预览一致",
        ],
        adopted_model_actions=row["doc"].get("assisted", []),
        references=result["used"],
        document=doc,
        images=len(images),
        cover=True,
    )
    if history:
        meta["editorial_review"] = dict(rubric=summary["desk"]["rubric"],history=history)
    packet = publication.package(doc, images, summary["audit"], meta, cover=cover)
    rich = publication.rich(doc)
    with refresh_lock(root):
        latest = checked(root, body)
        # Re-read the current follow-up set under the same lock as publication.
        if (
            proof(latest, *rc.finish_export(root, body, prepared))["review"]
            != result["review"]
            or Journal(root).history(latest["id"]) != history
        ):
            raise HTTPException(409, "研究依据已变，请重新审校")
        key = store.freeze(
            root,
            {
                k: v
                for k, v in meta.items()
                if k not in ("references", "document", "editorial_review")
            },
            review,
            prepared.raw,
            packet,
            rich,
        )
    return dict(archive=key, images=len(images), cover=True, rich=rich)
