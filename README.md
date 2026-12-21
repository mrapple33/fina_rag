# fina_rag

金融领域 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

> 当前处于**骨架阶段**：目录分层、配置声明、两张 langgraph 工作流、接口契约与前端页面都已就绪，
> 每个流程节点只打日志，无真实业务实现。详见 `CLAUDE.md` 与 `.CLAUDE/`。

## 启动

```bash
# 后端（uv 项目在仓库根目录，api 是包目录）
uv run python -m uvicorn api.main:app --reload

# 前端（另开一个终端）
cd app && npm install && npm run dev
```

- 前端 http://127.0.0.1:5173
- 后端 http://127.0.0.1:8000 ，接口文档 http://127.0.0.1:8000/docs

默认账号 `admin` / `admin123`（骨架阶段用户存在后端进程内存，重启即清空）。

## 配置

后端配置在仓库根 `.env`（样例见 `.env.example`），前端配置在 `app/.env`。
所有配置项都有默认值，未填 `.env` 也能启动。

## 检查

```bash
uv run ruff check .              # 后端 lint
uv run pytest -q                 # 骨架冒烟测试
cd app && npx vue-tsc --noEmit   # 前端类型检查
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
