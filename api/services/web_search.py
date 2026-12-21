"""可选的 MCP 搜索。只发送改写后的查询，工具参数名由部署方配置。"""

import asyncio
import json
import re
from contextlib import AsyncExitStack
from urllib.parse import urlsplit

import httpx

from api.core.config import settings


async def _call(query: str, limit: int):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.sse import sse_client
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamable_http_client

    cfg = settings.mcp_web
    if not cfg.tool_name or not cfg.query_arg:
        raise ValueError("缺少 MCP_WEB_TOOL_NAME 或 MCP_WEB_QUERY_ARG")
    args = {**cfg.extra_args, cfg.query_arg: query}
    if cfg.limit_arg:
        args[cfg.limit_arg] = limit
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    async with AsyncExitStack() as stack:
        if cfg.transport == "stdio":
            if not cfg.command:
                raise ValueError("缺少 MCP_WEB_COMMAND")
            params = StdioServerParameters(
                command=cfg.command, args=cfg.args, env={"MCP_WEB_API_KEY": cfg.api_key}
            )
            transport = stdio_client(params)
        elif not cfg.server_url:
            raise ValueError("缺少 MCP_WEB_SERVER_URL")
        elif cfg.transport == "streamable-http":
            client = await stack.enter_async_context(
                httpx.AsyncClient(headers=headers, timeout=cfg.timeout_seconds)
            )
            transport = streamable_http_client(cfg.server_url, http_client=client)
        elif cfg.transport == "sse":
            transport = sse_client(
                cfg.server_url,
                headers=headers,
                timeout=cfg.timeout_seconds,
                sse_read_timeout=cfg.timeout_seconds,
            )
        else:
            raise ValueError("不支持的 MCP_WEB_TRANSPORT")
        read, write, *_ = await stack.enter_async_context(transport)
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        result = await session.call_tool(cfg.tool_name, arguments=args)
        if result.isError:
            raise ValueError("MCP 搜索工具返回错误")
        return result


def _items(payload):
    if isinstance(payload, list):
        for item in payload:
            yield from _items(item)
    elif isinstance(payload, dict):
        for key in ("pages", "results", "items", "data", "result", "webPages", "value"):
            if isinstance(payload.get(key), (dict, list)):
                yield from _items(payload[key])
                return
        yield payload
    elif isinstance(payload, str) and payload.strip():
        try:
            nested = json.loads(payload)
        except ValueError:
            nested = None
        if isinstance(nested, (dict, list)):
            yield from _items(nested)
        else:
            match = re.search(r"https?://[^\s)\]>]+", payload)
            yield {"content": payload, "url": match[0] if match else None}


async def search(query: str, limit: int) -> list[dict]:
    async with asyncio.timeout(settings.mcp_web.timeout_seconds):
        result = await _call(query, limit)
    texts = [part.text for part in result.content if part.type == "text"]
    docs = []
    for payload in (result.structuredContent, texts):
        for item in _items(payload):
            body = next(
                (
                    item.get(key)
                    for key in ("content", "snippet", "description", "text")
                    if isinstance(item.get(key), str) and item[key].strip()
                ),
                None,
            )
            if not body:
                continue
            url = item.get("url") or item.get("link")
            parsed = urlsplit(url) if isinstance(url, str) else None
            if not parsed or not parsed.hostname or parsed.scheme not in ("http", "https"):
                url = None
            title = item.get("title") or item.get("name") or (parsed.hostname if url else None)
            docs.append(
                {
                    "source": "web",
                    "chunk_id": None,
                    "url": url,
                    "title": str(title or "网络检索结果")[:250],
                    "content": body[:8000],
                }
            )
            if len(docs) >= limit:
                return docs
        if docs:
            break
    return docs
