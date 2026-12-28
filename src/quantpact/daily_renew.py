"""Closed, evidence-bound alternatives for protected sentences and chart titles."""
from . import daily_variants as variants
from .daily_layout import caption_alternatives
from .daily_panels import (PLANNED, PLAN_REVISED, is_planned, _BASE, _EVENT, _FREQUENCY, _REVISED,
                           _SEARCH, _SECOND_TITLES, _TITLES,
                           _panels, _subtitle, calculation_digest, is_revised, is_study)
from .daily_types import Article29, Evidence


def _verified(evidence, article):
    plans, charts = _panels(evidence, article)
    if (not is_study(article) or article.chart_specs != charts or article.style_version != "plain"
            or article.cover.subtitle != _subtitle(evidence.topic.recipe, plans)
            or any(p.heading != b.heading for p, b in zip(plans, article.blocks, strict=True))):
        raise ValueError("原稿与已核验的研究版式不符")


def _sentences(evidence, article):
    from .daily_article import _reader_fields, reader_sentences
    return {(key, i): part[0] for key, text in _reader_fields(article, evidence).items()
            for i, part in enumerate(reader_sentences(text), 1)}


def _advance(evidence, article, requested):
    """Map positions to verified findings or search descriptions, never to authored text or numeric inputs."""
    from .daily_article import reader_sentences, resolve_text
    selected = variants.choices(article)
    blocks = []
    for block in article.blocks:
        key = block.block_id
        lines = block.text.splitlines()
        i = 2 if key == "observation" else 1
        before = sum(1 for _ in reader_sentences(resolve_text("\n".join(lines[:i]), evidence)))
        size = sum(1 for _ in reader_sentences(resolve_text(lines[i], evidence)))
        scope_position = None
        if key == "context" and evidence.topic.recipe == "volume_breadth" and lines[0].count(_SEARCH) == 1:
            prefix = resolve_text(lines[0].partition(_SEARCH)[0], evidence)
            if prefix.endswith("。"):
                scope_position = 1 + sum(1 for _ in reader_sentences(prefix))
        for target, n in requested:
            if target == key:
                if n == scope_position:
                    lines[0] = lines[0].replace(_SEARCH, variants.SCOPED)
                    continue
                index = n - before - 1
                if not 0 <= index < size or selected[key] & (1 << index):
                    raise ValueError("指定句不在可用的研究替代范围内")
                selected[key] |= 1 << index
        lines[i] = "{{" + variants.token(key, selected[key]) + "}}"
        blocks.append(block.model_copy(update={"text": "\n".join(lines)}))
    return tuple(blocks)


def renew(evidence: Evidence, article: Article29, locations) -> Article29:
    """Do not accept proposed prose. Compare the complete rendered delta to the authorized spans."""
    _verified(evidence, article)
    requested = set()
    for key, n in locations:
        if type(key) is not str or type(n) is not int or n < 1:
            raise ValueError("受保护位置无效")
        requested.add((key, n))
    if not requested:
        raise ValueError("没有指定受保护位置")
    targets = {k for k, _ in requested}
    charts = []
    for chart in article.chart_specs:
        key = chart.series_ids[0]
        if f"chart.{chart.id}.title" in targets:
            from . import daily_flow, daily_chart_scope
            if daily_flow.active(chart):
                title = daily_flow.ALT_TITLE
            elif daily_chart_scope.active(chart):
                title = daily_chart_scope.alternate(chart)
            elif key in _SECOND_TITLES and chart.title in (_TITLES[key], _SECOND_TITLES[key]):
                title = _SECOND_TITLES[key]
            else:
                title = _TITLES[key]
            chart = chart.model_copy(update={"title": title})
        caption = f"chart.{chart.id}.caption"
        if caption in targets:
            focus, note = caption_alternatives(chart)
            first, _, second = chart.caption.partition("。")
            first = focus if (caption, 1) in requested else first + "。"
            second = note if (caption, 2) in requested else second
            chart = chart.model_copy(update={"caption": first + second})
        charts.append(chart)
    blocks = list(article.blocks)
    stable = variants.choices(article) is not None
    if stable:
        blocks = _advance(evidence, article, requested)
    elif evidence.topic.recipe == "breadth_streak" and "context" in targets:
        blocks[-1] = blocks[-1].model_copy(update={"text": blocks[-1].text.replace(_EVENT, _FREQUENCY)})
    if not stable and evidence.topic.recipe in ("volume_breadth", "breadth_streak") and "observation" in targets:
        old, new = ("{{"+PLANNED+"}}", "{{"+PLAN_REVISED+"}}") if is_planned(article) else (_BASE, _REVISED)
        blocks[0] = blocks[0].model_copy(update={"text": blocks[0].text.replace(old, new)})
    draft = article.model_copy(update={"blocks": tuple(blocks), "chart_specs": tuple(charts)})
    digest = calculation_digest(evidence, study=True, revised=is_revised(draft), planned=is_planned(draft),
                                masks=variants.choices(draft))
    draft = draft.model_copy(update={"calculation_digest": digest})
    _verified(evidence, draft)
    before, after = _sentences(evidence, article), _sentences(evidence, draft)
    if before.keys() != after.keys() or {k for k in before if before[k] != after[k]} != requested:
        raise ValueError("指定位置缺少可验证的替代内容")
    return draft
