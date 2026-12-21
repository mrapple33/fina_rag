"""仅验证向量 HTTP 客户端，响应和网络异常均在内存构造。"""

from unittest.mock import patch

import httpx
import pytest

from api.core.config import settings
from api.services.vector_store import encode


@pytest.mark.parametrize(
    "vectors",
    [
        [],
        [{"dense": [1.0], "sparse": {"9": 0.1}}],
        [{"dense": [1.0, 0.0], "sparse": {}}],
        [{"dense": [1.0, 0.0], "sparse": {"-2": 1}}],
        [{"dense": [1.0, 0.0], "sparse": {"9": "NaN"}}],
        [{"dense": ["Infinity", 0.0], "sparse": {"9": 0.1}}],
    ],
)
def test_invalid_vectors(monkeypatch, vectors):
    monkeypatch.setattr(settings.milvus, "dense_dim", 2)
    request = httpx.Request("POST", "http://127.0.0.1/encode")
    response = httpx.Response(200, request=request, json={"vectors": vectors})
    with (
        patch.object(httpx, "post", return_value=response),
        pytest.raises(ValueError, match="BGE-M3"),
    ):
        encode(["模拟客户"])


@pytest.mark.parametrize(
    ("exception", "message"),
    [(httpx.ConnectError, "服务不可用"), (httpx.ReadTimeout, "请求超时")],
)
def test_service_unavailable(exception, message):
    with patch.object(httpx, "post", side_effect=exception("模拟客户")):
        with pytest.raises(ValueError, match=message) as error:
            encode(["模拟客户"])
    assert "模拟客户" not in str(error.value)


def test_service_failure():
    request = httpx.Request("POST", "http://127.0.0.1/encode")
    response = httpx.Response(500, request=request, text="模拟客户")
    with patch.object(httpx, "post", return_value=response):
        with pytest.raises(ValueError, match="HTTP 500") as error:
            encode(["模拟客户"])
    assert "模拟客户" not in str(error.value)
