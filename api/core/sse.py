"""统一的 SSE 事件定义。导入流程与检索流程共用同一套协议。

事件类型：
  node      节点状态流转（pending / running / done / failed）
  token     答案增量文本
  citation  引用来源
  done      流程结束
  error     流程异常
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

EVENT_NODE = "node"
EVENT_TOKEN = "token"
EVENT_CITATION = "citation"
EVENT_DONE = "done"
EVENT_ERROR = "error"


@dataclass(slots=True)
class SSEEvent:
    event: str
    data: dict[str, Any] = field(default_factory=dict)

    def encode(self) -> str:
        payload = json.dumps(self.data, ensure_ascii=False)
        return f"event: {self.event}\ndata: {payload}\n\n"

    def to_dict(self) -> dict[str, str]:
        """交给 sse_starlette 的 EventSourceResponse 使用的形态。"""
        return {
            "event": self.event,
            "data": json.dumps(self.data, ensure_ascii=False),
        }


def node_event(name: str, label: str, status: str, **extra: Any) -> SSEEvent:
    return SSEEvent(EVENT_NODE, {"name": name, "label": label, "status": status, **extra})


def token_event(text: str) -> SSEEvent:
    return SSEEvent(EVENT_TOKEN, {"text": text})


def citation_event(citations: list[dict[str, Any]]) -> SSEEvent:
    return SSEEvent(EVENT_CITATION, {"citations": citations})


def done_event(**extra: Any) -> SSEEvent:
    return SSEEvent(EVENT_DONE, {**extra})


def error_event(message: str, **extra: Any) -> SSEEvent:
    return SSEEvent(EVENT_ERROR, {"message": message, **extra})
