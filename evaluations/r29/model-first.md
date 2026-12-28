# 第 16 项本机模型首轮记录

本机隔离试验，合成演练，禁止上传。固定题 20 个，另加完全自动选题 1 个。仅本机预览、失败和需要人工接管均不能作为合格文章。耗时为实际到预览或停止的秒数，合格稿的 P90 另按失败计超时。逐例记录未附调用材料。

|编号|题型|结果|本机步骤|模型请求|返修|秒|输入 / 输出 token|程序记录|
|---|---|---|---:|---:|---:|---:|---:|---|
|V1|volume_breadth|blocked|5|2|1|43.7|900 / 741|direction、invalid、unsafe|
|V2|volume_breadth|blocked|5|2|1|53.5|991 / 1334|direction、invalid、meta、number、unsafe|
|V3|volume_breadth|blocked|7|3|2|55.4|1346 / 1395|claim、direction、meta、number|
|V4|volume_breadth|blocked|7|3|2|48.2|1242 / 1013|claim、direction、invalid、unsafe|
|T1|turnover_concentration|private_only|8|3|1|93.0|6793 / 1813|meta、length、manual|
|T2|turnover_concentration|blocked|7|3|2|50.1|1490 / 1149|claim、direction、number|
|T3|turnover_concentration|blocked|7|3|2|39.6|1416 / 968|claim、meta、number、unsafe|
|M1|ma20_breadth|private_only|8|3|1|111.6|9524 / 1893|claim、meta、number、length、manual|
|M2|ma20_breadth|private_only|8|3|1|90.2|9459 / 1151|claim、number、length、manual|
|M3|ma20_breadth|private_only|10|4|2|178.8|9862 / 5915|direction、invalid、number、unsafe、manual|
|B1|board_rank|private_only|10|4|2|87.1|6812 / 1610|claim、direction、meta、number、unsafe、length、manual|
|B2|board_rank|blocked|7|3|2|62.5|1451 / 1597|direction、number、unsafe|
|B3|board_rank|blocked|7|3|2|57.8|1434 / 1417|claim、direction、meta、number、unsafe|
|S1|breadth_streak|blocked|7|3|2|51.0|1220 / 1083|claim、direction、number|
|S2|breadth_streak|blocked|7|3|2|51.3|1322 / 1183|direction、history、meta、schema|
|S3|breadth_streak|blocked|7|3|2|47.5|1221 / 1112|direction、history、number、schema、unsafe|
|W1|breadth_streak|private_only|8|3|1|117.7|7374 / 2676|meta、unsafe、length、manual|
|W2|ma20_breadth|private_only|8|3|1|162.5|9484 / 1993|number、length、manual|
|E1|indicator_explainer|blocked|7|3|2|48.1|1224 / 1056|meta、number、unsafe|
|E2|indicator_explainer|blocked|7|3|2|50.6|1247 / 1185|claim、direction、invalid、number、unsafe|
|AUTO|breadth_streak|blocked|7|3|2|56.6|1277 / 1332|claim、invalid、meta、unsafe|

blocked 为停稿，private_only 为仅供本机核对，ready 为等待作者确认。类别记录包括首稿、返修及审校中途的反馈。number 为无核验的数量，direction 为方向，claim 为无据判断，unsafe 为文字边界，meta 为混入写作或流程说明，invalid 为回执格式错误，length 为篇幅提示，manual 为需人工复核。用量只加总模型实际返回的计数，缺失不推估。
