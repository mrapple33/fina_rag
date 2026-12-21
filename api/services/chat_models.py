"""检索侧的 OpenAI 兼容模型调用，流式响应只转发正文。"""

import asyncio
import json
from collections.abc import Iterator

import httpx
from httpx_sse import SSEError, connect_sse

from api.core.config import settings
from api.services.ingest_models import complete

DOMAINS = ("banking", "securities", "insurance")


def ask(prompt: str) -> str:
    async def request():
        async with httpx.AsyncClient() as client:
            return await complete(client, prompt)

    return asyncio.run(request())


def intent(query: str, history: str) -> dict:
    prompt = settings.prompt.intent_classify.format(query=query, history=history)
    raw = ask(prompt)
    # 接受 Markdown 代码围栏或 JSON 前后的说明文字，严格校验关键字段。
    try:
        data, _ = json.JSONDecoder().raw_decode(raw[raw.index("{") :])
        relevant = data["relevant"]
        domains = data.get("domains", [])
        rewritten = data.get("rewritten_query") or query
        if not isinstance(relevant, bool) or not isinstance(domains, list):
            raise ValueError
        if not isinstance(rewritten, str):
            raise ValueError
        selected = [domain for domain in DOMAINS if domain in domains]
        if relevant and (not selected or any(d not in DOMAINS for d in domains)):
            raise ValueError
    except ValueError, KeyError, TypeError:
        raise ValueError("意图模型未返回有效的 relevant、domains 和 rewritten_query") from None
    return {
        "relevant": relevant,
        "domains": selected if relevant else [],
        "rewritten_query": rewritten.strip() or query,
    }


def stream(prompt: str, system: str) -> Iterator[str]:
    cfg = settings.llm
    if not cfg.base_url or not cfg.model:
        raise ValueError("请配置 LLM_BASE_URL 和 LLM_MODEL")
    payload = {
        "model": cfg.model,
        "temperature": cfg.temperature,
        "stream": True,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    finished = False
    try:
        with (
            httpx.Client(timeout=cfg.timeout_seconds) as client,
            connect_sse(
                client,
                "POST",
                cfg.base_url.rstrip("/") + "/chat/completions",
                headers=headers,
                json=payload,
            ) as source,
        ):
            source.response.raise_for_status()
            for event in source.iter_sse():
                if not event.data:
                    continue
                if event.data.strip() == "[DONE]":
                    finished = True
                    break
                data = event.json()
                if "error" in data:
                    raise ValueError("模型在生成过程中返回错误")
                if not data.get("choices"):
                    continue
                choice = data["choices"][0]
                text = choice.get("delta", {}).get("content")
                if isinstance(text, str) and text:
                    yield text
                if reason := choice.get("finish_reason"):
                    if reason != "stop":
                        raise ValueError("模型输出被截断或中止，请调整上下文长度或模型配置")
                    finished = True
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"生成模型请求失败，HTTP {exc.response.status_code}") from None
    except httpx.HTTPError, SSEError, json.JSONDecodeError, TypeError, AttributeError:
        raise ValueError("模型流式响应异常，请检查 LLM 服务及其 SSE 支持") from None
    if not finished:
        raise ValueError("模型响应提前中断，本轮未保存")
