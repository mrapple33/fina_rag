"""FastAPI 入口。

启动：uv run python -m uvicorn api.main:app --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from api.core.config import settings
from api.core.logging import get_logger, setup_logging
from api.routers import auth, chat, graph, ingest
from api.services import graph_store

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    logger.info("启动 %s（env=%s）", settings.app.name, settings.app.env)
    yield
    graph_store.close()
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
app.include_router(graph.router)


@app.exception_handler(psycopg.Error)
async def postgres_unavailable(_: Request, exc: psycopg.Error) -> JSONResponse:
    logger.error("PostgreSQL 不可用 (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=503, content={"detail": "PostgreSQL 不可用，请检查连接和建表配置"}
    )


@app.exception_handler(PyMongoError)
async def mongo_unavailable(_: Request, exc: PyMongoError) -> JSONResponse:
    logger.error("会话存储不可用 (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=503, content={"detail": "会话存储不可用，请检查 MongoDB 配置和权限"}
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app.name}
