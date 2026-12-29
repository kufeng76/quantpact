"""Immutable, owner-only article revisions and frozen exports. All writes hold the market lock."""

import base64
import json
import os
import re
import uuid
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

from . import publication
from .common import ZONE, checksum, verified_record
from .local_io import create_immutable, private_bytes
from .studio_document import TOKEN, validate

LEGACY = re.compile(r"QP-\d{4}-\d\d-\d\d-[a-f0-9]{10}\.md")


def folder(root, *parts, create=False):
    for part in parts:
        root = root / part
        if create:
            root.mkdir(mode=0o700, exist_ok=True)
        if (
            root.is_symlink()
            or root.exists()
            and (root.stat().st_mode & 0o077 or not root.is_dir())
        ):
            raise ValueError("请核对创作目录权限")
    return root


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("无效文章编号")
    return value


def write(path, row):
    data = json.dumps(
        dict(payload=row, checksum=checksum(row)), ensure_ascii=False
    ).encode()
    create_immutable(path, data, prefix=f".qp-write-{os.getpid()}-")


def read(path):
    saved = json.loads(private_bytes(path))
    if checksum(saved["payload"]) != saved["checksum"]:
        raise ValueError("文件校验失败，请核对备份")
    return saved["payload"]


def versions(root, uid):
    return sorted(
        folder(root, "studio", identifier(uid)).glob("[0-9]*.json"), reverse=True
    )


def load(root, uid, version=None):
    if version is None:
        files = versions(root, uid)
        if not files:
            return None
        path = files[0]
    else:
        if type(version) is not int or not 0 < version < 10**10:
            raise ValueError("版本号无效")
        path = folder(root, "studio", identifier(uid)) / f"{version:010d}.json"
    row = read(path)
    if (
        row["id"] != uid
        or row["version"] != int(path.stem)
        or validate(row["doc"]) != row["doc"]
    ):
        raise ValueError("稿件版本校验失败")
    return row


def scope(data):
    return {k: data[k] for k in ("digest", "day", "topic")}


def save(root, body, display):
    uid, version = identifier(body["id"]), body["version"]
    if type(version) is not int or not 0 <= version < 10**10:
        raise ValueError
    doc = validate(body["doc"])
    prior = load(root, uid)
    if prior and scope(prior) != scope(body):
        raise ValueError("日期、选题或批次不同，请另存副本")
    conflict = version != (prior["version"] if prior else 0)
    if conflict:
        uid, version = uuid.uuid4().hex, 0
    note = "conflict" if conflict else ("manual" if body.get("keep") else "auto")
    known = {**(prior or {}).get("labels", {}), **display}
    labels = {
        key: known[key]
        for key in TOKEN.findall(json.dumps(doc, ensure_ascii=False))
        if key in known
    }
    row = dict(
        scope(body),
        labels=labels,
        id=uid,
        version=version + 1,
        doc=doc,
        reason=note,
        saved=datetime.now(ZONE).isoformat(timespec="seconds"),
    )
    write(folder(root, "studio", uid, create=True) / f"{version + 1:010d}.json", row)
    return row


def metadata(row):
    return {
        k: v for k, v in row.items() if k not in ("doc", "bundle", "rich", "labels")
    }


