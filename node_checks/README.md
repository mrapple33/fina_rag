# 导入与检索节点验证

## 图谱扩展召回单节点

[graph_expand.py](graph_expand.py) 直接构造融合结果和一个模拟网页，只调用 `graph_expand`。
真实用例按 [样本](data/graph_expand.json) 读取已回填文档，跳过向量化、重排和生成。
检查关联路径、原文、批次、去重、候选顺序和输入是否被修改。

~~~powershell
uv run python -m node_checks graph_expand_bank
uv run python -m node_checks graph_expand_sec
uv run python -m node_checks graph_expand_ins
uv run python -m node_checks graph_expand
uv run python -m node_checks graph_expand_range_bank
uv run python -m node_checks graph_expand_range_sec
uv run python -m node_checks graph_expand_range_ins
uv run python -m node_checks graph_expand_range_sec06
~~~

[连续条款样本](data/graph_ranges.json)要求输入块只写明区间，且返回的 `REFERENCES` 路径指向区间内部的指定条文。每次只调用一次 `graph_expand`，沿用项目配置的候选上限。
另可用 `uv run python -m node_checks graph_expand_range_sec06_full` 将该用例的扩展上限临时设为 12，检查第十八条至第二十四条的正文是否全部召回，不改动 `.env`。

三领域联合快照写入 [results/graph_expand.json](results/graph_expand.json)，含真实原文，仅保留在本地。
使用 `uv run python -m node_checks graph_expand_control` 可单独执行模拟两库的对照用例。

## 知识库优先与回答排版

以下用例分别构造输入，不连接外部服务。三个单节点命令使用默认优先策略并输出 JSON 到 `results/`。

~~~powershell
./.venv/Scripts/python.exe -X utf8 -m pytest -q node_checks/test_local_priority.py
./.venv/Scripts/python.exe -X utf8 -m node_checks local_priority
./.venv/Scripts/python.exe -X utf8 -m node_checks build_prompt
./.venv/Scripts/python.exe -X utf8 -m node_checks generate_priority
~~~

下方浏览器检查同时覆盖 Markdown 流式渲染、历史表格、引用标签、加权详情和纯文本输入。

## 导入记录及页面

从项目根运行 `./.venv/Scripts/python.exe -X utf8 -m pytest -q node_checks/test_ingest_history.py`。接口测试使用内存和虚拟账号。数据库测试需要已建表的 `POSTGRES_DSN` 和临时表权限，在独立事务里创建同名临时表，验证成功、重启中断、断线补写和回放后回滚。没有配置 DSN 时跳过该项。

前端检查使用本机 Chrome、静态构建和模拟请求。截图写入 `node_checks/results`，脚本不会连接应用后端。PowerShell 可执行以下命令。

~~~powershell
npm --prefix app run build
npm install --prefix node_checks/work/ui --no-audit --no-fund --ignore-scripts playwright-core
$env:NODE_PATH = (Resolve-Path node_checks/work/ui/node_modules).Path
node node_checks/check_frontend.cjs
~~~

## 结构化切块单节点复测

使用 [虚构规章](data/clauses.md) 检查混排标题和条号。以下命令都离线运行，不写入 Milvus。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m node_checks chunk_clauses
.\.venv\Scripts\python.exe -X utf8 -m node_checks chunk
.\.venv\Scripts\python.exe -X utf8 -m pytest -q node_checks/test_chunking.py
~~~

在最小 200、最大 600、重叠 100 字符的配置下，[条文报告](results/chunk_clauses.json) 应有 4 块。公告单独保留，第一、二条和第三、四条分别合并，第五条独立。核对 `delta` 仅包含 `chunks`，`after` 中的原始输入未变。[长文报告](results/chunk.json) 另检验超长正文、表格和图片。

## 本机向量服务单节点复测

按 [启动说明](../README.md) 启动向量服务，确认健康检查返回 ready。以下命令逐条执行。每次单独构造输入并调用一个节点，使用真实本机 BGE-M3 和模拟 Milvus。HyDE 会调用已配置的 LLM。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m node_checks embed_store
.\.venv\Scripts\python.exe -X utf8 -m node_checks hybrid_search
.\.venv\Scripts\python.exe -X utf8 -m node_checks hyde_search
~~~

| 节点 | 独立输入 | 本次 state 增量 |
|---|---|---|
| [embed_store](results/embed_store.json) | [三个虚构文本块](data/embed_bank.md)，按 2 + 1 提交 | stored_count 为 3 |
| [hybrid_search](results/hybrid_search.json) | [模拟问题及领域](data/search.json) | hybrid_docs 有 1 条模拟命中 |
| [hyde_search](results/hyde_search.json) | 同一个独立问题，实际编码 LLM 生成的假想段落 | hyde_docs 有 1 条模拟命中 |

