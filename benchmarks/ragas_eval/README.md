# 金融知识库评估

[在线查看本轮交互报告](https://mrapple33.github.io/fina_rag/benchmarks/reports/ragas-20261221-2118/report.html)，可按领域筛选、按回答正确性排序或展开逐题证据。也可下载 [HTML 文件](../reports/ragas-20261221-2118/report.html) 离线查看。报告包含 30 道题的原始回答、实际上下文、黄金答案、裁判标注和五项指标。所有统计按问题等权平均。

## 题集

[golden.jsonl](golden.jsonl) 采用 UTF-8 编码，每行仅含 `question`、`ground_truth`。每题独立提问。答案依据导入版本编写，保留文中的机构名称与时间口径，未按外部法规更新。

| 编号 | 领域 | 文档 |
| --- | --- | --- |
| B01–B10 | 银行 | 商业银行法、商业银行资本管理办法、商业银行金融资产风险分类办法、存款保险条例 |
| S01–S10 | 证券 | 证券法、证券投资基金法、上市公司信息披露管理办法 |
| I01–I10 | 保险 | 保险法、保险销售行为管理办法、人身保险公司保险条款和保险费率管理办法、财产保险公司保险条款和保险费率管理办法 |

本版从原题集中保留银行 01、03、06、09、11、12、16、17、19、20，证券 01、03、07、08、10、11、15、16、19、20，保险 01、04、05、09、10、13、14、16、19、20，分别重新连续编号。共 3 道事实、11 道情景、4 道对比、6 道多条款和 6 道跨文档题。只覆盖可回答问题，不衡量拒答。

[sources.jsonl](sources.jsonl) 与题集逐行对应。每题附编号、题型、文件名、条号、从 1 开始且含首尾的行号区间，以及按 LF 拼接选中行计算的 SHA-256。校验脚本从 `data/uploads/md` 查找文件。给命令加上 `--show I10` 可对照原文。

## 运行

以下 PowerShell 命令均从项目根执行。采集和向量化使用项目 Python 3.14 环境，RAGAS 0.4.4 使用单独的 3.11 环境。当前机器已完成安装。在新环境中可执行一次下列命令。

```powershell
uv venv --python 3.11 benchmarks/ragas_eval/.venv
uv pip install --python benchmarks/ragas_eval/.venv/Scripts/python.exe ragas==0.4.4
```

启动根目录说明中的 BGE-M3 服务后，直接使用项目的检索图和 `.env`。不需要启动 Web 后端。采集会调用已配置的生成模型、向量服务、Milvus、重排服务及已启用的 MCP，可能消耗额度。只传入问题和空历史，不写会话，不将参考答案或来源索引送入检索。上下文来自 `build_prompt` 完成预算裁切后的分段，采集时会校验拼接文本与生成输入一致。

```powershell
$py = ".\.venv\Scripts\python.exe"
$judge = ".\benchmarks\ragas_eval\.venv\Scripts\python.exe"
$run = "benchmarks/reports/ragas-$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py -X utf8 benchmarks/ragas_eval/verify_golden.py
& $py -X utf8 -m benchmarks.ragas_eval.collect $run --workers 3
& $py -X utf8 -m benchmarks.ragas_eval.prepare $run
```

采集逐题保存，若服务报错可在同一目录续跑。更换配置或需要重新采样时新建目录。首次执行 prepare 生成裁判模板。将本次的 `samples.jsonl` 和模板交给 Codex 逐题审阅。命令行不会自动调用当前聊天中的助手，也不调用被测模型给自己评分。新一轮需重新裁判。评分程序验证四项输入的摘要，报告生成时也会核对裁判记录摘要。

**复算本轮**可跳过上述采集和标注，设置 `$run = "benchmarks/reports/ragas-20261221-2118"` 并沿用上述两个 Python 路径。以下命令使用填好的裁判记录计算分数。

```powershell
& $py -X utf8 -m benchmarks.ragas_eval.prepare $run
& $judge -X utf8 -m benchmarks.ragas_eval.score $run
& $py -X utf8 -m benchmarks.ragas_eval.report $run
```

向量文件已存在时可以跳过第二次 prepare，将直接复用本轮向量。仅重建 HTML 时执行最后一条即可。评分和报告不调用在线模型。结果目录含原文，外发前应检查数据范围。

## 裁判与指标

本轮由编写题集的 Codex 助手作出语义判定，已知原问题和参考答案，未盲评。评分时用 `ReplayJudge` 将判定提供给 `ragas.metrics.collections` 中的指标类，所有分数由 RAGAS 计算。这里的回放依赖 0.4.4 版的结构化响应和调用顺序。若响应为空、没有检索上下文或没有可判断的主张，当前评分程序会明确报错，避免默默排除样本。

| 指标 | 本轮判定方法 |
| --- | --- |
| [faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | 按回答中的独立事实检查上下文是否支持，允许结合题设进行直接计算。相同结论去重 |
| [answer_relevancy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_relevance/) | 从回答反推三个问题，使用项目 BGE-M3 稠密向量计算它们与原题的平均余弦相似度。完全回避回答时置零 |
| [context_precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/) | 对照标准答案，按原顺序判定每段是否有用。对有用段所在位置的累计精确率求均值。无关尾段可能不降低此分 |
| [context_recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/) | 统计参考事实中能从检索内容得到支持的比例 |
| [Answer Correctness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_correctness/) | 事实 F1 占 75%，原答与标准答案的余弦相似度占 25%。独立补充事实若超出标准答案也计入 FP，不能据此认定其内容虚假 |

## 发布报告

GitHub Pages 从 `gh-pages` 分支的根目录发布。更新报告时，将审核过的 `report.html` 按原目录结构放入该分支，保留历史报告，并更新该分支的 `index.html` 和主分支两份 README 中的链接。

## 每轮产物

- `run.json` 记录开始时间与模型、向量设备、检索参数。未保存密钥。
- `samples.jsonl` 保存四要素及改写问题、引用、领域、分支错误和耗时。context 为有序字符串数组。
- `judgments.jsonl` 中，context_useful 按原始顺序逐段标 0/1。reference 列出黄金事实，每项 matched 表示原答是否覆盖，support 给出从 1 开始的代表性支持片段编号，空数组表示缺少支持。additional 列出原答新增的独立事实及其支持片段。reverse_questions 给出三个反向问题。noncommittal 表示整段回避回答。note 记录简短评语。
- `vectors.json` 为本地可重建的稠密向量缓存，已忽略。
- `scores.jsonl` 保存按 id 关联的五个原始指标，`report.html` 可离线筛选和查看证据。
