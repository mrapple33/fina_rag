"""导入流程使用的 OpenAI 兼容模型调用。"""

import json
import re

import httpx

from api.core.config import settings


async def complete(client: httpx.AsyncClient, prompt: str, image_url: str | None = None) -> str:
    cfg = settings.vlm if image_url else settings.llm
    name = "VLM" if image_url else "LLM"
    if not cfg.base_url or not cfg.model:
        raise ValueError(f"请配置 {name}_BASE_URL 和 {name}_MODEL")
    content = prompt
    if image_url:
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]
    try:
        response = await client.post(
            cfg.base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {},
            json={
                "model": cfg.model,
                "messages": [{"role": "user", "content": content}],
                "temperature": 0 if image_url else cfg.temperature,
                "stream": False,
            },
            timeout=cfg.timeout_seconds,
        )
        response.raise_for_status()
        result = response.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"{name} 调用失败，HTTP {exc.response.status_code}") from None
    except httpx.HTTPError, KeyError, IndexError, TypeError, ValueError:
        raise ValueError(f"{name} 请求失败或响应格式异常") from None
    if not isinstance(result, str) or not result.strip():
        raise ValueError(f"{name} 返回空内容")
    return result.strip()


async def classify(title: str, text: str) -> str:
    # 限制提示长度，长文档兼顾开头、中部和结尾。
    if len(text) > 12000:
        middle = len(text) // 2
        text = "\n…\n".join((text[:6000], text[middle - 1500 : middle + 1500], text[-3000:]))
    prompt = settings.prompt.domain_classify.format(title=title, content=text)
    async with httpx.AsyncClient() as client:
        answer = await complete(client, prompt)
    try:
        payload = re.sub(r"^```(?:json)?\s*|\s*```$", "", answer, flags=re.I)
        domain = json.loads(payload)["domain"]
        if domain in ("banking", "securities", "insurance", "other"):
            return domain
    except ValueError, KeyError, TypeError:
        pass
    raise ValueError("LLM 未返回有效的文档领域")
