"""A/B regression fixtures. Neither reader judgments nor production checks."""
from html.parser import HTMLParser
import json

from evaluations.r32 import check
from evaluations.r32.fixtures import EXPECTED, TOPICS


def test_author_examples_and_missing_evidence():
    check.check_pairs()
    for item in check.table("cases.tsv"):
        assert check.assess(item, {}) == "退回"
        for flag in ("rejected", "revoked"):
            assert check.assess(item, {"note": "合成", flag: True}) == "退回"


def test_hypothesis_precedes_research():
    claim = {**check.table("cases.tsv")[8], "source": "事前作者记录"}
    assert check.assess(claim, {"note": "合成", "before": True}) == "放行"
    assert check.assess(claim, {"note": "合成", "before": False}) == "退回"
    assert check.assess(claim, {"note": "合成"}) == "退回"


def test_number_and_attribution():
    claim = check.table("cases.tsv")[17]
    receipt = json.loads((check.HERE / "receipts.json").read_text())[claim["id"]]
    assert check.assess(claim, dict(receipt, value=8)) == "退回"
    assert check.assess(claim, dict(receipt, verified=None)) == "退回"
    assert check.assess(dict(claim, source="未知"), receipt) == "退回"


def test_question_bank_and_proposals():
    assert check.check_bank() == {"当前可做": 30, "需补能力": 16, "证据不足": 4}
    assert check.recount() == EXPECTED
    check.check_remaining()


def test_originals_and_review_navigation():
    check.check_originals()
    ids, links = [], []

    class Links(HTMLParser):
        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if "id" in values:
                ids.append(values["id"])
            if tag == "a":
                links.append(values["href"])

    Links().feed((check.HERE / "review.html").read_text())
    assert len(ids) == len(set(ids))
    assert {link for link in links if not link.startswith("#")} == {f"original/{k}.html" for k in TOPICS}
    assert all(link[1:] in ids for link in links if link.startswith("#"))
    assert all(name in ids for name in (*TOPICS, "E01"))
