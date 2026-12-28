"""Controller-owned author revisions. Model repairs have separate leases and scope."""
from collections import Counter
from datetime import datetime
import json
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from . import daily_composition as writing
from .common import ZONE
from itertools import zip_longest

from .daily_archived_charts import prior_title, templates
from .daily_article import _canonical, resolve_text
from .daily_images import check_chart_specs
from .daily_jobs import JobError
from .daily_layout import PAIR_READING
from .daily_types import Article29, ChartSpec, DailyModel, Text


Role = Literal["observation", "comparison", "context"]


class Paragraph(DailyModel):
    op: Literal["paragraph"]
    block_id: Literal["lead", "observation", "comparison", "context", "caution", "follow_up", "summary", "cover_line"]
    paragraph: int = Field(default=1, ge=1, le=3)
    text: Text


class Title(DailyModel):
    op: Literal["title"]
    text: Text


class Chart(DailyModel):
    op: Literal["chart"]
    block_id: Role
    variant: Literal["original", "method", "common"]


class Style(DailyModel):
    op: Literal["style"]
    style: Literal["plain", "compact"]


class TopicChoice(DailyModel):
    op: Literal["topic"]
    rank: int = Field(ge=1, le=3)
    accept_private: bool = False


class Restore(DailyModel):
    op: Literal["restore"]
    revision: int = Field(ge=1, le=2147483647)


Patch = Annotated[Paragraph | Title | Chart | Style | TopicChoice | Restore, Field(discriminator="op")]


class Feedback(DailyModel):
    rating: Literal["采用", "小改", "重写", "弃用"]
    reason: Literal["重复选题", "误报", "事实修正", "删图", "改稿耗时", "文风", "其他"] | None = None
    seconds: int | None = Field(default=None, ge=0, le=86400)


def _week():
    return datetime.now(ZONE).strftime("%G-W%V")


def _ordered(values):
    return dict(Counter(values).most_common())


_METHOD = {
    "tail_sensitivity": ("把各档剩余净额对齐零线", "剩余净额为{{value:rest_one}}。每档都和剔除前的净额比较。"),
    "tail_sizes": ("共同样本中，实际剔除多少", "实际剔除{{value:removed_one}}。先按共同样本算门槛，再核对并列。"),
    "historical_net": ("读折线时先找配对日期", "末期共同样本净变化为{{value:common_net}}。每个点都用本期和上期共同出现的股票。"),
    "daily_cash": ("金额和占比按日期对齐", "{{up_share}}。上下图单位不同，先对齐日期，再分别看各自的读数。"),
    "common_turnover": ("把名单进出放在一旁", "{{common_up_share}}。先找前后都有记录的股票，再分别核对成交额和上涨面。"),
    "historical_pairs": ("哪些配对计入了比较", "{{breadth_flat}}。先筛出成交额高于上期的配对，再按上涨面分组。"),
    "board_returns": ("按板块内每只股票等权比较", "{{board_return}}。先逐股计算涨跌幅，再在各自板块内求平均。"),
    "board_up_shares": ("板块规模不同，怎么比上涨面", "{{board_up_share}}。分母各取板内当日有记录的股票，平盘也算在内。"),
    "board_spread": ("先对齐板块名单再看差距", "{{spread}}。只选与末期板块集合相同的观测，再算等权涨跌幅首尾差。"),
    "daily_breadth": ("沿参考线回看连续记录", "{{up_share}}。从末期向前逐日核对，压线也不算越过参考线。"),
    "first_half_comparison": ("先分前后，再核对各自期数", "{{last_half_share}}。各段都按自己的有效观测期数计算频率。"),
    "breadth_range": ("按占比排序能看到什么", "{{window_median}}。位置按当期上涨占比排列，不能从排序读出日期先后。"),
    "ma_and_daily": ("均线和前收盘分别作参照", "{{ma_share}}。对照读数前，先分清价格参照和样本范围。"),
    "denominators": ("当日收涨和均线合格各看谁", "{{stock_count}}。核对均线时还要检查历史记录是否够长。"),
    "eligibility_partition": ("把历史不足单独列出", "{{ma_missing}}。先核对历史是否完整，再比较合格成员和均线的位置。"),
}


