"""Private, transactional job ledger. Construct one store per trusted account context."""
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from . import daily_research_links
from .daily_types import IssueKey, JobView
from .research_api import ResearchError, get_data_status
from .research_datasets import private_dir


class JobError(ResearchError):
    pass


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _slot(issue):
    return _json([issue.account_alias, issue.column, issue.issue_day, issue.edition])


_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS owners(account TEXT PRIMARY KEY, operator TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, account TEXT NOT NULL, slot TEXT NOT NULL, issue TEXT NOT NULL UNIQUE,
        current INTEGER NOT NULL, state TEXT NOT NULL, rev INTEGER NOT NULL, resume TEXT,
        sync_until REAL, sync_hash TEXT, receipt TEXT)""",
    """CREATE TABLE IF NOT EXISTS draft_reviews(
        event TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(id), binding TEXT NOT NULL,
        created REAL NOT NULL, expires REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS draft_intents(
        job TEXT NOT NULL REFERENCES jobs(id), rev INTEGER NOT NULL, approval TEXT NOT NULL,
        PRIMARY KEY(job, rev))""",
    """CREATE TABLE IF NOT EXISTS draft_attempts(
        intent TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(id), rev INTEGER NOT NULL,
        approval TEXT NOT NULL, media_id TEXT, receipt TEXT)""",
    """CREATE TABLE IF NOT EXISTS draft_assets(
        route TEXT, account_id TEXT, cover INTEGER, digest TEXT, remote TEXT NOT NULL,
        PRIMARY KEY(route,account_id,cover,digest))""",
    """CREATE TABLE IF NOT EXISTS mock_drafts(
        media_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, article TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS daily_events(
        account TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL,
        PRIMARY KEY(account, day, kind))""",
    """CREATE TABLE IF NOT EXISTS research_cleanup(
        job TEXT PRIMARY KEY REFERENCES jobs(id), reason TEXT)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS current_issue ON jobs(slot) WHERE current=1",
    """CREATE TABLE IF NOT EXISTS steps(
        job TEXT NOT NULL REFERENCES jobs(id), rev INTEGER NOT NULL, request TEXT NOT NULL,
        stage TEXT NOT NULL, input TEXT NOT NULL, input_hash TEXT NOT NULL, seconds INTEGER NOT NULL,
        model TEXT, token TEXT, expires REAL, output TEXT, output_hash TEXT,
        PRIMARY KEY(job, rev, request))""",
    """CREATE TABLE IF NOT EXISTS author_feedback(
        job TEXT NOT NULL REFERENCES jobs(id), rev INTEGER NOT NULL, week TEXT NOT NULL,
        recipe TEXT NOT NULL, operation TEXT NOT NULL, rating TEXT NOT NULL, reason TEXT, seconds INTEGER,
        PRIMARY KEY(job, rev))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS one_lease ON steps(job) WHERE token IS NOT NULL",
)

_EVENTS = {
    ("waiting", "start"): "researching",
    ("researching", "composed_input"): "composing",
    ("composing", "check"): "checking",
    ("checking", "verified"): "ready",
    ("checking", "repair"): "composing",
    ("composing", "repair"): "composing",
    ("ready", "revise"): "composing",
}
_WORK = {"waiting", "researching", "composing", "checking", "ready"}
_PROGRESS = dict(waiting=0, researching=15, composing=40, checking=70, ready=90,
                 syncing=95, sync_unknown=95, saved_draft=100)
_REASONS = dict(blocked="数据或前置条件尚未就绪", paused="已暂停", stale="数据批次已替换",
                private_only="仅供私人查看", sync_unknown="草稿回执待核对", cancelled="已取消")


@dataclass(frozen=True)
class Step:
    job_id: str
    revision: int
    request: str
    token: str | None
    cached: bool = False
    output: object = None


def _checked_output(step):
    """Both replay paths must verify the same output and critique pair binding."""
    raw = step["output"]
    if raw is None:
        return None
    if _digest(raw) != step["output_hash"]:
        raise JobError("RESULT_CHANGED")
    output = json.loads(raw)
    if step["request"] == "critique" and isinstance(output, dict):
        edits = output.get("edits")
        if isinstance(edits, dict) and _json(edits.get("pairs")) != _json(output.get("pairs")):
            raise JobError("RESULT_CHANGED")
    return output


def _view(row):
    state = row["state"]
    actions = tuple(event for (source, event) in _EVENTS if source == state)
    if state in {"blocked", "paused"}:
        actions = ("resume",)
    return JobView(job_id=row["id"], revision=row["rev"], state=state, next_actions=actions,
                   progress=_PROGRESS.get(state, 0), reason=_REASONS.get(state))


def local_job_view(root: Path, account_alias: str, *, job_id=None, issue=None) -> JobView:
    """Read an existing OS-owned job. No migration, binding, recovery or grant cleanup."""
    path = private_dir(root) / "jobs.sqlite3"
    if path.is_symlink() or not path.is_file() or (job_id is None) == (issue is None):
        raise PermissionError
    query = """SELECT id, rev, state FROM jobs JOIN owners USING(account)
               WHERE account=? AND operator=? AND """
    if issue is not None:
        query += "current=1 AND issue=?"
        key = issue.model_dump_json()
    else:
        query += "id=?"
        key = job_id
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(query, (account_alias, f"uid:{os.getuid()}", key)).fetchone()
        if row is None:
            raise PermissionError
        return _view(row)


class DailyJobs:
    def __init__(self, root: Path, account_alias: str, *, operator_id: str | None = None,
                 clock=time.time, market_root: Path | None = None, read_only=False):
        self._account_alias = account_alias
        if operator_id is not None and (not isinstance(operator_id, str) or not operator_id.strip()):
            raise JobError("INVALID_OPERATOR")
        local_operator = f"uid:{os.getuid()}"
        operator = local_operator if operator_id is None else f"host:{operator_id}"
        self.clock = clock
        self.market_root = market_root
        self.read_only = read_only
        if not read_only:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
        private_dir(root)
        self.path = root / "jobs.sqlite3"
        if self.path.is_symlink():
            raise JobError("LEDGER_DENIED")
        if read_only:
            with self._tx(write=False) as db:
                owner = db.execute("SELECT operator FROM owners WHERE account=?", (account_alias,)).fetchone()
                if not owner or owner[0] != operator:
                    raise JobError("OPERATOR_MISMATCH")
            return
        with self._tx(settle_jobs=None) as db:
            for statement in _SCHEMA:
                db.execute(statement)
            owner = db.execute("SELECT operator FROM owners WHERE account=?", (account_alias,)).fetchone()
            if owner is None:
                # Earlier single-user ledgers belonged to the local OS user.
                existing = db.execute("SELECT 1 FROM jobs WHERE account=? LIMIT 1", (account_alias,)).fetchone()
                bound = local_operator if existing else operator
                db.execute("INSERT INTO owners VALUES(?,?)", (account_alias, bound))
            else:
                bound = owner[0]
            if bound != operator:
                raise JobError("OPERATOR_MISMATCH")

    @property
    def account_alias(self):
        return self._account_alias

    @contextmanager
    def _tx(self, *, write=True, settle_jobs=()):
        if self.read_only:
            if write or settle_jobs != ():
                raise PermissionError
            db = sqlite3.connect(self.path.absolute().as_uri() + "?mode=ro", uri=True, isolation_level=None)
        else:
            db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
            if self.market_root is not None and (settle_jobs is None or settle_jobs):
                self._settle_research(db, settle_jobs)
        except sqlite3.Error as error:
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                raise JobError("DISK_FULL") from None
            raise
        finally:
            db.close()  # Rolls back any uncommitted transaction.

    def _settle_research(self, db, job_ids):
        # Reopen scans unfinished associations. Normal transitions only settle their own jobs.
        if job_ids is None:
            # Import links from older ledgers or an attachment interrupted before commit.
            try:
                records = daily_research_links.links(self.market_root)
            except (ResearchError, OSError, ValueError):
                records = {}
            db.executemany("""INSERT OR IGNORE INTO research_cleanup(job)
                              SELECT id FROM jobs WHERE id=? AND account=?""",
                           ((job, self.account_alias) for job, link in records.items() if not link["settled"]))
            job_ids = [row[0] for row in db.execute("""SELECT job FROM research_cleanup
                       JOIN jobs ON jobs.id=job WHERE account=?""", (self.account_alias,))]
        for job in job_ids:
            row = db.execute("""SELECT state FROM jobs JOIN research_cleanup ON job=id
                                WHERE id=? AND account=?""", (job, self.account_alias)).fetchone()
            if not row or row["state"] in {"waiting", "researching", "paused", "blocked"}:
                continue
            try:
                daily_research_links.settle(self.market_root, job)
            except (ResearchError, OSError, ValueError) as exc:
                if isinstance(exc, ResearchError) and exc.code == "RESEARCH_BUSY":
                    continue
                reason = ("研究证据待留存，请核对本机存储" if isinstance(exc, OSError)
                          else "研究证据待留存，请核对研究记录")
                db.execute("UPDATE research_cleanup SET reason=? WHERE job=?", (reason, job))
            else:
                db.execute("DELETE FROM research_cleanup WHERE job=?", (job,))

    def attach_research(self, job_id, run_id, *, assign_to_job=False):
        """Native operator operation. Exclusivity requires explicit assignment of an unused grant."""
        if self.market_root is None or type(assign_to_job) is not bool:
            raise JobError("RESEARCH_REQUIRED")
        with self._tx() as db:
            row = self._row(db, job_id)
            self._expect(row, "researching", row["rev"])
            daily_research_links.attach(self.market_root, job_id, IssueKey.model_validate_json(row["issue"]),
                                        run_id, assign_to_job=assign_to_job)
            db.execute("INSERT OR IGNORE INTO research_cleanup(job) VALUES(?)", (job_id,))

    def _row(self, db, job_id):
        row = db.execute("SELECT * FROM jobs WHERE id=? AND account=?", (job_id, self.account_alias)).fetchone()
        if row is None:
            raise JobError("JOB_NOT_FOUND")
        return row

    def _account(self, issue):
        if issue.account_alias != self.account_alias:
            raise JobError("JOB_NOT_FOUND")

    def record_event(self, day, kind):
        """One local receipt per date, across wake, restart and concurrent hosts."""
        with self._tx() as db:
            return bool(db.execute("INSERT OR IGNORE INTO daily_events VALUES(?,?,?)",
                                   (self.account_alias, day, kind)).rowcount)

    def expire_pending(self, today):
        """Mark missed issue days, including notices that never got a batch.
        Never infer a pending issue from an older observation or touch a lease.
        """
        with self._tx() as db:
            db.execute("""WITH heads AS (
                              SELECT json_extract(issue,'$.issue_day') day, state
                              FROM jobs WHERE account=? AND current=1
                          ), pending AS (
                              SELECT day FROM heads
                              WHERE state IN ('waiting','researching','composing','checking','blocked')
                              UNION
                              SELECT day FROM daily_events
                              WHERE account=? AND kind IN ('waiting','missing')
                              AND day NOT IN (SELECT day FROM heads)
                          )
                          INSERT OR IGNORE INTO daily_events(account,day,kind)
                          SELECT ?,day,'expired' FROM pending WHERE day<?""",
                       (self.account_alias, self.account_alias, self.account_alias, today))

    def has_event(self, day, kind):
        with self._tx(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_events'").fetchone():
                return False
            return db.execute("SELECT 1 FROM daily_events WHERE account=? AND day=? AND kind=?",
                              (self.account_alias, day, kind)).fetchone() is not None

    def current_issue(self, issue: IssueKey) -> IssueKey | None:
        self._account(issue)
        with self._tx(write=False) as db:
            row = db.execute("SELECT issue FROM jobs WHERE slot=? AND current=1", (_slot(issue),)).fetchone()
            return IssueKey.model_validate_json(row[0]) if row else None

    def ensure_job(self, issue: IssueKey, *, previous_digest=None, unattended=False) -> JobView:
        self._account(issue)
        key = issue.model_dump_json()
        slot = _slot(issue)
        superseded = []
        with self._tx(settle_jobs=superseded) as db:
            known = db.execute("SELECT * FROM jobs WHERE issue=?", (key,)).fetchone()
            if known:
                return _view(known)
            head = db.execute("SELECT * FROM jobs WHERE slot=? AND current=1", (slot,)).fetchone()
            current = True
            if head:
                if unattended and head["state"] in {"cancelled", "syncing", "sync_unknown", "saved_draft"}:
                    return _view(head)
                previous = IssueKey.model_validate_json(head["issue"])
                current = issue.as_of >= previous.as_of
                if current:
                    needs_predecessor = previous_digest is not None or issue.as_of == previous.as_of
                    if needs_predecessor and previous_digest != previous.batch_digest:
                        raise JobError("BATCH_CHANGED")
                    superseded.append(head["id"])
                    state = head["state"]
                    if state == "syncing":
                        state = "sync_unknown"
                    elif state not in {"saved_draft", "sync_unknown", "cancelled"}:
                        state = "stale"
                    db.execute("UPDATE jobs SET current=0, state=? WHERE id=?", (state, head["id"]))
                    db.execute("UPDATE steps SET token=NULL WHERE job=?", (head["id"],))
            if current:
                self._verify_batch(issue)
            job_id = uuid4().hex
            db.execute("""INSERT INTO jobs(id, account, slot, issue, current, state, rev)
                          VALUES(?,?,?,?,?,?,1)""", (job_id, self.account_alias, slot, key, current,
                                                     "waiting" if current else "stale"))
            return _view(self._row(db, job_id))

    def view(self, job_id) -> JobView:
        with self._tx(write=False) as db:
            view = _view(self._row(db, job_id))
            error = db.execute("SELECT reason FROM research_cleanup WHERE job=? AND reason IS NOT NULL", (job_id,)).fetchone()
            if error:
                reason = "。".join(filter(None, (view.reason, error["reason"])))
                return view.model_copy(update={"reason": reason})
            return view

    def issue_for(self, job_id) -> IssueKey:
        with self._tx(write=False) as db:
            return IssueKey.model_validate_json(self._row(db, job_id)["issue"])

    def _expect(self, row, state, revision, *, verify_batch=True):
        if row["rev"] != revision or row["state"] != state or not row["current"]:
            raise JobError("STATE_CHANGED")

        if verify_batch:
            self._verify_batch(IssueKey.model_validate_json(row["issue"]))

    def _verify_batch(self, issue):
        if self.market_root is not None:
            status = get_data_status(self.market_root)
            if status["batch_digest"] is None:
                raise JobError("NO_DATA")
            if issue.batch_digest != status["batch_digest"] or issue.as_of not in status["result"]["dates"]:
                raise JobError("BATCH_CHANGED")

    def _transition(self, db, row, event):
        state = row["state"]
        resume = row["resume"]
        if event == "cancel" and state in _WORK | {"blocked", "paused", "private_only"}:
            # A completed edition can depend on earlier research or repairs.
            # Keep that immutable prefix. Fence every lease, retaining charges.
            db.execute("UPDATE steps SET token=NULL WHERE job=?", (row["id"],))
            db.execute("""UPDATE steps SET input='null', output=NULL, output_hash=NULL WHERE job=? AND rev>(
                        SELECT coalesce(max(rev),0) FROM steps
                        WHERE job=? AND request='edition' AND output IS NOT NULL)""", (row["id"], row["id"]))
            target = "cancelled"
        elif event in {"pause", "block", "private"} and state in _WORK:
            resume, target = state, {"pause": "paused", "block": "blocked", "private": "private_only"}[event]
        elif event == "resume" and state in {"paused", "blocked"}:
            target, resume = resume, None
        else:
            target = _EVENTS.get((state, event))
        if not target:
            raise JobError("INVALID_TRANSITION")
        if state == "ready":
            # Resuming a paused or blocked version cannot reactivate an earlier click.
            db.execute("DELETE FROM draft_reviews WHERE job=?", (row["id"],))
        db.execute("UPDATE jobs SET state=?, rev=rev+?, resume=? WHERE id=?",
                   (target, int(event in {"repair", "revise"}), resume, row["id"]))
        return _view(self._row(db, row["id"]))

    def advance(self, job_id, expected_state, revision, event) -> JobView:
        with self._tx(settle_jobs=(job_id,)) as db:
            row = self._row(db, job_id)
            self._expect(row, expected_state, revision, verify_batch=event not in {"cancel", "pause", "block", "private"})
            if event != "cancel" and db.execute("SELECT 1 FROM steps WHERE job=? AND token IS NOT NULL",
                                                (job_id,)).fetchone():
                raise JobError("BUSY")
            return self._transition(db, row, event)

    @staticmethod
    def _usage(db, slot):
        return db.execute("""SELECT count(*) FILTER (WHERE seconds>0), coalesce(sum(seconds),0),
                             count(*) FILTER (WHERE model IN ('outline','copy','critique')
                                              AND request NOT IN ('facts','reading','empty_timeout')),
                             count(*) FILTER (WHERE model='repair') FROM steps
                             JOIN jobs ON jobs.id=steps.job WHERE jobs.slot=?""", (slot,)).fetchone()

    @staticmethod
    def _study(record, *, initial=False):
        article = record.get("article") if isinstance(record, dict) else None
        if not isinstance(article, dict) or article.get("schema_id") != "column29":
            return False
        blocks = article.get("blocks")
        if (isinstance(blocks, list) and len(blocks) == 3 and all(isinstance(b, dict)
                and isinstance(b.get("text"), str) for b in blocks)):
            from .daily_variants import masks, token, ROLES, SCOPED
            try:
                keys = masks(line[2:-2] for b in blocks for line in b["text"].splitlines()
                             if line.startswith("{{") and line.endswith("}}"))
            except ValueError:
                return False
            if (keys is None or initial) and any(SCOPED in b["text"] for b in blocks):
                return False
            if keys is not None:
                if initial and any(keys.values()):
                    return False
                return all(b.get("block_id") == k and "{{" + token(k, keys[k]) + "}}" in b["text"].splitlines()
                           for b, k in zip(blocks, ROLES, strict=True))
        markers = {"{{finding:study_plan_observation}}", "{{finding:study_plan_revised_observation}}",
                   "{{finding:study_observation}}", "{{finding:study_revised_observation}}"}
        return bool(isinstance(blocks, list) and blocks and isinstance(blocks[0], dict)
                    and isinstance(blocks[0].get("text"), str)
                    and markers.intersection(blocks[0]["text"].splitlines()))

    @classmethod
    def _limits(cls, db, slot):
        # Never derive an increase from a request, unvalidated working copy or manual edit.
        rows = db.execute("""SELECT output,output_hash FROM steps JOIN jobs ON jobs.id=steps.job
                             WHERE jobs.slot=? AND request IN ('copy','repair') AND model=request
                             AND stage='composing' AND output IS NOT NULL AND token IS NULL""", (slot,))
        study = False
        for raw, digest in rows:
            if _digest(raw) != digest:
                raise JobError("RESULT_CHANGED")
            study |= cls._study(json.loads(raw), initial=True)
        return (5, 5) if study else (3, 2)

    @staticmethod
    def _writer_left(db, slot):
        count, = db.execute("""SELECT count(*) FROM steps JOIN jobs ON jobs.id=steps.job
                               WHERE jobs.slot=? AND model='repair' AND request!='edit'""", (slot,)).fetchone()
        return max(0, 2-count)

    def writer_repairs_left(self, job_id):
        with self._tx(write=False) as db:
            slot = self._row(db, job_id)["slot"]
            left = self._limits(db, slot)[1] - self._usage(db, slot)[3]
            return max(0, min(left, self._writer_left(db, slot)))

    def limits(self, job_id):
        with self._tx(write=False) as db:
            return self._limits(db, self._row(db, job_id)["slot"])

    @classmethod
    def _can_redraft(cls, db, row, redraft):
        """An extended chain must start with this job's first successfully composed study."""
        history = list(db.execute("""SELECT request,rev,model,output,output_hash FROM steps WHERE job=?
                                   AND (request IN ('edition','edit','critique','copy','repair')
                                   OR request='research' AND rev>1) ORDER BY rowid""", (row["id"],)))
        if any(step["request"] in ("edition", "research") for step in history):
            return False
        if not cls._study(redraft):
            if any(step["request"] in ("copy", "repair") and step["output"]
                   and cls._study(json.loads(step["output"])) for step in history):
                return False
            return not any(step["request"] == "edit" or step["request"] == "critique" and step["rev"] != row["rev"]
                           for step in history)
        if (redraft.get("op") != "redraft" or type(redraft.get("source")) is not int
                or redraft["source"] != row["rev"] or redraft.get("request_critique") is not True):
            return False
        count = sum(step["request"] == "critique" for step in history)
        first = row["rev"] - count + 1
        if not 1 <= count <= 3 or not 1 <= first <= 3:
            return False
        expected = [("copy", 1, "copy")] + [("repair", r, "repair") for r in range(2, first+1)]
        for r in range(first, row["rev"]+1):
            if r > first:
                expected.append(("edit", r, "repair"))
            expected.append(("critique", r, "critique"))
        if [tuple(step)[:3] for step in history] != expected:
            return False
        for name, rev, _, raw, digest in history:
            if raw is None or _digest(raw) != digest:
                raise JobError("RESULT_CHANGED")
            record = json.loads(raw)
            if name == "critique":
                if not (record.get("critique") or {}).get("objections"):
                    return False
            elif rev >= first:
                if not cls._study(record, initial=name != "edit") or record.get("request_critique") is not True:
                    return False
            elif cls._study(record):
                return False
        return True

    def usage(self, job_id):
        with self._tx(write=False) as db:
            return tuple(self._usage(db, self._row(db, job_id)["slot"]))[:2]

    def _check_budget(self, db, slot, request, expected_state, payload, model_stage, research_seconds):
        """Only new work consumes a slot's research, model or repair budget."""
        calls, seconds, model, repairs = self._usage(db, slot)
        model_limit, repair_limit = self._limits(db, slot)
        if request == "empty_timeout":
            raise JobError("INVALID_STEP")
        if request == "facts":
            used, = db.execute("""SELECT count(*) FROM steps JOIN jobs ON jobs.id=steps.job
                                 WHERE jobs.slot=? AND request='facts'""", (slot,)).fetchone()
            if (model_stage != "critique" or expected_state != "checking" or
                    model_limit != 5 or used >= 4 or not isinstance(payload, dict) or payload.get("desk") != "facts"):
                raise JobError("BUDGET_EXHAUSTED")
        if model_stage == "repair" and repairs >= 2 and not self._writer_left(db, slot):
            raise JobError("BUDGET_EXHAUSTED")
        if (research_seconds and (calls >= 10 or seconds + research_seconds > 300) or
                model_stage == "repair" and repairs >= repair_limit or
                model_stage in ("outline", "copy", "critique") and model >= model_limit):
            raise JobError("BUDGET_EXHAUSTED")

    def claim(self, job_id, expected_state, revision, request, payload, *, lease_seconds=60,
              research_seconds=0, model_stage=None) -> Step:
        """Reserve before dispatch. Reclaim expired pure local work using the same request."""
        if (type(lease_seconds) is not int or not 1 <= lease_seconds <= 300 or
                type(research_seconds) is not int or not 0 <= research_seconds <= 60 or
                model_stage not in (None, "outline", "copy", "critique", "repair") or
                type(request) is not str or not 1 <= len(request) <= 96 or request == "reading" or request == "edit" and model_stage):
            raise JobError("INVALID_STEP")
        raw = _json(payload)
        digest = _digest(raw)
        with self._tx() as db:
            row = self._row(db, job_id)
            if not row["current"] or row["rev"] != revision or row["state"] in {"cancelled", "stale"}:
                raise JobError("STATE_CHANGED")
            key = (job_id, revision, request)
            step = db.execute("SELECT * FROM steps WHERE job=? AND rev=? AND request=?", key).fetchone()
            if step:
                if (step["stage"], step["input"], step["input_hash"], step["seconds"], step["model"]) != (
                        expected_state, raw, digest, research_seconds, model_stage):
                    raise JobError("REQUEST_CHANGED")
                if step["token"] is None and step["output"] is None:
                    raise JobError("STEP_UNKNOWN")
                if step["output"] is not None:
                    self._expect(row, row["state"], revision)
                    return Step(*key, token=None, cached=True, output=_checked_output(step))
            self._expect(row, expected_state, revision)
            if expected_state not in {"researching", "composing", "checking"}:
                raise JobError("INVALID_TRANSITION")
            now = self.clock()
            active = db.execute("SELECT * FROM steps WHERE job=? AND token IS NOT NULL", (job_id,)).fetchone()
            if active:
                if active["expires"] > now or active["request"] != request:
                    raise JobError("BUSY")
                if research_seconds or model_stage:
                    raise JobError("STEP_UNKNOWN")
            token = uuid4().hex
            if step:
                db.execute("UPDATE steps SET token=?, expires=? WHERE job=? AND rev=? AND request=?",
                           (token, now + lease_seconds, *key))
            else:
                self._check_budget(db, row["slot"], request, expected_state, payload, model_stage, research_seconds)
                db.execute("""INSERT INTO steps(job,rev,request,stage,input,input_hash,seconds,model,token,expires)
                              VALUES(?,?,?,?,?,?,?,?,?,?)""", (*key, expected_state, raw, digest, research_seconds,
                                                               model_stage, token, now + lease_seconds))
            return Step(*key, token=token)

    def previous_article(self, day, column):
        """Latest readable issue for the bound account, never a superseded job."""
        with self._tx(write=False) as db:
            row = db.execute("""SELECT * FROM jobs WHERE account=? AND current=1
                             AND state IN ('ready','private_only','saved_draft','sync_unknown')
                             AND json_extract(issue,'$.column')=? AND json_extract(issue,'$.issue_day')<?
                             ORDER BY json_extract(issue,'$.issue_day') DESC LIMIT 1""",
                             (self.account_alias, column, day)).fetchone()
            return _view(row) if row else None

    def prior_articles(self, issue):
        """Current heads with a completed edition, oldest first and restricted to the column."""
        self._account(issue)
        with self._tx(write=False) as db:
            rows = db.execute("""SELECT id, issue FROM jobs WHERE account=? AND current=1
                                 AND state IN ('ready','private_only','syncing','saved_draft','sync_unknown')
                                 ORDER BY rowid""", (issue.account_alias,))
            previous = [(IssueKey.model_validate_json(row["issue"]), row["id"]) for row in rows]
            return [job for prior, job in sorted(previous, key=lambda pair: pair[0].issue_day)
                    if prior.column == issue.column and prior.issue_day < issue.issue_day]

    def budget(self, job_id):
        """Remaining reservations across every revision and batch for this issue."""
        with self._tx(write=False) as db:
            slot = self._row(db, job_id)["slot"]
            calls, seconds, model, repairs = self._usage(db, slot)
            model_limit, repair_limit = self._limits(db, slot)
            return dict(research_left=10-calls, seconds_left=300-seconds,
                        model_left=max(0, model_limit-model), repairs_left=max(0, repair_limit-repairs))

    def checkpoint(self, job_id, revision, request):
        """Trusted local recovery only. Never serialize lease tokens or stored inputs to a client."""
        with self._tx(write=False) as db:
            self._row(db, job_id)
            key = (job_id, revision, request)
            row = db.execute("SELECT * FROM steps WHERE job=? AND rev=? AND request=?", key).fetchone()
            if not row or (row["token"] is None and row["output"] is None):
                return None
            if _digest(row["input"]) != row["input_hash"]:
                raise JobError("REQUEST_CHANGED")
            step = Step(*key, token=row["token"], cached=row["output"] is not None, output=_checked_output(row))
            return step, json.loads(row["input"])

    def pending(self, job_id) -> dict | None:
        """Trusted scheduler checkpoint for rediscovering an interrupted local step."""
        with self._tx(write=False) as db:
            row = self._row(db, job_id)
            step = db.execute("SELECT * FROM steps WHERE job=? AND token IS NOT NULL", (job_id,)).fetchone()
            if not step:
                return None
            if _digest(step["input"]) != step["input_hash"]:
                raise JobError("REQUEST_CHANGED")
            return dict(expected_state=step["stage"], revision=row["rev"], request=step["request"],
                        payload=json.loads(step["input"]), research_seconds=step["seconds"], model_stage=step["model"])

    def defer_reading(self, lease: Step, output):
        """Retain a charged editor response before reserving the separate revision call."""
        raw = _json(output)
        with self._tx(settle_jobs=(lease.job_id,)) as db:
            row = self._row(db, lease.job_id)
            self._expect(row, "checking", lease.revision)
            count, = db.execute("""SELECT count(*) FROM steps JOIN jobs ON jobs.id=steps.job
                                   WHERE jobs.slot=? AND request='reading'""", (row["slot"],)).fetchone()
            if count >= 3 or lease.request != "critique":
                raise JobError("INVALID_TRANSITION")
            changed = db.execute("""UPDATE steps SET token=NULL, request='reading', output=?, output_hash=?
                                    WHERE job=? AND rev=? AND request='critique' AND model='critique'
                                    AND stage='checking' AND token=? AND expires>?
                                    AND json_extract(input,'$.desk')='editor'
                                    AND json_extract(input,'$.protocol')=5
                                    AND json_extract(input,'$.editable')=json_extract(input,'$.digest')""",
                                 (raw, _digest(raw), lease.job_id, lease.revision, lease.token, self.clock())).rowcount
            if not changed:
                raise JobError("LEASE_LOST")

    def retire_empty_timeout(self, lease: Step):
        """One charged, positively identified empty stream per issue, across jobs and revisions."""
        with self._tx(settle_jobs=(lease.job_id,)) as db:
            row = self._row(db, lease.job_id)
            self._expect(row, "checking", lease.revision)
            if lease.request not in ("facts", "critique") or db.execute(
                    """SELECT 1 FROM steps JOIN jobs ON jobs.id=steps.job
                       WHERE jobs.slot=? AND request='empty_timeout'""", (row["slot"],)).fetchone():
                return False
            raw = _json(dict(failure="empty_timeout", request=lease.request))
            changed = db.execute("""UPDATE steps SET token=NULL, request='empty_timeout', output=?, output_hash=?
                                    WHERE job=? AND rev=? AND request=? AND model='critique'
                                    AND token=? AND expires>?""",
                                 (raw, _digest(raw), lease.job_id, lease.revision, lease.request,
                                  lease.token, self.clock())).rowcount
            if not changed:
                raise JobError("LEASE_LOST")
            return True

    def complete(self, lease: Step, output, event=None, *, redraft=None) -> JobView:
        raw = _json(output)
        with self._tx(settle_jobs=(lease.job_id,)) as db:
            row = self._row(db, lease.job_id)
            step = db.execute("SELECT * FROM steps WHERE job=? AND rev=? AND request=?",
                              (lease.job_id, lease.revision, lease.request)).fetchone()
            if not step or not lease.token or step["token"] != lease.token or step["expires"] <= self.clock():
                raise JobError("LEASE_LOST")
            self._expect(row, step["stage"], lease.revision)
            db.execute("UPDATE steps SET token=NULL, output=?, output_hash=? WHERE job=? AND rev=? AND request=?",
                       (raw, _digest(raw), lease.job_id, lease.revision, lease.request))
            if redraft is not None:
                if (event or step["request"] != "critique" or step["model"] != "critique"
                        or step["stage"] != "checking" or not output["critique"]["objections"]):
                    raise JobError("INVALID_TRANSITION")
                # The dissent and charged revision commit together. No unreviewed opening
                # on reconnect, and no new revision if either shared quota has run out.
                _, _, model, repairs = self._usage(db, row["slot"])
                model_limit, repair_limit = self._limits(db, row["slot"])
                if (model >= model_limit or repairs >= repair_limit
                        or not self._can_redraft(db, row, redraft)):
                    return _view(row)
                raw = _json(redraft)
                db.execute("""INSERT INTO steps(job,rev,request,stage,input,input_hash,seconds,model,output,output_hash)
                              VALUES(?,?,'edit','checking','{}',?,0,'repair',?,?)""",
                           (lease.job_id, lease.revision+1, _digest("{}"), raw, _digest(raw)))
                db.execute("UPDATE jobs SET rev=rev+1 WHERE id=?", (lease.job_id,))
                return _view(self._row(db, lease.job_id))
            return self._transition(db, row, event) if event else _view(row)

    def revisions(self, job_id, request, through):
        with self._tx(write=False) as db:
            self._row(db, job_id)
            return [row[0] for row in db.execute(
                """SELECT rev FROM steps WHERE job=? AND request=? AND rev<=?
                   AND output IS NOT NULL ORDER BY rev DESC""", (job_id, request, through))]

    def fail_edition(self, lease):
        """Release exactly one failed local renderer. Keep earlier editions readable."""
        with self._tx() as db:
            row = self._row(db, lease.job_id)
            deleted = db.execute("""DELETE FROM steps WHERE job=? AND rev=? AND token=?
                                    AND stage='checking' AND request='edition' AND model IS NULL AND seconds=0""",
                                 (lease.job_id, lease.revision, lease.token))
            if deleted.rowcount != 1:
                raise JobError("LEASE_LOST")
            self._expect(row, "checking", lease.revision, verify_batch=False)
            if not db.execute("""SELECT 1 FROM steps WHERE job=? AND rev<? AND request='edition'
                                 AND output IS NOT NULL""", (lease.job_id, lease.revision)).fetchone():
                # A durable local failure is neither an edition nor a paid step.
                raw = _json({"failed": True})
                db.execute("""INSERT OR IGNORE INTO steps(
                               job,rev,request,stage,input,input_hash,seconds,output,output_hash)
                               VALUES(?,?,'first_render_failed','checking','{}',?,0,?,?)""",
                           (lease.job_id, lease.revision, _digest("{}"), raw, _digest(raw)))
            return self._transition(db, row, "block")

    def can_restore(self, job_id, revision):
        """Read-only counterpart to the atomic lease check in fork."""
        with self._tx(write=False) as db:
            row = self._row(db, job_id)
            active = db.execute("""SELECT request, expires, model, seconds, rev FROM steps
                                   WHERE job=? AND token IS NOT NULL""", (job_id,)).fetchone()
            return row["rev"] == revision and (not active or (
                active["rev"] == revision and active["request"] == "edition" and active["model"] is None
                and not active["seconds"] and active["expires"] <= self.clock()))

    @staticmethod
    def _discard_expired_topic(db, job_id, revision, now):
        db.execute("""DELETE FROM steps WHERE job=? AND rev=? AND request='topic' AND token IS NOT NULL
                      AND model IS NULL AND seconds=0 AND expires<=?""", (job_id, revision, now))

    def reserve_topic(self, job_id, state, revision, topic_id, *, accept_private=False):
        """Reserve the base edition before any ranking, computation or independent verification."""
        with self._tx() as db:
            row = self._row(db, job_id)
            self._expect(row, state, revision)
            if state not in {"ready", "private_only"}:
                raise JobError("STATE_CHANGED")
            now = self.clock()
            self._discard_expired_topic(db, job_id, revision, now)
            if db.execute("SELECT 1 FROM steps WHERE job=? AND token IS NOT NULL", (job_id,)).fetchone():
                raise JobError("BUSY")
            used = self._usage(db, row["slot"])[2]
            limit, _ = self._limits(db, row["slot"])
            if used >= limit:
                raise JobError("BUDGET_EXHAUSTED")
            if used == limit-1 and accept_private is not True:
                raise JobError("PRIVATE_CONSENT_REQUIRED")
            raw = _json(dict(topic=topic_id))
            token = uuid4().hex
            db.execute("""INSERT INTO steps(job,rev,request,stage,input,input_hash,seconds,token,expires)
                          VALUES(?,?,'topic',?,?,?,0,?,?)""",
                       (job_id, revision, state, raw, _digest(raw), token, now+300))
            return Step(job_id, revision, "topic", token)

    def release_topic(self, lease):
        with self._tx() as db:
            self._row(db, lease.job_id)
            db.execute("DELETE FROM steps WHERE job=? AND rev=? AND request='topic' AND token=?",
                       (lease.job_id, lease.revision, lease.token))

    def fork(self, job_id, state, base_revision, *, research=None, edit=None, lease=None):
        """Atomically install a new question or a locally validated draft. Never copy a verdict."""
        with self._tx() as db:
            row = self._row(db, job_id)
            self._expect(row, state, base_revision)
            restore = edit and edit["op"] == "restore"
            if state not in {"ready", "private_only"} and not (restore and state in {"composing", "blocked", "checking"}):
                raise JobError("STATE_CHANGED")
            now = self.clock()
            if not edit:
                topic = _json(dict(topic=research["evidence"]["topic"]["id"]))
                if not lease or not db.execute("""DELETE FROM steps WHERE job=? AND rev=? AND request='topic'
                        AND input=? AND token=? AND expires>?""", (job_id, base_revision, topic, lease.token, now)).rowcount:
                    raise JobError("LEASE_LOST")
            else:
                self._discard_expired_topic(db, job_id, base_revision, now)
            if restore:
                db.execute("""DELETE FROM steps WHERE job=? AND rev=? AND request='edition' AND stage='checking'
                             AND token IS NOT NULL AND model IS NULL AND seconds=0 AND expires<=?""",
                           (job_id, base_revision, now))
            if db.execute("SELECT 1 FROM steps WHERE job=? AND token IS NOT NULL", (job_id,)).fetchone():
                raise JobError("BUSY")
            if (not edit or edit["request_critique"]) and self._usage(db, row["slot"])[2] >= self._limits(db, row["slot"])[0]:
                raise JobError("BUDGET_EXHAUSTED")
            target = "checking" if edit else "composing"
            db.execute("UPDATE jobs SET rev=rev+1, state=?, resume=NULL WHERE id=?", (target, job_id))
            for name, record in (("research", research), ("edit", edit)):
                if record is None:
                    continue
                raw = _json(record)
                db.execute("""INSERT INTO steps(job,rev,request,stage,input,input_hash,seconds,output,output_hash)
                              VALUES(?,?,?,?,'{}',?,0,?,?)""",
                           (job_id, base_revision+1, name, state, _digest("{}"), raw, _digest(raw)))
            return _view(self._row(db, job_id))

    def record_feedback(self, job_id, revision, week, recipe, operation, feedback):
        with self._tx() as db:
            row = self._row(db, job_id)
            self._expect(row, row["state"], revision)
            if row["state"] not in {"ready", "private_only", "saved_draft"}:
                raise JobError("STATE_CHANGED")
            db.execute("""INSERT OR REPLACE INTO author_feedback VALUES(?,?,?,?,?,?,?,?)""",
                       (job_id, revision, week, recipe, operation, feedback.rating, feedback.reason, feedback.seconds))

    def weekly_feedback(self, week):
        with self._tx(write=False) as db:
            # Older ledgers opened by a read-only preview must not be migrated here.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='author_feedback'").fetchone():
                return []
            return db.execute("""SELECT f.rating, f.reason, f.seconds FROM author_feedback AS f
                                 JOIN jobs ON f.job=jobs.id WHERE week=? AND account=?""",
                              (week, self.account_alias)).fetchall()

    def draft_label(self, job_id, revision):
        """A display label only. Keep account, media and approval identifiers private."""
        with self._tx(write=False) as db:
            self._row(db, job_id)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='draft_intents'").fetchone():
                record = db.execute("SELECT approval FROM draft_intents WHERE job=? AND rev=?",
                                    (job_id, revision)).fetchone()
                if record:
                    return {"mock": "本机模拟草稿，未上传微信", "wechat": "微信草稿回执，未发表"}.get(
                        json.loads(record[0]).get("route"), "请核对本机草稿回执")
        return "请核对本机草稿回执"

    def begin_sync(self, job_id, revision, content_hash, authorize: Callable, *, lease_seconds=60):
        """Legacy, editionless jobs only. Frozen editions require an atomic author intent."""
        if (not isinstance(content_hash, str) or len(content_hash) != 64 or
                any(c not in "0123456789abcdef" for c in content_hash) or
                type(lease_seconds) is not int or not 1 <= lease_seconds <= 300):
            raise JobError("INVALID_SYNC")
        with self._tx() as db:
            row = self._row(db, job_id)
            self._expect(row, "ready", revision)
            if (self.market_root is not None or db.execute(
                    "SELECT 1 FROM steps WHERE job=? AND request='edition'", (job_id,)).fetchone()
                    or authorize(job_id, revision, IssueKey.model_validate_json(row["issue"]), content_hash) is not True):
                raise JobError("APPROVAL_REQUIRED")
            return self._start_sync(db, row, revision, content_hash, lease_seconds)

    def _start_sync(self, db, row, revision, content_hash, lease_seconds):
        job_id = row["id"]
        self._discard_expired_topic(db, job_id, revision, self.clock())
        if db.execute("SELECT 1 FROM steps WHERE job=? AND token IS NOT NULL", (job_id,)).fetchone():
            raise JobError("BUSY")
        if db.execute("SELECT 1 FROM jobs WHERE slot=? AND state IN ('syncing','sync_unknown')",
                      (row["slot"],)).fetchone():
            raise JobError("SYNC_UNKNOWN")
        # An earlier edition cannot be substituted even if a connector reuses its valid approval.
        edition = db.execute("""SELECT output, output_hash FROM steps
                                WHERE job=? AND rev=? AND request='edition'""", (job_id, revision)).fetchone()
        if edition and (not edition["output"] or _digest(edition["output"]) != edition["output_hash"]
                        or json.loads(edition["output"]).get("bundle", {}).get("content_hash") != content_hash):
            raise JobError("APPROVAL_REQUIRED")
        db.execute("UPDATE jobs SET state='syncing', sync_until=?, sync_hash=? WHERE id=?",
                   (self.clock() + lease_seconds, content_hash, job_id))
        return _view(self._row(db, job_id))

    def recover(self, job_id):
        """Fence ambiguous draft writes persistently. Never dispatch during recovery."""
        if self.read_only:
            return self.view(job_id)
        with self._tx(settle_jobs=(job_id,)) as db:
            row = self._row(db, job_id)
            expired = db.execute("""SELECT request, model, rev, seconds FROM steps WHERE job=? AND token IS NOT NULL
                                  AND expires<=? AND (seconds>0 OR model IS NOT NULL)""",
                                 (job_id, self.clock())).fetchone()
            if expired:
                if (row["state"] == "checking" and row["rev"] == expired["rev"] and not expired["seconds"]
                        and expired["model"] == "critique" and expired["request"] in ("facts", "critique")):
                    # A missing critique never invalidates a valid copy. Fence the response
                    # and record a negative outcome atomically, keeping the model charge.
                    raw = _json(dict(critique=None, expired=True))
                    db.execute("""UPDATE steps SET token=NULL, output=?, output_hash=?
                                  WHERE job=? AND rev=? AND request=?""",
                               (raw, _digest(raw), job_id, row["rev"], expired["request"]))
                    return _view(row)
                db.execute("UPDATE steps SET token=NULL WHERE job=? AND token IS NOT NULL", (job_id,))
                return self._transition(db, row, "block")
            if row["state"] == "syncing" and row["sync_until"] <= self.clock():
                db.execute("UPDATE jobs SET state='sync_unknown' WHERE id=?", (job_id,))
            return _view(self._row(db, job_id))

    def record_receipt(self, job_id, revision, content_hash, receipt, verify: Callable):
        """Legacy editionless jobs only. The daily connector records its own audited receipts."""
        with self._tx() as db:
            row = self._row(db, job_id)
            if (self.market_root is not None or
                    db.execute("SELECT 1 FROM draft_intents WHERE job=?", (job_id,)).fetchone() or
                    row["state"] not in {"syncing", "sync_unknown"} or row["rev"] != revision or
                    row["sync_hash"] != content_hash or not isinstance(receipt, str) or not receipt or
                    verify(job_id, revision, IssueKey.model_validate_json(row["issue"]), content_hash, receipt) is not True):
                raise JobError("RECEIPT_UNVERIFIED")
            db.execute("UPDATE jobs SET state='saved_draft', receipt=? WHERE id=?", (receipt, job_id))
            return _view(self._row(db, job_id))


def ensure_job(root: Path, issue: IssueKey, *, previous_digest=None, operator_id=None,
               market_root: Path | None = None) -> JobView:
    """Production callers must supply the trusted published market root for batch validation."""
    store = DailyJobs(root, issue.account_alias, operator_id=operator_id, market_root=market_root)
    return store.ensure_job(issue, previous_digest=previous_digest)
