import argparse
import json
import subprocess
from pathlib import Path

from .inputs import SCHEMAS, day, load_inputs


def _mcp(args):
    try:
        from .mcp_server import serve
    except ModuleNotFoundError as exc:
        if exc.name == "mcp":
            raise ValueError("请安装可选依赖：uv sync --locked --extra mcp")
        raise
    serve(daily=args.daily)


def _quotes_update(args):
    from .update_result import exit_code, report, run_updates

    results = run_updates(manual_watch=args.now)
    payload = report(results)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        for key, label in (("market", "市场"), ("watchlist", "自选")):
            row = results[key]
            if row.reason != "not_selected":
                print(label, row.outcome, row.reason, row.actual_day or "未知", row.stage)
        if payload.get("warning"):
            print("诊断记录不可用")
    if exit_code(results):
        raise SystemExit(1)


def _quotes_schedule(args):
    from .schedule import install

    install()
    print("已安装自选股更新任务")


def _quotes(args):
    import uvicorn

    from .local_io import read_token
    from .market import ROOT as MARKET_ROOT
    from .providers.pro import ProClient
    from .quotes import QUOTES, capture, create_app, load
    from .watchlist import ROOT

    if not 1 <= args.port <= 65535:
        raise ValueError("端口无效")
    if args.refresh:
        with ProClient(read_token(), live=True) as client:
            capture(client)
    sample = load() if (QUOTES / "quotes.json").exists() else None
    uvicorn.run(
        create_app(sample, watch_root=ROOT, market_root=MARKET_ROOT),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
    )


def _configure_tushare(args):
    from .local_io import configure_token

    configure_token()
    print("已保存本机凭据。尚未请求行情。")


def _tushare_demo(args):
    from .providers.synthetic import demo

    print(json.dumps(demo(args.out), ensure_ascii=False, indent=2))


def _ingest(args):
    inputs = load_inputs(args.root)
    print(json.dumps({"digest": inputs.digest, "rows": {k: len(getattr(inputs, k)) for k in SCHEMAS}}))


def _daily(args):
    from .indicators import compute
    from .snapshot import publish
    from .universe import universe

    package = Path(__file__).resolve().parent
    root = package / "assets/daily"
    if not root.is_dir():
        root = package.parents[1] / "examples/daily"
    inputs = load_inputs(args.root or root)
    result = compute(inputs, args.day, args.pool_id)
    scope = universe(inputs, args.day, args.pool_id)
    report = dict(
        day=args.day.isoformat(),
        pool_id=args.pool_id,
        pool_version=scope.version,
        members=len(scope.members),
        source_revision=inputs.manifest[args.day, args.pool_id][2],
        input_digest=inputs.digest,
        counts=result.counts,
        trend_error=result.trend_error,
    )
    if args.out:
        release = publish(inputs, args.out)
        report.update(snapshot=str(release.path), sha256=release.digest)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(prog="quantpact")
    commands = parser.add_subparsers(required=True, dest="command")

    def command(name, handler, **kwargs):
        subparser = commands.add_parser(name, **kwargs)
        subparser.set_defaults(handler=handler)
        return subparser

    mcp = command("mcp", _mcp, help="启动本机 stdio 服务，支持只读查询和授权研究")
    mcp.add_argument("--daily", action="store_true", help="仅启用每日图文工具")
    job = command("quotes-update", _quotes_update, help="按北京时间检查并更新市场与自选股，不启动网页服务")
    job.add_argument("--json", action="store_true", help="输出两路安全诊断")
    job.add_argument("--now", action="store_true", help="立即刷新自选股")
    command("quotes-schedule", _quotes_schedule, help="在本机为当前用户安装 macOS 收盘更新任务")
    quotes = command("quotes", _quotes, help="本机查看 Tushare 真实日线，仅按实际返回日期统计")
    quotes.add_argument("--refresh", action="store_true", help="从 Tushare 重新采集日线")
    quotes.add_argument("--port", type=int, default=8788)
    command("ingest", _ingest, help="校验七份 CSV 并计算摘要").add_argument("root", type=Path)
    mock = command("tushare-demo", _tushare_demo, help="离线模拟 Tushare Pro 分页采集与因子修订")
    mock.add_argument("--out", type=Path, default=Path("var/tushare-demo"))
    command("configure-tushare", _configure_tushare, help="在本机终端隐藏输入并保存个人 Tushare Pro 令牌")
    daily = command("daily", _daily, help="本地计算日频指标，可选发布只读快照")
    daily.add_argument("--day", type=day, required=True)
    daily.add_argument("--pool-id", default="WATCH01")
    daily.add_argument("--root", type=Path, help="默认使用内置的完整合成批次")
    daily.add_argument("--out", type=Path, help="保存整批数据的不可变快照")
    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
