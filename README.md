# fina_rag

面向银行 / 证券 / 保险三个金融领域的 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

两个核心场景：

- **文档导入**：上传 docx / doc / md / pdf，转 Markdown、处理图片与表格、判定金融领域、切块、混合向量化后写入 Milvus
- **知识检索**：像聊天一样提问，意图识别后三路并行召回、RRF 融合、重排、断崖过滤，再流式生成带引用的答案

知识库只收金融三个领域的文档，领域外的文档在导入阶段就被拒绝并清理。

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
│       ├── api/                client（fetch 封装 + Bearer）· sse（流式解析）· auth / ingest / chat
│       ├── components/         NodeFlow（节点进度）· AnswerMarkdown · BrandMark · SkylineArt
│       ├── constants/          permissions.ts（与后端权限码保持一致）
│       ├── layouts/            AppLayout（顶栏导航，按权限渲染）
│       ├── router/             路由表 + 权限守卫
│       ├── stores/             auth.ts（登录态、权限判断、落地页）
│       ├── types/              flow.ts（FlowNode / NodeEvent）
│       └── views/              LoginView · WorkspaceView · ChatView · ImportView
│
├── api/                        后端 · FastAPI + langgraph
│   ├── main.py                 应用入口、CORS、路由注册、异常处理
│   ├── core/                   config（全量配置）· logging · permissions · security · sse · progress
│   ├── graphs/
│   │   ├── ingest/             导入图：state · nodes · graph
│   │   └── retrieval/          检索图：state · nodes · graph（Send 条件并行扇出）
│   ├── routers/                auth · ingest · chat
│   └── services/               真实客户端与业务逻辑（见下）
│
├── embedding_service.py        本机 BGE-M3 向量服务（Conda py311 独立进程）
├── examples/retrieval/         三份纯文本样例：银行 / 证券 / 保险
├── node_checks/                单节点复测脚本、样本与结果
├── tests/                      test_skeleton.py（骨架契约）· test_ingest.py（导入）
├── init_postgresql.sql         用户表与导入任务表
├── .CLAUDE/                    详细设计文档
├── CLAUDE.md                   索引与关键决策速查
└── pyproject.toml / uv.lock    后端依赖（uv 项目根在仓库根目录）
```

`services/` 的分工：

| 文件 | 职责 |
|---|---|
| `mineru.py` · `media.py` · `markdown.py` | MinerU 转换、图片与表格处理、结构化切块 |
| `vector_store.py` | 对接本机 BGE-M3 服务，Milvus 建集合、写入与混合检索 |
| `retrieval.py` | RRF 融合、重排、断崖过滤 |
| `chat_models.py` · `chat_store.py` · `web_search.py` | 意图/生成模型调用、会话存储、可选 MCP 联网 |
| `ingest_models.py` · `ingest_history.py` · `task_registry.py` | 领域判定、导入历史、任务队列与执行器 |
| `users.py` · `mock_store.py` | PostgreSQL 用户校验，未配置 DSN 时回退内存 |

## 系统架构

![fina_rag 系统架构](architecture.svg)

> 矢量图源文件 [architecture.svg](architecture.svg)，另附 2 倍分辨率位图 [architecture.png](architecture.png)。
> 连线颜色区分链路：松绿为导入链路，黄铜为检索链路，墨色为接入与账号；方框右上角标签是部署位置。

要点：

- 前端直连后端，不走代理；导入进度与问答答案都是 SSE 流。
- 导入任务交给**常驻 worker** 消费队列，整个图在线程里跑完，不受请求生命周期影响。
- 导入与检索**共用同一个 BGE-M3 服务**输出 dense(1024) + sparse 混合向量，单进程预热一次，串行处理请求。
- 基础设施全在云端独立部署，本仓库不写 docker-compose，只配连接串。
- 导入与检索都要求**单个后端 worker**，多进程下 SSE 订阅会连到没有该任务的进程。

## 导入流程

```mermaid
flowchart TD
    U["上传 docx / doc / md / pdf"] --> S["save_file<br/>暂存到 STORAGE_ROOT/扩展名/任务ID"]
    S --> C["convert_mineru<br/>pdf / docx / doc 走 MinerU 异步接口<br/>md 直接跳过"]
    C --> M["process_media<br/>图片 → MinIO + 视觉模型摘要<br/>表格 → LLM 摘要<br/>产出 &lt;原名&gt;.enriched.md"]
    M --> D{"classify_domain<br/>LLM 判定领域"}
    D -- "banking / securities / insurance" --> K["chunk<br/>按标题与条文分段，短节合并<br/>长节细分，图表原子化"]
    K --> E["embed_store<br/>BGE-M3 dense + sparse → Milvus"]
    D -- "other" --> X["cleanup<br/>删除本任务的全部文件与图片"]
    E --> OK(["任务完成 · stored_count"])
    X --> NG(["任务失败 · 附失败原因"])
