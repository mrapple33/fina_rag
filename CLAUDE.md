# fina-rag

> **最新进度** 见 [检索配置与手测](.CLAUDE/11-检索配置与手测.md) 和 [导入实施](.CLAUDE/10-导入实施.md)。
> 检索已开发，尚未运行测试。会话由 save_session 节点整轮写入，路由不再写入消息。

金融领域 RAG 知识库检索系统。前后端分离：前端入口 `app/`，后端入口 `api/`。

详细设计文档在 `.CLAUDE/` 目录，本文件是索引 + 关键决策速查（每次会话自动加载）。

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Vue 3 + Vite + TypeScript + Element Plus（Node.js 直接用本机） |
| 后端 | Python 3.14，uv 管理，FastAPI |
| 编排 | langchain + langgraph（导入与检索全程图编排） |
| 向量库 | Milvus（云端独立服务，本项目只做客户端调用） |
| 嵌入 | [embedding_service.py](embedding_service.py) 用 Conda py311 常驻加载 BGE-M3，导入与检索共用本机 HTTP 服务，输出 dense(1024) + sparse |
| 重排 | dashscope `TextReRank` |
| 对象存储 | MinIO（云端） |
| 会话与聊天记录 | MongoDB（云端） |
| 用户、权限与导入历史 | PostgreSQL |

基础设施全部部署在云服务器，**本仓库不写 docker-compose**，只配连接串。

## 启动

```bash
# 后端（uv 项目在仓库根，api 是包目录）
uv run python -m uvicorn api.main:app --reload

# 前端
cd app && npm run dev        # http://127.0.0.1:5173
```

检查：`uv run ruff check .` / `uv run pytest -q` / `cd app && npx vue-tsc --noEmit`

开发初始账号 `admin` / `admin123`，详见根目录 `init_postgresql.sql`。未配置 DSN 时仅 dev 使用内存用户。

## 目录

```
api/
  main.py            FastAPI 入口
  core/              config（全量配置）· logging · permissions · security · sse · progress
  graphs/ingest/     导入图：graph.py · state.py · nodes.py
  graphs/retrieval/  检索图：graph.py · state.py · nodes.py
  routers/           auth · ingest · chat
  services/          mock_store（内存用户/会话）· task_registry（导入任务与执行器）
app/src/
  api/               client · sse · auth · ingest · chat
  stores/auth.ts     登录态与权限
  router/index.ts    路由与权限守卫
  views/             LoginView · WorkspaceView · ChatView · ImportView
  components/        NodeFlow（节点进度）
  constants/         permissions.ts
  types/flow.ts      FlowNode / NodeEvent
tests/test_skeleton.py
```

## 权限

四个权限码，前后端各一份常量（`api/core/permissions.py` 与 `app/src/constants/permissions.ts`），改名两处都要改：

`login` / `retrieve` / `import` / `user:create`

- 无 `retrieve` 不展示检索页，无 `import` 不能导入，无 `login` 拒绝登录
- 新建用户默认 `login` + `retrieve`，**无导入、无创建用户**
- 创建用户入口在**登录页**（与登录并列的 tab），表单内必须填**授权账号密码**，后端校验该账号有 `user:create` 权限
  - 授权账号密码错误与「无权限」返回**同一句文案**，避免被用来枚举账号
- 只有 `login` 权限的用户登录后落到「工作台」页，提示联系管理员
- 「用户权限管理」入口（可开关他人权限）**待实现**，见 `.CLAUDE/05-权限与用户.md`

## 导入流程

```
save_file → convert_mineru → process_media → classify_domain
                                                  ├─ 银行/证券/保险 → chunk → embed_store → END
                                                  └─ 其他 ─────────→ cleanup → END
```

- 暂存：`.env` 只配一个 `STORAGE_ROOT`，原始文件按扩展名落在其下同名子目录（`{root}/docx/`、`{root}/pdf/`…）
- MinerU：官方**异步**接口（提交 → 轮询 → 下载 zip → 安全解压），只处理 pdf/docx/doc，md 直接跳过
- 图片：上传 MinIO → 视觉模型生成摘要 → 保留图片语法并在其下追加 `> 图片摘要：xxx`，另存 `<原名>.enriched.md`，**后续节点都以它为准**
- 表格：LLM 生成表格摘要参与向量化，**原表 Markdown 与摘要同 chunk、不拆散**
- 领域判定：只允许 `banking` / `securities` / `insurance`；不符则走 `cleanup` 删除本流程所有文件，任务标记失败
  - 注意：**不在节点里抛 Python 异常**。异常会让 langgraph 中断流程，cleanup 没机会执行、文件残留。改为把 domain 置为 `other`，由条件边路由到 cleanup
- 切块先按标题和条文分段，同父级相邻短节合并，超长小节内部按段落和句子细分。详见 [导入流程](.CLAUDE/03-导入流程.md)。
- 入库：BGE-M3 混合向量 → Milvus，检查集合并自动建表，按 `doc_id` 写完新批次再清旧批次

## 检索流程

```
load_session → classify_intent
                  ├─ 不相关 → chitchat ────────────────────────────────────→ save_session → END
                  └─ 相关 → [hybrid_search | hyde_search | mcp_web_search] 并行
                              → fusion → rerank → cliff_filter
                                    ├─ 有文档 → build_prompt → generate → save_session → END
                                    └─ 无文档 → not_found ──────────────→ save_session → END
```

