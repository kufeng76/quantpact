"""Freeze and recheck reader editions. Only the controller supplies inputs and storage."""
import base64
import re
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from . import publication, studio_store
from .common import checksum
from .daily_article import (READER_ACTIONS, TOKEN, article_notice, copy_digest, reader_footer,
                            reference_id, require_authorized_copy, require_consistency, resolve_text, validate_copy)
from .daily_images import draw_assets, image_map
from .daily_policy import DailyPolicy, OperatorSettings, allowed
from .daily_types import Article29, Bundle, DailyModel, Evidence, Text
from .local_io import private_bytes
from .research_datasets import private_dir


class Figure(DailyModel):
    file: Literal["01.png", "02.png", "03.png", "04.png", "05.png"]
    title: Text
    caption: Text
    alt: Text


class Section(DailyModel):
    heading: Text
    paragraphs: tuple[Text, ...]
    figures: tuple[Figure, ...]


class Reader(DailyModel):
    title: Text
    summary: Text
    notice: Text
    byline: str
    cover_alt: Text
    blocks: tuple[Section, ...]
    footer: Text


def _references(text):
    keys = {reference_id(token) for token in TOKEN.findall(text)}
    if "net_direction" in keys:
        keys.add("common_net")
    if "tail_direction" in keys:
        keys.update(("common_net", "rest_one"))
    return keys


def _placements(article, mapping):
    """Bind each chart independently before checking its printed figure number."""
    blocks = [_references(block.text) for block in article.blocks]
    groups = [[] for _ in blocks]
    previous = 0
    for i, spec in enumerate(article.chart_specs, 1):
        row = mapping[spec.id]
        focus = _references(spec.title + " " + spec.caption)
        plotted = set(row["facts"])
        # The historical net series shares its endpoint with the opening totals.
        # The counterexample check covers this series of adjacent pairs.
        history = spec.series_ids == ("historical_net",)
        scores = [(history and bool(keys & ((plotted - {"common_net"}) | {"counterexamples"})),
                   len(keys & focus), len(keys & plotted)) for keys in blocks]
        best = max(scores)
        if not any(best) or scores.count(best) != 1:
            raise ValueError(f"图 {i} 的对应段落不明确，请在相关正文和图注引用同一事实")
        position = scores.index(best)
        if position < previous:
            raise ValueError(f"图 {i} 与正文顺序不符，请调整图序或段落")
        previous = position
        groups[position].append(Figure(file=f"{i:02}.png", title=row["title"],
                                       caption=row["caption"], alt=row["alt"]))
    return groups


def _reader(article, evidence, mapping, byline, rehearsal):
    if byline and not re.fullmatch(r"[\u3400-\u9fffA-Za-z]+(?:[ ·][\u3400-\u9fffA-Za-z]+)*", byline):
        raise ValueError("请核对公开署名")

    def resolve(text):
        return resolve_text(text, evidence).strip()

    groups = _placements(article, mapping)
    blocks = tuple(Section(heading=resolve(b.heading), figures=tuple(figures),
                           paragraphs=tuple(p.strip() for p in resolve(b.text).splitlines() if p.strip()))
                   for b, figures in zip(article.blocks, groups, strict=True))
    return Reader(title=resolve(article.title), summary=resolve(article.summary),
                  notice=article_notice(reader=True, synthetic=rehearsal), byline=byline,
                  cover_alt=mapping["cover"]["alt"], blocks=blocks,
                  footer=reader_footer(evidence, synthetic=rehearsal))


