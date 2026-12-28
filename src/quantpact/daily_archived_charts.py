"""Frozen local presentation defaults for early R29 author editions only."""

# Count charts before the caption explicitly allowed several equally long bars.
LEGACY_PARTITION = "横条按各组家数画长短，最长的一行占满横轴。"

# 951ccc7f used the first heading as its cover subtitle.
_FIRST = {
    "ma_and_daily": ("站上均线和当日收涨", "收盘相对谁更高",
                      "{{ma_share}}。均线看收盘所处的位置，日涨跌看相对前收盘的变化。"),
    "denominators": ("各自的分母怎么选", "哪些股票进入分母",
                      "{{stock_count}}。计算日涨跌时，即便均线历史不足，仍可保留当日记录。"),
    "eligibility_partition": ("把历史不够的股票单列", "能算均线和不能算的股票",
                               "{{ma_missing}}。缺少足够记录时，无法判断收盘和均线的相对位置。"),
    "tail_sensitivity": ("把同向变化居前的成员单列", "剔除前后，净额怎么算",
                          "剩余净额为{{value:rest_one}}。中间一档只剔除与原净额同向的成员。"),
    "tail_sizes": ("门槛和实际家数有多远", "换档时，哪些成员算在内",
                    "中间一档实际剔除{{value:removed_one}}。边界并列时，同样幅度的成员都算在内。"),
    "historical_net": ("换个日期再做这道减法", "相邻观测的成交额差",
                        "末期共同样本净变化为{{value:common_net}}。折线记录剔除前的差额，各期名单可能不同。"),
    "daily_cash": ("把成交和上涨面放在同一条时间线上", "成交额和上涨面同步吗",
                    "末期{{up_share}}。沿同一日期上下读图，成交额按金额合计，上涨面按家数计算。"),
    "common_turnover": ("只留两期都在的股票", "固定名单之后",
                         "{{common_up_share}}。把新来和缺席的成员放在一旁，才能对照同一批股票。"),
    "historical_pairs": ("成交更活跃时，哪些情况出现过", "成交额变大时的上涨面",
                          "{{breadth_flat}}。只统计成交额高于前期的配对，其他配对未列入图中。"),
    "board_returns": ("按每只股票等权来排", "板块等权涨跌幅排名",
                       "{{board_return}}。显示值相近时，先读左侧名次。"),
    "board_up_shares": ("再按板内上涨占比排序", "板内上涨占比排名",
                         "{{board_up_share}}。板内收涨家数作分子，板内有记录的家数作分母，平盘也在分母内。"),
    "board_spread": ("首位名单和首尾差距", "同组板块的首尾差距",
                      "{{spread}}。这里比较的是等权涨跌幅最高和最低的板块，不是名次差。"),
    "daily_breadth": ("这段连续记录有多长", "每天有多少股票收涨",
                       "{{up_share}}。从末期往前数，遇到已知空日也要停下。"),
    "first_half_comparison": ("前后两段分别看", "前后两段的出现频率",
                               "{{last_half_share}}。这里数的是符合条件的观测期，分母也按期数算。"),
    "breadth_range": ("把末期放回整个窗口", "上涨面的范围和中位水平",
                       "{{window_median}}。把各期占比从小到大排列，取中间位置的水平。"),
}

