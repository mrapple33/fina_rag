# fina_rag

金融领域 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

> 导入和检索已接入实际模型与存储，检索待联调。请先阅读 [检索配置与手测](.CLAUDE/11-检索配置与手测.md)。
> [导入配置与验收](.CLAUDE/10-导入实施.md) 说明了导入依赖、集合结构和失败处理。

## 启动

先在项目根目录单独启动 [BGE-M3 向量服务](embedding_service.py)，保持该终端运行。本机已有 Conda 环境，可在 PowerShell 执行以下命令。

```powershell
conda run --no-capture-output -p D:\DevEnv\python_lib\py311 python -X utf8 embedding_service.py
```

预热后访问 [健康检查](http://127.0.0.1:8765/health)，确认 `status=ready`、`device=xpu:0`。如果服务已在运行，无需重复启动。另开终端启动后端和前端。

```bash
# 后端（uv 项目在仓库根目录，api 是包目录）
uv sync --locked
uv run python -m uvicorn api.main:app --reload

# 前端（另开一个终端）
cd app && npm install && npm run dev
```

- 前端 http://127.0.0.1:5173
- 后端 http://127.0.0.1:8000 ，接口文档 http://127.0.0.1:8000/docs

开发初始账号 `admin` / `admin123`。默认开发模式使用内存用户，重启清空。
使用 PostgreSQL 时先在目标库执行 [init_postgresql.sql](init_postgresql.sql)，再配置
`POSTGRES_DSN`（psycopg 连接串）。部署前替换初始密码哈希，设置独立的 `JWT_SECRET`。

## 配置

后端配置在仓库根 `.env`（样例见 `.env.example`），前端配置在 `app/.env`。
向量服务和后端共用根目录 `.env`。将 `BGE_M3_MODEL_PATH` 指向本地模型，Intel 显卡使用
`BGE_M3_DEVICE=xpu:0`、`BGE_M3_FP16=true` 和 `BGE_M3_BATCH_SIZE=2`。
服务仅监听本机，端口由 `BGE_M3_PORT` 指定，后端单次请求超时由 `BGE_M3_TIMEOUT_SECONDS` 指定，默认 120 秒。
更改模型配置后重启向量服务，修改批大小或端口后同时重启后端。

服务使用 Conda 环境中的 PyTorch XPU、FlagEmbedding、FastAPI、Uvicorn 和 pydantic-settings。
本机验证版本为 Python 3.11.18、torch 2.15.0+xpu、FlagEmbedding 1.4.2。
后端的 uv 环境仅通过本机 HTTP 请求向量。服务单进程预热一次，串行处理导入和检索请求，避免重复占用显存。
服务不可用时导入会报错，检索记录对应分支错误。单节点复测见 [node_checks](node_checks/README.md)。

配置 `POSTGRES_DSN` 后，账号与导入历史共用 PostgreSQL。已有用户表的环境也要执行一次
[初始化 SQL](init_postgresql.sql) 新增 `ingest_tasks` 和索引，重复执行不会重置现有账号。
导入页按账号展示历史，点击「查看流程」回放节点和耗时。「隐藏流程」只收起详情，当前浏览器会按账号记住选择。
未配置 DSN 的开发环境仍使用内存，重启后历史会丢失。

未填 `.env` 可以启动后端。纯文本 Markdown 导入至少需要 LLM、BGE-M3 向量服务与 Milvus。
PDF、DOC、DOCX 还需要 MinerU，包含图片时需要 MinIO 与视觉模型。请使用单个后端 worker。
检索需额外配置 DashScope 重排模型及密钥。配置 `MONGO_URI` 启用会话持久化。
开发环境留空时使用内存。MCP 默认关闭。手测示例位于 [examples/retrieval](examples/retrieval/)。

重排后先按模型原分过滤。通过过滤且原分达到 0.80 的 Milvus 片段在选材时加 0.08 分，
默认享有两倍上下文权重。回答优先引用这些片段，网页用于补充。可在「检索详情」对照原分与加权分，
调参见 [检索配置](.CLAUDE/02-配置项.md)。设置 `RERANK_LOCAL_BONUS=0` 可关闭优先策略。

问答页对流式回答和历史回答渲染 Markdown，支持标题、列表、引用、表格、代码和网页链接。
用户消息与错误提示保留纯文本。为避免自动加载外部资源，回答中的图片只显示替代文字。

## 检查

```bash
uv run ruff check api tests
uv run pytest -q
cd app && npm run build
```

## 文档

`CLAUDE.md` 是索引与关键决策速查，详细设计在 `.CLAUDE/`：

| 文档 | 内容 |
|---|---|
| `00-总览.md` | 定位、边界、整体数据流 |
| `01-目录结构.md` | 前后端文件职责 |
| `02-配置项.md` | 全部 `.env` 配置项 |
| `03-导入流程.md` | 导入各节点实现要点 |
| `04-检索流程.md` | 检索各节点、融合与断崖算法 |
| `05-权限与用户.md` | 权限模型与创建用户流程 |
| `06-接口契约.md` | HTTP 接口与 SSE 事件 |
| `07-数据模型.md` | Milvus / MongoDB / PostgreSQL 结构 |
| `08-风险与待办.md` | 已知风险与实现顺序 |
| `09-交接.md` | 初始骨架交接记录 |
| `10-导入实施.md` | 当前实现、配置、集合结构与验收 |
| `11-检索配置与手测.md` | 检索依赖、样例、测试步骤及预期 |
