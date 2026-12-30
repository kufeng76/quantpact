"""Evidence-bound local reports and independently assembled editorial drafts."""
import json

from . import research_budget as budget, research_runs as runs, research_verify as verify
from .research_api import ResearchError
from .research_audit import audit
from .research_datasets import EQUITY
from .research_design import review

TITLES = {
    "volume_breadth": "成交放大、上涨面收窄之后，下一期怎样了？",
    "turnover_median": "哪些观测日的成交额超过了中位数？",
    "both_up": "成交额和上涨面有几次一起上升？",
    "majority": "上涨家数过半，最长持续了几期？",
    "breadth_range": "上涨家数占比在什么范围内波动？",
}


def _scope(meta, synthetic):
    dates = meta["dates"]
    missing = "、".join(meta["missing_dates"]) or "窗口内未记录空日"
    return (("合成数据演练。 " if synthetic else "") +
            f"{dates[0]} 至 {dates[-1]}，共 {len(dates)} 个有效观测日。"
            f"沪深逐日实际样本，空日记录为 {missing}。相邻观测未必是连续交易日，缺行不能推断停牌。")


def _draft(meta, facts, synthetic):
    # Only locally recomputed values and validated public metadata enter this channel.
    dates = "、".join(facts["dates"])
    body = facts["summary"] + (f"\n\n对应日期为 {dates}。" if dates else "")
    caveats = "存在修订提示，需核对历史版本。" if meta["warnings"] else ""
    label = "（合成数据演练）" if synthetic else ""
    return (f"# {TITLES[facts['topic']]}{label}\n\n{body}\n\n"
            f"## 这些数字能说明什么\n\n"
            "这是对所选窗口的描述。样本会变化，换一段时期或只比较共同成员，结论可能不同。"
            "成交变化不能说明指数贡献，样本内的次数也不能证明因果关系或预测收益。\n\n"
            f"## 数据与口径\n\n{_scope(meta, False)}{caveats}"
            "上涨占比按上涨家数除以当期样本家数计算，比较前不舍入。\n\n"
            "公众号初稿，待作者人工核对口径、数据授权及措辞，未发布。\n")


def _private(record, last, facts, synthetic):
    req = record.request
    meta = record.snapshot["manifest"]
    result = json.dumps(record.result["result"], ensure_ascii=False, sort_keys=True)
    interpretation = facts.get("summary", "未能独立确认指标定义与数值，请人工核对分母、条件和反例。")
    warnings = "、".join(meta["warnings"]) or "无"
    return f"""# 私人研究报告

## 研究问题与方法

{req['question']}

{req['methodology']}

## 方法待独立复核

实验声明（仅供本地审阅） {json.dumps(req.get("design"), ensure_ascii=False)}
时点和分母检查 {json.dumps(review(record), ensure_ascii=False)}
逐项检查选样、对照、未来信息、事后筛选与推断。独立计算关键数值，注明竞争解释与停止条件。

## 已核对的快照与复跑

{_scope(meta, synthetic)}修订提示为{warnings}。
原尝试 {req['attempt']} 与复跑 {last} 的指标及日期逐项一致。原执行耗时 {record.result['elapsed']:.3f} 秒。

## 探索性结果

{interpretation}

```json
{result}
```

## 研究假设与反例

- 时间边界。若按下一期表现挑选本期样本，会引入前视偏差。当日完整成交额只能在收盘后核对。
- 样本选择。换一个窗口并按共同成员再算一次，检查方向是否改变。缺失观测不能当作零。
- 证据边界。上涨家数占比反映市场宽度，不能据此判断指数涨跌。计算指数贡献还需成分、权重和收益。
- 可重复性。复跑只检验计算一致性。长期有效性仍需样本外验证，因果判断还需独立的识别依据。

## 作者观点

待作者独立填写。仅供私人复核，未发布。

## 证据索引

- 研究 `{req['run_id']}`，批次 `{req['batch_digest']}`
- 数据集 `{meta['dataset']}`，快照 `{req['dataset_id']}.json`
- 原程序 `attempt-{req['attempt']:02d}/analysis.py`，摘要 `{req['code_digest']}`
- 输入、环境与结果见原尝试的 input.json、environment.json 和 result.json
- 镜像 `{record.environment['image']}`，Python random 初始种子 {record.environment['seed']}
- 复跑 `attempt-{last:02d}/result.json`，独立计算检查 {facts['status']}
"""


def require_reader_grant(state, record):
    grant = runs.manifest(record.path.parent)
    if (record.snapshot["manifest"]["dataset"] == EQUITY or not state["allow_reader_draft"]
            or not grant["allow_reader_draft"] or state["synthetic"] != grant["synthetic"]):
        raise ResearchError("DRAFT_DENIED")


def generate(root, *, run_id, attempt, reader_draft=False, standalone=False):
    with budget._lock(root):
        state = budget._active(root, run_id, standalone=standalone)
        if state["pending"]:
            raise ResearchError("RESEARCH_BUSY")
        record = verify.load_authorized(root, state, attempt)
        folder = record.path.parent
        meta = record.snapshot["manifest"]
        local = meta["dataset"] == EQUITY
        if reader_draft:
            require_reader_grant(state, record)
        last = verify.latest_match(record)
        facts = audit(record)
        synthetic = state["synthetic"]
        files = {"report.md": _private(record, last, facts, synthetic)}
        reply = dict(private_saved=True, attempt=attempt, replay_attempt=last,
                     local_only=local, published=False, review_required=True)
        if reader_draft:
            if facts["status"] != "corroborated":
                raise ResearchError("INSUFFICIENT_EVIDENCE")
            files["reader-draft.md"] = reply["draft"] = _draft(meta, facts, synthetic)
        for name, text in files.items():
            runs.write_text(record.path/name, text)
            runs.write_text(folder/name, text)
        return reply
