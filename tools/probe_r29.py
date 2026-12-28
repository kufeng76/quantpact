"""Generate a local synthetic article and summarize an operator's smoke observations."""

import argparse
import json
import plistlib
from pathlib import Path

from quantpact.figures import png


EVENTS = {
    "inline_preview": "desktop_inline_sample",
    "trusted_action": "desktop_bound_action_callback",
    "resume_event": "desktop_offline_reopen_callback",
    "draft_access": "authorized_account_draft_readback",
}


def probe(profile: Path) -> dict:
    """Summarize evidence for humans. This report grants no write capability."""
    receipts = profile / "operator-receipts.json"
    try:
        records = json.loads(receipts.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        records = {}
    info = Path("/Applications/DeepSeek Harness.app/Contents/Info.plist")
    version = plistlib.loads(info.read_bytes()).get("CFBundleShortVersionString") if info.is_file() else None
    report = {"desktop_version": {
        "status": "passed" if version else "unverified",
        "evidence": f"安装包 Info.plist：{version}" if version else "未取得安装包版本",
    }}
    for name, event in EVENTS.items():
        record = records.get(name) if isinstance(records, dict) else None
        if (isinstance(record, dict) and record.get("source") == "operator"
            and record.get("event") == event and record.get("result") in ("passed", "failed")
            and isinstance(record.get("evidence"), str) and record["evidence"].strip()):
            report[name] = dict(status=record["result"], evidence=record["evidence"])
        else:
            report[name] = dict(status="unverified", evidence="未取得该项实机观察记录")
    return report


def sample(output: Path) -> None:
    """Write the static smoke fixture. Only invented counts enter the renderer."""
    observations = [("甲组", 12, 20), ("乙组", 7, 20)]
    rows = [[group, f"{up * 100 // total}%", f"{up}只", f"{total}只"]
            for group, up, total in observations]
    title = "合成样刊｜两组股票的上涨面相差多少？"
    lead = "同一个观测日，两组各有 20 只有效样本。甲组有 12 只上涨，乙组有 7 只上涨。"
    caption = "图一　上涨占比等于上涨家数除以组内有效样本数。"
    conclusion = "甲组上涨占比为 60%，乙组为 35%，相差 25 个百分点。差别反映上涨覆盖面，涨幅大小仍需逐只比较。"
    source = "本刊使用虚构分组和合成计数，仅供桌面排版与离线重开验收。"
    chart = dict(kind="ranking", title="两组合成样本的上涨占比", caption=caption,
                 headers=["分组", "上涨占比", "上涨", "样本"], rows=rows,
                 values=[[up * 100 / total] for _, up, total in observations])
    image = png(chart, "2026-12-25", "clean", source_label="数据来源  /  合成样本")
    output.mkdir(exist_ok=True, parents=True)
    (output / "chart.png").write_bytes(image)
    (output / "article.md").write_text(
        f"# {title}\n\n{source}\n\n{lead}\n\n![{caption}](chart.png)\n\n{caption}\n\n{conclusion}\n")
    (output / "article.html").write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title}</title><style>body{{margin:2rem auto;padding:0 1rem;'
        'max-width:42rem;line-height:1.75}figure{margin:1.5rem 0}img{width:100%}'
        '</style><main>'
        f'<h1>{title}</h1><p>{source}</p><p>{lead}</p><figure><img src="chart.png" '
        f'alt="{caption}"><figcaption>{caption}</figcaption></figure><p>{conclusion}</p></main></html>')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args()
    if args.sample:
        sample(args.sample)
    print(json.dumps(probe(args.profile), ensure_ascii=False, indent=2))
