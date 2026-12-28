"""The supported CLI, build metadata and financial checks must stand on their own."""
from importlib.metadata import metadata, requires
from pathlib import Path
import re
import subprocess


def test_public_cli():
    cli = subprocess.check_output(["quantpact", "--help"], text=True)
    assert set(re.search(r"\{([^}]+)\}", cli)[1].split(",")) == {
        "quotes", "quotes-update", "quotes-schedule", "ingest", "daily",
        "configure-tushare", "tushare-demo", "mcp",
    }
    quotes = subprocess.check_output(["quantpact", "quotes", "--help"], text=True)
    assert set(re.findall(r"--[\w-]+", quotes)) == {"--refresh", "--port", "--help"}


def test_build_and_source_boundary():
    assert 'lab' not in metadata("quantpact").get_all("Provides-Extra", [])
    dependencies = requires("quantpact")
    assert not any(r.startswith("datumpact-runtime") for r in dependencies)
    optional = [r for r in dependencies if r.startswith("mcp")]
    assert len(optional) == 1 and "extra == 'mcp'" in optional[0].replace('"', "'")
    root = Path(__file__).parents[1]
    assert not (root / "products").exists()
    for f in (root / "src/quantpact").rglob("*"):
        if f.suffix in {".html", ".js", ".py", ".css"}:
            if f.name not in {"cli.py", "mcp_server.py", "mcp_tools.py"}:
                assert not re.search(r"(?i)\bmcp\b", f.read_text()), f
            assert not re.search(r"(?i)datumpact|\bdpr\b|QUANTPACT_DPR|数契", f.read_text()), f


def test_local_reference_matches_engine_including_suspensions_and_revisions(tmp_path):
    from quantpact import reference, indicators
    from datetime import date
    for variant in ({}, {"revised": True}, {"swap_suspension": True}):
        inputs = reference.collect(tmp_path, rehearse=True, **variant)
        expected = reference.check(inputs, True)
        assert len(expected) == 20
        for day, counts in expected.items():
            actual = indicators.compute(inputs, date.fromisoformat(day), 'MOCK20').counts
            assert [actual[k] for k in reference.COUNTS] == counts
        if not variant:
            assert counts == [20, 14, 3, 3, 19, 13]


def test_current_guides_use_the_standalone_entrypoint():
    root = Path(__file__).parents[1]
    for filename in ("README.md", "README.en.md", "docs/PRODUCT_STRATEGY.md", "docs/roadmap.md",
                     "docs/research.md", "docs/watchlist.md", "docs/models.md"):
        text = (root / filename).read_text()
        assert not re.search(r"(?i)quantpact (?:web|pilot|demo|trial|prepare|reconcile|verify)\b|--extra lab|数契|datumpact", text)
        if filename.startswith("README"):
            assert "quantpact quotes" in text and "R25" in text


def test_recovery_guide_provides_restore_destination():
    import shlex

    guide = (Path(__file__).parents[1] / "docs/baseline-r25.md").read_text()
    lines = [line for line in guide.splitlines() if line.startswith(".venv/bin/python tools/recovery_drill.py restore-check ")]
    assert len(lines) == 1
    args = shlex.split(lines[0])
    for key in ("--snapshot", "--volume", "--destination"):
        assert args[args.index(key) + 1].startswith("$")
