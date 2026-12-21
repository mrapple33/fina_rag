"""全量配置声明。

所有配置项集中在此，通过 .env 覆盖。空值沿用默认配置。
分组规则：每个子 Settings 用独立前缀，避免多服务共用同一个 api key。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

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
        "你是一个金融领域意图识别助手。请判断用户的问题是否与银行、证券、保险相关。\n"
        "只输出一个 JSON：\n"
        "{{\"relevant\": true|false, \"domains\": [\"banking\"|\"securities\"|\"insurance\"], "
        "\"rewritten_query\": \"改写后的标准问法\"}}\n"
        "domains 可多选；relevant 为 false 时 domains 为空数组。\n\n"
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
        "参考资料：\n{context}\n\n对话历史：\n{history}\n\n用户问题：{query}"
    )

    chitchat: str = (
        "你是一个金融检索助手。用户当前的问题与银行、证券、保险无关，"
        "你可以和用户简单聊天，但每次回复都必须在开头明确提醒："
        "「我只是一个金融检索助手，以下内容可能不准确」。\n\n"
        "对话历史：\n{history}\n用户问题：{query}"
    )


# --------------------------------------------------------------------------- 嵌入
class BGEM3Settings(_Base):
    """进程内加载 BGE-M3，输出 dense(1024) + sparse 混合向量。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "BGE_M3_"})

    model_path: str = ""
    device: str = "cpu"
    fp16: bool = False
    batch_size: int = 8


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

    hybrid_top_k: int = 20
    hyde_top_k: int = 20
    mcp_web_top_k: int = 3
    history_limit: int = 10


class FusionSettings(_Base):
    """RRF 融合，只作用于混合向量检索与 HyDE 检索两路。"""

    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "FUSION_"})

    rrf_k: int = 60
    weight_hybrid: float = 1.0
    weight_hyde: float = 1.0
    top_k: int = 10


# --------------------------------------------------------------------------- 重排与断崖
class RerankSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "RERANK_"})

    api_key: str = ""
    model: str = ""
    instruct: str = ""
    timeout_seconds: float = 60.0

    # 生成答案时最多使用多少篇重排后的文档
    top_n: int = 5
    # 断崖过滤后的保底文档数
    min_docs: int = 1
    # 绝对分数下限：低于此分数的文档直接丢弃
    min_score: float = 0.3
    # 相邻两篇的绝对分差达到此值即视为断崖
    abs_gap: float = 0.5
    # 相邻两篇的相对分差达到此值即视为断崖
    rel_gap: float = 0.25


# --------------------------------------------------------------------------- MCP web 检索
class MCPWebSettings(_Base):
    model_config = SettingsConfigDict(**{**_Base.model_config, "env_prefix": "MCP_WEB_"})

    enabled: bool = True
    transport: str = "streamable-http"
    server_url: str = ""
    api_key: str = ""
    tool_name: str = ""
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
