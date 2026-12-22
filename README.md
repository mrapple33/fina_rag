# fina_rag

面向银行 / 证券 / 保险三个金融领域的 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

- **[文档导入](#导入流程)** 将金融文档按标题和条款切块，写入 Milvus，并可同步构建 Neo4j 结构图谱。领域外文档在导入阶段清理。
- **[知识检索](#检索流程)** 融合混合检索与 HyDE 结果，按需补充关联条款与网页，统一重排后流式生成带引用的答案。
- **[知识图谱](#neo4j-结构知识图谱)** 支持按领域浏览文档、章节、条款和文本块，沿引用或相邻关系查看原文。

> 全部节点已实现并完成单节点验证（[node_checks](node_checks/README.md)）。端到端联调按
> [检索配置与手测](.CLAUDE/11-检索配置与手测.md) 验收；导入的依赖、集合结构与失败处理见
> [导入实施与验收](.CLAUDE/10-导入实施.md)。

## 评估报告

| 报告（2026-12-21） | 测试范围 | 原始数据 |
|---|---|---|
| [知识库问答评估（RAGAS）](https://mrapple33.github.io/fina_rag/benchmarks/reports/ragas-20261221-2118/report.html) | 银行、证券、保险各 10 题，含五项指标和逐题证据 | [运行配置](benchmarks/reports/ragas-20261221-2118/run.json) · [问答样本](benchmarks/reports/ragas-20261221-2118/samples.jsonl) · [裁判记录](benchmarks/reports/ragas-20261221-2118/judgments.jsonl) · [逐题得分](benchmarks/reports/ragas-20261221-2118/scores.jsonl) |
| [接口压测报告](benchmarks/reports/loadtest-20261221-204619.md) | 并发 1、2、4 三档，共 582 次请求，含成功率、吞吐量和延迟分布 | [压测数据](benchmarks/reports/loadtest-20261221-204619.json) |

## 快速开始

### 1. 本机 BGE-M3 向量服务

先在项目根目录单独启动 [embedding_service.py](embedding_service.py)，**保持该终端运行**。
本机已有 Conda 环境，可在 PowerShell 执行：

```powershell
conda run --no-capture-output -p D:\DevEnv\python_lib\py311 python -X utf8 embedding_service.py
```

预热后访问 [健康检查](http://127.0.0.1:8765/health)，确认 `status=ready`、`device=xpu:0`。
服务已在运行则无需重复启动。

### 2. 后端与前端

```bash
# 后端（uv 项目在仓库根目录，api 是包目录）
uv sync --locked
uv run python -m uvicorn api.main:app --reload

# 前端（另开一个终端）
cd app && npm install && npm run dev
```

- 前端 <http://127.0.0.1:5173>
- 后端 <http://127.0.0.1:8000> ，接口文档 <http://127.0.0.1:8000/docs>

开发初始账号 `admin` / `admin123`。默认开发模式使用内存用户，重启清空。
使用 PostgreSQL 时先在目标库执行 [init_postgresql.sql](init_postgresql.sql)，再配置 `POSTGRES_DSN`。
部署前替换初始密码哈希并设置独立的 `JWT_SECRET`。

## 项目结构

```
fina_rag/
├── app/                        前端 · Vue 3 + Vite + TypeScript + Element Plus
│   └── src/
│       ├── api/                client（fetch 封装 + Bearer）· sse（流式解析）· auth / ingest / chat / graph
│       ├── components/         NodeFlow · GraphCanvas · AnswerMarkdown · BrandMark · SkylineArt
│       ├── constants/          permissions.ts（与后端权限码保持一致）
│       ├── layouts/            AppLayout（顶栏导航，按权限渲染）
│       ├── router/             路由表 + 权限守卫
│       ├── stores/             auth.ts（登录态、权限判断、落地页）
│       ├── types/              flow.ts（FlowNode / NodeEvent）
│       └── views/              LoginView · WorkspaceView · ChatView · GraphView · ImportView
│
├── api/                        后端 · FastAPI + langgraph
│   ├── main.py                 应用入口、CORS、路由注册、异常处理
│   ├── core/                   config（全量配置）· logging · permissions · security · sse · progress
│   ├── graphs/
│   │   ├── ingest/             导入图：state · nodes · graph
│   │   └── retrieval/          检索图：state · nodes · graph（Send 条件并行扇出）
│   ├── routers/                auth · ingest · chat · graph
│   ├── graph_backfill.py       历史文档核对与图谱回填
│   └── services/               真实客户端与业务逻辑（见下）
│
├── embedding_service.py        本机 BGE-M3 向量服务（Conda py311 独立进程）
├── examples/retrieval/         三份纯文本样例：银行 / 证券 / 保险
├── node_checks/                单节点复测脚本、样本与结果
├── tests/                      test_skeleton.py · test_ingest.py · test_graph.py
├── init_postgresql.sql         用户表与导入任务表
├── .CLAUDE/                    详细设计文档
├── CLAUDE.md                   索引与关键决策速查
└── pyproject.toml / uv.lock    后端依赖（uv 项目根在仓库根目录）
```

`services/` 的分工：

| 文件 | 职责 |
|---|---|
| `mineru.py` · `media.py` · `markdown.py` | MinerU 转换、图片与表格处理、结构化切块 |
| `vector_store.py` | 对接本机 BGE-M3 服务，Milvus 建集合、写入与批次管理 |
| `retrieval.py` | Milvus 混合检索、RRF 融合、图谱扩展与原文回查、重排和断崖过滤 |
| `graph_structure.py` · `graph_store.py` | 章条结构、同文引用、Neo4j 写入与查询 |
| `chat_models.py` · `chat_store.py` · `web_search.py` | 意图/生成模型调用、会话存储、可选 MCP 联网 |
| `ingest_models.py` · `ingest_history.py` · `task_registry.py` | 领域判定、导入历史、任务队列与执行器 |
| `users.py` · `mock_store.py` | PostgreSQL 用户校验，未配置 DSN 时回退内存 |

## 系统架构

[![fina_rag 系统架构，左侧为导入，右侧为检索，中间为共享服务，下方为连续条款引用示例](architecture.svg)](architecture.png)

[打开矢量图](architecture.svg) · [查看 2 倍分辨率 PNG](architecture.png)

**Milvus 保存可检索的原文和向量，Neo4j 保存条款之间的关系。** 两者通过文档、导入批次和块序号对齐。启用图谱后，导入先完成向量入库，再写图谱。检索先融合本地候选，再沿图谱查找相关条款，回到 Milvus 取原文，最后统一重排。

图中采用当前学习环境的部署方式，服务地址由各自的环境变量决定。

| 位置 | 组件与职责 |
|---|---|
| 本机 | Vue 3 前端直连 FastAPI，LangGraph 编排导入与问答。独立的 BGE-M3 服务使用 Intel XPU，供两条流程共用 |
| 虚拟机 | PostgreSQL 保存用户、权限与导入历史，MongoDB 保存会话，MinIO 保存图片，Milvus 保存文本块和稠密、稀疏向量 |
| 云端 | 银行、证券、保险共用一个 Neo4j 数据库，按 `domain` 区分领域 |
| 外部接口 | MinerU 解析文档，LLM 和视觉模型处理内容，TextReRank 负责重排，可选 MCP 工具提供网页结果 |

## 导入流程

`POST /api/ingest/upload` 校验文件并返回 HTTP 202 和 `task_id`。常驻 worker 从队列取出任务，在线程中执行[导入图](api/graphs/ingest/graph.py)。前端通过 `GET /api/ingest/tasks/{task_id}/events` 订阅或重放 SSE 事件。

```mermaid
flowchart TD
    U["上传 PDF / DOC / DOCX / MD"] --> S["save_file · 保存原件并计算 SHA-256"]
    S --> C["convert_mineru · 转为 Markdown，MD 直接复用"]
    C --> M["process_media · 图片入 MinIO，生成图表摘要"]
    M --> D{"classify_domain · 判断领域"}
    D -->|其他领域| X["cleanup · 清理本任务文件与图片，任务失败"]
    D -->|银行、证券、保险| K["chunk · 结构化切块，按需保留条文映射"]
    K --> E["embed_store · BGE-M3 编码，写入并核对 Milvus"]
    E --> A{"存在 section_links？"}
    A -->|否| OK(["任务完成 · stored_count"])
    A -->|是| G["graph_store · 按文档写入 Neo4j"]
    G -->|成功| OK
    G -->|失败| W["记录 graph_error，保留向量，支持回填"]
    W --> OK
```

| 阶段 | 关键 State 与数据处理 |
|---|---|
| 原件与解析 | `doc_id` 为原件 SHA-256，`task_id` 同时用作 `import_id`。原件、转换结果和 `.enriched.md` 分任务存放，后续处理读取 `enriched_md_path` |
| 媒体与分类 | 图片保留对象地址和视觉摘要，表格保留原表及 LLM 摘要。图表各自成块，摘要用于编码。分类结果为 `banking`、`securities`、`insurance` 或 `other` |
| 切块与映射 | 先识别标题、章节和条号，再合并同级相邻短节、拆分超长正文。启用 Neo4j 时同时生成 `section_links`，保留一条多块、多条一块的对应关系 |
| 向量入库 | 自动创建缺失的集合，已有集合先校验结构。批量写入 1,024 维稠密向量、稀疏向量、正文及元数据，核对新批次数量后再清理同一 `doc_id` 的旧批次 |
| 图谱写入 | 有映射时才执行 `graph_store`。在单个事务内替换该文档的结构，成功返回 `graph_count`。图谱写入失败时，导入仍可显示完成，需从节点事件确认图谱状态 |

配置 PostgreSQL 后，`ingest_tasks` 保存任务状态、入库数和按序记录的事件。导入页的「查看流程」可回放各节点耗时与失败信息。

## 检索流程

`POST /api/chat/stream` 启动[检索图](api/graphs/retrieval/graph.py)。金融问题先并行召回，**图谱扩展在 RRF 融合之后、重排之前执行**。闲聊与无匹配结果各有独立分支。

```mermaid
flowchart TD
    Q["用户提问"] --> L["load_session · 加载会话历史"]
    L --> I{"classify_intent · 判断意图、选择领域、改写问题"}
    I -->|非金融| CH["chitchat · 带提醒的闲聊"]
    I -->|金融| P["并行召回"]
    P --> H["hybrid_search<br/>改写问题混合检索"]
    P --> Y["hyde_search<br/>假想文档混合检索"]
    P --> W["mcp_web_search<br/>可选网页搜索"]
    H --> F["fusion · 两路本地候选做 RRF，另保留网页"]
    Y --> F
    W --> F
    F --> A{"图谱和扩展均开启<br/>且 fused_docs 非空？"}
    A -->|否| R["rerank · TextReRank 统一重排"]
    A -->|是| G["graph_expand · Neo4j 扩展，Milvus 回查原文"]
    G -->|新增候选或降级保留原候选| R
    R --> C{"cliff_filter · 过滤与选材后有结果？"}
    C -->|是| B["build_prompt · 分配上下文预算，编排引用"]
    B --> T["generate · 先发引用，再流式输出答案"]
    C -->|否| N["not_found · 返回未找到提示"]
    CH --> SV["save_session · 保存整轮对话、引用与检索轨迹"]
    T --> SV
    N --> SV
```

1. **并行召回。** 改写问题和 HyDE 假想文档分别经 BGE-M3 编码，在目标领域内进行 Milvus 稠密、稀疏加权混合检索。MCP 默认关闭。单路失败记录对应的 `*_error`，其余分支继续。所有已启用的通道都失败时，`fusion` 报错。
2. **融合与扩展。** 两路本地结果按 `chunk_id` 去重，按加权 RRF 计算 `Σ weight / (k + rank)`，得到 `fused_docs`。网页不参与 RRF。图谱扩展成功后，`candidates = fused_docs + graph_docs + web_docs`。跳过扩展或扩展失败时，保留本地融合结果与网页。
3. **重排与选材。** TextReRank 对全部候选打分。先按模型原分检查最低分、相邻绝对分差和相对分差，并应用 `RERANK_MIN_DOCS` 保底。达到 `RERANK_LOCAL_MIN_SCORE` 和 `RERANK_MIN_SCORE` 两个门槛的知识库片段获得 `RERANK_LOCAL_BONUS` 加分，再按选材分取前 `RERANK_TOP_N` 个候选。引用仍展示原分，设加分为 0 可关闭知识库优先策略。
4. **回答与追溯。** `build_prompt` 按 `RERANK_LOCAL_CONTEXT_WEIGHT` 给主要依据分配更多字符，生成 `context_sections`、`context` 和对应的 `citations`。没有可用资料时走 `not_found`，跳过答案生成。会话保存引用与 `trace`，可回看分支、改写、各路数量、重排结果和图谱路径。

## Neo4j 结构知识图谱

### 图谱如何连接条款与原文

[结构构建模块](api/services/graph_structure.py)将切块前的章节、条号与切块后的序号对齐。图谱包含领域 `Domain`、文档 `Document`、章节 `Chapter`、条款 `Article` 和文本块 `Chunk` 五类节点，均带有 `FinaKG` 标签。Neo4j 只保存结构、标题与定位信息，原文和向量保留在 Milvus。

| 关系 | 方向 | 用途 |
|---|---|---|
| `CONTAINS` | 领域 → 文档 → 章节 → 条款 | 保留标题层级，允许多级章节或文档直接包含条款 |
| `HAS_CHUNK` | 条款、章节或文档 → 文本块 | 将结构映射到实际块，无条号的正文也可定位 |
| `NEXT` | 条款 → 下一条款 | 按原文顺序连接相邻条文，查询时可双向遍历 |
| `REFERENCES` | 引用条款 → 被引用条款 | 解析同一文档内可唯一定位的显式条号及连续区间，去重并排除自引用 |

**连续条款示例。** SEC-06《证券期货投资者适当性管理办法》第四十一条引用“第十八条至第二十四条”。两个端点均唯一且按原文正序出现时，解析器会将中间五条也建立为引用，共得到七条关系。它沿实际条文顺序展开，保留“条之一”等插入条款。端点缺失、重号或逆序时不推断中间范围。当前不做跨法规语义推断。

**从图谱取回证据。** [图谱查询](api/services/graph_store.py)默认从 RRF 前 3 个本地块出发，优先顺序为引用条款、同条续文、反向引用、相邻条款。排除已融合的块，按目标块去重，最多新增 6 块。[原文回查](api/services/retrieval.py)同时核对 `doc_id`、`import_id`、`chunk_index` 和 `domain`，并把来源条号、目标条号和关系保存在 `graph_path`。引用关系数与召回块数可以不同，多条条文可能共用一个块，其他引用也会占用扩展名额。

**浏览与验证。** 具有 `retrieve` 权限的用户可在[知识图谱页](http://127.0.0.1:5173/graph)选择证券领域，搜索“第四十一条”，打开 SEC-06 的对应节点。点击相邻节点查看关系，点击文本块回查 Milvus 原文。前端通过 `/api/graph/search` 和 `/api/graph/neighbors` 访问后端。单节点验证与 State 快照说明见 [node_checks](node_checks/README.md#图谱扩展召回单节点)。

### 启用与调节

从 [.env.example](.env.example) 复制 `NEO4J_*` 分组到根目录 `.env`，填写 URI、用户名、密码和数据库名，修改后重启后端。当前学习环境使用未加密的 `bolt://host:7687`，启用 TLS 后按服务端证书与路由方式选择连接协议。首次写入会创建 `FinaKG.key` 唯一约束及 `FinaKG.doc_id` 索引。

| 配置项 | 默认值 | 作用 |
|---|---|---|
| `NEO4J_ENABLED` | `false` | 设为 `true` 后启用导入建图、图谱浏览和历史回填 |
| `NEO4J_EXPAND_ENABLED` | `true` | 单独控制检索扩展，关闭后仍可建图与浏览 |
| `NEO4J_SEED_TOP_K` | `3` | 从融合结果中选取的起始块数 |
| `NEO4J_EXPAND_TOP_K` | `6` | 图谱新增的去重文本块上限 |
| `NEO4J_TIMEOUT_SECONDS` | `5` | 图谱读取与关联原文回查的超时秒数 |

### 历史文档回填

在项目根目录执行[回填工具](api/graph_backfill.py)，保留原切块配置，回填期间避免同时重新导入相同文件。

```powershell
# 只读核对 Milvus 与 STORAGE_ROOT/md 下的 enriched.md
uv run python -m api.graph_backfill
# 将核对通过的文档写入 Neo4j
uv run python -m api.graph_backfill --apply
# 只处理一批，将任务编号替换为实际值
uv run python -m api.graph_backfill --task t-实际任务编号 --apply
```

回填复用已有 Markdown 和 Milvus 块，不调用 MinerU、LLM 或向量服务，也不写 Milvus。工具逐块核对批次、序号、标题、类型和正文。块数不同时尝试复现旧版纯文本切法（`a33d2cb`），仅在原文可唯一定位且核对通过时沿用原块号。已被替换的旧批次跳过，数据不匹配或存在多个有效批次时拒绝写入该文档。

### 连续引用修复验证

- **回填核对**覆盖 14 份历史文档、603 个文本块。四处连续引用共补入 20 条关系，`REFERENCES` 从 210 条增至 230 条。该批数据回读共 2,075 个节点、4,365 条关系。
- **单节点测试**以 SEC-06 第四十一条所在块为输入。默认最多扩展 6 块，其中命中区间内的第二十三条和第二十四条。仅在测试进程中将上限调至 12 后，第十八条至第二十四条全部命中，对应 `chunk_index` 12 至 15。架构图底部画出了这组映射。

## 权限

四个权限码，前后端各一份常量（`api/core/permissions.py` 与 `app/src/constants/permissions.ts`），改名两处都要改：

`login` / `retrieve` / `import` / `user:create`

- 无 `retrieve` 不展示检索页，无 `import` 不能导入，无 `login` 拒绝登录
- 新建用户默认 `login` + `retrieve`，**无导入、无创建用户**
- 创建用户入口在**登录页**（与登录并列的 tab），表单内必须填**授权账号密码**，后端校验该账号有 `user:create` 权限
  - 授权账号密码错误与「无权限」返回**同一句文案**，避免被用来枚举账号
- 只有 `login` 权限的用户登录后落到「工作台」页，提示联系管理员
- 「用户权限管理」入口（可开关他人权限）**待实现**，见 [.CLAUDE/05-权限与用户.md](.CLAUDE/05-权限与用户.md)

## 配置

后端配置在仓库根 `.env`（样例见 [.env.example](.env.example)），前端配置在 `app/.env`，全部配置项说明见
[.CLAUDE/02-配置项.md](.CLAUDE/02-配置项.md)。所有配置项在 `api/core/config.py` 里有默认值，未填也能启动；
导入与检索按需连接服务，缺少必需配置会明确失败。

**向量服务与后端共用根目录 `.env`**。将 `BGE_M3_MODEL_PATH` 指向本地模型，Intel 显卡使用
`BGE_M3_DEVICE=xpu:0`、`BGE_M3_FP16=true`、`BGE_M3_BATCH_SIZE=2`。服务仅监听本机，端口由 `BGE_M3_PORT` 指定，
后端单次请求超时由 `BGE_M3_TIMEOUT_SECONDS` 指定，默认 120 秒。改模型配置后重启向量服务，
改批大小或端口后同时重启后端。

服务使用 Conda 环境中的 PyTorch XPU、FlagEmbedding、FastAPI、Uvicorn 和 pydantic-settings，
本机验证版本为 Python 3.11.18、torch 2.15.0+xpu、FlagEmbedding 1.4.2。
后端的 uv 环境只通过本机 HTTP 请求向量。服务不可用时导入报错，检索记录对应分支的错误。

按需配置的外部服务：

| 服务 | 必需场景 | 关键配置 |
|---|---|---|
| LLM | 领域判定、表格摘要、意图识别、HyDE、答案生成 | `LLM_BASE_URL` · `LLM_MODEL` · `LLM_API_KEY` |
| BGE-M3 向量服务 | 导入与检索 | `BGE_M3_MODEL_PATH` · `BGE_M3_DEVICE` · `BGE_M3_BATCH_SIZE` |
| Milvus | 导入与检索 | `MILVUS_URI` · `MILVUS_TOKEN` · `MILVUS_COLLECTION` |
| Neo4j | 结构图谱，可选 | `NEO4J_ENABLED` · `NEO4J_URI` · `NEO4J_USERNAME` · `NEO4J_PASSWORD` · `NEO4J_DATABASE` |
| MinerU | pdf / docx / doc | `MINERU_API_TOKEN` |
| MinIO + 视觉模型 | 文档含图片 | `MINIO_*` · `VLM_BASE_URL` · `VLM_MODEL` · `VLM_API_KEY` |
| 重排 | 检索 | `RERANK_API_KEY` · `RERANK_MODEL` |
| MongoDB | 会话持久化（dev 可留空用内存） | `MONGO_URI` |
| PostgreSQL | 账号与导入历史（dev 可留空用内存） | `POSTGRES_DSN` |
| MCP 联网 | 可选，默认关闭 | `MCP_WEB_SERVER_URL` · `MCP_WEB_TOOL_NAME` |

其他要点：

- **纯文本 Markdown 导入**只需要 LLM、BGE-M3 向量服务与 Milvus；PDF / DOC / DOCX 还需要 MinerU，含图片还需要 MinIO 与视觉模型。
- **PostgreSQL** 已配置时，账号与导入历史共用同一个库。已有用户表的环境也要执行一次
  [init_postgresql.sql](init_postgresql.sql) 新增 `ingest_tasks` 和索引，重复执行不会重置现有账号。
  导入页按账号展示历史，点击「查看流程」回放节点与耗时。
- **切块**：`CHUNK_MIN_SIZE` / `CHUNK_MAX_SIZE` / `CHUNK_OVERLAP` / `CHUNK_SEPARATORS` 可配，
  先按标题与条文分段，同父级相邻短节合并，超长小节内部再细分。
- **答案渲染**：问答页对流式回答和历史回答渲染 Markdown，支持标题、列表、引用、表格、代码和网页链接；
  用户消息与错误提示保留纯文本；回答中的图片只显示替代文字，避免自动加载外部资源。
- **密钥隔离**：每个服务用自己的一把 key（`LLM_` / `VLM_` / `RERANK_` / `MCP_WEB_` / `MINERU_` / `MILVUS_`），
  不要多个服务共用同一个 `API_KEY`。

## 检查

```bash
uv run ruff check api tests
uv run pytest -q
cd app && npm run build
```

单节点复测与浏览器截图检查见 [node_checks/README.md](node_checks/README.md)。
手测示例位于 [examples/retrieval](examples/retrieval/)。

## 已知限制

- **单进程部署**：实时事件订阅与任务队列都在进程内存，多 worker 会导致 SSE 连到没有该任务的进程；导入期间避免热重载。
- **重启不续跑**：进程重启后遗留的运行中任务标记为中断失败，已写入 Milvus 的数据不会回滚，需核对后重试。
- **断崖阈值是初值**：`RERANK_MIN_SCORE` / `RERANK_ABS_GAP` / `RERANK_REL_GAP` 需按真实重排分数分布校准，
  金融场景建议偏保守 —— 宁可少给文档，也不要给不相关的。
- **MCP 联网检索**的 server URL 与工具名待确认，配置已留通用项。
- **「用户权限管理」入口未实现**，目前想给用户开导入权限只能改内存或数据库。

## 文档

`CLAUDE.md` 是索引与关键决策速查，详细设计在 `.CLAUDE/`：

| 文档 | 内容 |
|---|---|
| `00-总览.md` | 定位、边界、整体数据流、关键设计取舍 |
| `01-目录结构.md` | 前后端文件职责 |
| `02-配置项.md` | 全部 `.env` 配置项 |
| `03-导入流程.md` | 导入各节点实现要点 |
| `04-检索流程.md` | 检索各节点、融合与断崖算法 |
| `05-权限与用户.md` | 权限模型与创建用户流程 |
| `06-接口契约.md` | HTTP 接口与 SSE 事件 |
| `07-数据模型.md` | Milvus / MongoDB / PostgreSQL / MinIO 结构 |
| `08-风险与待办.md` | 已知风险与踩过的坑 |
| `09-交接.md` | 初始骨架交接记录 |
| `10-导入实施.md` | 导入实现、集合结构、失败处理与验收 |
| `11-检索配置与手测.md` | 检索依赖、样例、测试步骤及预期 |