def library(root, digest):
    archives, articles, issued = [], [], {}
    d = folder(root, "editions")
    for path in d.glob("article-*.json"):
        row = metadata(read(path))
        issued.setdefault((row["id"], row["version"]), row["title"])
        archives.append(row)
    for path in d.glob("QP-*.md"):
        if LEGACY.fullmatch(path.name):
            title = private_bytes(path).decode().splitlines()[0].lstrip("# ")
            archives.append(
                dict(archive=path.name, title=title, day=path.name[3:13], legacy=True)
            )
    for p in folder(root, "studio").glob("*"):
        if not p.is_dir():
            continue
        row = load(root, p.name)
        if row:
            key = row["id"], row["version"]
            if key in issued:
                title = issued[key]
                state = "已归档"
            else:
                labels = row.get("labels", {})
                title = TOKEN.sub(lambda m, labels=labels: labels.get(m[1], "〔引用〕"), row["doc"]["title"])
                state = (
                    "待复核"
                    if row["digest"] != digest
                    else ("冲突副本" if row["reason"] == "conflict" else "草稿")
                )
            if state == "草稿" and row["version"] > 1:
                state = "编辑中"
            articles.append(dict(metadata(row), title=title, status=state))
    return dict(
        articles=sorted(articles, key=lambda x: x["saved"], reverse=True),
        archives=sorted(
            archives, key=lambda x: (x["day"], x.get("saved", "")), reverse=True
        ),
    )


def freeze(root, row, review, raw, packet, rich):
    d = folder(root, "editions", create=True)
    key = review[:32]
    dest = d / ("article-" + identifier(key) + ".json")
    source = d / (row["digest"] + ".json")
    if not source.exists():
        source.hardlink_to(root / "latest.json")
    if private_bytes(source) != raw:
        raise ValueError("原始批次不匹配")
    if dest.exists():
        if read(dest)["review"] != review:
            raise ValueError
        return key
    write(
        dest,
        dict(
            row,
            archive=key,
            review=review,
            sha256=sha256(packet).hexdigest(),
            bundle=base64.b64encode(packet).decode(),
            rich=rich,
        ),
    )
    return key


def download(root, key, kind, number=0):
    d = folder(root, "editions")
    if isinstance(key, str) and LEGACY.fullmatch(key):
        if kind != "audit":
            raise ValueError("旧稿仅提供原始审校版")
        return private_bytes(d / key), key, "text/markdown"
    row = read(d / ("article-" + identifier(key) + ".json"))
    if row["archive"] != key or row["review"][:32] != key:
        raise ValueError
    data = base64.b64decode(row["bundle"], validate=True)
    if sha256(data).hexdigest() != row["sha256"]:
        raise ValueError
    name = f"QP-{row['day']}-{key[:8]}-"
    if kind == "zip":
        return data, name + "private.zip", "application/zip"
    if kind == "rich":
        return row["rich"].encode(), name + "clipboard.txt", "text/plain"
    with ZipFile(BytesIO(data)) as z:
        if kind == "cover":
            if not row.get("cover"):
                raise ValueError("该归档未包含封面")
            return z.read("封面.png"), name + "cover.png", "image/png"
        if kind in ("png", "gallery"):
            images = [
                z.read(n) for n in z.namelist() if re.fullmatch(r"图表/[0-9]{2}.png", n)
            ]
            if not images:
                raise ValueError("本稿没有图片")
            if kind == "gallery":
                return (
                    publication.gallery(images),
                    name + "charts.zip",
                    "application/zip",
                )
            if type(number) is not int or not 0 <= number < len(images):
                raise ValueError
            return images[number], name + f"{number + 1:02}.png", "image/png"
        target, mime, suffix = {
            "reader": ("读者稿.md", "text/markdown", "reader.md"),
            "audit": ("私人审校/完整审校稿.md", "text/markdown", "audit.md"),
            "html": ("读者稿.html", "text/html", "reader.html"),
        }[kind]
        return z.read(target), name + suffix, mime


def verify(root):
    library(root, "")
    for directory in folder(root, "studio").glob("*"):
        if directory.is_dir():
            for path in versions(root, directory.name):
                load(root, directory.name, int(path.stem))
    for p in folder(root, "editions").glob("article-*.json"):
        row = read(p)
        download(root, row["archive"], "zip")
        if load(root, row["id"], row["version"])["digest"] != row["digest"]:
            raise ValueError
        raw = private_bytes(p.parent / (row["digest"] + ".json"))
        verified_record(raw, expected=row["digest"], error="归档批次缺失或变更")
