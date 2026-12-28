# 日频计算与快照复验

> 历史记录，适用于 R24 或更早版本。原命令、文件位置和部署方式请在相应历史提交中复核。当前版本见 [R25 使用与恢复](baseline-r25.md)。

[项目首页](../README.md) · [验证记录](STATUS.md) · [完整合成数据](../examples/daily)

## 从同一批模拟数据核对一次

```sh
uv run --locked quantpact ingest examples/daily
uv run --locked quantpact daily --day 2026-12-09
uv run --locked quantpact daily --day 2026-12-10
uv run --locked quantpact daily --day 2026-12-16 --out var/releases
```

两次跨日查询分别指向两个成员版本。12 月 9 日，A、B、C、D、F、G 在池内。10 日起 G 退出、E 上市入池。F 整日停牌，留在池内但不计应到。12 月 16 日 B 盘中临停，已有有效日线，参与统计。E 仅有 5 根日线，可以计算涨跌，不能进入均线分母。

| 12 月 16 日指标 | 预期 | 可复核的依据 |
|---|---:|---|
| traded_count | 5 | A 至 E |
| up_count | 2 | A、B |
| down_count | 2 | C、D |
| flat_count | 1 | E |
| ma20_eligible_count | 4 | A 至 D |
| above_ma20_count | 2 | A、C |

每天用当日收盘与输入的除权参考昨收进行十进制比较。均线按每只股票截至当日的最近 20 根有效日线计算。只跳过有证据的休市和整日停牌。允许已核验的入池前行情。把各日收盘乘当日复权因子，比较当日乘积的 20 倍与窗口乘积总和。严格大于才计入，不预先舍入。等于均线、样本不足、历史未知分别表示为合格未站上、不合格、趋势批次阻断。

## 采集与对账

一个批次包含一只股票池、一个显式日历和[七类文件](local-host.md)。证券代码为合成标识。日历逐自然日提供 OPEN / CLOSED。证券状态为 TRADE、INTRADAY 或 SUSPENDED。上市日期、成员加入日含当天，退市日期和离开日不含当天。上市与入池是两个独立边界。

- `pool_version` 按池标识、有效成员及其生效日起算。排序、短暂停牌和价格变化不改变这个版本。未来退出不会回写当天的版本。
- `source_revision` 来自独立清单。名单和应到数先于行情确定，不能由实到数倒推。逐日对比证券集合并检查重复、缺少、多出、等量错股。历史窗口同样按当时的成员核验。
- `input_digest` 对七份输入原始字节生成摘要。它和快照文件摘要的用途不同。
- 格式错误、重复键、非法数值和上市区间在读取时拒绝。缺日历、成员或状态依据时不猜测。历史断档、缺因子行或历史清单未就绪只阻断相关趋势。未上市满 20 根有效日线必须有可核实的上市日期。
- 当日缺行情、应到清单缺失或状态未就绪时，单日命令以非零状态退出，不输出计数。按其他完整日期发布整批快照时，核验不通过的日期只记录阻断状态和原因，不写入该组事实。无法确定应到集合的结构性错误会中止整批发布。

## 回放与故障复验

```sh
uv run --locked quantpact daily --day 2026-12-16 --root examples/synthetic
uv run --locked quantpact daily --day 2026-12-11 --root examples/synthetic
uv run --locked pytest tests/test_universe.py tests/test_snapshot.py -q
```

第一条对故障批次返回当天四项行情指标和 HISTORY_NOT_READY。第二条应以 MISSING_SYMBOL 退出。历史样本尚未覆盖到窗口起点时，CALENDAR_MISSING 表示缺少历史日历，不能当成新股样本不足。

快照写在同一父目录的临时目录，核验后将 SQLite 和 release.json 一并重命名。相同输入和相同计算结果复用目录并核对摘要。修订另存，文件设为只读。文件属主仍能修改权限，摘要用于复核，不提供对抗恶意篡改的存储保证。输入数据需自行留存，快照反映本次重算，不能证明过去某时刻已经可见。

在 SQLite 以只读模式打开命令返回的 snapshot 文件，按当日状态核对行数。下面的查询只返回两个批次都就绪的日期。

```sql
SELECT day, pool_id, count(*) AS traded_count,
       sum(direction='UP') AS up_count, sum(direction='DOWN') AS down_count,
       sum(direction='FLAT') AS flat_count, sum(eligible) AS ma20_eligible_count,
       sum(above) AS above_ma20_count
FROM market_flags JOIN trend_flags USING(day,pool_id,symbol)
JOIN market_batch AS m USING(day,pool_id)
JOIN trend_batch AS t USING(day,pool_id)
WHERE day='2026-12-16' AND pool_id='WATCH01' AND m.state='READY' AND t.state='READY'
GROUP BY day,pool_id
```

此查询用于核对样例。在全池确认停牌时事实表没有行，应对照两份就绪清单的 expected_rows 为 0 和程序返回的六个 0。evidence 表保留每日成员、应到名单、池版本和来源修订号。六个产品均可通过[工作台和双协议演示](workbench.md)复验。
