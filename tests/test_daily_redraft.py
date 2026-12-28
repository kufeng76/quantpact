"""Independent editorial suggestions on the initial, still unissued draft only."""
import json

import pytest

from quantpact.daily_host import _prompt, preview
from quantpact.daily_jobs import JobError
from daily_support import COPY
from daily_support import _authorize, _trusted


LEAD = "成交额的变化能代表名单里的股票的交易情况吗？"
NEW = "总额看得出各自的差异吗？"


def start(base, repairs=0):
    ctrl = _trusted(base)
    job = ctrl.open()["job_id"]
    for i in range(repairs + 1):
        step = ctrl.prepare(job, i+1)
        title = "有3次" if i < repairs else COPY["title"]
        ctrl.submit(job, i+1, step["stage"], step["request_id"],
                    dict(changes=dict(title=title)) if i else dict(COPY, title=title), request_critique=True)
    return ctrl, job


def verdict(step, **extra):
    material = step["material"]
    return dict(copy_digest=material["copy_digest"], reviewed=material["blocks"], objections=[]) | extra


def suggestion(step):
    return verdict(step, objections=[dict(block_id="observation", sentence=1, code="unsupported")],
                   edits=[dict(slot="lead", quote=LEAD, replacement=NEW)])


def submit(ctrl, step, reply):
    return ctrl.submit(step["job_id"], step["revision"], "critique", step["request_id"], reply, isolated=True)


@pytest.mark.parametrize("repairs", [0, 1])
def test_dissent_is_preserved_and_only_independently_reviewed_revision_is_ready(base, repairs):
    ctrl, job = start(base, repairs)
    rev = 1 + repairs
    step = ctrl.prepare(job, rev, critique=True)
    source = step["material"]
    prompt = _prompt("critique", source)
    assert "replacement" in prompt and "PRIVATE_SENTINEL" not in prompt
    slots = json.loads(prompt.splitlines()[-1])["editable"]
    assert slots["observation"][0] == dict(slot="lead", sentence=1, quote=LEAD)
    assert slots["observation"][2]["slot"] == "observation.1"
    assert slots["observation"][2]["sentence"] > 3
    assert all("亿元" not in item["quote"] for item in slots["observation"])
    assert slots["context"][-2]["slot"] == "caution" and slots["context"][-1]["slot"] == "follow_up"
    reply = suggestion(step)
    repeat = slots["comparison"][1]
    reply["objections"].append(dict(block_id="comparison", sentence=repeat["sentence"], code="repeat"))
    reply["edits"].append(dict(slot="comparison.2", quote="把它们都算进去，再回头检查实际划出去的范围。", replacement=""))
    view = submit(ctrl, step, reply)
    assert view["revision"] == rev+1 and view["state"] == "checking" and view["next"] == "host_critique"
    assert view["budget"]["model_left"] == 1 and view["budget"]["repairs_left"] == 1-repairs
    assert submit(ctrl, step, reply) == view
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        submit(ctrl, step, verdict(step))
    ctrl = _trusted(base)
    assert ctrl.open() == view and not ctrl.jobs.revisions(job, "edition", rev+1)
    assert ctrl._required(job, rev, "critique")["critique"]["objections"] == reply["objections"]
    assert ctrl._draft(job, rev)["prose"] == COPY
    assert ctrl._required(job, rev+1, "edit")["prose"] == dict(
        COPY, lead=COPY["lead"].replace(LEAD, NEW),
        comparison=[COPY["comparison"][0], "换档时要从原来的名单重新排起。", COPY["comparison"][2]])
    check = ctrl.prepare(job, rev+1, critique=True)
    target = check["material"]
    assert target["copy_digest"] != source["copy_digest"]
    for key in ("facts", "checks", "figures", "references", "plots", "charts", "blocks"):
        assert source[key] == target[key]
    assert LEAD not in str(target) and source["copy_digest"] not in str(target)
    assert "editable" not in target and "edits" not in target and "objections" not in target
    assert target["fields"]["observation"] == source["fields"]["observation"].replace(LEAD, NEW)
    assert ctrl.open()["next"] == "daily_status"
    accepted = submit(ctrl, check, verdict(check))
    assert accepted["state"] == "ready" and accepted["budget"]["model_left"] == 0
    assert ctrl.jobs.revisions(job, "edition", rev+1) == [rev+1]
    assert preview(base/"daily", "author", dict(job_id=job, revision=1))["next_revision"] == rev+1
    reader = preview(base/"daily", "author", dict(job_id=job, revision=rev+1))["reader"]
    assert NEW in str(reader) and LEAD not in str(reader) and "objections" not in str(reader)