# 0ef5f13 introduced the later chart titles and separate cover subtitles.
_TITLES = {
    "ma_and_daily": "站上均线占比与当日上涨占比",
    "denominators": "历史合格家数与当日样本家数",
    "eligibility_partition": "按均线判定结果分组的家数",
    "tail_sensitivity": "原净额与各档剔除后的剩余净额",
    "tail_sizes": "各档预设与实际剔除家数",
    "historical_net": "逐对共同样本的原净额",
    "daily_cash": "逐日成交额与上涨占比",
    "common_turnover": "共同样本成交额与上涨占比",
    "historical_pairs": "按上涨占比变化分组的配对数",
    "board_returns": "板块等权涨跌幅排名",
    "board_up_shares": "板内上涨占比排名",
    "board_spread": "同组板块等权涨跌幅首尾差",
    "daily_breadth": "逐日上涨占比",
    "first_half_comparison": "前后段上涨占比达标频率",
    "breadth_range": "上涨占比最低值、中位数与最高值",
}
_SECOND = {
    "ma_and_daily": "{{ma_share}}。横条旁的分子各按自己的条件统计，收涨的股票也可能站上均线。",
    "denominators": "{{stock_count}}。用合格家数除以这个数，才知道均线覆盖了当日样本的多大部分。",
    "eligibility_partition": "{{ma_missing}}。核对均线合格家数时，只加站上与合格未站上这两组。",
    "tail_sensitivity": "中间一档剩余净额为{{value:rest_one}}。各档都从原样本扣起，读剩余净额时都与原净额对照。",
    "tail_sizes": "中间一档实际剔除{{value:removed_one}}。同向候选不足时，横条会在预设刻线前停下。",
    "historical_net": "末期共同样本净变化为{{value:common_net}}。检验剔除后是否跨过零线，还要另算当时的剩余净额。",
    "daily_cash": "末期{{up_share}}。下图按家数计算，成交额再大也不会得到额外权重。",
    "common_turnover": "{{common_up_share}}。这里前后的分母相同，收涨的成员却未必相同。",
    "historical_pairs": "{{breadth_flat}}。只计逐日样本成交额严格高于前期的配对，按未舍入的占比分组。",
    "board_returns": "{{board_return}}。显示值相同也要看左侧名次，排名用的是未舍入值。",
    "board_up_shares": "{{board_up_share}}。分母取各板块有记录的家数，横条相同也未必有同样多的股票收涨。",
    "board_spread": "{{spread}}。相邻点所含板块相同，各板块里的股票却可能有进出。",
    "daily_breadth": "{{up_share}}。从末期往前数，碰到压线的点就停，已知空日也会截断连续记录。",
    "first_half_comparison": "{{last_half_share}}。每段用自己的观测期数作分母，段长不同时不能只比达标期数。",
    "breadth_range": "{{window_median}}。排序后若有两个居中的占比，就取它们的平均值。",
}

# be8f95c changed just these two captions before the later reading cues.
_REVISED = {
    **_SECOND,
    "tail_sizes": "中间一档实际剔除{{value:removed_one}}。横条末端与刻线看似重合时，仍要核对标注的预设家数和实际家数。",
    "daily_breadth": "{{up_share}}。折线只供定位，收涨家数严格多于其余家数才达标。已知空日也会截断连续记录。",
}


def prior_title(spec):
    """The title shared by later R29 defaults, even if editorial titles change."""
    return spec.model_copy(update={"title": _TITLES[spec.series_ids[0]]})


def templates(article, defaults):
    """Return only local sets compatible with this exact generation of body references."""
    if any("{{guide:" in c.caption or "{{period:" in c.caption for c in defaults):
        # A method variant can hide the old or the new default. The original
        # checkpoint disambiguates the two when restoring that chart.
        for i, chart in enumerate(defaults):
            if chart.caption.startswith("{{guide:ma_missing}}。") and not chart.caption.endswith(LEGACY_PARTITION):
                legacy = chart.model_copy(update={"caption": "{{guide:ma_missing}}。" + LEGACY_PARTITION})
                return defaults, (*defaults[:i], legacy, *defaults[i+1:])
        return (defaults,)
    keys = [c.series_ids[0] for c in defaults]
    if (article.cover.subtitle == article.blocks[0].heading
            and tuple(b.heading for b in article.blocks) == tuple(_FIRST[k][0] for k in keys)):
        first = tuple(c.model_copy(update=dict(title=_FIRST[k][1], caption=_FIRST[k][2]))
                      for c, k in zip(defaults, keys, strict=True))
        return (first,)

    def captions(table):
        return tuple(c.model_copy(update=dict(title=_TITLES[k], caption=table[k]))
                     for c, k in zip(defaults, keys, strict=True))

    return defaults, captions(_SECOND), captions(_REVISED)