报告中的 embedding_calls 记录每批 HTTP 状态、条数、服务进程号、设备与精度。核对各次调用 PID 一致，设备为 xpu:0。每个报告都保存原始输入、节点返回值、合并快照及事件，不保存向量值。另可运行 `.\.venv\Scripts\python.exe -m pytest -q node_checks/test_embedding_client.py` 离线验证客户端异常处理。

## MinerU 单节点复测与 Conda 设备检查

[mineru_live](results/mineru_live.json) 仅调用 convert_mineru。真实上传[虚构 PDF](data/mineru_demo.pdf) 前校验文件摘要，需配置官方 v4 地址和令牌，可能消耗解析额度。此次请求耗时 16.375 秒，云端状态依次为 waiting-file、pending、done。节点事件为 running、done。输入未被修改，返回值仅含 md_path。对应的 Markdown 保留在 results/mineru/md 下，中文正文与表格两行的金额、期限均通过核对。报告中的 after 是本地合并快照。

从项目根目录执行以下命令即可复测。已提供 PDF，无需重新生成。[生成脚本](make_mineru_pdf.py) 使用 ReportLab 和 Windows 微软雅黑，重新生成的文件若有变化，需先核对内容和摘要。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m node_checks mineru_live
~~~

[conda_xpu.py](conda_xpu.py) 在向量服务未启动时可独立检查本机模型。此脚本另行加载一次模型，会占用显存。[本机结果](results/conda_xpu.json) 显示 Python 3.11.18 和 torch 2.15.0+xpu 下，权重、输入、稠密和稀疏输出均在 xpu:0。

~~~powershell
$model = .\.venv\Scripts\python.exe -X utf8 -c "from api.core.config import settings; print(settings.bge_m3.model_path)"
conda run --no-capture-output -p D:\DevEnv\python_lib\py311 python -X utf8 node_checks\conda_xpu.py "$model"
~~~

## 初次验证记录

初次分别调用了导入图的 7 个节点和检索图的 13 个节点。共 35 个独立用例，27 项通过，4 项失败，4 项受限。统计包含服务检查和对照用例，不包含上述复测。没有启动服务或调用图的 invoke、stream。

### 初次发现的两项问题

1. 初测时后端环境为 PyTorch CPU 构建，启用 XPU 失败。现由 Conda py311 常驻进程独立编码，最新节点报告见本页顶部。
2. 初测时 MCP 搜索返回的 pages 数组没有被解析。现已支持 pages，复测结果见 [真实 MCP](results/mcp_web_search.json) 与 [离线对照](results/mcp_pages_control.json)。

[空结果对照](results/fusion_empty.json) 将两条本地通道报错和无错误字段的空 web_docs 作为模拟输入，fusion 返回空 candidates。因此看到“未找到”时，应同时检查召回错误及网络返回条数。

## 连接与权限

| 用例 | 本次观测 | 未验证范围 |
| --- | --- | --- |
| [postgres](results/postgres.json) | PostgreSQL 默认端口 5432 就绪，POSTGRES_DSN 为空 | 账号、数据库、users 表及 admin。填好 DSN 后此用例以只读事务检查表字段和管理员是否启用 |
| [minio](results/minio.json) | 9000 端口可用，凭据可列桶，fina-rag 尚不存在 | 创建桶、上传和删除权限 |
| [milvus](results/milvus.json) | 19530 端口可用，default 下未找到 fina_chunks | 真实建集合、索引、写入和向量查询 |
| [mongo](results/mongo.json) | 27017 端口 ping 正常，对两个配置集合按虚拟 ID 查询成功 | 不证明集合已存在，不建索引、不写入 |
| [auth](results/auth.json) | 本进程模拟身份签发和校验通过 | JWT_SECRET 为默认占位，后端使用临时密钥，重启后令牌会失效 |

桶和集合由业务代码在首次写入时按需创建，本次没有执行。没有登录虚拟机执行管理命令，也没有修改远端的服务、配置、索引或数据。

## 导入节点与 State

