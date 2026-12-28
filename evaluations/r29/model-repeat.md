# 第 16 项本机模型返修提示改进后复验

本机隔离试验，合成演练，禁止上传。固定题 20 个，另加完全自动选题 1 个。仅本机预览、失败和需要人工接管均不能作为合格文章。耗时为实际到预览或停止的秒数，合格稿的 P90 另按失败计超时。逐例记录未附调用材料。

|编号|题型|结果|本机步骤|模型请求|返修|秒|输入 / 输出 token|程序记录|
|---|---|---|---:|---:|---:|---:|---:|---|
|V1|volume_breadth|blocked|7|3|2|70.6|1709 / 1338|claim、direction、meta、number|
|V2|volume_breadth|blocked|7|3|2|49.1|1667 / 1117|claim、direction、unsafe|
|V3|volume_breadth|blocked|7|3|2|38.3|1583 / 872|claim、direction、meta|
|V4|volume_breadth|blocked|7|3|2|51.1|1672 / 1117|claim、direction、meta、number、unsafe|
|T1|turnover_concentration|blocked|7|3|2|55.4|1957 / 1353|claim、direction、meta、number、unsafe|
|T2|turnover_concentration|blocked|7|3|2|43.8|1783 / 1026|direction、distribution、invalid、meta、number|
|T3|turnover_concentration|blocked|7|3|2|42.5|1780 / 1063|claim、distribution、meta、number、unsafe|
|M1|ma20_breadth|blocked|7|3|2|48.0|1689 / 1159|claim、direction、meta、unsafe|
|M2|ma20_breadth|private_only|8|3|1|113.0|10077 / 2258|claim、direction、unsafe、manual|
|M3|ma20_breadth|blocked|7|3|2|44.3|1551 / 1070|claim、invalid、meta、unsafe|
|B1|board_rank|blocked|7|3|2|68.8|1957 / 1665|claim、direction、meta、number、unsafe|
|B2|board_rank|blocked|7|3|2|59.5|1907 / 1562|claim、direction、meta、number、unsafe|
|B3|board_rank|blocked|7|3|2|33.9|1593 / 844|claim、meta|
|S1|breadth_streak|blocked|7|3|2|66.3|1758 / 1592|claim、direction、number|
|S2|breadth_streak|private_only|10|4|2|81.7|8220 / 1336|direction、meta、length、manual|
|S3|breadth_streak|private_only|10|4|2|78.1|8137 / 1202|unsafe、length、manual|
|W1|breadth_streak|private_only|10|4|2|89.7|8401 / 1385|claim、number、manual|
|W2|ma20_breadth|private_only|8|3|1|79.1|9680 / 793|claim、length、manual|
|E1|indicator_explainer|blocked|7|3|2|51.7|1737 / 1204|claim、invalid、meta、unsafe|
|E2|indicator_explainer|private_only|8|3|1|88.5|9898 / 1116|claim、meta、number、length、manual|
|AUTO|breadth_streak|blocked|7|3|2|37.6|1530 / 848|claim、unsafe|

blocked 为停稿，private_only 为仅供本机核对，ready 为等待作者确认。类别记录包括首稿、返修及审校中途的反馈。number 为无核验的数量，direction 为方向，claim 为无据判断，unsafe 为文字边界，meta 为混入写作或流程说明，invalid 为回执格式错误，length 为篇幅提示，manual 为需人工复核。用量只加总模型实际返回的计数，缺失不推估。