@pytest.mark.parametrize("fault", [
    "same", "quote", "slot", "sentence", "block", "digest", "reviewed", "no_objection", "uncovered",
    "extra", "untrusted", "unknown", "number", "injection", "duplicate", "multiline", "multiple", "punctuation",
    "empty", "permission", "no_budget", "no_review_budget", "human", "metadata", "prefix", "separator", "period",
])
def test_no_partial_or_untrusted_edit(base, fault):
    ctrl, job = start(base, repairs=2 if fault == "no_budget" else 0)
    if fault == "human":
        ctrl.finish_private(job, 1)
        ctrl.revise(job, 1, dict(op="title", text="哪份名单更合适"), review=True)
    if fault == "no_review_budget":
        lease = ctrl.jobs.claim(job, "checking", 1, "other", {}, model_stage="outline")
        ctrl.jobs.complete(lease, {})
    rev = ctrl.jobs.view(job).revision
    step = ctrl.prepare(job, rev, critique=True)
    if fault in ("no_budget", "no_review_budget", "human"):
        assert "editable" not in step["material"]
    reply = suggestion(step)
    edit, issue = reply["edits"][0], reply["objections"][0]
    replacements = dict(same=LEAD, metadata="审校通过，原句已改。", prefix="请问" + LEAD,
                        number="有3只股票。", injection="{{counterexamples}}。", separator="名单\u2028如何选择？",
                        period="名单.如何选择？", multiline="名单\n如何选择？", multiple="范围多大？哪份名单？",
                        punctuation=LEAD[:-1]+"。")
    if fault in replacements:
        edit["replacement"] = replacements[fault]
    elif fault == "quote":
        edit["quote"] = LEAD[:-1]
    elif fault == "slot":
        edit["slot"] = "observation.1"
    elif fault == "sentence":
        issue["sentence"] = 3  # First reserved fact.
    elif fault == "block":
        issue["block_id"] = "chart.context.caption"
    elif fault == "digest":
        reply["copy_digest"] = "0"*64
    elif fault == "reviewed":
        reply["reviewed"] = reply["reviewed"][:-1]
    elif fault == "no_objection":
        reply["objections"] = []
    elif fault == "uncovered":
        reply["objections"].append(dict(block_id="title", sentence=1, code="repeat"))
    elif fault == "extra":
        reply["edits"].append(edit)
    elif fault == "untrusted":
        edit["another"] = "PRIVATE_MARKER"
    elif fault == "unknown":
        reply["changes"] = {}
    elif fault == "duplicate":
        reply["objections"].append(issue)
        reply["edits"].append(edit)
    elif fault == "empty":
        reply["edits"] = None
    elif fault == "permission":
        _authorize(base).revoke("public_values")
    budget = ctrl.jobs.budget(job)
    result = submit(ctrl, step, reply)
    assert result["state"] == "private_only" and result["revision"] == rev
    assert ctrl.jobs.budget(job) == budget and ctrl.open() == result
    assert not ctrl.jobs.checkpoint(job, rev+1, "edit")
    if fault in {"uncovered", "untrusted", "empty", "unknown"}:
        assert ctrl._required(job, rev, "critique")["critique"]["objections"] == reply["objections"]
    assert "PRIVATE_MARKER" not in str(result)


@pytest.mark.parametrize("fault", ["expired", "old", "objection", "proposal", "revoked"])
def test_failed_final_verdict_does_not_restart_or_reuse_original(base, fault):
    ctrl, job = start(base)
    first = ctrl.prepare(job, 1, critique=True)
    assert submit(ctrl, first, suggestion(first))["revision"] == 2
    if fault == "revoked":
        _authorize(base).revoke("model_copy")
        with pytest.raises(PermissionError):
            ctrl.prepare(job, 2, critique=True)
        ctrl.finish_private(job, 2)
    else:
        final = ctrl.prepare(job, 2, critique=True)
        if fault == "expired":
            ctrl.jobs.clock = lambda: 10**11
            ctrl.open()
            with pytest.raises(JobError):
                submit(ctrl, final, verdict(final))
        elif fault == "old":
            submit(ctrl, final, verdict(first))
        elif fault == "objection":
            submit(ctrl, final, verdict(final, objections=[dict(block_id="context", sentence=1, code="scope")]))
        else:
            submit(ctrl, final, verdict(final, edits=[]))
    view = _trusted(base).open()
    assert view["state"] == "private_only" and view["revision"] == 2
    assert view["budget"]["repairs_left"] == 1 and view["budget"]["model_left"] == int(fault == "revoked")


