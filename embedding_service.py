"""在 Conda py311 中运行的本机 BGE-M3 服务。启动命令见 README.md。"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
logger = logging.getLogger("uvicorn.error")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BGE_M3_",
        env_file=Path(__file__).with_name(".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )
    port: int = Field(default=8765, ge=1, le=65535)
    model_path: str
    device: str = "xpu:0"
    fp16: bool = True
    batch_size: int = Field(default=2, gt=0)


class Batch(BaseModel):
    texts: list[str] = Field(min_length=1)


class Encoder:
    def __init__(self, cfg: Settings):
        if not Path(cfg.model_path).is_dir():
            raise RuntimeError("BGE_M3_MODEL_PATH 必须指向本地模型目录")
        import torch
        from FlagEmbedding import BGEM3FlagModel

        device = torch.device(cfg.device)
        if device.type == "xpu" and not torch.xpu.is_available():
            raise RuntimeError("XPU 不可用，请检查 Conda 解释器和 PyTorch 构建")
        self.device = str(
            device
            if device.index is not None or device.type == "cpu"
            else torch.device(device.type, 0)
        )
        self.batch_size = cfg.batch_size
        self.lock = Lock()
        self.model = BGEM3FlagModel(
            cfg.model_path, devices=self.device, use_fp16=cfg.fp16, normalize_embeddings=True
        )
        self.runtime = {"pid": os.getpid(), "torch": str(torch.__version__), "device": self.device}
        if device.type == "xpu":
            self.runtime["gpu"] = torch.xpu.get_device_name(self.device)

    def encode(self, texts: list[str]):
        def verify_device(module, args, outputs):
            weight = next(module.parameters())
            devices = {
                str(t.device)
                for t in (
                    weight,
                    args[0]["input_ids"],
                    outputs["dense_vecs"],
                    outputs["sparse_vecs"],
                )
            }
            if devices != {self.device}:
                raise RuntimeError("向量计算设备与配置不符")
            runtime["dtype"] = str(weight.dtype)

        runtime = self.runtime.copy()
        # FlagEmbedding 会调整设备和批大小。同一模型的导入与检索请求串行执行。
        with self.lock, self.model.model.register_forward_hook(verify_device):
            result = self.model.encode(
                texts,
                batch_size=self.batch_size,
                max_length=8192,
                return_dense=True,
                return_sparse=True,
                return_colbert_vecs=False,
            )
        vectors = [
            {"dense": dense.tolist(), "sparse": {str(k): float(v) for k, v in sparse.items() if v}}
            for dense, sparse in zip(result["dense_vecs"], result["lexical_weights"], strict=True)
        ]
        if len(vectors) != len(texts) or "dtype" not in runtime:
            raise RuntimeError("BGE-M3 未完成推理")
        return {"vectors": vectors, "runtime": runtime}


@asynccontextmanager
async def lifespan(app: FastAPI):
    encoder = Encoder(Settings())
    sample = encoder.encode(["向量服务就绪检查"])
    vector = sample["vectors"][0]
    if len(vector["dense"]) != 1024 or not vector["sparse"]:
        raise RuntimeError("BGE-M3 预热结果异常")
    app.state.encoder = encoder
    app.state.runtime = sample["runtime"]
    logger.info("BGE-M3 ready %s", app.state.runtime)
    yield


app = FastAPI(lifespan=lifespan, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "请提供非空文本列表"}, status_code=422)


@app.get("/health")
async def health():
    return {"status": "ready", **app.state.runtime}


@app.post("/encode")
def encode(batch: Batch):
    encoder = app.state.encoder
    if len(batch.texts) > encoder.batch_size or any(not t.strip() for t in batch.texts):
        raise HTTPException(422, "文本为空或超过 BGE_M3_BATCH_SIZE")
    try:
        return encoder.encode(batch.texts)
    except Exception as exc:
        logger.error("BGE-M3 inference failed (%s)", type(exc).__name__)
        raise HTTPException(500, "BGE-M3 推理失败") from None


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=Settings().port, workers=1, access_log=False)