- 全程强制流式（SSE）
- 进入页面自动加载上一次会话，没有则新建；支持会话列表的新建/切换/删除
- 意图识别可**多选领域**，用于按 `domain` 过滤召回
- 闲聊分支每次回复都必须带【金融检索助手】提醒
- **三路检索并行且各自降级**：任一路失败只记日志、置空结果，不影响其余两路
- **RRF 只融两路向量检索**（混合向量 + HyDE），`score = Σ weight/(k+rank)`
  MCP web 检索**不进 RRF** —— 它没有相关性分数，且本地知识库权威性更高；它的结果原顺序追加到候选集尾部，照样进 rerank
- rerank 后做**断崖检测**：绝对下限 `RERANK_MIN_SCORE`、相邻绝对分差 `RERANK_ABS_GAP`、相邻相对分差 `RERANK_REL_GAP`，命中其一即截断
- 按原分做断崖检测和 `RERANK_MIN_DOCS` 保底，再对达标的 Milvus 片段加分并取 `RERANK_TOP_N`。主要依据获得更大的上下文预算，生成时按引用编号优先使用。参数见 `RERANK_LOCAL_*`
- **完全没有文档时走 `not_found`**，直接回复未找到，**不调生成 LLM** —— 金融场景编造答案的危害远大于说没找到

## SSE 事件协议（导入与检索共用）

```
event: node      data: {"name","label","status","elapsed?","error?"}   status: running|done|failed
event: token     data: {"text"}
event: citation  data: {"citations":[{"chunk_id","title","source","url","score"}]}
event: done      data: {...}
event: error     data: {"message", ...}
```

## 实现约定（踩过的坑，改代码前先看）

1. **langgraph 并行节点只能返回自己改动的键**。三路检索并行时若各自返回 `{**state, ...}`，
   会触发 `INVALID_CONCURRENT_GRAPH_UPDATE`。各路失败原因也要拆成独立字段，不能共用一个字典键。
2. **后台长任务不要在请求处理函数里 `asyncio.create_task`**。那是请求作用域的任务，响应结束后可能被取消。
   导入走常驻 worker 从队列消费（`task_registry.enqueue`）。
3. **任务收尾必须在线程里完成**。终止事件、最终状态、`finished` 置位全部放在线程内，
   且 `finished` 在终止事件之后置位 —— SSE 端点靠「已结束且已排空」判断收尾。
4. **SSE 帧边界要兼容 `\r\n\r\n`**。`sse_starlette` 发的是 CRLF，只按 `\n\n` 切分会一个事件都读不到。
5. **SSE 回调里要改的对象必须 `reactive()`**。`ref` 数组里取到的原始对象直接改不会触发重渲染。
6. **CORS 同时放行 `localhost` 与 `127.0.0.1`** —— 它们是不同的 Origin。
7. **`.env` 每个服务用独立的 key**（`LLM_API_KEY` / `VLM_API_KEY` / `RERANK_API_KEY` / `MCP_WEB_API_KEY`），
   不要多个服务共用一个。

## 当前状态

- 导入图与检索图已接入实际服务，依赖配置见 `.env.example`。MCP 默认关闭。
- 配置项全部声明在 `api/core/config.py`，带默认值，未填 `.env` 也能启动
- 配置 `MONGO_URI` 后会话使用 MongoDB，开发环境可回退内存。配置 `POSTGRES_DSN` 后用户使用 PostgreSQL + Argon2id。
- 开发内存模式允许勾选已有权限的子集。数据库模式由服务端决定权限。
- 检索页新增检索详情，本轮尚未在浏览器验证。

## 待办与开放项

见 `.CLAUDE/08-风险与待办.md`。最要紧的三条：

1. MCP web 检索的 server URL 与工具名待确认（`.env` 已留通用配置）
2. 「用户权限管理」入口未实现 —— 目前想给用户开导入权限只能改内存/数据库
3. 已配置 PostgreSQL 时导入历史持久化。实时事件订阅和任务队列仍要求一个后端进程，不支持重启续跑

## 文档索引

| 文档 | 内容 |
|---|---|
| `.CLAUDE/00-总览.md` | 项目定位、边界、整体数据流 |
| `.CLAUDE/01-目录结构.md` | 前后端文件职责 |
| `.CLAUDE/02-配置项.md` | 全部 `.env` 配置项及含义 |
| `.CLAUDE/03-导入流程.md` | 导入各节点实现要点 |
| `.CLAUDE/04-检索流程.md` | 检索各节点实现要点、融合与断崖算法 |
| `.CLAUDE/05-权限与用户.md` | 权限模型、用户表、创建用户流程 |
| `.CLAUDE/06-接口契约.md` | 全部 HTTP 接口与 SSE 事件 |
| `.CLAUDE/07-数据模型.md` | Milvus / MongoDB / PostgreSQL 数据结构 |
| `.CLAUDE/08-风险与待办.md` | 已知风险、实现顺序建议 |
| `.CLAUDE/09-交接.md` | **接手必读**：当前状态、已做/未做、临时实现、踩过的坑 |
| `.CLAUDE/10-导入实施.md` | 导入与用户配置 |
| `.CLAUDE/11-检索配置与手测.md` | 检索配置、样例与手动测试点 |
