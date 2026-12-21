"""MinerU v4 单文件批次。只向 API 发送 Bearer，签名上传和下载地址单独请求。"""

import asyncio
import ntpath
import shutil
import stat
from pathlib import Path, PurePosixPath
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile

import httpx

from api.core.config import settings

_MAX_ZIP = 256 * 1024**2
_MAX_EXPANDED = 512 * 1024**2


def extract_markdown(archive, target: Path) -> Path:
    """解压到独占目录，保留图片相对于 full.md 的路径。"""
    with ZipFile(archive) as z:
        entries = z.infolist()
        if len(entries) > 10000 or sum(item.file_size for item in entries) > _MAX_EXPANDED:
            raise ValueError("MinerU 解压结果超出限制")
        documents = []
        for item in entries:
            relative = PurePosixPath(item.filename.replace("\\", "/"))
            path = target / relative
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or ":" in item.filename
                or ntpath.isreserved(item.filename)
                or stat.S_ISLNK(item.external_attr >> 16)
                or not path.resolve().is_relative_to(target.resolve())
            ):
                raise ValueError("MinerU 压缩包包含非法路径")
            if item.is_dir():
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as source, path.open("xb") as out:
                shutil.copyfileobj(source, out)
            if path.name == "full.md":
                documents.append(path)
        if len(documents) != 1:
            raise ValueError("MinerU 结果必须包含唯一的 full.md")
        return documents[0]


def _data(response: httpx.Response) -> dict:
    response.raise_for_status()
    body = response.json()
    if body.get("code") != 0:
        raise ValueError(f"MinerU 请求失败，错误码 {body.get('code')}")
    return body["data"]


async def convert(raw: Path, target: Path) -> Path:
    cfg = settings.mineru
    if not cfg.api_token or not cfg.base_url:
        raise ValueError("请配置 MINERU_BASE_URL 和 MINERU_API_TOKEN")
    base = cfg.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {cfg.api_token}"}
    try:
        async with (
            asyncio.timeout(cfg.timeout_seconds),
            httpx.AsyncClient(timeout=cfg.timeout_seconds) as client,
        ):
            batch = _data(
                await client.post(
                    f"{base}/file-urls/batch",
                    headers=headers,
                    json={"files": [{"name": raw.name}], "model_version": cfg.model_version},
                )
            )
            response = await client.put(batch["file_urls"][0], content=raw.read_bytes())
            response.raise_for_status()
            while True:
                result = _data(
                    await client.get(
                        f"{base}/extract-results/batch/{batch['batch_id']}", headers=headers
                    )
                )
                items = result.get("extract_result", [])
                if items and items[0]["state"] == "failed":
                    raise ValueError("MinerU 解析失败，请检查文档格式和页数")
                if items and items[0]["state"] == "done":
                    break
                await asyncio.sleep(cfg.poll_interval_seconds)

            with SpooledTemporaryFile(max_size=8 * 1024**2) as archive:
                async with client.stream(
                    "GET", items[0]["full_zip_url"], follow_redirects=True
                ) as response:
                    response.raise_for_status()
                    async for block in response.aiter_bytes():
                        archive.write(block)
                        if archive.tell() > _MAX_ZIP:
                            raise ValueError("MinerU 压缩包过大")
                md = extract_markdown(archive, target)
                return md.rename(md.with_name(raw.stem + ".md"))
    except TimeoutError, httpx.TimeoutException:
        raise ValueError("MinerU 解析超时") from None
    except httpx.HTTPError, KeyError, IndexError:
        raise ValueError("MinerU 请求失败或响应格式异常") from None
