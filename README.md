# fina_rag

金融领域 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

> **导入流程已实现，检索仍使用占位数据**。导入结果以任务的实际入库条数为准。
> 先阅读 [导入配置与验收](.CLAUDE/10-导入实施.md)，了解依赖、集合结构和失败处理。

## 启动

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
未填 `.env` 可以启动。纯文本 Markdown 导入至少需要 LLM、BGE-M3 本地模型与 Milvus。
PDF、DOC、DOCX 还需要 MinerU，包含图片时需要 MinIO 与视觉模型。请使用单个后端 worker。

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
