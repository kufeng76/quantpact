"""Owner-only, single-attempt WeChat draft delivery. No generic request or publish operation."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
import logging
import os
import re
import secrets
import subprocess
import sys
from typing import Literal

import httpx

from .daily_approval import Approval, DailyApproval
from .daily_article import article_notice
from .daily_controller import daily_root, local_controller
from .daily_policy import account_secret
from .daily_render import Reader, _body
from .daily_types import Bundle, DailyModel, Id


class Receipt(DailyModel):
    account_alias: Id
    route: Literal["mock", "wechat"]
    revision: int
    media_id: str | None
    state: Literal["saved_draft", "sync_unknown", "blocked"]
    reason: str


def _media_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", value):
        raise ValueError
    return value


def _image_url(value):
    # Official uploadimg examples return http. Only embed the HTTPS equivalent on this exact host.
    if not isinstance(value, str) or not re.fullmatch(
            r"https?://mmbiz\.qpic\.cn/[a-zA-Z0-9_./%?&=~+-]{1,900}", value):
        raise ValueError
    return value.replace("http://", "https://", 1)


def _article(doc, compact, cover, urls):
    figures = [fig for block in doc.blocks for fig in block.figures]
    if len(set(urls)) != len(figures):
        raise ValueError
    slots = {fig.file: f'<img src="{escape(_image_url(url))}" alt="{escape(fig.alt)}" style="width:100%">'
             for fig, url in zip(figures, urls, strict=True)}
    content = "".join(_body(doc, slots, offline=False, compact=compact))
    if len(content) >= 20000 or len(content.encode()) >= 1_000_000 or content.count("<img ") != len(figures):
        raise ValueError
    return dict(article_type="news", title=doc.title, digest=doc.summary, author=doc.byline,
                thumb_media_id=_media_id(cover), content=content)


def prepare(files, compact):
    """Use only the exact public bytes already re-rendered and checked by the controller."""
    doc = Reader.model_validate_json(files["article.json"])
    # Only fact_number's two sub-cent displays for verified scale-2
    # units may contain angle brackets. The original text stays escaped by _body.
    checked = re.sub(r"(?:<|>-)0\.01(?=亿元|个百分点|%)", "0.01", doc.model_dump_json())
    if (len(doc.title) > 32 or len(doc.byline) > 16 or len(doc.summary) > 120
            or doc.notice != article_notice(synthetic=False, reader=True)
            or re.search(r"\{\{|\}\}|[<>@]|://|data:|/Users/|私人|演练|未核实|提示词|占位符|待填|密钥|凭据|令牌",
                         checked, re.I)):
        raise ValueError
    names = [fig.file for block in doc.blocks for fig in block.figures]
    if (not 3 <= len(names) <= 5 or names != [f"{i:02}.png" for i in range(1, len(names)+1)]
            or {k for k in files if k.endswith(".png")} != {"cover.png", *names}):
        raise ValueError
    images = [files[name] for name in ["cover.png", *names]]
    if any(not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) >= (1_000_000 if i else 10_000_000)
           for i, data in enumerate(images)):
        raise ValueError
    _article(doc, compact, "cover", [f"https://mmbiz.qpic.cn/{n}" for n in names])
    return doc, images


def audit(article, reply):
    """Allow removal of inline styles only. Text, tags, image positions and URLs must be identical."""
    item, = reply["news_item"]
    # No in-body cover or custom crop was requested. Do not certify platform changes.
    display = item.get("show_cover_pic", 0)
    if type(display) is not int or display != 0 or item.get("cover_info", {}) not in ({}, {"crop_percent_list": []}):
        raise ValueError
    if (any(item.get(k, "news" if k == "article_type" else "") != v
            for k, v in article.items() if k != "content")
            or any(item.get(k) for k in ("content_source_url", "need_open_comment", "only_fans_can_comment",
                                         "image_info", "product_info"))):
        raise ValueError
    expected, found = article["content"], item["content"]
    if expected == found:
        return False
    pattern = "".join(f"(?:{re.escape(part)})?" if i % 2 else re.escape(part)
                      for i, part in enumerate(re.split(r'( style="[^"]*")', expected)))
    if not re.fullmatch(pattern, found):
        raise ValueError
    return True


class MockDrafts:
    """Isolated local material IDs and an append-only simulated remote, including restart readback."""
    route = "mock"

    def __init__(self, service, account_id):
        self.service = service
        self.account_id = account_id

    def connect(self, approval, verify, *, recheck):
        pass

    def upload(self, image, cover):
        digest = sha256(image).hexdigest()
        return "mock-cover-" + digest if cover else "https://mmbiz.qpic.cn/mock/" + digest

    def add(self, article):
        media_id = "mock-" + secrets.token_hex(16)
        with self.service.jobs._tx() as db:
            db.execute("INSERT INTO mock_drafts VALUES(?,?,?)", (media_id, self.account_id, json.dumps(article)))
        return media_id

    def get(self, media_id):
        with self.service.jobs._tx(write=False) as db:
            row = db.execute("SELECT article FROM mock_drafts WHERE media_id=? AND account_id=?",
                             (media_id, self.account_id)).fetchone()
        return {"news_item": [json.loads(row[0])]}


class _Rejected(Exception):
    """Explicit response that the operation was rejected. No remote message escapes."""


class OfficialDrafts:
    route = "wechat"

    def __init__(self, service, account_id, *, transport=None):
        self.service = service
        self.account_id = account_id
        self._transport = transport
        self._token = None

    def _send(self, request, transport):
        # Prepare the transport first. Even a wait for credentials or a slow TLS
        # context setup cannot move an old approval past the last check.
        with ExitStack() as locks:
            try:
                locks.enter_context(self.service.handoff(self._approval, route=self.route,
                                                        account_id=self.account_id, recheck=self._recheck))
            except Exception:
                raise _Rejected("授权、账号或版本已改变，未发送本次请求。") from None

            def trace(event, _info):
                if event in {"http11.send_request_headers.started", "http11.send_request_body.started"}:
                    self.service.require_current(self._approval, recheck=self._recheck)
                elif event == "http11.send_request_body.complete":
                    # Release before waiting for the reply. Transports without trace
                    # support retain both locks until handle_request returns.
                    locks.close()

            request.extensions["trace"] = trace
            return transport.handle_request(request)

    def _post(self, path, *, body=None, image=None):
        if path not in ("stable_token", "material/add_material", "media/uploadimg", "draft/add", "draft/get"):
            raise ValueError
        params = {}
        if path != "stable_token":
            if not self._token:
                raise PermissionError
            params["access_token"] = self._token
        if path == "material/add_material":
            params["type"] = "image"
        # Direct transport avoids URL-bearing client request logs, cookies, redirects and retries.
        request = httpx.Request("POST", "https://api.weixin.qq.com/cgi-bin/" + path, params=params,
                                json=body, files={"media": ("image.png", image, "image/png")} if image else None,
                                extensions={"timeout": httpx.Timeout(6).as_dict()})
        with self._transport or httpx.HTTPTransport(trust_env=False, retries=0) as transport:
            response = self._send(request, transport)
            try:
                if response.status_code != 200:
                    raise ValueError
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 1_000_000:
                        raise ValueError
                result = json.loads(data)
            finally:
                response.close()
        # A malformed success must never turn an echoed credential into a cached URL or receipt.
        if self._token and self._token in json.dumps({k: v for k, v in result.items() if k != "errmsg"}):
            raise ValueError
        code = result.get("errcode", 0)
        if type(code) is not int:
            raise ValueError
        if code:
            if "media_id" in result:
                raise ValueError
            if code in {40001, 40013, 40014, 40125, 40164, 42001}:
                raise _Rejected("请核对凭据、有效期与账号访问范围。")
            if code in {45009, 45011}:
                raise _Rejected("接口额度不足，请检查当日和每分钟限额。")
            if code in {40005, 40007, 40009}:
                raise _Rejected("素材被拒收，请核对格式、大小和素材编号。")
            raise ValueError
        return result

    def connect(self, approval, verify, *, recheck):
        self._token = None
        self._approval, self._recheck = approval, recheck
        raw = account_secret(self.service.policy, approval.issue, datetime.now(timezone.utc))
        stored = json.loads(raw.get_secret_value())
        if (stored.keys() != {"appid", "secret"} or stored["appid"] != self.account_id
                or not isinstance(stored["secret"], str) or not stored["secret"]):
            raise PermissionError
        verify()  # Unlocking the native keychain may take time.
        result = self._post("stable_token", body=dict(grant_type="client_credential", force_refresh=False, **stored))
        if (not isinstance(result["access_token"], str) or not result["access_token"]
                or type(result["expires_in"]) is not int or result["expires_in"] <= 0):
            raise PermissionError
        self._token = result["access_token"]

    def upload(self, image, cover):
        if cover:
            result = self._post("material/add_material", image=image)
            _image_url(result["url"])
            return result["media_id"]
        return self._post("media/uploadimg", image=image)["url"]

    def add(self, article):
        return self._post("draft/add", body={"articles": [article]})["media_id"]

    def get(self, media_id):
        return self._post("draft/get", body={"media_id": _media_id(media_id)})


def _asset(client, image, cover, verify, *, recheck):
    jobs = client.service.jobs
    key = (client.route, client.account_id, cover, sha256(image).hexdigest())
    validate = _media_id if cover else _image_url
    with jobs._tx(write=False) as db:
        row = db.execute("SELECT remote FROM draft_assets WHERE route=? AND account_id=? AND cover=? AND digest=?",
                         key).fetchone()
    if row:
        return validate(row[0])
    if recheck:
        raise PermissionError
    verify()
    remote = validate(client.upload(image, cover))
    with jobs._tx() as db:
        db.execute("INSERT INTO draft_assets VALUES(?,?,?,?,?)", (*key, remote))
    return remote


def _claim(jobs, approval, recheck):
    """An attempt is consumed before any external effect. A crash can never free it."""
    with jobs._tx() as db:
        row = jobs._row(db, approval.job_id)
        attempt = db.execute("SELECT * FROM draft_attempts WHERE intent=?", (approval.intent_id,)).fetchone()
        encoded = approval.model_dump_json()
        if attempt and attempt["approval"] != encoded:
            raise PermissionError
        if attempt and not recheck:
            return Receipt.model_validate_json(attempt["receipt"]) if attempt["receipt"] else None
        active = db.execute("SELECT approval FROM draft_intents WHERE job=? AND rev=?",
                            (approval.job_id, approval.revision)).fetchone()
        if not active or active[0] != encoded:
            raise PermissionError
        jobs._expect(row, "sync_unknown" if recheck else "syncing", approval.revision)
        if recheck:
            if not attempt or not attempt["media_id"]:
                raise PermissionError
            return _media_id(attempt["media_id"])
        if row["sync_until"] <= jobs.clock():
            raise PermissionError
        db.execute("INSERT INTO draft_attempts(intent,job,rev,approval) VALUES(?,?,?,?)",
                   (approval.intent_id, approval.job_id, approval.revision, encoded))
        return True


def _finish(jobs, approval, receipt, *, recheck):
    with jobs._tx() as db:
        row = jobs._row(db, approval.job_id)
        if (row["state"] not in {"syncing", "sync_unknown"} or row["rev"] != approval.revision
                or row["sync_hash"] != approval.content_hash):
            raise PermissionError
        expected = "sync_unknown" if recheck else "syncing"
        now = jobs.clock()
        if (row["state"] != expected or not row["current"] or now < approval.confirmed_at
                or (not recheck and now >= row["sync_until"])):
            receipt = receipt.model_copy(update=dict(state="sync_unknown", reason="状态已改变，请人工核对。"))
        encoded = receipt.model_dump_json()
        db.execute("UPDATE draft_attempts SET receipt=? WHERE intent=?", (encoded, approval.intent_id))
        # A definitive failure before draft creation permits only a fresh, deliberate approval.
        if receipt.state == "blocked":
            db.execute("DELETE FROM draft_intents WHERE job=? AND rev=?", (approval.job_id, approval.revision))
        db.execute("UPDATE jobs SET state=?, receipt=? WHERE id=?",
                   ("ready" if receipt.state == "blocked" else receipt.state, encoded, approval.job_id))
    return receipt


def sync_draft(approval: Approval, bundle: Bundle, client, *, recheck=False) -> Receipt:
    service, job, rev = client.service, approval.job_id, approval.revision
    jobs = service.jobs
    media_id = None

    def receipt(state, reason):
        return Receipt(account_alias=approval.issue.account_alias, revision=rev, route=approval.route,
                       media_id=media_id, state=state, reason=reason)

    def verify():
        if bundle != service.verify(approval, route=client.route, account_id=client.account_id, recheck=recheck):
            raise PermissionError

    try:
        if client.route != approval.route or client.account_id != approval.account_id:
            raise PermissionError
        claim = _claim(jobs, approval, recheck)
    except Exception:
        return receipt("blocked", "确认或账号无效，未启动传输。")
    if isinstance(claim, Receipt):
        return claim
    if claim is None:
        return receipt("sync_unknown", "前次任务已有记录，不会重发。")
    if recheck:
        media_id = claim
    uncertain = recheck
    reason = "请检查当前版本、授权和账号。"
    try:
        verify()
        compact = service.controller._draft(job, rev)["article"]["style_version"] == "compact"
        reason = "请检查标题、摘要、署名、图片和正文限制。"
        doc, images = prepare(service.controller.preview(job, rev), compact)
        reason = "请核对账号、凭据及网络。"
        verify()
        client.connect(approval, verify, recheck=recheck)
        reason = "请核对素材、账号、授权和版本。"
        assets = [_asset(client, image, i == 0, verify, recheck=recheck) for i, image in enumerate(images)]
        article = _article(doc, compact, assets[0], assets[1:])
        if not recheck:
            verify()
            uncertain = True
            try:
                media_id = _media_id(client.add(article))
            except _Rejected:
                uncertain = False
                raise
            with jobs._tx() as db:
                db.execute("UPDATE draft_attempts SET media_id=? WHERE intent=?", (media_id, approval.intent_id))
        verify()
        filtered = audit(article, client.get(media_id))
        verify()
        outcome = receipt("saved_draft", "图文已核对。平台过滤了部分样式，请预览。" if filtered else "已回读核对图文。")
    except Exception as exc:
        if uncertain:
            outcome = receipt("sync_unknown", "草稿回执待核对，不会自动重试。请核对草稿箱。")
        else:
            outcome = receipt("blocked", "草稿处理失败。" + (str(exc) if isinstance(exc, _Rejected) else reason))
    finally:
        if isinstance(client, OfficialDrafts):
            client._token = None
    try:
        return _finish(jobs, approval, outcome, recheck=recheck)
    except Exception:
        return receipt("sync_unknown", "本机回执未能核验，不会重发。")


def history(jobs):
    """Owner settings only. Never recover, render or return an executable intent."""
    with jobs._tx(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='draft_attempts'").fetchone():
            return []
        rows = db.execute("""SELECT j.id,j.issue,j.rev,j.state,i.approval,a.media_id
                           FROM jobs j JOIN draft_intents i ON i.job=j.id AND i.rev=j.rev
                           LEFT JOIN draft_attempts a ON a.job=j.id AND a.rev=j.rev AND a.approval=i.approval
                           WHERE j.account=? AND j.state IN ('saved_draft','sync_unknown','syncing')
                           ORDER BY i.rowid DESC""", (jobs.account_alias,))
        result = []
        for row in rows:
            approval = Approval.model_validate_json(row["approval"])
            if (approval.issue.account_alias != jobs.account_alias or approval.issue.model_dump_json() != row["issue"]
                    or approval.job_id != row["id"] or approval.revision != row["rev"]):
                raise PermissionError
            result.append(dict(day=approval.issue.issue_day, revision=approval.revision, route=approval.route,
                               account_alias=jobs.account_alias, account_id=approval.account_id,
                               media_id=_media_id(row["media_id"]) if row["media_id"] else None,
                               state=row["state"] if row["state"] != "syncing" else "sync_unknown"))
        return result


def status(jobs, view, *, owner):
    """Owner sees the exact destination and local receipt. A fence sees neither identifiers nor grants."""
    with jobs._tx(write=False) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='draft_attempts'").fetchone():
            return {}
        active = db.execute("SELECT approval FROM draft_intents WHERE job=? AND rev=?",
                            (view.job_id, view.revision)).fetchone()
        attempt = db.execute("""SELECT * FROM draft_attempts WHERE job=? AND rev=?
                                ORDER BY rowid DESC LIMIT 1""", (view.job_id, view.revision)).fetchone()
    if not active and not attempt:
        return {}
    approval = Approval.model_validate_json((active or attempt)["approval"])
    if attempt and attempt["intent"] != approval.intent_id:
        attempt = None
    saved = Receipt.model_validate_json(attempt["receipt"]) if attempt and attempt["receipt"] else None
    media_id = attempt and attempt["media_id"]
    if view.state == "saved_draft":
        message = "已存草稿箱，未发表。" + (saved.reason if saved else "")
    elif view.state == "sync_unknown":
        message = "草稿回执待核对，不会自动重试。请核对草稿箱。"
    elif view.state == "syncing":
        message = "正在传输并核对草稿。"
    elif view.state == "ready" and saved and saved.state == "blocked":
        message = saved.reason + "未建稿，排查后请重新确认。"
    else:
        return {}
    prefix = "本机模拟 · 未上传微信 · " if approval.route == "mock" else "微信公众号 · "
    if owner:
        prefix += f"{approval.issue.account_alias}（{approval.account_id}） · "
        if media_id:
            message += " 编号 " + _media_id(media_id)
    return dict(reason=prefix + message, route=approval.route, pending=owner and view.state == "syncing",
                recheck=bool(owner and media_id and view.state == "sync_unknown"))


def launch(root, approval, *, recheck=False):
    """Detach delivery from the short-lived host RPC. Never put the approval on argv."""
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR") if k in os.environ}
    env["QUANTPACT_DAILY_ROOT"] = str(root)
    op = "recheck" if recheck else "deliver"
    process = subprocess.Popen([sys.executable, "-I", "-m", "quantpact.wechat_drafts", op],
                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=env, start_new_session=True)
    with process.stdin as pipe:
        pipe.write(approval.model_dump_json().encode())
    if recheck:
        # A read-only, explicit owner lookup. The host has a 60 s deadline.
        process.wait(timeout=40)


def _worker(op):
    if op not in ("deliver", "recheck"):
        raise ValueError
    logging.disable(logging.CRITICAL)
    approval = Approval.model_validate_json(sys.stdin.buffer.read(65536))
    service = DailyApproval(local_controller(root=daily_root(), account_alias=approval.issue.account_alias))
    client = MockDrafts if approval.route == "mock" else OfficialDrafts
    bundle = service._bundle(approval.job_id, approval.revision)
    sync_draft(approval, bundle, client(service, approval.account_id), recheck=op == "recheck")


def configure(root):
    """Interactive local installation only. Never a host command or a model tool."""
    from getpass import GetPassWarning, getpass
    import warnings
    from .daily_policy import WechatAccount
    from .daily_policy import ACCOUNT_SERVICE, OperatorSettings
    from .local_io import _write_json, refresh_lock
    from .model_settings import vault
    from .research_datasets import private_dir

    if not sys.stdin.isatty() or private_dir(root).stat().st_uid != os.getuid():
        raise PermissionError
    active = root / "wechat-draft.json"
    mock = root / "mock-draft.json"

    def check():
        settings = OperatorSettings(root).read()
        if (settings["mode"] != "live" or settings["paused"] or mock.exists() or mock.is_symlink()
                or active.is_symlink()):
            raise PermissionError

    check()
    alias = input("已安装的每日图文本机账号别名 ").strip()
    appid = input("微信公众号 AppID（公开标识） ").strip()
    account = WechatAccount(account_alias=alias, account_id=appid, allow_draft_upload=True)
    if alias == "synthetic" or input(
            f"将启用 {alias} 的微信草稿通道并替换该别名的本机凭据。每篇仍需确认。请再次输入 {appid} ") != appid:
        raise PermissionError
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        secret = getpass("AppSecret（输入隐藏） ")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", secret):
        raise ValueError
    with refresh_lock(root):
        check()
        vault().set_password(ACCOUNT_SERVICE, alias, json.dumps(dict(appid=appid, secret=secret)))
        _write_json(active, account.model_dump())


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["configure"]:
            configure(daily_root())
            print("已绑定微信公众号，尚未联网。每篇均须另行核对许可和确认。")
        elif len(sys.argv) == 2:
            _worker(sys.argv[1])
        else:
            raise ValueError
    except Exception:
        sys.exit("操作未完成。请检查本机私有目录、正式模式、账号和钥匙串。模拟账号与微信账号不能同时配置。")
