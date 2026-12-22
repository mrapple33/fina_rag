"""节点进度上报。

节点本身不关心 SSE 怎么发：它在执行前后调用上下文里的 emitter，
由调用方（路由层）在跑图之前把 emitter 塞进 contextvar。
这样同一张图既能在 SSE 里流式展示节点，也能在脚本里静默跑完。
"""

from __future__ import annotations

import contextvars
import functools
import time
from collections.abc import Callable
from typing import Any

from api.core.logging import get_logger
from api.core.sse import SSEEvent, node_event

logger = get_logger(__name__)

Emitter = Callable[[SSEEvent], None]

_emitter: contextvars.ContextVar[Emitter | None] = contextvars.ContextVar(
    "sse_emitter", default=None
)

# 节点名 -> 前端展示名
NODE_LABELS: dict[str, str] = {
    # 导入流程
    "save_file": "保存上传文件",
    "convert_mineru": "MinerU 转换为 Markdown",
    "process_media": "处理图片与表格",
    "classify_domain": "判定金融领域",
    "cleanup": "清理流程文件",
    "chunk": "文档切块",
    "embed_store": "向量化并入库",
    "graph_store": "写入结构图谱",
    "graph_expand": "图谱关联召回",
    # 检索流程
    "load_session": "加载会话历史",
    "classify_intent": "识别问题领域",
    "hybrid_search": "混合向量检索",
    "hyde_search": "HyDE 检索",
    "mcp_web_search": "MCP 网络检索",
    "fusion": "RRF 融合",
    "rerank": "重排序",
    "cliff_filter": "断崖检测过滤",
    "build_prompt": "构建提示词",
    "generate": "生成答案",
    "chitchat": "闲聊",
    "not_found": "未找到相关内容",
    "save_session": "保存会话",
}


def set_emitter(emitter: Emitter | None) -> contextvars.Token[Emitter | None]:
    return _emitter.set(emitter)


def reset_emitter(token: contextvars.Token[Emitter | None]) -> None:
    _emitter.reset(token)


def emit(event: SSEEvent) -> None:
    emitter = _emitter.get()
    if emitter is not None:
        emitter(event)


def label_of(node_name: str) -> str:
    return NODE_LABELS.get(node_name, node_name)


def tracked(node_name: str) -> Callable[..., Any]:
    """装饰器：给节点加上开始/结束/失败的上报与日志。

    异常原样抛出，由 langgraph 的错误处理决定后续走向。
    """

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(state: Any) -> Any:
            label = label_of(node_name)
            logger.info("[%s] 开始 | %s", node_name, label)
            emit(node_event(node_name, label, "running"))
            started = time.perf_counter()
            try:
                result = fn(state)
            except Exception as exc:
                elapsed = time.perf_counter() - started
                logger.exception("[%s] 失败 | 耗时 %.2fs | %s", node_name, elapsed, exc)
                message = str(exc) if isinstance(exc, ValueError) else f"{label}失败"
                emit(node_event(node_name, label, "failed", error=message))
                raise
            elapsed = time.perf_counter() - started
            logger.info("[%s] 完成 | 耗时 %.2fs", node_name, elapsed)
            channel = {"hybrid_search": "hybrid", "hyde_search": "hyde", "mcp_web_search": "web"}
            reason = result.get(f"{channel[node_name]}_error") if node_name in channel else None
            if node_name in ("graph_store", "graph_expand") and result.get("graph_error"):
                emit(node_event(node_name, label, "failed", error=result["graph_error"]))
            elif reason:
                emit(node_event(node_name, label, "failed", error=f"已跳过本路（{reason}）"))
            else:
                emit(node_event(node_name, label, "done", elapsed=round(elapsed, 3)))
            return result

        return wrapper

    return decorator