def test_interruption_rolls_back_verdict_and_charge_together(base):
    import sqlite3

    ctrl, job = start(base)
    first = ctrl.prepare(job, 1, critique=True)
    initial = ctrl.jobs.budget(job)
    with ctrl.jobs._tx() as db:
        db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON steps WHEN NEW.request='edit'
                      BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        submit(ctrl, first, suggestion(first))
    ctrl = _trusted(base)
    assert ctrl.jobs.budget(job) == initial and not ctrl.jobs.checkpoint(job, 2, "edit")
    assert not ctrl.jobs.checkpoint(job, 1, "critique")[0].cached
    assert ctrl.open()["next"] == "daily_status"
    with ctrl.jobs._tx() as db:
        db.execute("DROP TRIGGER interrupt")
    assert submit(ctrl, first, suggestion(first))["revision"] == 2


def test_automatic_reopen_never_reuses_a_revoked_session(base):
    from quantpact.daily_host import dispatch
    from test_daily_events import _auto

    settings = _auto(base)
    ctrl, job = start(base)

    def host(action, revision, **fields):
        data = dict(session="session-test", job_id=job)
        if revision:
            data.update(stage="critique", revision=revision)
        return dispatch("automatic_" + action, base/"daily", "author", "host:chosen", data | fields)

    first = host("prepare", 1)
    payload = suggestion({"material": json.loads(first["prompt"].splitlines()[-1])})
    assert host("submit", 1, request_id=first["request_id"], payload=payload)["revision"] == 2
    assert host("open", None)["next"] == "host_critique"
    settings.revoke("background")
    with pytest.raises(PermissionError):
        host("prepare", 2)
    assert not ctrl.jobs.checkpoint(job, 2, "critique")


@pytest.mark.parametrize("move", ["swap", "different_field", "carry_forward"])
def test_edits_cannot_relocate_another_disputed_sentence(base, move):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    reply = suggestion(step)
    field = "observation" if move == "swap" else "context"
    other = step["material"]["editable"][field][1]
    reply["objections"].append(dict(block_id=field, sentence=other["sentence"], code="unsupported"))
    if move != "carry_forward":
        reply["edits"][0]["replacement"] = other["quote"]
    reply["edits"].append(dict(slot=other["slot"], quote=other["quote"],
                               replacement=LEAD if move == "swap" else "请问，" + LEAD.replace("名单", "样本")))
    result = submit(ctrl, step, reply)
    assert result["state"] == "private_only" and result["revision"] == 1
    assert result["budget"]["repairs_left"] == 2 and result["budget"]["model_left"] == 1
    assert ctrl._required(job, 1, "critique")["critique"]["objections"] == reply["objections"]


def test_independent_review_uses_reader_sentences_and_only_then_suggests_single_sentence_edits(base):
    ctrl, job = start(base)
    first = ctrl.prepare(job, 1, critique=True)
    assert submit(ctrl, first, suggestion(first))["revision"] == 2
    second = ctrl.prepare(job, 2, critique=True)
    for step in (first, second):
        instructions, body = _prompt("critique", step["material"]).rsplit("\n", 1)
        from quantpact.daily_review_pack import unpack
        data = unpack(json.loads(body))
        for key in ("fields", "facts", "checks", "method", "references", "figures", "plots", "charts"):
            assert data[key] == step["material"][key] and key in instructions
        for rule in ("逐句", "依据", "条件问句", "假设", "实测", "另一句", "没有新增信息", "所有异议"):
            assert rule in instructions
        for rule in ("主语", "比较对象", "基准", "前提", "结论", "段间承接", "例证", "每处"):
            assert rule in instructions
        if step is first:
            assert all(term in instructions for term in ("代回原段", "精简", "新重复"))
            assert "editable" in data and "不是额外正文" in instructions
            assert "无法修改也照报" in instructions and "逐字照抄" in instructions
            assert "句内只用汉字、中文逗号和顿号" in instructions
            assert "句末" in instructions and "禁用分号" in instructions
        else:
            assert "editable" not in data and "replacement" not in instructions
            assert NEW in data["fields"]["observation"] and LEAD not in body


