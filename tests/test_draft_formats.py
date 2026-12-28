from itertools import product
import pytest
from quantpact import drafts
from quantpact.draft_format import resolve_format, adapt_request
from test_research_drafts import setup


@pytest.mark.parametrize("switches", list(product([False, True], repeat=4)))
def test_legacy_flag_matrix(switches, tmp_path):
    old = dict(
        zip(["series", "lead", "feature", "issue15"], switches), day="d", topic="board", digest="x"
    )
    if switches[-1] and any(switches[:-1]):
        with pytest.raises(ValueError):
            resolve_format(old)
        return
    key = next(
        (k for k, v in zip(["issue15", "feature14", "lead13", "series12"], switches[::-1]) if v),
        "base",
    )
    assert resolve_format(old) == key
    before = dict(old)
    new = adapt_request(dict(day="d", topic="board", digest="x", format=key))
    assert drafts.working_copy(tmp_path, new) == drafts.working_copy(tmp_path, old)
    assert drafts.edits(old) == drafts.edits(new)
    assert adapt_request(old) == adapt_request(dict(old, format=key))
    assert old == before


@pytest.mark.parametrize(
    "body",
    [
        {"format": None},
        {"format": "test"},
        {"lead": 1},
        {"format": "feature14", "lead": True},
        {"format": "base", "feature": True},
        {"issue15": "true"},
        {"issue15": False, "format": "issue15"},
    ],
)
def test_invalid_format(body, tmp_path):
    with pytest.raises(ValueError):
        adapt_request(body)
    c, q, _ = setup(tmp_path)
    for path in [
        "restore",
        "save",
        "checkpoints/list",
        "preview",
        "export",
        "feature-options",
        "ask",
    ]:
        assert c.post("/api/market/" + path, json=dict(q, **body)).status_code == 422


def test_equivalent_format_same_slot(tmp_path):
    c, q, d = setup(tmp_path)
    for fmt, flags in [
        ("base", {}),
        ("series12", dict(series=True)),
        ("lead13", dict(lead=True, series=True)),
        ("feature14", dict(series=True, lead=True, feature=True)),
        ("issue15", dict(issue15=True)),
    ]:
        assert c.post("/api/market/save", json=dict(q, **flags)).json()["version"] == 1
        new = dict(q, format=fmt, version=1)
        assert c.post("/api/market/restore", json=new).json()["current"]["version"] == 1
        old = c.post("/api/market/preview", json=dict(q, version=1, **flags))
        assert (
            old.status_code == 200 and old.json() == c.post("/api/market/preview", json=new).json()
        )
        assert c.post("/api/market/checkpoints/list", json=new).json()["versions"]
    assert resolve_format({}) == "base"
    from quantpact import research_context

    assert research_context.current(tmp_path, dict(q, format="issue15"))["decision"]
    assert (
        c.post("/api/market/restore", json=dict(q, format="base", topic="history")).status_code
        == 422
    )
