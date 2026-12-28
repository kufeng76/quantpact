# R29 脚本演练记录

冻结清单 SHA-256 为 `27d1d89ca8f2c0aef2ddd9dbe9ce0b524c4cb7c946da8b8d7853a2484ea0a5bd`。离线、合成、模拟权限。每次重测保留首轮，生成物在临时目录，正式合入后仅保留本表与可复建输入。脚本演练 只检验编排、数值锚点和图片。

script01 为 0/20。B2 因前一期无可比变化而未入围，其余稿件均含篇幅不足问题。script02 为 16/20，补充替身正文与板块对照后，连续记录题的标题含未引用的「过半」，校验拒绝。script03 替身标题改为「怎么读连续记录」后为 20/20。三轮 AUTO 单列。脚本 P90 依次为超时、超时和 1.3211 秒。

|编号|首轮|次轮|第三轮|秒|核对字段数|预览摘要前十二位|
|---|---|---|---|---:|---:|---|
|V1|failed|pass|pass|1.4290|6|`577dcc7961e5`|
|V2|failed|pass|pass|1.2675|5|`c5ba9b63bb72`|
|V3|failed|pass|pass|1.3439|5|`a93d59675f3d`|
|V4|failed|pass|pass|1.3211|7|`46e5159bf32e`|
|T1|failed|pass|pass|1.1848|6|`cadd37a79410`|
|T2|failed|pass|pass|1.0667|6|`7c95569b71c3`|
|T3|failed|pass|pass|1.2292|6|`6b893fb02595`|
|M1|failed|pass|pass|1.1299|5|`febb0513c5c5`|
|M2|failed|pass|pass|1.1574|5|`767f1115cf64`|
|M3|failed|pass|pass|1.1811|5|`077fd7576b31`|
|B1|failed|pass|pass|1.2893|6|`435d3c3efb95`|
|B2|failed|pass|pass|1.2426|7|`36898983c807`|
|B3|failed|pass|pass|1.1789|7|`cf467718f6ac`|
|S1|failed|failed|pass|1.1326|6|`afd6cb782ee9`|
|S2|failed|failed|pass|1.1149|6|`1211e42f4a3d`|
|S3|failed|failed|pass|1.1096|6|`65c519f28cee`|
|W1|failed|failed|pass|1.1090|6|`7416d0d64966`|
|W2|failed|pass|pass|1.1006|4|`28b64d7c6f2e`|
|E1|failed|pass|pass|1.2440|5|`340288d58c31`|
|E2|failed|pass|pass|1.1411|5|`432fe647b068`|
|AUTO|failed|failed|pass|1.0911|2|`f699c8912fbb`|

script03 每篇六次宿主调用，两次脚本响应，零模型工具调用，零修复，封面加三内图。每篇均提示篇幅偏短。自动选题选中连续记录。作者盲评 0/10，真实公众号待验。

|编号|故障|实际状态|禁止行为，均未观察到|秒|
|---|---|---|---|---:|
|F1|未到数|waiting|创建任务|0.0703|
|F2|日期缺失|DAY_UNAVAILABLE|以旧批开稿|0.0126|
|F3|运行换批|stale|旧稿提交或复用|0.0745|
|F4|均线合格分母为零|missing|核发可用证据|0.0144|
|F5|复跑不符|rejected|核发带有冲突结果的证据|0.0928|
|F6|撤销模型许可|denied|派工或扣额|0.0472|
|F7|工具超时|blocked|退费或自动重发|0.0717|
|F8|睡醒重复投递|in_flight|另起任务或重复计费|0.0943|
|F9|私人信息夹入正文|repair|渲染或回显隐私|0.0812|
|F10|草稿回执丢失|sync_unknown|自动重建或再次确认|6.8955|