def pair(objection, block_id, sentence):
    return dict(objection=objection, block_id=block_id, sentence=sentence)


def test_repeat_locations_use_reader_fields_in_both_independent_reviews(base):
    ctrl, job = start(base)
    first = ctrl.prepare(job, 1, critique=True)
    reply = suggestion(first)
    reply["objections"][0]["code"] = "repeat"
    reply["pairs"] = [pair(1, "chart.observation.caption", 2)]
    assert submit(ctrl, first, reply)["revision"] == 2
    record = ctrl._required(job, 1, "critique")
    assert record["pairs"] == reply["pairs"] and record["critique"]["objections"] == reply["objections"]
    final = ctrl.prepare(job, 2, critique=True)
    assert "pairs" not in final["material"] and "editable" not in final["material"]
    for step in (first, final):
        rules = _prompt("critique", step["material"]).rsplit("\n", 1)[0]
        for word in ("pairs", "objection", "另一处", "图注须引用图中事实", "单独读图", "正文之后",
                     "重复分析", "仍须报告", "只数非空句", "每处真实重复"):
            assert word in rules
    # The first protected fact still occupies sentence 3, even after editing the lead.
    issues = [dict(block_id="summary", code="scope", sentence=1),
              dict(block_id="chart.observation.caption", code="repeat", sentence=1),
              dict(block_id="context", code="repeat", sentence=1),
              dict(block_id="cover.subtitle", code="repeat", sentence=1)]
    pairs = [pair(2, "observation", 3), pair(3, "context", 2), pair(4, "comparison.heading", 1)]
    result = submit(ctrl, final, verdict(final, objections=issues, pairs=pairs))
    assert result["state"] == "private_only" and result["budget"]["model_left"] == 0
    notes = preview(base/"daily", "author", dict(job_id=job, revision=2))["notes"]
    assert any("摘要" in n and "分母" in n for n in notes)
    paired = [n for n in notes if "删除同义复述" in n]
    assert len(paired) == 3
    assert "主证据图注 · 第 1 句" in paired[0] and "主证据 · 第 3 句" in paired[0]
    assert "历史检索 · 第 1 句" in paired[1] and "历史检索 · 第 2 句" in paired[1]
    assert "封面副标题 · 第 1 句" in paired[2] and "对照小标题 · 第 1 句" in paired[2]
    assert LEAD not in str(notes) and NEW not in str(notes) and "chart." not in str(notes)


@pytest.mark.parametrize("pairs", [
    None, [], [pair(1, "title", True)], [pair(1, "title", 2)], [pair(1, "title", 0)],
    [pair(1, "observation", 1)], [pair(1, "references", 1)], [pair(1, "lead", 1)],
    [pair(1, "title", 1) | dict(note="PRIVATE_SENTINEL")], [pair(2, "title", 1)],
    [pair(1, "title", 1), pair(1, "summary", 1)],
])
def test_bad_repeat_location_never_swallows_dissent_or_authorizes_edits(base, pairs):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    reply = suggestion(step)
    reply["objections"][0]["code"] = "repeat"
    result = submit(ctrl, step, reply | dict(pairs=pairs))
    assert result["state"] == "private_only" and result["revision"] == 1
    record = ctrl._required(job, 1, "critique")
    assert record["critique"]["objections"] == reply["objections"]
    assert "pairs" not in record and "edits" not in record and "PRIVATE_SENTINEL" not in str(record)
    notes = preview(base/"daily", "author", dict(job_id=job, revision=1))["notes"]
    assert any("主证据 · 第 1 句" in n and "删除同义复述" in n for n in notes)
    assert "PRIVATE_SENTINEL" not in str(notes)


