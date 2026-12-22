"""全量配置声明。

所有配置项集中在此，通过 .env 覆盖。空值沿用默认配置。
分组规则：每个子 Settings 用独立前缀，避免多服务共用同一个 api key。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = ".env"


class _Base(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )


# --------------------------------------------------------------------------- 应用
class AppSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "APP_"})

    name: str = "fina-rag"
    env: str = "dev"
    host: str = "127.0.0.1"
    port: int = 8000
    # 本地开发时 localhost 与 127.0.0.1 是两个不同的 Origin，都要放行
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    log_level: str = "INFO"


# --------------------------------------------------------------------------- 文件暂存
class StorageSettings(_Base):
    """上传文件的暂存根目录。

    只需配置这一个路径；原始文件按扩展名落在其下的同名子目录中，
    例如 docx 文件落在 {root}/docx/，转换后的 md 落在 {root}/md/。
    """

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "STORAGE_"})

    root: Path = Path("./data/uploads")
    max_size_mb: int = 50
    allowed_extensions: list[str] = ["docx", "doc", "md", "pdf"]


# --------------------------------------------------------------------------- MinerU
class MinerUSettings(_Base):
    """MinerU 走官方异步接口：提交任务 -> 轮询 -> 下载 zip -> 解压取 md。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MINERU_"})

    base_url: str = "https://mineru.net/api/v4"
    api_token: str = ""
    model_version: str = "vlm"
    poll_interval_seconds: float = 3.0
    timeout_seconds: float = 300.0


# --------------------------------------------------------------------------- LLM / 视觉模型
class LLMSettings(_Base):
    """OpenAI 兼容协议。用于领域判定、表格摘要、意图识别、HyDE、答案生成。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "LLM_"})

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    temperature: float = 0.0
    timeout_seconds: float = 120.0


class VLMSettings(_Base):
    """视觉模型，用于生成图片摘要。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "VLM_"})

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout_seconds: float = 60.0
    max_concurrency: int = 4
    prompt: str = (
        "这是一篇金融文档中的一张图片，图片上文为：{context_before}\n"
        "下文为：{context_after}\n"
        "请用中文简要描述这张图片的内容，用于 Markdown 图片标题。"
        "要求：只输出描述本身，不要解释，不要超过 100 字。"
    )


class PromptSettings(_Base):
    """可配置的提示词。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "PROMPT_"})

    table_summary: str = (
        "以下是一篇金融文档中的一张表格，所在章节为：{section_title}\n"
        "表格内容：\n{table}\n"
        "请用中文简要描述这张表格：它讲的是什么、行列分别代表什么、关键数值有哪些。"
        "要求：只输出描述本身，不要解释，不要超过 200 字。"
    )

    domain_classify: str = (
        "你是一个金融文档分类助手。请判断以下文档属于哪个领域。\n"
        "可选领域：banking（银行）、securities（证券）、insurance（保险）。\n"
        "如果文档不属于这三个领域中的任何一个，返回 other。\n"
        '只输出一个 JSON：{{"domain": "banking|securities|insurance|other"}}\n\n'
        "文档标题：{title}\n文档内容：\n{content}"
    )

    intent_classify: str = (
        "判断用户本轮问题是否涉及 banking（银行）、securities（证券）或 insurance（保险）。"
        "结合历史补全指代，保留名称、编号和限制条件，把问题改写成可独立检索的一句话。"
        "只输出 JSON 对象，relevant 为布尔值，domains 为相关领域代码数组，可多选。"
        "涉及多个领域时不要遗漏。不相关时 relevant 为 false，domains 为空数组。\n"
        '格式示例：{{"relevant": true, "domains": ["banking"], '
        '"rewritten_query": "某银行存款的期限是多久？"}}\n'
        "对话历史：\n{history}\n用户问题：{query}"
    )

    hyde: str = (
        "请针对下面的问题，写出一段约 300 字的假想文档内容，"
        "这段内容应当像是一篇金融资料里会出现的、能够回答该问题的段落。"
        "只输出正文，不要标题，不要解释。\n\n问题：{query}"
    )

    answer: str = (
        "你是一个金融检索助手。请严格依据下面提供的参考资料回答用户问题。\n"
        "要求：\n"
        "1. 只使用参考资料中的信息，不要编造；\n"
        "2. 如果参考资料不足以回答问题，明确说明缺少哪些信息；\n"
        "3. 在引用处标注来源编号，如 [1]、[2]。\n\n"
        "参考资料：\n{context}\n\n对话历史：\n{history}\n\n"
        "结合历史改写的问题：{rewritten_query}\n用户原始问题：{query}"
    )

    chitchat: str = (
        "你是一个金融检索助手。用户当前的问题与银行、证券、保险无关。"
        "请简短回复。系统会添加身份提醒，不要重复提醒。\n\n"
        "对话历史：\n{history}\n用户问题：{query}"
    )


# --------------------------------------------------------------------------- 嵌入
class BGEM3Settings(_Base):
    """本机 BGE-M3 服务。模型参数由独立的 py311 进程读取。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "BGE_M3_"})

    port: int = Field(default=8765, ge=1, le=65535)
    timeout_seconds: float = Field(default=120, gt=0)
    model_path: str = ""
    device: str = "xpu:0"
    fp16: bool = True
    batch_size: int = Field(default=2, gt=0)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


