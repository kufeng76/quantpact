"""Synthetic daily workflow setup shared by tests and offline fault drills."""

COPY = dict(
    title="成交额变了，先看谁在变",
    alternatives=["名单相同，交易节奏相同吗", "并列的股票该怎么算"],
    summary="把同向变化居前的成员单列出来，再看其余股票的合计，才知道这个差额能代表谁。",
    lead="成交额的变化能代表名单里的股票的交易情况吗？先把名单里新来和暂缺的名字放在旁边。",
    observation=[
        "把两张成交单摊开，找出都能看到的名字。只对这些股票逐个计算成交额的差，再合到一起。",
        "就能避开名单进出带来的干扰。不过，合计看不见名单内部的差异。",
        "有的股票前后相差很远，有的几乎没有动静，它们在总数里却只留下相抵之后的痕迹。",
    ],
    comparison=[
        "边界上若有好些股票的变化幅度相同，按代码挑选就会把情况相同的名字拆开。",
        "把它们都算进去，再回头检查实际划出去的范围。换档时要从原来的名单重新排起。",
        "若划出去的仍是同样的成员，几档结果就不能当成互相独立的证据。",
    ],
    context=[
        "把相邻日期连起来看，每次都得重新找共同成员。今天能配对的股票，往前找未必也在。",
        "还要分清原名单的净变化和剔除后的结果。",
        "前者标在折线上，后者得回到相应日期的名单里重算。",
    ],
    caution="这种算法只是在账面上换个范围，无法还原这些交易缺席时其他人会如何选择。",
    follow_up="等新记录到齐，边界上还会有同样的并列现象吗？",
)


def _published(tmp_path, *, offset=0):
    from datetime import datetime, timedelta

    from quantpact.common import ZONE
    from quantpact.market import publish

    market = tmp_path / "market"
    market.mkdir(exist_ok=True, mode=0o700)
    day = datetime.now(ZONE).date() + timedelta(days=offset)
    days = {}
    for i in range(12):
        values = [15, 15, 8, 10, 10, 10, 10] if i == 11 else [10, 10, 10, 10, 10, 10, 10 + (10 - i) % 3]
        rows = {f"600{n:03}.SH": ["10", "10", str(value * 100000)] for n, value in enumerate(values)}
        days[str(day - timedelta(days=11 - i))] = rows
    return publish(
        market,
        dict(
            source="tushare.daily",
            days=days,
            empty=[],
            reference=list(rows),
            fetched=f"{day}T16:31:00+08:00",
            indices={},
            sectors={},
            industries={},
            limits=None,
        ),
    )


def _authorize(tmp_path, *actions):
    from datetime import datetime, timedelta, timezone

    from quantpact.daily_policy import MODEL_ACTIONS, Grant, OperatorSettings

    settings = OperatorSettings(tmp_path / "daily")
    settings.set_mode("live")
    for action in actions:
        settings.set_grant(
            Grant(
                action=action,
                model="host:chosen" if action in MODEL_ACTIONS else None,
                account_alias="author",
                basis="PRIVATE_SENTINEL",
                enabled=True,
                licensed=True,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
    return settings


def _trusted(tmp_path, model="host:chosen", **kwargs):
    from quantpact.daily_controller import local_controller

    return local_controller(
        root=tmp_path / "daily",
        market_root=tmp_path / "market",
        model=model,
        account_alias="author",
        **kwargs,
    )


def authorized_market(tmp_path, monkeypatch):
    from quantpact.daily_article import READER_ACTIONS

    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / ".local/share/quantpact"
    folder.mkdir(parents=True)
    _published(folder)
    _authorize(folder, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    return folder


def write(service, job, revision, payload=COPY, *, review=False):
    step = service.prepare(job, revision)
    return service.submit(job, revision, step["stage"], step["request_id"], payload, request_critique=review)


def sample(tmp_path):
    from quantpact.daily_controller import local_controller

    service = local_controller(root=tmp_path)
    job = service.open()["job_id"]
    assert write(service, job, 1)["state"] == "private_only"
    return service, job