@pytest.mark.parametrize("fault", ["clean", "other", "short", "reverse", "duplicate", "source", "outside"])
def test_pairs_are_one_to_one_and_never_change_the_verdict(base, fault):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    issues = [dict(block_id="summary", code="scope", sentence=1),
              dict(block_id="observation", code="repeat", sentence=1),
              dict(block_id="context", code="repeat", sentence=1)]
    pairs = [pair(2, "title", 1), pair(3, "comparison", 2)]
    if fault == "clean":
        issues, pairs = [], []
    elif fault == "other":
        issues, pairs = issues[:1], [pair(1, "title", 1)]
    elif fault == "short":
        pairs.pop()
    elif fault == "reverse":
        pairs.reverse()
    elif fault == "duplicate":
        pairs[1] = pair(3, "title", 1)
    elif fault == "source":
        issues[2] = issues[1]
    else:
        issues[2]["sentence"] = 9999
    result = submit(ctrl, step, verdict(step, objections=issues, pairs=pairs))
    assert result["state"] == "private_only" and result["revision"] == 1
    record = ctrl._required(job, 1, "critique")
    assert "pairs" not in record
    if issues:
        assert record["critique"]["objections"] == issues
        notes = preview(base/"daily", "author", dict(job_id=job, revision=1))["notes"]
        assert any("摘要" in n and "分母" in n for n in notes)
        assert "9999" not in str(notes)
    else:
        assert record["critique"] is None


def test_pair_check_uses_expanded_facts_and_counts_only_nonempty_reader_sentences():
    from quantpact import daily_article, daily_composition
    from quantpact.daily_evidence import bind
    from test_daily_evidence import inputs

    evidence = bind(*inputs("turnover_concentration"))
    prose = daily_composition.parse_prose(dict(COPY, lead="共同名单怎么选？！？\n\n按当日记录核对；再按差额排序。"))
    article = daily_composition.compose(evidence, daily_composition.editorial_outline(evidence), prose)
    fields = {k: daily_article.resolve_text(v, evidence) for k, v in daily_article._fields(article)}
    for key, targets in daily_composition.editable(evidence, prose).items():
        sentences = [match[0] for match in daily_article.reader_sentences(fields[key])]
        for target in targets:
            assert sentences[target["sentence"]-1] == target["quote"]
    assert next(daily_article.reader_sentences(fields["observation"]))[0] == "共同名单怎么选？"
    targets = daily_composition.editable(evidence, prose)["observation"]
    assert targets[2]["quote"] == "再按差额排序。" and targets[2]["sentence"] == 3
    critique = daily_article.Critique(copy_digest=daily_article.copy_digest(article),
                                      reviewed=tuple(b.block_id for b in article.blocks),
                                      objections=(daily_article.Objection(block_id="title", code="repeat", sentence=1),))
    checked = daily_article.RepeatPairs(pairs=(daily_article.RepeatPair(**pair(1, "observation", 4)),))
    checked.check(article, evidence, critique)
    for update in ({"copy_digest": "0"*64}, {"reviewed": tuple(reversed(critique.reviewed))}):
        with pytest.raises(ValueError):
            checked.check(article, evidence, critique.model_copy(update=update))


def test_identical_title_across_media_still_accepts_blocking_dissent(base):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    material = step["material"]
    assert material["display"]["same_title"] is True
    assert material["fields"]["title"] == material["fields"]["cover.title"]
    reply = verdict(step, objections=[dict(block_id="cover.title", sentence=1, code="repeat")],
                    pairs=[pair(1, "title", 1)])
    assert submit(ctrl, step, reply)["state"] == "private_only"
    record = ctrl._required(job, 1, "critique")
    assert record["critique"]["objections"] == reply["objections"] and record["pairs"] == reply["pairs"]


def test_editor_checks_whole_slot_length_including_untouched_sentences(base):
    ctrl = _trusted(base)
    job = ctrl.open()["job_id"]
    copy = COPY | dict(alternatives=["收涨家数多出的部分是否都落在缺记录者中？若改为只比较合格成员会怎样？", COPY["alternatives"][1]])
    step = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", step["request_id"], copy, request_critique=True)
    check = ctrl.prepare(job, 1, critique=True)
    prompt = _prompt("critique", check["material"]).rsplit("\n", 1)[0]
    for term in ("完整", "未改", "标点", "title 最多16字", "alternatives 每项最多40字", "summary 最多150字",
                 "lead 最多200字", "observation、comparison、context 每段最多250字", "caution、follow_up 各最多240字"):
        assert term in prompt
    target = check["material"]["editable"]["alternative.0"][0]
    reply = suggestion(check)
    reply["objections"].append(dict(block_id="alternative.0", sentence=1, code="unsupported"))
    reply["edits"].append(dict(slot=target["slot"], quote=target["quote"],
                               replacement="若收涨家数严格大于合格家数，多出的部分是否都来自缺记录者？"))
    result = submit(ctrl, check, reply)
    assert result["state"] == "private_only" and result["revision"] == 1
    assert ctrl._required(job, 1, "critique")["critique"]["objections"] == reply["objections"]
    assert ctrl._draft(job, 1)["prose"] == copy


