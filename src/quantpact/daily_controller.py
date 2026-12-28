"""Trusted local daily workflow. No model transport, credential handling or publication."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from typing import get_origin

from pydantic import TypeAdapter

from . import daily_composition as writing
from . import daily_article, daily_render, daily_topics
from .daily_events import previous_article, published_issue
from .common import ZONE, checksum
from .daily_check import recheck
from .daily_evidence import bind
from .daily_images import draw_assets
from .daily_jobs import DailyJobs, JobError
from .daily_policy import DailyPolicy, _effective_settings, allowed, allowed_account
from .daily_recipes import compute, research
from .daily_types import Article29, Bundle, Evidence, IssueKey
from .daily_versions import DailyVersions, _edition_outline


def _rehearsal(day):
    """Twelve explicitly fictional observations. No operator paths or permissions."""
    days = {}
    for i in range(12):
        cash = [15, 15, 8, 10, 10, 10, 10] if i == 11 else [10, 10, 10, 10, 10, 10, 10 + (10-i) % 3]
        days[str(day - timedelta(days=11-i))] = {
            f"600{n:03}.SH": ["10", "10", str(value * 100000)] for n, value in enumerate(cash)}
    data = dict(source="tushare.daily", days=days, empty=[])
    data["digest"] = checksum(data)
    issue = IssueKey(account_alias="synthetic", column="合成演练", issue_day=str(day), edition="daily",
                     as_of=str(day), batch_digest=data["digest"])
    return issue, data


def _json(model, data):
    return model.model_validate_json(json.dumps(data, ensure_ascii=False, allow_nan=False))


def _repair_scope(previous, first):
    """One allowlist for the requested skeleton and the submitted replacements."""
    scope = {}
    for field, spec in writing.prose_schema(first["working"]).model_fields.items():
        current = {e.get("paragraph") for e in previous["feedback"] if e["field"] == field}
        if not current:
            continue
        if not isinstance(previous["working"].get(field), list) or get_origin(spec.annotation) is not tuple:
            scope[field] = None
            continue
        original = {e.get("paragraph") for e in first["feedback"] if e["field"] == field}
        indices = current - {None}
        if original and None not in original:
            indices = indices & original if indices else original
            if not indices:
                continue
        scope[field] = indices or None
    return scope


def _patch(previous, payload, first):
    changes = payload.get("changes")
    if payload.keys() != {"changes"} or not isinstance(changes, dict) or not changes:
        raise JobError("PATCH_DENIED")
    old = previous["working"]
    patch = dict(changes)
    scope = _repair_scope(previous, first)
    for field, value in changes.items():
        if field not in scope:
            raise JobError("PATCH_DENIED")
        indices = scope[field]
        if indices is not None:
            before = old[field]
            if isinstance(value, dict):
                if not value or not value.keys() <= {str(i) for i in indices}:
                    raise JobError("PATCH_DENIED")
                # Tuple schema errors may identify trailing slots absent from the draft.
                patch[field] = [value.get(str(i+1), before[i] if i < len(before) else None)
                                for i in range(max(len(before), max(indices)))]
            elif (not isinstance(value, list) or len(value) < len(before)
                  or any(value[i] != v and i+1 not in indices for i, v in enumerate(before))):
                raise JobError("PATCH_DENIED")
        try:
            annotation = writing.prose_schema(old).model_fields[field].rebuild_annotation()
            TypeAdapter(annotation).validate_json(json.dumps(patch[field], allow_nan=False), strict=True)
        except (ValueError, TypeError):
            raise JobError("PATCH_DENIED") from None
    return old | patch


def _request_id(step):
    # Useful across reconnects without revealing the executor's lease capability.
    return checksum(["submit", step.job_id, step.revision, step.request, step.token])[:32]


def preview_fence(job_id, revision):
    ref = dict(job_id=job_id, revision=revision)
    return "```quantpact-daily\n" + json.dumps(ref, separators=(",", ":")) + "\n```"


def daily_root():
    return Path(os.getenv("QUANTPACT_DAILY_ROOT", Path.home() / ".local/share/quantpact/daily"))


class DailyController(DailyVersions):
    def __init__(self, policy, *, synthetic, operator_id=None, market_root=None, read_only=False):
        self.policy = policy
        self.synthetic = synthetic
        if (type(synthetic) is not bool or synthetic != (policy.account_alias == "synthetic")
                or synthetic != (market_root is None) or not policy.account_alias):
            raise PermissionError
        self.jobs = DailyJobs(policy.root, policy.account_alias, operator_id=operator_id,
                              market_root=market_root, read_only=read_only)

    def _settings(self):
        settings = _effective_settings(self.policy.root)
        if settings.paused or (settings.mode == "rehearsal") != self.synthetic:
            raise PermissionError
        if not self.synthetic and not allowed_account(self.policy, "local_research", datetime.now(timezone.utc)):
            raise PermissionError
        return settings

    def precheck(self):
        self._settings()
        if self.synthetic:
            return _rehearsal(datetime.now(ZONE).date())[0]
        return published_issue(self.policy, self.jobs.market_root)

    def _current(self, job_id, revision, *, history=False):
        self._settings()
        view = self.jobs.recover(job_id)
        if view.revision != revision or view.state == "stale" or (view.state == "cancelled" and not history):
            raise JobError("STATE_CHANGED")
        if not self.synthetic and self.jobs.issue_for(job_id) != self.precheck():
            raise JobError("BATCH_CHANGED")
        return view

    def _result(self, job_id, revision, request):
        saved = self.jobs.checkpoint(job_id, revision, request)
        if saved and saved[0].cached:
            return saved[0].output
        if request == "critique" and not saved:
            facts = self._result(job_id, revision, "facts")
            if facts and "payload" not in facts:
                return facts

    def _required(self, job_id, revision, request):
        result = self._result(job_id, revision, request)
        if not result:
            raise JobError("STEP_UNKNOWN")
        return result

    def _evidence(self, job_id, revision=None):
        origin = self._origin(job_id, revision or self.jobs.view(job_id).revision)
        evidence = _json(Evidence, self._required(job_id, origin, "research")["evidence"])
        if evidence.issue != self.jobs.issue_for(job_id):
            raise JobError("BATCH_CHANGED")
        return evidence

    def _research(self, job_id, issue, *, choice=1):
        if self.synthetic:
            actual, data = _rehearsal(datetime.now(ZONE).date())
            if actual != issue:
                raise JobError("BATCH_CHANGED")
            ranking = daily_topics._rank_records(data, issue, (), {})
        else:
            closed = issue.edition != "daily"
            gap = (datetime.fromisoformat(issue.issue_day) - datetime.fromisoformat(issue.as_of)).days
            snapshot = daily_topics.TopicSnapshot(self.jobs.market_root, issue, self.policy,
                                                   "closed" if closed else "open", long_closure=gap > 2)
            prior = self.jobs.prior_articles(issue)
            history = [daily_topics.HistoryEntry(**self._required(
                job, self._origin(job, self.jobs.view(job).revision), "research")["history"])
                       for job in (prior if snapshot.long_closure else prior[-10:])]
            ranking = daily_topics.rank_with_audit(snapshot, history, {})
        audit = asdict(ranking) | {"topics": [t.model_dump(mode="json") for t in ranking.topics]}
        if choice > len(ranking.topics):
            return dict(audit=audit, reason="无合格选题，请等待完整行情或下期数据")
        topic = ranking.topics[choice - 1]
        primary, independent = ((compute(issue, topic, data, study=True), recheck(issue, topic, data, study=True))
                                if self.synthetic else research(snapshot, topic, study=True))
        evidence = bind(issue, topic, primary, independent)
        try:
            outline = writing.editorial_outline(evidence)
        except ValueError:
            return dict(audit=audit, reason="选题的证据或图位不足，请在本机复查")
        return dict(evidence=evidence.model_dump(mode="json"), outline=outline.model_dump(mode="json"),
                    history=asdict(ranking.history_entries[topic.recipe]), audit=audit)

    def open(self, *, expected_issue=None):
        issue = self.precheck()
        if expected_issue is not None and issue != expected_issue:
            raise JobError("BATCH_CHANGED")
        head = self.jobs.current_issue(issue)
        view = self.jobs.ensure_job(issue, previous_digest=head.batch_digest if head else None)
        job = view.job_id
        if view.state == "checking":
            view = self.jobs.recover(job)
        try:
            retry_render = (view.state == "blocked" and expected_issue is None
                            and self._result(job, view.revision, "first_render_failed") is not None)
            if retry_render:
                view = self.jobs.advance(job, "blocked", view.revision, "resume")
            if view.state == "waiting":
                view = self.jobs.advance(job, "waiting", 1, "start")
            if view.state == "researching":
                lease = self.jobs.claim(job, "researching", 1, "research", {}, lease_seconds=300)
                if not lease.cached:
                    record = self._research(job, issue)
                    self._current(job, 1)
                    event = "block" if "reason" in record else "composed_input"
                    self.jobs.complete(lease, record, event)
            elif view.state == "checking":
                self._finish(job, view.revision, manual=retry_render)
        except JobError as exc:
            if exc.code not in {"BUSY", "STATE_CHANGED"}:
                raise
        return self.status(job)

    def status(self, job_id):
        view = self.jobs.recover(job_id)
        info = view.model_dump(mode="json")
        rev = view.revision
        action = stage = None
        budget = self.jobs.budget(job_id)
        if view.state in {"waiting", "researching"}:
            action = "daily_open"
        elif view.state == "composing":
            action = "daily_evidence"
            stage = self._stage(job_id, rev)
            if stage == "repair":
                info["feedback"] = self._draft(job_id, rev-1)["feedback"]
        elif view.state == "blocked":
            research_result = self._result(job_id, 1, "research")
            if research_result and "reason" in research_result:
                info.update(reason=research_result["reason"])
            last = self._result(job_id, rev, self._stage(job_id, rev))
            if self._result(job_id, rev, "first_render_failed"):
                info.update(stage="checking", reason="首版制图或保存失败，工作稿已保留。请检查本机存储与授权，"
                           "发送「今天的稿子」重试本机制图，不会重新派工。")
            elif self._result(job_id, rev, "edit") or last and last.get("article"):
                info.update(stage="checking", reason="本版制图或保存未完成，旧稿已保留。可恢复上版后重新编辑。")
            elif last and last.get("feedback"):
                reason = "问题不在允许修复的范围内" if self.jobs.writer_repairs_left(job_id) else "定向修复额度已用完"
                info.update(feedback=last["feedback"], reason=reason + "，保留工作稿供人工处理")
        elif view.state == "checking":
            action = "daily_open"
            draft = self._draft(job_id, rev)
            review = self._result(job_id, rev, "critique")
            if draft and draft.get("request_critique") and not review:
                stage, action = "critique", "host_critique"
            elif review and review.get("expired"):
                info.update(reason="独立审稿已超时，重新打开以生成本机人工核对稿。")
        elif view.state in {"private_only", "ready"}:
            action = "daily_view"
            edition = self._result(job_id, rev, "edition")
            if edition:
                info.update(progress=100, reason=edition["reason"], advice=edition["advice"])
        if stage:
            info["stage"] = stage
            pending = self.jobs.pending(job_id)
            if pending and pending["model_stage"] == stage:
                if not self.synthetic:
                    action = "daily_status"
                    info.update(reason="已派工，等待当前请求回执。")
            elif not (self.jobs.writer_repairs_left(job_id) if stage == "repair" else budget["model_left"]):
                action = "finish_private" if stage == "critique" else None
                info.update(reason="本期模型额度已用完，保留当前进度。")
        return info | dict(synthetic=self.synthetic, next=action, next_actions=[action] if action else [],
                           budget=budget)

    def _authorize_model(self, evidence, stage):
        self._settings()
        if not self.synthetic:
            actions = ("model_summary",) if stage == "copy" else ("model_summary", "model_copy")
            now = datetime.now(timezone.utc)
            if not all(allowed(self.policy, action, evidence.issue, now) for action in actions):
                raise PermissionError

    def _offer_edits(self, job_id, revision, draft, evidence):
        budget = self.jobs.budget(job_id)
        study = daily_article.is_study(_json(Article29, draft["article"]))
        again = study and draft.get("op") == "redraft"
        return (not self.synthetic and ("op" not in draft or again) and self._origin(job_id, revision) == 1
                and budget["repairs_left"] > 0 and budget["model_left"] >= 2
                and not self.jobs.revisions(job_id, "edition", revision)
                and (again or not self.jobs.revisions(job_id, "critique", revision))
                and all(allowed(self.policy, action, evidence.issue, datetime.now(timezone.utc))
                        for action in daily_article.READER_ACTIONS))

    def prepare(self, job_id, revision, *, critique=False):
        view = self._current(job_id, revision)
        if view.state != ("checking" if critique else "composing"):
            raise JobError("STATE_CHANGED")
        stage = "critique" if critique else self._stage(job_id, revision)
        evidence = self._evidence(job_id, revision)
        self._authorize_model(evidence, stage)
        binding = {"model": self.policy.model}
        if critique:
            draft = self._draft(job_id, revision)
            if not draft["request_critique"]:
                raise JobError("STATE_CHANGED")
            article = _json(Article29, draft["article"])
            _edition_outline(article, evidence)
            editable = self._offer_edits(job_id, revision, draft, evidence)
            material = self._review_material(article, evidence, draft, editable)
            if editable:
                binding["editable"] = material["copy_digest"]
        else:
            scope, feedback = None, ()
            if stage == "repair":
                previous = self._draft(job_id, revision-1)
                scope = _repair_scope(previous, self._required(job_id, self._origin(job_id, revision), "copy"))
                if not scope:
                    raise JobError("PATCH_DENIED")
                feedback = previous["feedback"]
            legacy = self._legacy_pair(job_id, revision, evidence)
            schema = writing.prose_schema(previous["working"]) if stage == "repair" else None
            column = not legacy and (schema is None or issubclass(schema, writing.Column))
            material = writing.writer_material(evidence, self.policy, synthetic=self.synthetic, column=column,
                                               repair_scope=scope, repair_feedback=feedback, prior_schema=schema,
                                               legacy_pair=legacy)
        request = stage
        if critique and material.get("study") and self.jobs.limits(job_id)[0] == 5:
            facts = self._result(job_id, revision, "facts")
            if facts and "payload" not in facts:
                raise JobError("STATE_CHANGED")
            if not facts:
                request = "facts"
            from .daily_checked_review import attach
            attach(material, evidence)
            reading = self._result(job_id, revision, "reading")
            if reading:
                material["casebook"] = reading["casebook"]
            desk = "ruling" if reading else "editor" if facts else "facts"
            binding.update(desk=desk, digest=material["copy_digest"], protocol=5)
        saved = self.jobs.checkpoint(job_id, revision, request)
        if saved:
            lease, _ = saved
            if lease.cached:
                raise JobError("STATE_CHANGED")
            if not self.synthetic:
                # A host dispatch may already be in flight; do not bill twice on reconnect.
                raise JobError("BUSY")
        else:
            lease = self.jobs.claim(job_id, view.state, revision, request, binding,
                                    model_stage=stage, lease_seconds=300)
        response = self.status(job_id)
        if response["state"] != view.state or response["revision"] != revision:
            raise JobError("STATE_CHANGED")
        self._authorize_model(evidence, stage)
        return response | dict(stage=stage, desk=binding.get("desk"), reason=None, request_id=_request_id(lease), material=material,
                               next="daily_submit", next_actions=["daily_submit"])

    def _redraft(self, lease, evidence, critique, edits, *, ruling=None):
        job_id, revision = lease.job_id, lease.revision
        original = self._draft(job_id, revision)
        prose = writing.parse_prose(original["prose"])
        words = self._settings().preferences.banned_words
        source = _json(Article29, original["article"])
        outline = writing.editorial_outline(evidence, source=source)
        before = writing.compose(evidence, outline, prose, banned_words=words, source=source)
        if before.model_dump(mode="json") != original["article"]:
            raise ValueError("稿件与原有写作字段不一致")
        # A reviewer may correct either side of a duplicate. Check the actual
        # amended article below before saving it or requesting another review.
        daily_article.check_edit_scope(outline, before, evidence, self.policy, critique)
        if ruling:
            from .daily_ruling import apply
            revised, before = apply(evidence, before, prose, *ruling)
        else:
            revised = writing.redraft(evidence, prose, critique, edits, source=before)
        self._check_originality(job_id, revision+1, revised)
        article = writing.compose(evidence, outline, revised, banned_words=words, source=before)
        daily_article.require_article(article, evidence, self.policy)
        digest = daily_article.copy_digest(article)
        if any(self._required(job_id, n, "critique")["critique"]["copy_digest"] == digest
               for n in self.jobs.revisions(job_id, "critique", revision-1)):
            raise ValueError("不能退回已否决的版本")
        if digest == critique.copy_digest:
            raise ValueError("稿件未变")
        self._current(job_id, revision)
        self._authorize_model(evidence, "repair")
        return dict(op="redraft", source=revision, article=article.model_dump(mode="json"),
                    prose=revised.model_dump(mode="json"), request_critique=True)

    @staticmethod
    def _changes(payload, record):
        changes = payload["edits"]
        if "pairs" in record:
            changes = dict(changes=changes, pairs=record["pairs"])
        return _json(writing.Edits, {"edits": changes})

    def _review_material(self, article, evidence, draft, editable):
        material = daily_article.critique_material(article, evidence, self.policy)
        if editable:
            prose = writing.parse_prose(draft["prose"])
            material.update(editable=writing.editable(evidence, prose, source=article),
                            slot_room=writing.slot_room(prose))
        return material

    def _read_desk(self, lease, binding, material, evidence, raw):
        """Bind the response to this copy and restore the editor's coverage for a ruling."""
        from . import daily_ruling, daily_sentence
        if binding["digest"] != material["copy_digest"]:
            raise daily_sentence.InvalidReview("digest")
        reading = self._result(lease.job_id, lease.revision, "reading")
        desk = "facts" if lease.request == "facts" else "ruling" if reading else "editor"
        if binding.get("protocol") != 5 or binding["desk"] != desk:
            raise daily_sentence.InvalidReview("protocol")
        from .daily_checked_review import attach
        attach(material, evidence)
        if reading:
            if reading["coverage"] != daily_sentence.markers(material, "editor"):
                raise daily_sentence.InvalidReview("editor_changed")
            return reading["editor"], reading["coverage"], reading
        return daily_ruling.decode(material, desk, raw), raw["reviewed"], None

    def _submit_critique(self, lease, evidence, binding, receipt, payload, *, failure=None):
        # Keep valid dissent even if its separate edit proposal is unusable.
        record = dict(receipt=receipt, critique=None)
        submitted = payload
        redraft = None
        edit_failure = None
        from . import daily_sentence, daily_ruling
        merged = reading = None
        diagnose_ruling = False
        raw = payload
        try:
            draft = self._draft(lease.job_id, lease.revision)
            original = _json(Article29, draft["article"])
            if daily_article.is_study(original):
                material = self._review_material(original, evidence, draft, "editable" in binding)
                material["series_count"] = {k:len(v) for k,v in material["plots"].items()}
                if binding.get("desk"):
                    submitted, record["coverage"], reading = self._read_desk(lease, binding, material, evidence, raw)
                    payload = submitted
                    if lease.request == "facts":
                        self.jobs.complete(lease, dict(receipt=receipt, payload=payload, coverage=record["coverage"]))
                        return self.status(lease.job_id)
                    facts = self._required(lease.job_id, lease.revision, "facts")
                    if facts.get("coverage") != daily_sentence.markers(material, "facts"):
                        raise daily_sentence.InvalidReview("facts_changed")
                    payload = daily_sentence.combine(material, facts["payload"], submitted)
                    merged = payload
                    if reading and (not merged["objections"] or "editable" not in binding):
                        raise daily_sentence.InvalidReview("casebook")
                payload = daily_sentence.expand(material, payload)
            fields = daily_article.Critique.model_fields.keys()
            verdict = {k: v for k, v in payload.items() if k in fields}
            critique = _json(daily_article.Critique, verdict)
            extras = payload.keys() - fields
            if critique.objections or not extras:
                record["critique"] = critique.model_dump(mode="json")
            if critique.objections and "pairs" in extras and extras <= {"pairs", "edits"}:
                edit_failure = "invalid_pairs"
                pairs = _json(daily_article.RepeatPairs, {"pairs": payload["pairs"]})
                pairs.check(original, evidence, critique)
                record.update(pairs.model_dump(mode="json"))
                extras = extras - {"pairs"}
            if critique.objections:
                if "editable" not in binding:
                    edit_failure = "not_offered"
                elif critique.copy_digest != binding["editable"]:
                    edit_failure = "digest_mismatch"
                elif merged:
                    edit_failure = "invalid_pairs"
                    plan = daily_ruling.casebook(material, facts["payload"], submitted)
                    if reading and (reading["casebook"] != plan or not plan["targets"]):
                        raise daily_sentence.InvalidReview("casebook")
                    if not reading and merged.get("edits"):
                        try:
                            edits = self._changes(payload, record)
                            redraft = self._redraft(lease, evidence, critique, edits)
                        except ValueError:
                            pass  # The two proposals cannot produce a valid revision together.
                        else:
                            record.update(edits.model_dump(mode="json"))
                    edit_failure = "protected"
                    if plan["targets"] and not reading and not redraft:
                        if plan["fixed"]:
                            from .daily_renew import renew
                            renew(evidence, original, daily_ruling.places(material, plan))
                        self.jobs.defer_reading(lease, dict(receipt=receipt, coverage=record["coverage"],
                                                           editor=submitted, casebook=plan))
                        return self.status(lease.job_id)
                    patches = []
                    if failure:
                        record["failure"] = failure
                        edit_failure = "dispatch"
                        raise ValueError
                    if reading:
                        edit_failure = "invalid_ruling"
                        patches = daily_ruling.decide(material | {"casebook": plan}, raw)
                        record["ruling_coverage"] = raw["reviewed"]
                        diagnose_ruling = "review_map" in material
                    if not redraft:
                        edit_failure = "invalid_redraft"
                        redraft = self._redraft(lease, evidence, critique, None, ruling=(material, plan, patches))
                        record["edits"] = dict(ruling=patches)
                        if "pairs" in record:
                            record["edits"]["pairs"] = record["pairs"]
                elif not extras:
                    edit_failure = "not_proposed"
                else:
                    edit_failure = "invalid_format"
                    if extras == {"edits"} and isinstance(payload["edits"], list):
                        edits = self._changes(payload, record)
                        edit_failure = "invalid_redraft"
                        redraft = self._redraft(lease, evidence, critique, edits)
                        record.update(edits.model_dump(mode="json"))
        except daily_sentence.InvalidReview as error:
            record["review_failure"] = error.code
        except writing.RejectedEdit as error:
            if diagnose_ruling and edit_failure == "invalid_redraft":
                record["redraft_check"] = dict(field=error.field, code=error.check)
        except writing.WriterError as error:
            if diagnose_ruling and edit_failure == "invalid_redraft" and error.feedback:
                item = error.feedback[0]
                field, code = item.get("field"), item.get("code")
                record["redraft_check"] = dict(
                    field=field if field in writing.Study.model_fields else "fields",
                    code=code if code in {"schema", "reference", "repeat", "meta", "number",
                                          "direction", "claim", "history", "unsafe"} else "composition")
        except ValueError:
            pass  # Missing or malformed review stays private. No second opinion on identical text.
        # Only keep the failed stage. Proposals and exception text may contain private copy.
        if redraft is None and edit_failure:
            record["edit_failure"] = edit_failure
        if binding.get("desk") in ("editor", "ruling") and (redraft or record["critique"] and not record["critique"]["objections"]):
            record["editor"] = submitted
        elif (binding.get("desk") == "editor" and record["critique"] and "audit" in submitted
              and raw is not submitted):
            record["editor_audit"] = submitted["audit"]
        result = self.jobs.complete(lease, record, redraft=redraft)
        if result.revision == lease.revision:
            self._finish(lease.job_id, lease.revision)
        return self.status(lease.job_id)

    def _response_step(self, job_id, revision, stage, request_id):
        if stage == "critique":
            facts = self.jobs.checkpoint(job_id, revision, "facts")
            if facts and not facts[0].cached and _request_id(facts[0]) == request_id:
                return facts
        return self.jobs.checkpoint(job_id, revision, stage)

    def submit(self, job_id, revision, stage, request_id, payload, *, isolated=False, request_critique=False):
        if stage not in {"copy", "repair", "critique"} or not isinstance(payload, dict):
            raise JobError("INVALID_ARGUMENTS")
        if stage == "critique" and (isolated is not True or self.synthetic):
            raise PermissionError
        if type(request_critique) is not bool or (request_critique and self.synthetic):
            raise JobError("INVALID_ARGUMENTS")
        self._settings()
        saved = self._response_step(job_id, revision, stage, request_id)
        if not saved:
            raise JobError("REQUEST_CHANGED")
        lease, binding = saved
        if binding["model"] != self.policy.model:
            raise PermissionError
        evidence = self._evidence(job_id, revision)
        self._authorize_model(evidence, stage)
        receipt = checksum([request_id, payload, request_critique])
        if lease.cached:
            if lease.output.get("receipt") != receipt:
                raise JobError("REQUEST_CHANGED")
            return self.status(job_id)
        view = self._current(job_id, revision)
        expected = "checking" if stage == "critique" else "composing"
        if view.state != expected or request_id != _request_id(lease):
            raise JobError("REQUEST_CHANGED")
        if stage == "critique":
            return self._submit_critique(lease, evidence, binding, receipt, payload)
        if stage == "copy" and not payload.keys() <= writing.prose_schema(payload).model_fields.keys():
            raise JobError("INVALID_ARGUMENTS")
        working = payload
        # Legacy clients still return three paragraphs. A response to the
        # two-slot contract that omits its cover must repair that slot only.
        if (stage == "copy" and "cover_line" not in payload
                and sum(isinstance(payload.get(k), list) and len(payload[k]) in (1, 2)
                        for k in ("observation", "comparison", "context")) >= 2
                and not self._legacy_pair(job_id, revision, evidence)):
            working = dict(payload, cover_line=None)
        if stage == "repair":
            previous = self._draft(job_id, revision-1)
            working = _patch(previous, payload, self._required(job_id, self._origin(job_id, revision), "copy"))
        try:
            prose = writing.parse_prose(working)
            self._check_originality(job_id, revision, prose)
            legacy_pair = self._legacy_pair(job_id, revision, evidence)
            outline = writing.editorial_outline(evidence, legacy_pair=legacy_pair)
            article = writing.compose(evidence, outline, prose, legacy_pair=legacy_pair,
                                      stable=isinstance(prose, writing.Study) and not legacy_pair,
                                      banned_words=self._settings().preferences.banned_words)
        except writing.WriterError as exc:
            # Retain only known prose fields locally. Never echo the submitted text.
            draft = {k: v for k, v in working.items() if k in writing.prose_schema(working).model_fields}
            record = dict(receipt=receipt, feedback=exc.feedback, working=draft)
            first = record if stage == "copy" else self._required(job_id, self._origin(job_id, revision), "copy")
            repairable = self.jobs.writer_repairs_left(job_id) and _repair_scope(record, first)
            self.jobs.complete(lease, record, "repair" if repairable else "block")
        else:
            record = dict(receipt=receipt, article=article.model_dump(mode="json"), prose=prose.model_dump(mode="json"),
                          request_critique=request_critique)
            self.jobs.complete(lease, record, "check")
            if not request_critique:
                self._finish(job_id, revision)
        return self.status(job_id)

    def fail_dispatch(self, job_id, revision, stage, request_id, failure):
        """Close only this host's outstanding model lease, without refund or replay."""
        if (self.synthetic or stage not in {"copy", "repair", "critique"}
                or failure not in {"network", "invalid", "timeout", "submit", "route", "stopped", "refused", "empty_timeout"}):
            raise PermissionError
        self._current(job_id, revision)
        saved = self._response_step(job_id, revision, stage, request_id)
        if (not saved or saved[0].cached or saved[1]["model"] != self.policy.model
                or _request_id(saved[0]) != request_id):
            raise JobError("REQUEST_CHANGED")
        if stage == "critique":
            if failure == "empty_timeout" and saved[1].get("desk") and self.jobs.retire_empty_timeout(saved[0]):
                return self.status(job_id)
            if saved[1].get("desk") == "ruling":
                return self._submit_critique(saved[0], self._evidence(job_id, revision), saved[1],
                                             checksum([request_id, failure]), {}, failure=failure)
            self.jobs.complete(saved[0], dict(critique=None, failure=failure))
            self._finish(job_id, revision)
        else:
            self.jobs.complete(saved[0], dict(failure=failure), "block")
        return self.status(job_id)

    def finish_private(self, job_id, revision):
        """Host fallback when an independent context cannot be opened."""
        if self._current(job_id, revision).state != "checking":
            raise JobError("STATE_CHANGED")
        self._finish(job_id, revision, manual=True)
        return self.status(job_id)

    def _finish(self, job_id, revision, *, manual=False):
        draft = self._draft(job_id, revision)
        review = self._result(job_id, revision, "critique")
        if draft["request_critique"] and not review and not manual:
            return
        lease = self.jobs.claim(job_id, "checking", revision, "edition", {})
        if lease.cached:
            return
        try:
            self._render_edition(lease, draft, review)
        except Exception:
            # Stop timed retries. Only the owner can retry a first render or
            # restore a previously completed edition after an unsuccessful edit.
            self.jobs.fail_edition(lease)

    def _render_edition(self, lease, draft, review):
        job_id, revision = lease.job_id, lease.revision
        article, evidence = _json(Article29, draft["article"]), self._evidence(job_id, revision)
        critique = _json(daily_article.Critique, review["critique"]) if review and review["critique"] else None
        pairs = tuple(_json(daily_article.RepeatPair, p) for p in (review or {}).get("pairs", ()))
        findings = daily_article.review(_edition_outline(article, evidence), article, evidence,
                                        self.policy, critique, isolated=critique is not None, pairs=pairs)
        record = dict(advice=writing.length_feedback(article, evidence),
                      findings=[f.model_dump(mode="json") for f in findings])
        if self.synthetic or not findings:
            render = daily_render.render_rehearsal if self.synthetic else daily_render.render
            assets = draw_assets(article, evidence, synthetic=self.synthetic, theme=self._settings().preferences.theme)
            bundle = render(article, evidence, assets, self.policy, revision=revision)
            record["bundle"] = bundle.model_dump(mode="json")
        else:
            files = daily_render.private_preview(article, evidence, self.policy)
            record["preview_hash"] = sha256(files["article.html"]).hexdigest()
        if self.synthetic:
            record["reason"] = "合成演练，禁止上传。当版尚无独立审稿，请人工核对。"
        elif review and review.get("expired"):
            record["reason"] = "独立审稿超时，仅供本机预览，请人工核对。"
        elif findings:
            record["reason"] = "仅供本机预览，审校或读者授权未通过，请人工核对。"
        else:
            record["reason"] = "当版已完成独立审校，待作者确认。"
        self._current(job_id, revision)
        self.jobs.complete(lease, record, "private" if self.synthetic or findings else "verified")

    def preview(self, job_id, revision, *, previous=False):
        """For a trusted local reader only. Never forward the files to model tools."""
        view = self.jobs.view(job_id)
        def checked():
            if previous and self.jobs.read_only and not self.synthetic:
                if previous_article(self.policy, self.jobs) != view:
                    raise JobError("BATCH_CHANGED")
                return view
            return self._current(job_id, view.revision, history=revision < view.revision)

        checked()
        if revision > view.revision or not (edition := self._result(job_id, revision, "edition")):
            raise JobError("STATE_CHANGED")
        article = _json(Article29, self._draft(job_id, revision)["article"])
        evidence = self._evidence(job_id, revision)
        if "bundle" in edition:
            bundle = _json(Bundle, edition["bundle"])
            if bundle.revision != revision:
                raise JobError("STATE_CHANGED")
            files = daily_render.verified_files(bundle, article, evidence, self.policy, rehearsal=self.synthetic)
        else:
            files = daily_render.private_preview(article, evidence, self.policy)
            if sha256(files["article.html"]).hexdigest() != edition["preview_hash"]:
                raise JobError("RESULT_CHANGED")
        if checked().state != view.state:
            raise JobError("STATE_CHANGED")
        return files

    def view(self, job_id, revision, *, section=None):
        if not self.synthetic:
            raise PermissionError
        files = self.preview(job_id, revision)
        doc = json.loads(files["article.json"])
        if section is not None:
            doc["blocks"] = [doc["blocks"][section-1]]
        ref = dict(job_id=job_id, revision=revision)
        images = []

        def handle(name):
            key = checksum([ref, name])[:24]
            images.append(key)
            return key

        doc["cover"] = handle("cover.png")
        for block in doc["blocks"]:
            for figure in block["figures"]:
                figure["image"] = handle(figure.pop("file"))
        fence = preview_fence(job_id, revision)
        status = self.status(job_id)
        if status["revision"] != revision:
            status = dict(job_id=job_id, revision=revision, current_revision=status["revision"],
                          synthetic=True, reason="合成演练历史版本，仅供查看，禁止上传。")
        else:
            status["edit"] = self.edit_info(job_id, revision)
        return status | dict(article=doc, images=images, fence=fence, next=None, next_actions=[])

    def cancel(self, job_id, revision):
        self.jobs.advance(job_id, self.jobs.view(job_id).state, revision, "cancel")
        return self.status(job_id)


def local_controller(*, root=None, operator_id=None, account_alias=None, model=None, market_root=None, read_only=False):
    if root is None:
        root = daily_root()
    if _effective_settings(root).mode == "rehearsal":
        if account_alias not in (None, "synthetic"):
            raise PermissionError
        return DailyController(DailyPolicy(root, "synthetic", None), synthetic=True,
                               operator_id=operator_id, read_only=read_only)
    alias = account_alias or os.getenv("QUANTPACT_DAILY_ACCOUNT")
    if market_root is None:
        market_root = Path.home() / ".local/share/quantpact/market"
    return DailyController(DailyPolicy(root, alias, model), synthetic=False, operator_id=operator_id,
                           market_root=market_root, read_only=read_only)
