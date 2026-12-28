import runpy
from pathlib import Path

ROOT = Path(__file__).parents[1]
graph = runpy.run_path(str(ROOT / "tools/check_imports.py"))["measure"](ROOT / "src/quantpact")


def test_no_package_cycles():
    assert not graph["mutual_pairs"]
    assert not graph["groups"]


def test_rules_have_no_web_or_disk_imports():
    for name in ("market_rules", "common", "turnover_rules"):
        assert not set(graph["edges"][name]) & {
            "research",
            "market",
            "watchlist",
            "quotes",
            "followup",
            "market_refresh",
            "stock_names",
        }
        assert "fastapi" not in (ROOT / "src/quantpact" / f"{name}.py").read_text()