def _markdown(doc):
    literal = publication.literal
    lines = ["# " + literal(doc.title), literal(doc.notice), "> " + literal(doc.summary),
             f"![{literal(doc.cover_alt)}](cover.png)"]
    for block in doc.blocks:
        lines.append("## " + literal(block.heading))
        lines.extend(map(literal, block.paragraphs))
        for fig in block.figures:
            lines.extend([f"![{literal(fig.alt)}]({fig.file})", literal(fig.caption)])
    if doc.byline:
        lines.append(literal(doc.byline))
    lines.append(literal(doc.footer))
    return "\n\n".join(lines) + "\n"


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline'">
<style>
body{margin:0;background:#fcfbf7}
article{max-width:39em;margin:auto;padding:2em clamp(18px,5vw,40px)}
h1,h2{font-family:"Songti SC","Noto Serif CJK SC",serif;text-wrap:balance}
h1{font-size:clamp(26px,5vw,39px);letter-spacing:.015em}
img{display:block;width:100%;height:auto}
figure{margin:1.6em -3% 2em}
figcaption{padding:.8em 3% 0}
</style>"""


def _body(doc, images, *, offline, compact=False):
    """Alternate escaped HTML fragments with typed local image slots for the connector."""
    def image(name, alt):
        if not offline:
            return images[name]
        data = base64.b64encode(images[name]).decode("ascii")
        return f'<img alt="{escape(alt)}" src="data:image/png;base64,{data}">'

    font = "16px/1.6" if compact else "17px/1.9"
    yield f'<section style="font:{font} system-ui,sans-serif;color:#102f38;overflow-wrap:anywhere">'
    yield f'<small style="color:#b54b1c">{escape(doc.notice)}</small>'
    yield f'<h1 style="line-height:1.35;margin:.45em 0">{escape(doc.title)}</h1>'
    yield ('<p style="color:#007766;border-left:3px solid;padding-left:1em;margin:1.2em 0">'
           f'{escape(doc.summary)}</p>')
    if offline:
        yield image("cover.png", doc.cover_alt)
    for block in doc.blocks:
        yield ('<h2 style="font-size:1.32em;color:#007766;line-height:1.5;margin:1.8em 0 .7em">'
               f'{escape(block.heading)}</h2>')
        for paragraph in block.paragraphs:
            yield f"<p>{escape(paragraph)}</p>"
        for fig in block.figures:
            yield "<figure>"
            yield image(fig.file, fig.alt)
            yield ('<figcaption style="font-size:14px;line-height:1.7;color:#465e64">'
                   f'{escape(fig.caption)}</figcaption></figure>')
    if doc.byline:
        yield f'<p style="text-align:right">{escape(doc.byline)}</p>'
    yield ('<p style="font-size:14px;color:#465e64;border-top:1px solid #cfdbd8;padding-top:1em">'
           f'{escape(doc.footer)}</p></section>')


def _rights(article, evidence, policy, rehearsal, rejected):
    settings = OperatorSettings(policy.root).read()
    prefs = settings["preferences"]
    if rehearsal:
        if (settings["mode"] != "rehearsal" or settings["paused"]
                or policy.account_alias != evidence.issue.account_alias):
            raise ValueError("仅限本机合成演练")
        if findings := validate_copy(article, evidence, banned_words=prefs["banned_words"], rejected=rejected):
            raise ValueError(findings[0].basis)
    else:
        require_authorized_copy(article, evidence, policy, rejected=rejected)
    return {"byline": "" if rehearsal else prefs["byline"], "theme": prefs["theme"],
            "grants": [] if rehearsal else [g for g in settings["grants"] if g["action"] in READER_ACTIONS]}


def _local_files(doc, expected, compact):
    images = {f"{i:02}.png" if i else "cover.png": data for i, data in enumerate(expected.values())}
    body = "".join(_body(doc, images, offline=True, compact=compact))
    html = f"{_HEAD}<title>{escape(doc.title)}</title></head><body><article>{body}</article></body></html>"
    return {"article.html": html.encode(), "article.json": publication._json(doc.model_dump(mode="json")), **images}


def private_preview(article, evidence, policy, *, rejected=()):
    """Live local review only. No reader package, byline, persisted files or channel output."""
    def authorize():
        if not allowed(policy, "local_research", evidence.issue, datetime.now(timezone.utc)):
            raise PermissionError
        prefs = OperatorSettings(policy.root).read()["preferences"]
        if validate_copy(article, evidence, banned_words=prefs["banned_words"], rejected=rejected):
            raise ValueError("稿件校验失败")
        return prefs["theme"]

    theme = authorize()
    images = draw_assets(article, evidence, synthetic=False, theme=theme)
    mapping = image_map(article, evidence, synthetic=False, theme=theme)
    doc = _reader(article, evidence, mapping, "", False).model_copy(
        update={"notice": article_notice(synthetic=False, reader=False)})
    files = _local_files(doc, images, article.style_version == "compact")
    if theme != authorize():
        raise ValueError("预览主题已变化")
    return files


def _build(article, evidence, policy, revision, rehearsal, rejected, assets=None):
    rights = _rights(article, evidence, policy, rehearsal, rejected)
    options = dict(synthetic=rehearsal, theme=rights["theme"])
    expected = draw_assets(article, evidence, **options)
    if assets is not None and (list(assets) != list(expected) or assets != expected):
        raise ValueError("图位或图像内容已改变")
    mapping = image_map(article, evidence, **options)
    doc = _reader(article, evidence, mapping, rights["byline"], rehearsal)
    # Report ambiguous chart placement before a duplicate evidence sentence.
    # Block unresolved claims before any deliverable is serialized or persisted.
    if not rehearsal:
        require_consistency(article, evidence)
    local = _local_files(doc, expected, article.style_version == "compact")
    images = {k: v for k, v in local.items() if k.endswith(".png")}
    files = {"article.html": local["article.html"], "article.md": _markdown(doc).encode(),
             "article.json": local["article.json"], **images}
    files["reader.zip"] = publication._zip(files)
    parts = tuple(_body(doc, images, offline=False, compact=article.style_version == "compact"))
    binding = {"revision": revision, "rehearsal": rehearsal, "issue": evidence.issue.model_dump(mode="json"),
               "copy": copy_digest(article), "rights": checksum(rights),
               "files": {k: sha256(v).hexdigest() for k, v in files.items()},
               "channel": checksum([sha256(p).hexdigest() if isinstance(p, bytes) else p for p in parts])}
    digest = checksum(binding)
    path = policy.root / "editions" / digest / "manifest.json"
    bundle = Bundle(revision=revision, content_hash=digest, public_files=tuple(files), private_manifest=str(path))
    if rights != _rights(article, evidence, policy, rehearsal, rejected):
        raise ValueError("授权或栏目设置已变化")
    return bundle, binding, files, parts


def _check(path, binding, files):
    reader = studio_store.folder(path, "reader")
    saved = studio_store.read(path / "manifest.json")
    if (saved["binding"] != binding or set(p.name for p in reader.iterdir()) != set(files)
            or any(private_bytes(reader / name) != data for name, data in files.items())):
        raise ValueError("版本内容校验失败")
    return saved["review"]


def _freeze(article, evidence, assets, policy, revision, rehearsal, rejected, review):
    if not isinstance(assets, dict):
        raise ValueError("缺少核验图稿")
    bundle, binding, files, _ = _build(article, evidence, policy, revision, rehearsal, rejected, assets)
    parent = studio_store.folder(private_dir(policy.root, create=True), "editions", create=True)
    dest = studio_store.folder(parent, bundle.content_hash)
    if not dest.exists():
        with TemporaryDirectory(dir=parent) as tmp:
            stage = Path(tmp)
            reader = studio_store.folder(stage, "reader", create=True)
            for name, data in files.items():
                path = reader / name
                path.touch(mode=0o600)
                path.write_bytes(data)
            studio_store.write(stage / "manifest.json", {"binding": binding, "review": review})
            if _check(stage, binding, files) != review:
                raise ValueError("请使用可无损保存的审校记录")
            try:
                stage.rename(dest)
            except OSError:
                if not dest.exists():
                    raise
    if _check(studio_store.folder(parent, bundle.content_hash), binding, files) != review:
        raise ValueError("审校记录变化，请另存新版本")
    return bundle


def render(article: Article29, evidence: Evidence, assets: dict[str, bytes], policy: DailyPolicy,
           *, revision=1, rejected=(), review=None) -> Bundle:
    """Controller only. Use current bound evidence and verified live-mode art."""
    return _freeze(article, evidence, assets, policy, revision, False, rejected, review)


def render_rehearsal(article: Article29, evidence: Evidence, assets: dict[str, bytes], policy: DailyPolicy,
                     *, revision=1, rejected=(), review=None) -> Bundle:
    """Trusted synthetic fixtures only. Never expose this entry point to model tools."""
    return _freeze(article, evidence, assets, policy, revision, True, rejected, review)


def _verified(bundle, article, evidence, policy, rehearsal, rejected):
    expected, binding, files, parts = _build(article, evidence, policy, bundle.revision, rehearsal, rejected)
    if bundle != expected:
        raise ValueError("版本不匹配")
    path = studio_store.folder(private_dir(policy.root), "editions", expected.content_hash)
    _check(path, binding, files)
    return files, parts


def verified_files(bundle, article, evidence, policy, *, rehearsal=False, rejected=()) -> dict[str, bytes]:
    """Return verified bytes, avoiding subsequent reads via caller-supplied paths."""
    return _verified(bundle, article, evidence, policy, rehearsal, rejected)[0]


def wechat_parts(bundle, article, evidence, policy, *, rejected=()) -> tuple[str | bytes, ...]:
    """Local preparation only. Connector must separately check approval and account rights."""
    return _verified(bundle, article, evidence, policy, False, rejected)[1]