```

- **领域不符不抛异常**：把 `domain` 置为 `other` 并由条件边路由到 `cleanup`。抛异常会让 langgraph 中断，清理节点没机会执行、文件残留。
- **后续节点以 `.enriched.md` 为准**：图片保留语法并在其下追加 `> 图片摘要：xxx`，摘要与图片落在同一块，向量化能吃到摘要。
- **表格是原子块**：摘要拼在表格前，切块时不拆散，超长也硬保留 —— 摘要负责被找到，原表负责被展示。
- **Milvus 写入按 `doc_id` 换代**：`doc_id` 是原始文件的 SHA-256，新批次写入并核对数量后才清理同文档的旧批次。
- **节点进度走 SSE**：事件端点会重放任务已产生的全部事件，页面刷新后重新订阅即可恢复流程。

## 检索流程

```mermaid
flowchart TD
    Q["用户提问"] --> L["load_session<br/>MongoDB 取最近 N 条历史"]
    L --> I{"classify_intent<br/>是否金融相关？领域可多选<br/>结合历史改写问题"}
    I -- 不相关 --> CH["chitchat<br/>强制带【金融检索助手】提醒"]
    I -- 相关 --> H["hybrid_search<br/>dense + sparse 混合检索"]
    I -- 相关 --> Y["hyde_search<br/>LLM 写假想文档再检索"]
    I -- 相关 --> W["mcp_web_search<br/>默认关闭"]
    H --> F["fusion<br/>RRF 只融两路向量<br/>web 按原顺序追加"]
    Y --> F
    W --> F
    F --> R["rerank<br/>TextReRank 重排"]
    R --> C{"cliff_filter<br/>断崖检测"}
    C -- 有文档 --> B["build_prompt<br/>主要依据预算倾斜"]
    B --> G["generate<br/>流式生成 + 引用"]
    C -- 无文档 --> N["not_found<br/>不调用生成模型"]
    CH --> SV["save_session<br/>整轮写入 MongoDB"]
    G --> SV
    N --> SV
```

- **三路并行且各自降级**：任一路失败只记日志、置空结果、写各自的 `*_error`，不影响其余两路。
- **RRF 只融两路向量检索**（混合向量 + HyDE），`score = Σ weight / (k + rank)`。
  MCP web 检索没有相关性分数、且本地知识库权威性更高，所以不进 RRF，只按原顺序追加到候选集尾部，照样进重排。
- **断崖检测**三选一即截断：绝对下限 `RERANK_MIN_SCORE`、相邻绝对分差 `RERANK_ABS_GAP`、相邻相对分差 `RERANK_REL_GAP`。
  只靠相对断崖分数分布会漂移，只靠绝对阈值很难长期调准，所以两者结合。
- **知识库优先**：重排原分达到 `RERANK_LOCAL_MIN_SCORE` 的 Milvus 片段在选材时加 `RERANK_LOCAL_BONUS` 分，
  并按 `RERANK_LOCAL_CONTEXT_WEIGHT` 获得更大的上下文预算；网页只作补充。设加分为 0 关闭整套策略。
- **完全没有文档时走 `not_found`，不调生成 LLM** —— 金融场景编造答案的危害远大于说没找到。
- **会话整轮写入**：本轮提问只在图状态里，直到 `save_session` 才写入，所以不会被重复计入历史。
  助手消息同时保存 `citations` 与 `trace`，前端可回看分支、改写、各路数量、融合与重排结果。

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
