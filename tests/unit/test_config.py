"""T01：配置读取与包导入的基础测试。"""

from pathlib import Path

import pytest

from ai_api_test_platform import __version__
from ai_api_test_platform.config import PROJECT_ROOT, AppConfig, get_config

ENV_NAMES = [
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "BGE_MODEL_NAME",
    "CHROMA_PERSIST_DIR",
    "RAG_TOP_K",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
]


def test_package_imports():
    assert __version__ == "0.1.0"


def test_project_root_points_to_repo_root():
    assert (PROJECT_ROOT / "src" / "ai_api_test_platform").is_dir()
    assert (PROJECT_ROOT / "pyproject.toml").is_file()


def test_defaults_when_env_is_clean(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)

    cfg = AppConfig.from_env()

    assert cfg.deepseek_api_key == ""
    assert cfg.deepseek_base_url == "https://api.deepseek.com"
    assert cfg.deepseek_model == ""
    assert cfg.bge_model_name == "BAAI/bge-small-zh-v1.5"
    assert cfg.chroma_persist_dir == (PROJECT_ROOT / "storage" / "chroma_db").resolve()
    assert cfg.rag_top_k == 3
    assert cfg.llm_timeout_seconds == 60.0
    assert cfg.llm_max_retries == 2


def test_env_override(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "test-model")
    monkeypatch.setenv("RAG_TOP_K", "5")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("LLM_MAX_RETRIES", "4")

    cfg = get_config()

    assert cfg.deepseek_api_key == "test-key"
    assert cfg.deepseek_model == "test-model"
    assert cfg.rag_top_k == 5
    assert cfg.llm_timeout_seconds == 30.0
    assert cfg.llm_max_retries == 4


def test_relative_chroma_dir_resolved_against_project_root(monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIR", "storage/chroma_db")

    cfg = AppConfig.from_env()

    assert cfg.chroma_persist_dir.is_absolute()
    assert cfg.chroma_persist_dir == (
        PROJECT_ROOT / "storage" / "chroma_db"
    ).resolve()


def test_invalid_int_raises(monkeypatch):
    monkeypatch.setenv("RAG_TOP_K", "not-a-number")
    with pytest.raises(ValueError):
        AppConfig.from_env()


def test_invalid_top_k_raises(monkeypatch):
    monkeypatch.setenv("RAG_TOP_K", "0")
    with pytest.raises(ValueError):
        AppConfig.from_env()


def test_invalid_max_retries_raises(monkeypatch):
    monkeypatch.setenv("LLM_MAX_RETRIES", "-1")
    with pytest.raises(ValueError):
        AppConfig.from_env()


def test_api_key_not_leaked_in_repr(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "super-secret-key")
    cfg = AppConfig.from_env()
    assert "super-secret-key" not in repr(cfg)
