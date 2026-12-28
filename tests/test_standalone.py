"""The installed daily workspace must work without any protocol host or client SDK."""
import subprocess
import sys
import os


def test_quotes_without_host_or_sdk(tmp_path):
    script = """
import sys
def reject(name, *args):
    if name.split('.')[0] in {'mcp', 'dpr'}:
        raise ImportError(name)
sys.meta_path.insert(0, type('NoHost', (), {'find_spec': staticmethod(reject)}))
from fastapi.testclient import TestClient
from quantpact import market, quotes, watchlist
app = quotes.create_app(None, market_root=market.ROOT, watch_root=watchlist.ROOT)
with TestClient(app, base_url='http://127.0.0.1') as client:
    assert '市场研究' in client.get('/').text
    assert '添加自选股' in client.get('/?pool=watch').text
"""
    result = subprocess.run([sys.executable, '-I', '-c', script], cwd=tmp_path,
                            env=dict(os.environ, HOME=str(tmp_path)), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_market_screening_without_reference_drift():
    from quantpact.market_rules import compare_members
    import pytest
    counts = compare_members(['A', 'B', 'B'], ['B', 'C', 'C'])
    assert (counts.matched, counts.missing, counts.extra) == (1, 1, 1)
    assert counts.reference_duplicates == counts.actual_duplicates == 1
    assert not counts.exact and not compare_members([], []).exact
    assert compare_members(['A'], {'A': 1}).exact
    for bad in ['abc', [None], ['  '], [1]]:
        with pytest.raises(ValueError):
            compare_members(['A'], bad)
