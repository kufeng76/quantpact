"""Private R31 review journal. All mutations run under the market writer lock."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import studio_files as store
from .common import ZONE, checksum

RUBRIC = "R31.1"
DIMENSIONS = (
    ("选题", 15, "读者会关心哪个问题？"),
    ("标题与导语", 15, "开头能否看见发现，范围和数字是否准确？"),
    ("核心洞察", 20, "总数之外解释了什么结构、差异或反例？"),
    ("叙事", 15, "问题是否逐步得到回答？"),
    ("语言", 10, "哪些句子自然，哪些还像模板？"),
    ("图表", 10, "图能否独立说明问题，尺度和来源是否清楚？"),
    ("阅读收获", 10, "读者下次能怎么用？"),
    ("手机体验", 5, "小屏上标题、段落和图表是否好读？"),
)
ACTIONS = {
    "remind": "仅作编辑提醒",
    "title-data": "优先数据发现标题",
    "title-question": "优先读者疑问标题",
    "title-angle": "优先观察视角标题",
    "theme-clean": "使用简洁财经版式",
    "theme-ink": "使用深度研究版式",
    "theme-light": "使用轻量阅读版式",
}
DECISIONS = {"accept": "主编认可", "revise": "退回修改", "reject": "不采用"}
FACTS = {"verified": "人工已核实", "unverified": "人工待核实", "failed": "人工发现问题"}
KINDS = {"edit": "本篇修改", "candidate": "候选偏好", "question": "新研究问题"}
STATES = {
    "open": "待复验",
    "candidate": "待确认",
    "confirmed": "已确认",
    "revoked": "已撤回",
    "dismissed": "不采纳",
    "resolved": "已复验",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Mark(Strict):
    points: int = Field(ge=0, le=20)
    reason: str = Field(min_length=1, max_length=300)


class FactCheck(Strict):
    facts: Literal["verified", "unverified", "failed"]
    fact_note: str = Field(min_length=1, max_length=600)


class Assessment(Strict):
    decision: Literal["accept", "revise", "reject"]
    marks: dict[str, Mark]


class Feedback(Strict):
    kind: Literal["edit", "candidate", "question"]
    text: str = Field(min_length=1, max_length=600)
    effect: str = "remind"


class Transition(Strict):
    target: int = Field(gt=0)
    action: Literal["confirm", "revoke", "dismiss", "resolve"]
    result: str = Field(default="", max_length=600)


def parse(model, data):
    try:
        return model.model_validate(data)
    except ValidationError:
        raise ValueError("请填写完整的评审或反馈，检查分值、依据和字数。") from None


def score(data):
    form = parse(Assessment, data)
    if set(form.marks) != {name for name, _, _ in DIMENSIONS}:
        raise ValueError("请按 R31 量表填写八项分数和具体依据。")
    total = 0
    for name, limit, _ in DIMENSIONS:
        mark = form.marks[name]
        if mark.points > limit:
            raise ValueError(f"「{name}」不能超过 {limit} 分。")
        total += mark.points
    return dict(**form.model_dump(), rubric=RUBRIC, total=total)


def evidence(result):
    return {key: checksum(ref) for key, ref in result["used"].items()}


def difference(before, after):
    return dict(
        added=sorted(after.keys() - before.keys()),
        removed=sorted(before.keys() - after.keys()),
        changed=sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
    )


class Journal:
    def __init__(self, root):
        self.root = root
        self.events = []
        self.items = {}
        self.last = ""
        directory = store.folder(root, "editorial-reviews")
        for path in sorted(directory.glob("*.json")):
            event = store.read(path)
            if (
                path.name != f"{len(self.events) + 1:010d}.json"
                or event["previous"] != self.last
                or event["seq"] != len(self.events) + 1
            ):
                raise ValueError("审阅记录不完整，请核对备份。")
            self._apply(event)

    def _apply(self, event):
        kind = event["type"]
        if kind == "feedback":
            status = "candidate" if event["kind"] == "candidate" else "open"
            self.items[event["seq"]] = dict(event, status=status)
        elif kind == "transition":
            item = self.items[event["target"]]
            new = {
                ("candidate", "confirm"): "confirmed",
                ("candidate", "dismiss"): "dismissed",
                ("confirmed", "revoke"): "revoked",
                ("open", "resolve"): "resolved",
            }.get((item["status"], event["action"]))
            if not new or item["id"] != event["id"]:
                raise ValueError("反馈状态已改变，请重新查看。")
            item.update(
                status=new, updated=event["seq"], result=event["result"], closed_version=event["version"]
            )
        elif kind not in ("assessment", "facts"):
            raise ValueError("未知审阅记录。")
        self.events.append(event)
        self.last = checksum(event)

    def _append(self, row, event_type, **fields):
        seq = len(self.events) + 1
        event = dict(
            seq=seq,
            previous=self.last,
            type=event_type,
            id=row["id"],
            version=row["version"],
            **store.scope(row),
            saved=datetime.now(ZONE).isoformat(timespec="seconds"),
            **fields,
        )
        self._apply(event)
        store.write(store.folder(self.root, "editorial-reviews", create=True) / f"{seq:010d}.json", event)

    def history(self, uid):
        return [e for e in self.events if e["id"] == uid]

    def active(self):
        confirmed = sorted(
            (i for i in self.items.values() if i["status"] == "confirmed"), key=lambda i: i["updated"]
        )
        # With conflicting title or theme choices, the last confirmation wins.
        return list(
            {
                i["seq"] if i["effect"] == "remind" else i["effect"].split("-")[0]: i for i in confirmed
            }.values()
        )

    def defaults(self, seed, fresh, apply):
        active = self.active()
        if apply and seed["planned"]:
            fresh = dict(fresh)
            for item in active:
                effect = item["effect"]
                if effect.startswith("title-"):
                    index = ("title-data", "title-question", "title-angle").index(effect)
                    fresh["title"] = seed["titles"][index]
                elif effect.startswith("theme-"):
                    fresh["theme"] = effect.split("-")[1]
        return fresh, [dict(text=i["text"], effect=ACTIONS[i["effect"]]) for i in active]

    def management(self):
        return dict(
            revision=len(self.events),
            actions=ACTIONS,
            states=STATES,
            kinds=KINDS,
            active=[i["seq"] for i in self.active()],
            items=[i for i in reversed(self.items.values()) if i["kind"] != "edit"],
        )

    def transition(self, data, row=None):
        change = parse(Transition, data)
        item = self.items[change.target]
        if row is not None and change.action != "resolve":
            raise ValueError("请在偏好管理中单独确认。")
        if change.action == "resolve":
            if not change.result or (row is None and item["kind"] != "question"):
                raise ValueError("请在原稿填写本次复验结果。")
            if row is not None and row["id"] != item["id"]:
                raise ValueError("复验结果与原稿不匹配。")
        elif change.result:
            raise ValueError("偏好操作不应附带复验结果。")

        self._append(row or item, "transition", **change.model_dump())

    def record(self, row, proof, action, payload):
        if action == "resolve":
            self.transition(payload, row)
            return
        if action == "feedback":
            note = parse(Feedback, payload)
            if note.effect not in ACTIONS or (note.kind != "candidate" and note.effect != "remind"):
                raise ValueError("只有候选偏好可以选择沿用方式。")
            self._append(row, action, proof=proof["review"], **note.model_dump())
            return
        state = self.state(row, proof)
        fields = parse(FactCheck, payload).model_dump() if action == "facts" else score(payload)
        self._append(
            row,
            action,
            proof=proof["review"],
            stage=proof["stage"],
            pending=proof["pending"],
            evidence=evidence(proof),
            delta=state["delta"],
            **fields,
        )

    def state(self, row, proof):
        history = self.history(row["id"])
        records = [e for e in history if e["type"] in ("assessment", "facts")]
        ratings = [e for e in records if e["type"] == "assessment"]
        checks = [e for e in records if e["type"] == "facts"]

        def bound(events):
            if events and events[-1]["proof"] == proof["review"] and events[-1]["version"] == row["version"]:
                return events[-1]
            return None

        check = bound(checks)
        current = bound(ratings)
        clear = not proof["pending"] and bool(check and check["facts"] == "verified")
        if current:
            current = dict(
                current,
                clear=clear,
                meets=clear and current["decision"] == "accept" and current["total"] >= 85,
            )
        # Existing private exports do not require a score. A recorded objection
        # cannot be bypassed by omitting the assessment or saving a new version.
        blocked = bool(
            proof["pending"]
            or (records and not clear)
            or (ratings and (not current or current["decision"] != "accept"))
        )
        last = records[-1] if records else None
        return dict(
            revision=len(self.events),
            rubric=RUBRIC,
            article_id=row["id"],
            version=row["version"],
            dimensions=DIMENSIONS,
            decisions=DECISIONS,
            facts=FACTS,
            states=STATES,
            kinds=KINDS,
            actions=ACTIONS,
            records=records,
            check=check,
            current=current,
            blocked=blocked,
            delta=difference(last["evidence"], evidence(proof)) if last else None,
            items=[i for i in self.items.values() if i["id"] == row["id"]],
        )


def worksheet(desk, result):
    """Private, human-readable copy of the current review, including unanswered fields."""
    from .publication import literal

    check, grade = desk["check"], desk["current"]
    doc = result["doc"]
    lines = [
        "# 主编评审单 · " + RUBRIC,
        "## " + literal(doc["title"]),
        doc["day"] + "　·　" + result["stage"] + "　·　仅供本机审阅",
        ("文章 " + desk["article_id"] + " · v" + str(desk["version"]))
        if desk.get("version")
        else "独立预览，未保存到工作稿。",
        "## 事实复核",
        "程序核验　" + ("、".join(map(literal, result["pending"])) or "通过。已检查引用和图表。"),
        f"可追查引用共 {len(result['used'])} 项。请核对关键数字、分母、图文一致性和解释边界。",
        "人工复核　" + (FACTS[check["facts"]] + " · " + literal(check["fact_note"]) if check else "待核实"),
        "## 主编评分",
        "每项填写分数及具体依据。85 分为内容参考线。主编评分不能代替事实复核、传播许可或发表决定。",
        "| 维度 | 得分 | 满分 | " + ("主编依据" if grade else "评审提示") + " |\n|---|---:|---:|---|",
    ]
    for name, limit, hint in DIMENSIONS:
        mark = grade["marks"][name] if grade else None
        points = str(mark["points"]) if mark else "—"
        reason = literal(mark["reason"]) if mark else hint
        lines[-1] += f"\n| {name} | {points} | {limit} | {reason} |"
    if grade:
        lines.append(
            f"合计 {grade['total']}/100 · "
            + DECISIONS[grade["decision"]]
            + " · "
            + ("达到内容候选线" if grade["meets"] else "未达内容候选线")
        )
    else:
        lines.append("本版尚未评分，主编决定待填写。")
    lines.append("## 本篇反馈与复验")
    for item in desk["items"]:
        text = KINDS[item["kind"]] + " · " + STATES[item["status"]] + "　" + literal(item["text"])
        if item["kind"] == "candidate":
            text += "　" + ACTIONS[item["effect"]]
        if item.get("result"):
            text += "　复验结果　" + literal(item["result"])
        lines.append(f"v{item['version']}　" + text)
    if not desk["items"]:
        lines.append("尚未记录。可在创作工作台分别记录本篇修改、候选偏好和新研究问题。")
    return "\n\n".join(lines) + "\n"
