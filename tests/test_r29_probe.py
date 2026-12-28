import json
import subprocess
from pathlib import Path

from PIL import Image


def test_capability_needs_observed_receipt(tmp_path):
    from tools.probe_r29 import probe

    records = {
        "inline_preview": {"source": "installed", "result": "passed"},
        "trusted_action": {"source": "chat", "result": "passed"},
        "resume_event": {"source": "timeout", "result": "failed"},
        "draft_access": {"source": "mock", "result": "passed"},
    }
    (tmp_path / "operator-receipts.json").write_text(json.dumps(records))
    report = probe(tmp_path)
    for name in records:
        assert report[name]["status"] == "unverified"
        assert report[name]["evidence"]


def test_observed_record_is_capability_specific(tmp_path):
    from tools.probe_r29 import probe

    receipt = dict(source="operator", event="desktop_inline_sample", result="passed",
                   evidence="隔离桌面截图 01 显示完整正文和合成图")
    (tmp_path / "operator-receipts.json").write_text(json.dumps(
        {"inline_preview": receipt, "trusted_action": receipt}))
    result = probe(tmp_path)
    assert result["inline_preview"] == dict(status="passed", evidence=receipt["evidence"])
    assert result["trusted_action"]["status"] == "unverified"


def test_sample_and_native_adapter(tmp_path):
    from tools.probe_r29 import sample

    sample(tmp_path)
    markdown = (tmp_path / "article.md").read_text()
    assert "60%" in markdown and "35%" in markdown and "合成" in markdown
    assert (tmp_path / "article.html").read_text().count('src="chart.png"') == 1
    with Image.open(tmp_path / "chart.png") as chart:
        assert chart.format == "PNG" and chart.width > 800
        chart.verify()
    adapter = Path("plugins/deepseek-harness/quantpact/ui/preview.ts").resolve().as_uri()
    script = f"""
        import {{ nativePreview }} from '{adapter}';
        import {{ readFileSync }} from 'node:fs';
        const message = nativePreview('sample-v1', () => readFileSync('article.md','utf8'));
        if (message !== readFileSync('article.md','utf8')) process.exit(1);
        if (nativePreview('../other', () => {{ throw Error('unexpected read') }}) !== null) process.exit(2);
    """
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=tmp_path, check=True)
