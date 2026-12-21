"""富化 Markdown。图片只取本次转换产物或内嵌数据，不下载文档中的外部链接。"""

import asyncio
import base64
import io
import mimetypes
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote

import httpx
from minio import Minio

from api.core.config import settings
from api.services.ingest_models import complete
from api.services.markdown import blocks, heading, image_parts


def _storage() -> Minio:
    cfg = settings.minio
    if not all((cfg.endpoint, cfg.access_key, cfg.secret_key, cfg.bucket)):
        raise ValueError("有图片需要上传，请配置 MinIO 地址、凭据和存储桶")
    return Minio(
        cfg.endpoint, access_key=cfg.access_key, secret_key=cfg.secret_key, secure=cfg.secure
    )


def remove_images(keys: list[str]):
    if keys:
        client = _storage()
        for key in keys:
            client.remove_object(settings.minio.bucket, key)


def _image(src: str, directory: Path) -> tuple[bytes, str]:
    if src.startswith("data:image/") and ";base64," in src:
        head, data = src.split(",", 1)
        raw, mime = base64.b64decode(data, validate=True), head[5:].split(";")[0]
    else:
        relative = unquote(src)
        if (
            ":" in relative
            or PureWindowsPath(relative).anchor
            or ".." in PureWindowsPath(relative).parts
        ):
            raise ValueError("图片路径必须是本次转换目录内的相对路径")
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory.resolve()) or not path.is_file():
            raise ValueError("图片必须位于本次转换目录，独立 Markdown 请使用内嵌图片")
        raw, mime = path.read_bytes(), mimetypes.guess_type(path)[0]
    if not raw or mime not in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"):
        raise ValueError("图片格式不受支持或内容为空")
    return raw, mime


async def enrich(md: Path, doc_id: str, task_id: str, keys: list[str]) -> Path:
    text = md.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("Markdown 文档为空")
    parts = list(blocks(text))
    cfg = settings.minio
    if any(p.kind == "image" for p in parts):
        storage = _storage()
        if not storage.bucket_exists(cfg.bucket):
            storage.make_bucket(cfg.bucket)
    limit = asyncio.Semaphore(max(1, settings.vlm.max_concurrency))

    async def process(i: int, title: str):
        part = parts[i]
        async with limit:
            if part.kind == "table":
                prompt = settings.prompt.table_summary.format(section_title=title, table=part.text)
                summary = " ".join((await complete(client, prompt)).split())
                return i, f"\n\n> 表格摘要：{summary}\n\n{part.text}\n\n"

            alt, src = image_parts(part.text)
            raw, mime = _image(src, md.parent)
            suffix = mimetypes.guess_extension(mime)
            key = f"{cfg.img_prefix.strip('/')}/{doc_id}/{task_id}/{i}{suffix}"
            keys.append(key)
            await asyncio.to_thread(
                storage.put_object, cfg.bucket, key, io.BytesIO(raw), len(raw), content_type=mime
            )
            prompt = settings.vlm.prompt.format(
                context_before=parts[i - 1].text.strip()[-500:] if i else "",
                context_after=parts[i + 1].text.strip()[:500] if i + 1 < len(parts) else "",
            )
            data = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
            summary = " ".join((await complete(client, prompt, data)).split())
            # 存稳定的私有对象地址，避免将过期签名写进知识库。
            return i, f"\n\n![{alt}](s3://{cfg.bucket}/{key})\n> 图片摘要：{summary}\n\n"

    async with httpx.AsyncClient() as client:
        jobs = []
        title = md.stem
        for i, part in enumerate(parts):
            if part.kind == "heading":
                title = heading(part)
            elif part.kind in ("image", "table"):
                jobs.append(process(i, title))
        # 等所有上传收尾再抛出错误，确保回滚不会遗漏仍在执行的请求。
        for result in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(result, BaseException):
                raise result
            index, replacement = result
            parts[index].text = replacement

    output = md.with_suffix(".enriched.md")
    output.write_text("".join(p.text for p in parts), encoding="utf-8")
    return output
