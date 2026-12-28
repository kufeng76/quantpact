"""One-use author review for a frozen daily edition, outside the conversation.

Only the authenticated owner dialog requests a challenge. A single, explicitly configured
destination is required. No credential access or delivery here.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import secrets
from typing import Literal

from pydantic import Field, TypeAdapter

from .common import checksum
from .daily_article import READER_ACTIONS
from .daily_policy import MockAccount, WechatAccount as WechatAccount, allowed, draft_account
from .daily_types import Bundle, DailyModel, Digest, Id, IssueKey
from .local_io import refresh_lock


_DECLARATIONS = (
    "已核对期号、事实截止日期、统计范围和各项分母。",
    "已核对标题、数字、图表、数据来源和作者观点。",
    "已检查正文、署名、封面、内图和图注中的隐私。",
    "已另行核实读者稿许可，以及数值、统计、图表、文字对外使用的依据。",
    "已核实指定账号的草稿许可。本次仅模拟存稿，不授权实际上传、群发或发表。",
)


def _declarations(account):
    if isinstance(account, MockAccount):
        return _DECLARATIONS
    return (*_DECLARATIONS[:-1], "已核实指定账号的草稿许可。仅授权本次实际上传封面、内图和图文到微信素材及草稿箱，允许核对回执，不授权群发或发表。")


class Approval(DailyModel):
    intent_id: Digest
    route: Literal["mock", "wechat"]
    account_id: Id
    issue: IssueKey
    job_id: Id
    revision: int = Field(ge=1)
    content_hash: Digest
    binding: Digest
    declarations: tuple[str, ...]
    confirmed_at: float


def _generation(path):
    # Atomic settings replacement invalidates the review even on revoke + restore.
    stat = path.stat()
    return (stat.st_dev, stat.st_ino, stat.st_ctime_ns)


class DailyApproval:
    def __init__(self, controller):
        if controller.synthetic or not controller.jobs.market_root:
            raise PermissionError
        self.controller = controller
        self.jobs = controller.jobs
        self.policy = controller.policy

    def _binding(self, issue, job_id, revision, content_hash):
        account, path, route = draft_account(self.policy.root, issue.account_alias)
        if issue != self.controller.precheck():
            raise PermissionError
        binding = checksum([route, account.model_dump(), _generation(path), _declarations(account),
                            _generation(self.policy.root / "operator.json"),
                            issue.model_dump(), job_id, revision, content_hash])
        return account, binding, route

    def _require_grants(self, issue):
        # Check after the expensive publication and ledger reads, still under the settings lock.
        for action in ("local_research", *READER_ACTIONS, "account_draft"):
            if not allowed(self.policy, action, issue, datetime.now(timezone.utc)):
                raise PermissionError

    def _bundle(self, job_id, revision):
        edition = self.controller._required(job_id, revision, "edition")
        if edition["findings"] or not edition.get("bundle"):
            raise PermissionError
        bundle = Bundle.model_validate_json(json.dumps(edition["bundle"]))
        if bundle.revision != revision:
            raise PermissionError
        return bundle

    def offer(self, job_id, revision):
        """Called only alongside the verified full owner preview, never by a fence."""
        bundle = self._bundle(job_id, revision)
        event = secrets.token_hex(32)
        with refresh_lock(self.policy.root), self.jobs._tx() as db:
            row = self.jobs._row(db, job_id)
            self.jobs._expect(row, "ready", revision)
            issue = IssueKey.model_validate_json(row["issue"])
            account, binding, route = self._binding(issue, job_id, revision, bundle.content_hash)
            self._require_grants(issue)
            now = self.jobs.clock()
            db.execute("DELETE FROM draft_reviews WHERE expires<=?", (now,))
            db.execute("INSERT INTO draft_reviews VALUES(?,?,?,?,?)",
                       (checksum(event), job_id, binding, now, now+600))
        return dict(view_event=event, account_alias=account.account_alias, account_id=account.account_id,
                    content_hash=bundle.content_hash, declarations=_declarations(account), route=route)

    def confirm(self, view_event, account_alias, job_id, revision, content_hash) -> Approval:
        event = TypeAdapter(Digest).validate_python(view_event)
        if account_alias != self.policy.account_alias or type(revision) is not int:
            raise PermissionError
        bundle = self._bundle(job_id, revision)
        if bundle.content_hash != content_hash:
            raise PermissionError
        # Re-render and compare every frozen file before admitting the intent.
        self.controller.preview(job_id, revision)
        with refresh_lock(self.policy.root), refresh_lock(self.jobs.market_root), self.jobs._tx() as db:
            row = self.jobs._row(db, job_id)
            self.jobs._expect(row, "ready", revision)
            issue = IssueKey.model_validate_json(row["issue"])
            account, binding, route = self._binding(issue, job_id, revision, content_hash)
            now = self.jobs.clock()
            if not db.execute("""SELECT 1 FROM draft_reviews
                                 WHERE event=? AND job=? AND binding=? AND created<=? AND expires>?""",
                              (checksum(event), job_id, binding, now, now)).fetchone():
                raise PermissionError
            approval = Approval(intent_id=secrets.token_hex(32), route=route, account_id=account.account_id,
                                issue=issue, job_id=job_id, revision=revision, content_hash=content_hash,
                                binding=binding, declarations=_declarations(account), confirmed_at=now)
            self._require_grants(issue)
            self.jobs._start_sync(db, row, revision, content_hash, 300)
            db.execute("DELETE FROM draft_reviews WHERE job=?", (job_id,))
            db.execute("INSERT INTO draft_intents VALUES(?,?,?)", (job_id, revision, approval.model_dump_json()))
            return approval

    def pending(self, job_id, revision, *, recheck=False) -> Approval:
        """Private connector lookup. The returned approval alone cannot authorize I/O."""
        with self.jobs._tx(write=False) as db:
            row = self.jobs._row(db, job_id)
            self.jobs._expect(row, "sync_unknown" if recheck else "syncing", revision)
            record = db.execute("SELECT approval FROM draft_intents WHERE job=? AND rev=?",
                                (job_id, revision)).fetchone()
            if not record or (not recheck and row["sync_until"] <= self.jobs.clock()):
                raise PermissionError
            approval = Approval.model_validate_json(record[0])
            if approval.content_hash != row["sync_hash"] or approval.issue != IssueKey.model_validate_json(row["issue"]):
                raise PermissionError
            return approval

    def verify(self, approval: Approval, *, route, account_id, recheck=False) -> Bundle:
        """Check before each connector write. A mock approval can never authorize a real client."""
        with self.handoff(approval, route=route, account_id=account_id, recheck=recheck) as bundle:
            return bundle

    @contextmanager
    def handoff(self, approval, *, route, account_id, recheck=False):
        """Re-render before locking. Fence changes from the final check through dispatch."""
        if approval.route != route or approval.account_id != account_id:
            raise PermissionError
        job, rev = approval.job_id, approval.revision
        self.controller.preview(job, rev)
        bundle = self._bundle(job, rev)
        with refresh_lock(self.policy.root), refresh_lock(self.jobs.market_root):
            account, binding, current_route = self._binding(approval.issue, job, rev, bundle.content_hash)
            if (route != current_route or account.account_id != account_id or binding != approval.binding
                    or approval.content_hash != bundle.content_hash):
                raise PermissionError
            pending = self.pending(job, rev, recheck=True) if recheck else self.pending(job, rev)
            if approval != pending:
                raise PermissionError
            self.require_current(approval, recheck=recheck)
            yield bundle

    def require_current(self, approval, *, recheck):
        """Under the handoff locks, check wall-clock expiry again after DNS and TLS."""
        with self.jobs._tx(write=False) as db:
            row = self.jobs._row(db, approval.job_id)
            self.jobs._expect(row, "sync_unknown" if recheck else "syncing", approval.revision, verify_batch=False)
            self._require_grants(approval.issue)
            now = self.jobs.clock()
            if (now < approval.confirmed_at or (not recheck and now >= row["sync_until"])
                    or row["sync_hash"] != approval.content_hash):
                raise PermissionError
