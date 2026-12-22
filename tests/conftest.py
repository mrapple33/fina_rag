import pytest

from api.core.config import settings


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """默认测试不访问部署环境的数据库、模型或上传目录。"""
    monkeypatch.setattr(settings.storage, "root", tmp_path)
    monkeypatch.setattr(settings.postgres, "dsn", "")
    monkeypatch.setattr(settings.app, "env", "dev")
    monkeypatch.setattr(settings.mineru, "api_token", "")
    monkeypatch.setattr(settings.llm, "base_url", "")
    monkeypatch.setattr(settings.vlm, "base_url", "")
    monkeypatch.setattr(settings.minio, "endpoint", "")
    monkeypatch.setattr(settings.milvus, "uri", "")
    monkeypatch.setattr(settings.neo4j, "enabled", False)
    monkeypatch.setattr(settings.neo4j, "uri", "")
    monkeypatch.setattr(settings.mongo, "uri", "")
    monkeypatch.setattr(settings.mcp_web, "enabled", False)
    monkeypatch.setattr(settings.rerank, "api_key", "")