| 用例 | 输入与变化 |
| --- | --- |
| [save_file](results/save_file.json) | 临时文件移动到独立测试目录，校验 raw_path 和 SHA-256 doc_id |
| [convert_mineru](results/convert_mineru.json) | Markdown 直通，md_path 与 raw_path 一致 |
| [mineru_pdf](results/mineru_pdf.json) / [mineru_mock](results/mineru_mock.json) | MINERU_API_TOKEN 为空，真实 PDF 和 Word 转换受限。离线模拟四步 HTTP 交互并解压，校验 md_path 和内容 |
| [media_table](results/media_table.json) | 真实 LLM 给出 3700 元和 18 个月的摘要，保留原表 |
| [media_image](results/media_image.json) | 真实 VLM 识别图中 100 与 200。模拟 MinIO 接收上传，image_keys 从空列表变为 1 项，原列表也被修改，供失败清理使用 |
| [classify_domain](results/classify_domain.json) / [cleanup](results/cleanup.json) | 真实分类得到 banking。另造 other 输入，确认只清理临时目录并返回 error |
| [chunk](results/chunk.json) | 3 个正文块长度为 599、600、540，首两块重叠 100 字符，另有表格和图片各 1 块 |
| [embed_cpu](results/embed_cpu.json) | 真实 CPU 编码得到 1024 维稠密向量和 27 个稀疏非零项。模拟 Milvus 返回 stored_count 为 1 |

## 检索节点与 State

| 用例 | 输入与变化 |
| --- | --- |
| [load_session](results/load_session.json) | 使用真实 MongoStore 和模拟 MongoClient，history 按时间顺序返回 2 条消息 |
| [classify_intent](results/classify_intent.json) / [intent_chat](results/intent_chat.json) | 真实 LLM 将追问补全为“云帆银行的云帆定存多少钱起存？”，领域为 banking。闲聊返回 relevant 为 false |
| hybrid_search / hyde_search | 初测曾使用 CPU 对照。现已改为常驻服务复测，最新报告见本页顶部。原问题和真实 HyDE 假想段落分别编码，构造 COSINE 和 IP 请求，均带 banking 过滤和 Top 20。Milvus 命中由模拟客户端提供。假想段落含虚构数值，只用于召回 |
| [fusion](results/fusion.json) | 两路本地命中去重后保留 3 条，双路命中的 101 排第一，网络结果追加在末尾 |
| [rerank](results/rerank.json) | 真实 DashScope HTTP 200，4 条重排结果中正确条款排第一，得分约 0.99996 |
| [cliff_filter](results/cliff_filter.json) / [cliff_low](results/cliff_low.json) | 模拟分数 0.97、0.93、0.31、0.02 保留前两条。单条 0.02 也会因 RERANK_MIN_DOCS=1 保留，若希望严格拒绝低分可设为 0 |
| [build_prompt](results/build_prompt.json) | context 和 citations 中的本地和网络来源顺序一致 |
| [generate](results/generate.json) | 真实流式回答“云帆定存的起存金额为人民币 3700 元 [1]。”，引用先于正文，token 拼接与 answer 一致 |
| [chitchat](results/chitchat.json) / [not_found](results/not_found.json) | 真实闲聊含身份提醒，空候选返回固定提示，两者引用均为空 |
| [save_session](results/save_session.json) | 模拟 MongoClient 接收一对消息，核对 trace、引用和角色顺序 |

## 单独复测

从项目根目录运行，每次命令只选择一个用例。下方分别展示列出用例、核对当前设备和检查 MCP 的命令。真实模型和 MCP 调用可能消耗额度。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m node_checks --help
.\.venv\Scripts\python.exe -X utf8 -m node_checks embed_store
.\.venv\Scripts\python.exe -X utf8 -m node_checks mcp_web_search
```

- [check.py](check.py) 负责服务检查、事件采集和 State 快照。[ingest.py](ingest.py) 与 [retrieval.py](retrieval.py) 各自构造输入，不会读取上一个用例的输出。
- [data](data/) 存放虚构资料和检索样本。[results](results/) 保存每个用例最近一次执行的 JSON，重复运行会覆盖对应文件。本文记录初次验证结果，不随重跑自动更新。
- before 是输入深拷贝，delta 是节点返回值，after 是按当前节点字段覆盖规则合并的快照，events 记录节点及流式事件。节点抛异常时没有返回值，保留输入、事件和错误。没有调用图调度器。
- 工作文件在 work 下临时生成，用例结束会清理，快照中的临时路径只用于追踪。results 和 work 已在本目录忽略。退出码 0 为通过，1 为失败，2 为条件不满足。
- mineru_pdf 仅测试缺少令牌时的拒绝逻辑。即使以后配置了令牌，此用例也不会提交文件。模拟条件与当前样本和参数有关，修改阈值或 Top K 后请结合输入重新判断断言。