def _variant(spec, choice, evidence):
    # Alternative art is local and bound to its own caption, never arbitrary paths or free claims.
    if choice == "original":
        return spec
    if choice == "common":
        if evidence.topic.recipe != "breadth_streak" or spec.id != "context":
            raise JobError("PATCH_DENIED")
        return ChartSpec(id=spec.id, kind="ranking", series_ids=("membership_contrast",),
                         title="换成共同样本再看上涨面",
                         caption="{{common_up_share}}。只保留相邻日期都有记录的成员，再与当日全部样本对照。")
    title, caption = _METHOD[spec.series_ids[0]]
    if spec.series_ids == ("first_half_comparison",) and (
            "{{period:first_half_share}}" in spec.caption or "{{guide:" in spec.caption):
        caption = "上排{{period:first_half_share}}，下排{{period:last_half_share}}。各段都按自己的有效观测期数计算频率。"
    return spec.model_copy(update={"title": title, "caption": caption})


def _changed(before, after):
    """Stable IDs survive paragraph edits. Compute display changes without exposing hashes."""
    def fields(article):
        return {"title": article.title, "summary": article.summary, "cover": article.cover,
                "style": article.style_version, **{b.block_id: b for b in article.blocks},
                **{"chart." + s.id: s for s in article.chart_specs}}

    prior = fields(before)
    return [k for k, value in fields(after).items() if prior.get(k) != value]


def _describe_changes(previous, current, prior_facts, facts):
    """Compare author-visible fields within stable blocks, including chart bindings."""
    old, new = _article(previous), _article(current)
    changes = []

    def add(field, before, after, **location):
        if before != after:
            changes.append(dict(field=field, before=before, after=after, **location))

    add("topic", prior_facts.topic.question, facts.topic.question)
    for field in writing.Column.model_fields:
        before, after = previous["prose"].get(field, ""), current["prose"].get(field, "")
        if isinstance(before, list):
            for n, (a, b) in enumerate(zip_longest(before, after, fillvalue=""), 1):
                add(field, a, b, paragraph=n)
        else:
            add(field, before, after)
    styles = {"plain": "舒展", "compact": "紧凑"}
    add("style", styles[old.style_version], styles[new.style_version])

    def labels(article, evidence):
        return {spec.id: resolve_text(spec.title + " · " + spec.caption, evidence)
                for spec in article.chart_specs}
    prior = labels(old, prior_facts)
    for key, text in labels(new, facts).items():
        add("chart." + key, prior[key], text)
    return changes


def _with_layout(composed, source):
    """Reuse only presentation fields from the verified edition, never its facts or prose."""
    blocks = tuple(block.model_copy(update={"heading": prior.heading})
                   for block, prior in zip(composed.blocks, source.blocks, strict=True))
    cover = composed.cover.model_copy(update={"subtitle": source.cover.subtitle})
    return composed.model_copy(update=dict(blocks=blocks, cover=cover, chart_specs=source.chart_specs,
                                           style_version=source.style_version))


def _edition_layout(article, evidence, origin=None):
    outline, _, defaults = writing._prepare(evidence, article)
    # A local variant hides its default. Every other slot must match the
    # same generation, including title, caption, chart type and series.
    choices = templates(article, defaults)
    for i, (chart, default) in enumerate(zip(article.chart_specs, defaults, strict=True)):
        if chart == _variant(default, "method", evidence):
            continue
        if (evidence.topic.recipe == "breadth_streak" and default.id == "context"
                and chart == _variant(default, "common", evidence)):
            continue
        # Preserve the existing edition fence for changes to editorial titles.
        choices = [group for group in choices if chart == group[i] or (
            group is defaults and chart == prior_title(default))]
    if origin is not None and len(choices) > 1:
        # Two releases can differ only in the slot being restored. Use the
        # original checkpoint to identify the local template, never its text.
        choices = [group for group in choices if group == origin.chart_specs]
    if not choices:
        raise ValueError("配图与原稿不符")
    return outline, choices[0]


def _edition_outline(article, evidence):
    return _edition_layout(article, evidence)[0]


def _apply(previous, patch, evidence, banned, *, origin=None):
    old = _article(previous)
    outline, defaults = _edition_layout(old, evidence, origin)
    original = writing.parse_prose(previous["prose"])
    base, locations = writing._assemble(evidence, outline, original, old)
    # A block-level target must not absorb a changed fact sentence alongside a paragraph edit.
    if _with_layout(base, old) != old:
        raise JobError("PATCH_DENIED")
    raw = previous["prose"].copy()
    if isinstance(patch, Paragraph):
        key, index = patch.block_id, patch.paragraph - 1
        if key not in raw or (isinstance(raw[key], list) and index >= len(raw[key])):
            raise JobError("PATCH_DENIED")
        if isinstance(raw[key], list):
            raw[key] = list(raw[key])
            raw[key][index] = patch.text
        elif index:
            raise JobError("PATCH_DENIED")
        else:
            raw[key] = patch.text
    elif isinstance(patch, Title):
        raw["title"] = patch.text
    prose = writing.parse_prose(raw)
    article = old
    if prose != original:
        revised, locations = writing._assemble(evidence, outline, prose, old)
        article = _with_layout(revised, old)
    elif isinstance(patch, Chart):
        charts = tuple(_variant(default, patch.variant, evidence) if default.id == patch.block_id else existing
                       for default, existing in zip(defaults, old.chart_specs, strict=True))
        article = article.model_copy(update={"chart_specs": charts})
    elif isinstance(patch, Style):
        article = article.model_copy(update={"style_version": patch.style})
    check_chart_specs(article.chart_specs, evidence)
    return writing._checked(article, locations, evidence, prose, banned_words=banned), prose


