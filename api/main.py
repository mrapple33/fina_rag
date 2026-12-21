"""FastAPI 入口。

启动：uv run python -m uvicorn api.main:app --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.core.config import settings
from api.core.logging import get_logger, setup_logging
from api.routers import auth, chat, ingest

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    logger.info("启动 %s（env=%s）", settings.app.name, settings.app.env)
    yield
    logger.info("关闭 %s", settings.app.name)


app = FastAPI(
    title="fina-rag API",
    description="金融领域 RAG 知识库检索系统",
    version="0.1.0",
    lifespan=lifespan,
)

# 前端与后端分离部署，来源必须显式列出，不能用 * 配合 allow_credentials
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.app.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(chat.router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app.name}
