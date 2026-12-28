from unittest.mock import patch
from quantpact import market, market_revisions, research
from test_research_drafts import setup

ASK = "/api/market/ask"


def test_invalid_preset_skips_analysis(tmp_path):
    c, req, _ = setup(tmp_path)
    with (
        patch.object(market, "analyze", wraps=market.analyze) as analyze,
        patch.object(research, "classify") as model,
    ):
        assert c.post(ASK, json=dict(req, preset="unknown")).status_code == 422
        assert (analyze.call_count, model.call_count) == (0, 0)


def test_precedence_matrix(tmp_path):
    c, req, _ = setup(tmp_path)
    for key in ["bad", "boards", ["bad"], {"bad": 1}]:
        q = dict(req, preset=key)
        assert (
            c.post(
                ASK, json=dict(q, format=1), headers={"X-QuantPact": "no"}
            ).status_code
            == 403
        )
        assert c.post(ASK, json=dict(q, format=1, digest="old")).status_code == 422
        for change in [dict(digest="old"), dict(day=None)]:
            assert c.post(ASK, json=dict(q, **change)).status_code == 409
        with patch.object(
            market_revisions, "latest_event", return_value={"missing": True}
        ):
            assert c.post(ASK, json=q).status_code == 409
    assert c.post(ASK, json=4).status_code == 422
    for value in [None, "", False]:
        assert (
            c.post(ASK, json=dict(req, preset=value, question="指数")).status_code
            == 200
        )
    (tmp_path / "latest.json").chmod(0o644)
    assert c.post(ASK, json=dict(req, preset="bad")).status_code == 409