def _targets(patch, previous):
    if isinstance(patch, Paragraph):
        parent = {"cover_line": "cover", "lead": "observation", "caution": "context", "follow_up": "context"}
        return {parent.get(patch.block_id, patch.block_id)}
    if isinstance(patch, Title):
        return {"title"} if "cover_line" in previous["prose"] else {"title", "cover"}
    if isinstance(patch, Chart):
        return {"chart." + patch.block_id}
    if isinstance(patch, Style):
        return {"style"}
    return set()


def _article(draft):
    return Article29.model_validate_json(json.dumps(draft["article"]))


def _research_layout(evidence, research):
    """Rebuild both allowed outlines locally. No existing article is required."""
    current, plans, _ = writing._prepare(evidence)
    stored = research.get("outline")
    if stored == current.model_dump(mode="json"):
        return current, False
    if evidence.topic.recipe == "volume_breadth" and plans[1].facts == PAIR_READING:
        prior = writing.editorial_outline(evidence, legacy_pair=True)
        if stored == prior.model_dump(mode="json"):
            return current, True
    raise JobError("RESULT_CHANGED")


class DailyVersions:
    """Revision operations bound to one authenticated DailyController."""

    def _origin(self, job_id, revision):
        versions = self.jobs.revisions(job_id, "research", revision)
        return versions[0] if versions else 1

    def _stage(self, job_id, revision):
        return "copy" if self._origin(job_id, revision) == revision else "repair"

    def _draft(self, job_id, revision):
        return self._result(job_id, revision, "edit") or self._required(job_id, revision, self._stage(job_id, revision))

    def _check_originality(self, job_id, revision, prose):
        origin = self._origin(job_id, revision)
        if origin == 1:
            return
        prior = self._completed(job_id, origin-1)["prose"]
        previous = {_canonical(text) for field in prior.values()
                    for text in (field if isinstance(field, list) else [field])}
        reused = []
        for key, value in prose.model_dump(mode="json").items():
            items = value if isinstance(value, list) else [value]
            for n, item in enumerate(items, 1):
                if _canonical(item) in previous:
                    reused.append(dict(field=key, paragraph=n if isinstance(value, list) else None,
                                       sentence=None, code="repeat", reason="与换题前的稿件重复",
                                       suggestion="只按新题材料重新写这一项。"))
        if reused:
            raise writing.WriterError(reused)

    def _completed(self, job_id, revision):
        if not self._result(job_id, revision, "edition"):
            raise JobError("STATE_CHANGED")
        return self._draft(job_id, revision)

    def _topics(self, job_id):
        return self._required(job_id, 1, "research")["audit"]["topics"]

    def _legacy_pair(self, job_id, revision, evidence):
        if evidence.topic.recipe != "volume_breadth":
            return False
        research = self._required(job_id, self._origin(job_id, revision), "research")
        return _research_layout(evidence, research)[1]

    def _switch_topic(self, view, evidence, choice):
        rank = choice.rank
        job, base = view.job_id, view.revision
        topics = self._topics(job)
        if rank > len(topics) or topics[rank-1]["id"] == evidence.topic.id:
            raise JobError("NO_TOPIC")
        candidate = topics[rank-1]
        lease = self.jobs.reserve_topic(job, view.state, base, candidate["id"], accept_private=choice.accept_private)
        try:
            for revision in self.jobs.revisions(job, "research", base):
                research = self._required(job, revision, "research")
                if research["evidence"]["topic"] == candidate:
                    # The immutable job binds the batch. Recheck the stored evidence before reuse.
                    bound = self._evidence(job, revision)
                    current, legacy_pair = _research_layout(bound, research)
                    if legacy_pair:
                        # A newly selected question starts fresh. Preserve the old checkpoint.
                        research = research | {"outline": current.model_dump(mode="json")}
                    break
            else:
                research = self._research(job, evidence.issue, choice=rank)
                if "reason" in research or research["evidence"]["topic"] != candidate:
                    raise JobError("NO_TOPIC")
            self._current(job, base)
            return self.jobs.fork(job, view.state, base, research=research, lease=lease)
        except Exception:
            self.jobs.release_topic(lease)
            raise

    def _original_article(self, job_id, revision, draft):
        # Follow author edits and restores only. A model redraft precedes
        # the first issued edition and is itself an original set of charts.
        while "op" in draft and draft["op"] != "redraft":
            prior = draft.get("source")
            if type(prior) is not int or not 1 <= prior < revision:
                raise JobError("PATCH_DENIED")
            revision, draft = prior, self._completed(job_id, prior)
        return _article(draft)

    def revise(self, job_id, base_revision, patch, *, review=False):
        patch = TypeAdapter(Patch).validate_python(patch)
        view = self._current(job_id, base_revision)
        if type(review) is not bool or (review and (self.synthetic or isinstance(patch, TopicChoice))):
            raise JobError("PATCH_DENIED")
        restoring = isinstance(patch, Restore)
        source = patch.revision if restoring else base_revision
        if restoring and source >= base_revision:
            raise JobError("STATE_CHANGED")
        previous = self._completed(job_id, source)
        evidence = self._evidence(job_id, source)
        if isinstance(patch, TopicChoice):
            return self._switch_topic(view, evidence, patch)
        try:
            # Recheck the source bundle or private preview before carrying its layout forward.
            self.preview(job_id, source)
            origin = (self._original_article(job_id, source, previous)
                      if isinstance(patch, Chart) and patch.variant == "original" else None)
            article, prose = _apply(previous, patch, evidence, self._settings().preferences.banned_words, origin=origin)
        except ValueError:
            raise JobError("PATCH_DENIED") from None
        if set(_changed(_article(previous), article)) != _targets(patch, previous):
            raise JobError("PATCH_DENIED")
        research = None
        if restoring and self._origin(job_id, source) != self._origin(job_id, base_revision):
            research = self._required(job_id, self._origin(job_id, source), "research")
        record = dict(op=patch.op, source=source, article=article.model_dump(mode="json"),
                      prose=prose.model_dump(mode="json"), request_critique=review)
        self._current(job_id, base_revision)
        new = self.jobs.fork(job_id, view.state, base_revision, research=research, edit=record)
        if not review:
            self._finish(job_id, new.revision)
        return self.jobs.view(job_id)

    def feedback(self, job_id, revision, rating, reason=None, *, seconds=None):
        """Explicit local opt-in per edition. No prose or arbitrary notes in the feedback table."""
        item = Feedback(rating=rating, reason=reason, seconds=seconds)
        self._current(job_id, revision)
        draft = self._completed(job_id, revision)
        recipe = self._evidence(job_id, revision).topic.recipe
        operation = draft.get("op", "topic" if self._origin(job_id, revision) > 1 else "initial")
        self.jobs.record_feedback(job_id, revision, _week(), recipe, operation, item)
        return self.weekly_feedback()

    def weekly_feedback(self):
        self._settings()
        week = _week()
        rows = self.jobs.weekly_feedback(week)
        return dict(week=week, ratings=_ordered(r["rating"] for r in rows),
                    issues=_ordered(r["reason"] for r in rows if r["reason"]),
                    seconds=sum(r["seconds"] or 0 for r in rows))

    def edit_info(self, job_id, revision, *, owner=False):
        current = self.jobs.view(job_id)
        draft = self._completed(job_id, revision)
        previous = self.jobs.revisions(job_id, "edition", revision-1)
        article = _article(draft)
        info = dict(previous=previous, style=article.style_version,
                    editable=current.revision == revision and current.state in {"private_only", "ready"})
        if owner:
            info["changes"] = []
            if previous:
                # Never surface superseded text after its grants or frozen files change.
                try:
                    self.preview(job_id, previous[0])
                except (JobError, ValueError, OSError):
                    info["comparison_unavailable"] = True
                else:
                    info["changes"] = _describe_changes(
                        self._completed(job_id, previous[0]), draft,
                        self._evidence(job_id, previous[0]), self._evidence(job_id, revision))
        if info["editable"]:
            topic = self._evidence(job_id, revision).topic
            choices = [dict(rank=n, question=t["question"]) for n, t in enumerate(self._topics(job_id), 1)
                       if t["id"] != topic.id]
            info.update(prose=draft["prose"], topics=choices, common=topic.recipe == "breadth_streak")
        return info