# --------------------------------------------------------------------------- Milvus
class MilvusSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MILVUS_"})

    uri: str = ""
    token: str = ""
    db_name: str = "default"
    collection: str = "fina_chunks"
    dense_dim: int = 1024
    metric_type: str = "COSINE"
    # 混合检索时 dense 与 sparse 的加权
    hybrid_dense_weight: float = 0.8
    hybrid_sparse_weight: float = 0.2


# --------------------------------------------------------------------------- Neo4j
class Neo4jSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "NEO4J_"})

    enabled: bool = False
    uri: str = ""
    username: str = "neo4j"
    password: str = Field("", repr=False)
    database: str = "neo4j"
    timeout_seconds: float = Field(5, gt=0, le=120)
    expand_enabled: bool = True
    seed_top_k: int = Field(3, ge=1, le=20)
    expand_top_k: int = Field(6, ge=1, le=30)


# --------------------------------------------------------------------------- MinIO
class MinIOSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MINIO_"})

    endpoint: str = ""
    access_key: str = ""
    secret_key: str = ""
    bucket: str = "fina-rag"
    secure: bool = False
    img_prefix: str = "images"


# --------------------------------------------------------------------------- MongoDB
class MongoSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MONGO_"})

    uri: str = ""
    db: str = "fina_rag"
    session_collection: str = "chat_sessions"
    message_collection: str = "chat_messages"


# --------------------------------------------------------------------------- PostgreSQL
class PostgresSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "POSTGRES_"})

    dsn: str = ""


# --------------------------------------------------------------------------- 切块
class ChunkSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "CHUNK_"})

    min_size: int = 300
    max_size: int = 1500
    overlap: int = 100
    separators: list[str] = ["\n\n", "\n", "。", "！", "？", "；", ".", "!", "?", ";", " "]


# --------------------------------------------------------------------------- 检索与融合
class RetrieveSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "RETRIEVE_"})

    hybrid_top_k: int = Field(20, ge=1)
    hyde_top_k: int = Field(20, ge=1)
    mcp_web_top_k: int = Field(3, ge=1)
    history_limit: int = Field(10, ge=0)
    context_max_chars: int = Field(24000, ge=1000)


class FusionSettings(_Base):
    """RRF 融合，只作用于混合向量检索与 HyDE 检索两路。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "FUSION_"})

    rrf_k: int = Field(60, ge=0)
    weight_hybrid: float = Field(1.0, gt=0)
    weight_hyde: float = Field(1.0, gt=0)
    top_k: int = Field(10, ge=1)


# --------------------------------------------------------------------------- 重排与断崖
class RerankSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "RERANK_"})

    api_key: str = ""
    model: str = ""
    instruct: str = ""
    timeout_seconds: float = 60.0

    # 生成答案时最多使用多少篇重排后的文档
    top_n: int = Field(5, ge=1)
    # 断崖过滤后的保底文档数
    min_docs: int = Field(1, ge=0)
    # 绝对分数下限：低于此分数的文档直接丢弃
    min_score: float = 0.3
    # 相邻两篇的绝对分差达到此值即视为断崖
    abs_gap: float = Field(0.5, ge=0)
    # 相邻两篇的相对分差达到此值即视为断崖
    rel_gap: float = Field(0.25, ge=0)
    # 仅对达到该重排原始分的 Milvus 片段加权，bonus 为 0 时关闭。
    local_min_score: float = Field(0.8, ge=0, le=1)
    local_bonus: float = Field(0.08, ge=0, le=1)
    local_context_weight: float = Field(2.0, ge=1, le=10)

    @model_validator(mode="after")
    def check_limits(self):
        if self.min_docs > self.top_n:
            raise ValueError("RERANK_MIN_DOCS 不能大于 RERANK_TOP_N")
        return self


# --------------------------------------------------------------------------- MCP web 检索
class MCPWebSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MCP_WEB_"})

    enabled: bool = False
    transport: str = "streamable-http"
    server_url: str = ""
    api_key: str = ""
    tool_name: str = ""
    query_arg: str = "query"
    limit_arg: str = ""
    extra_args: dict = {}
    command: str = ""
    args: list[str] = []
    timeout_seconds: float = 30.0


# --------------------------------------------------------------------------- 认证
class AuthSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "JWT_"})

    secret: str = "change-me-in-production"
    algorithm: str = "HS256"
    expire_minutes: int = 60 * 24


# --------------------------------------------------------------------------- 汇总
class Settings:
    """聚合所有配置分组。"""

    def __init__(self) -> None:
        self.app = AppSettings()
        self.storage = StorageSettings()
        self.mineru = MinerUSettings()
        self.llm = LLMSettings()
        self.vlm = VLMSettings()
        self.prompt = PromptSettings()
        self.bge_m3 = BGEM3Settings()
        self.milvus = MilvusSettings()
        self.neo4j = Neo4jSettings()
        self.minio = MinIOSettings()
        self.mongo = MongoSettings()
        self.postgres = PostgresSettings()
        self.chunk = ChunkSettings()
        self.retrieve = RetrieveSettings()
        self.fusion = FusionSettings()
        self.rerank = RerankSettings()
        self.mcp_web = MCPWebSettings()
        self.auth = AuthSettings()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