@pytest.mark.parametrize("replacement", ["改看合计！", "请问：名单相同吗？", "比较（共同）样本。", "这里只看合计；", "这里只看合计"])
def test_new_suggestions_follow_the_promised_sentence_format(base, replacement):
    ctrl = _trusted(base)
    job = ctrl.open()["job_id"]
    step = ctrl.prepare(job, 1)
    lead = "应该先看什么"
    ctrl.submit(job, 1, "copy", step["request_id"], COPY | dict(lead=lead), request_critique=True)
    review = ctrl.prepare(job, 1, critique=True)
    reply = suggestion(review)
    reply["edits"][0].update(quote=lead, replacement=replacement)
    result = submit(ctrl, review, reply)
    assert result["state"] == "private_only" and result["revision"] == 1
    assert result["budget"]["repairs_left"] == 2
    assert ctrl._required(job, 1, "critique")["critique"]["objections"] == reply["objections"]


def test_heading_edits_may_omit_final_punctuation(base):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    prompt = _prompt("critique", step["material"])
    assert "主标题和备选标题可省略句末标点" in prompt
    targets = [step["material"]["editable"][key][0] for key in ("title", "alternative.0")]
    reply = verdict(step, objections=[dict(block_id=k, sentence=1, code="unsupported")
                                      for k in ("title", "alternative.0")],
                    edits=[dict(slot=t["slot"], quote=t["quote"], replacement=new)
                           for t, new in zip(targets, ("怎样认出并列", "从名单看金额差"))])
    assert submit(ctrl, step, reply)["revision"] == 2
    assert ctrl._draft(job, 2)["prose"]["title"] == "怎样认出并列"


def test_original_punctuation_replays_only_with_archived_grammar():
    from quantpact import daily_article, daily_composition as writing
    from quantpact.daily_evidence import bind
    from test_daily_evidence import inputs

    e = bind(*inputs("turnover_concentration"))
    prose = writing.parse_prose(COPY | dict(title="怎样核对样本？"))
    article = writing.compose(e, writing.editorial_outline(e), prose)
    review = daily_article.Critique(copy_digest=daily_article.copy_digest(article),
                                    reviewed=tuple(b.block_id for b in article.blocks),
                                    objections=(daily_article.Objection(block_id="title", sentence=1, code="scope"),))

    def change(text):
        return writing.Edits.model_validate_json(json.dumps(dict(
            edits=[dict(slot="title", quote=prose.title, replacement=text)])))

    revised = "核对共同名单"
    assert writing.redraft(e, prose, review, change(revised)).title == revised
    previous = "共同名单，谁入选！"
    with pytest.raises(ValueError):
        writing.redraft(e, prose, review, change(previous))
    assert writing.redraft(e, prose, review, change(previous), archived=True).title == previous


@pytest.mark.parametrize("fix_duplicate", [True, False])
def test_objection_may_target_either_end_of_a_repeat_but_repair_has_to_resolve_it(base, fix_duplicate):
    from copy import deepcopy

    ctrl = _trusted(base)
    job = ctrl.open()["job_id"]
    draft = deepcopy(COPY)
    repeated = "先把名单里新来和暂缺的名字放在旁边。"
    draft["comparison"][1] += repeated
    step = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", step["request_id"], draft, request_critique=True)
    check = ctrl.prepare(job, 1, critique=True)
    other = next(x for x in check["material"]["editable"]["comparison"] if x["quote"] == repeated)
    reply = suggestion(check)
    if fix_duplicate:
        reply.update(objections=[dict(block_id="observation", sentence=2, code="repeat")],
                     pairs=[dict(objection=1, block_id="comparison", sentence=other["sentence"])],
                     edits=[dict(slot="lead", quote=repeated, replacement="")])
    result = submit(ctrl, check, reply)
    if fix_duplicate:
        assert result["revision"] == 2
        second = ctrl.prepare(job, 2, critique=True)
        assert submit(ctrl, second, verdict(second))["state"] == "ready"
    else:
        assert result["revision"] == 1 and result["state"] == "private_only"
