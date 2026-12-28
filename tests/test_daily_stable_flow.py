"""Sentence-level alternatives must survive the entire real job and scoring path."""
import json
import pytest

from evaluations.r29 import quality
from quantpact import daily_article, daily_composition as writing, daily_renew, daily_variants
from test_daily_proof import frozen
from test_daily_study_flow import draft, study_reply
from quality_support import dispatch


def test_joint_chart_protected_and_authored_revision_has_two_new_readings(workspace):
    reads = []

    def reply(req):
        wire = json.loads(req["prompt"].splitlines()[-1])
        response = study_reply(req)
        data = json.loads(response["text"])
        if wire.get("desk") == "ruling":
            num, = wire["casebook"]["targets"]
            assert num == reads[0]["fields"]["title"][0][0]
            data = dict(reviewed=wire["reviewed"], changes=[
                dict(id=num, basis="标题应指明比较口径", replacement="站上均线与收涨的分母")])
        elif wire.get("desk") in ("facts", "editor"):
            reads.append(wire)
            if len(reads) == 2:
                fields = wire["fields"]
                target, = (i for i, text in fields["observation"] if "严格过半的门槛" in text)
                data["objections"] = [dict(id=target, code="repeat", other=target+1),
                                      dict(id=fields["chart.observation.caption"][0][0], code="scope"),
                                      dict(id=fields["title"][0][0], code="unsupported")]
        return response | dict(text=json.dumps(data))

    status, attempts = dispatch(reply, "M3")
    assert status == 0 and len(attempts) == 6
    assert [r["desk"] for r in reads] == ["facts", "editor", "facts", "editor"]
    assert len({tuple(x["reviewed"]) for x in reads}) == 4
    assert reads[0]["copy_digest"] != reads[2]["copy_digest"]
    first, second = (dict(pair for field in r["fields"].values() for pair in field) for r in reads[::2])
    changes = [second[i] for i in first if first[i] != second[i]]
    assert len(changes) == 3 and any("12.50个百分点" in s for s in changes)
    folder = workspace/"normal/M3"
    quality.validate_redraft(folder, json.loads((folder/"result.json").read_text()))


@pytest.mark.parametrize("key", ["S1", "S2", "W1"])
def test_new_study_rejects_old_reading_variants(key):
    evidence = frozen(key)
    outline = writing.editorial_outline(evidence)
    doc = writing.compose(evidence, outline, draft(), stable=True)
    block = doc.blocks[-1]
    text = block.text.replace("{{read:observed}}", "{{read:window:observed}}")
    assert text != block.text
    altered = doc.model_copy(update={"blocks": (*doc.blocks[:-1], block.model_copy(update={"text": text}))})
    assert daily_article.validate_copy(altered, evidence)
    with pytest.raises(ValueError):
        writing.compose(evidence, outline, draft(), source=altered)


def test_no_renewal_of_fixed_facts_or_exhausted_sentence():
    evidence = frozen("M3")
    article = writing.compose(evidence, writing.editorial_outline(evidence), draft(), stable=True)
    location, = (k for k, text in daily_renew._sentences(evidence, article).items() if "严格过半的门槛" in text)
    amended = daily_renew.renew(evidence, article, [location])
    from quantpact.daily_jobs import DailyJobs
    assert DailyJobs._study(dict(article=article.model_dump(mode="json")), initial=True)
    assert not DailyJobs._study(dict(article=amended.model_dump(mode="json")), initial=True)
    assert DailyJobs._study(dict(article=amended.model_dump(mode="json")))
    assert daily_variants.choices(amended) == dict(observation=1, comparison=0, context=0)
    with pytest.raises(ValueError):
        daily_renew.renew(evidence, amended, [location])
    with pytest.raises(ValueError):
        daily_renew.renew(evidence, article, [("observation", location[1]-1)])
    for mask in (True, 65536, -1):
        with pytest.raises(ValueError):
            daily_variants.token("context", mask)
    with pytest.raises(ValueError):
        daily_variants.masks([daily_variants.token("observation", 0)])


@pytest.mark.parametrize("key", ["V1", "V2", "V3", "V4"])
def test_volume_search_uses_a_verified_date_only_for_real_matches(workspace, key):
    reads = []

    def reply(req):
        wire = json.loads(req["prompt"].splitlines()[-1])
        response = study_reply(req)
        data = json.loads(response["text"])
        if wire.get("desk") in ("facts", "editor"):
            reads.append(wire)
            if len(reads) == 2:
                target, = (i for i, t in wire["fields"]["context"] if "反例按后期记日" in t)
                data["objections"] = [dict(id=target, code="scope")]
        return response | dict(text=json.dumps(data))

    status, attempts = dispatch(reply, key)
    assert status == 0 and len(attempts) == 5
    assert [r["desk"] for r in reads] == ["facts", "editor", "facts", "editor"]
    assert reads[0]["copy_digest"] != reads[2]["copy_digest"]
    first, last = (dict(pair for field in r["fields"].values() for pair in field) for r in reads[::2])
    target, = (i for i in first if first[i] != last[i])
    if "最近一次" in first[target]:
        assert "最近一次" in last[target] and first[target][-11:] == last[target][-11:]
    else:
        assert "反例" not in last[target] and "18对未入选" in last[target]
    folder = workspace/"normal"/key
    quality.validate_redraft(folder, json.loads((folder/"result.json").read_text()))


@pytest.mark.parametrize("key", ["V1", "V2", "V3", "V4"])
def test_verified_search_is_a_revision_only_in_its_own_edition(key):
    from quantpact.daily_jobs import DailyJobs
    from daily_support import COPY
    e = frozen(key)
    outline = writing.editorial_outline(e)
    for prose, options in [(writing.parse_prose(COPY), {}), (draft(), {"planned": True})]:
        original = writing.compose(e, outline, prose, **options)
        block = original.blocks[-1]
        text = block.text.replace("{{read:counterexamples}}", daily_variants.SCOPED)
        assert text != block.text
        changed = original.model_copy(update={"blocks": (*original.blocks[:-1], block.model_copy(update={"text": text}))})
        assert daily_article.validate_copy(changed, e)
        with pytest.raises(ValueError):
            writing.compose(e, outline, prose, source=changed)
    doc = writing.compose(e, outline, draft(), stable=True)
    revised = daily_renew.renew(e, doc, [("context", 3)])
    assert not DailyJobs._study(dict(article=revised.model_dump(mode="json")), initial=True)
    assert DailyJobs._study(dict(article=revised.model_dump(mode="json")))
    for n in (1, 2, 4):
        with pytest.raises(ValueError):
            daily_renew.renew(e, doc, [("context", n)])
