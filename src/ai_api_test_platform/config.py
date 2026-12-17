"""集中管理项目配置。

配置全部从环境变量读取（可配合项目根目录下的 .env 文件）。
不把真实密钥写进代码，也不依赖启动时的工作目录。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录：src/ai_api_test_platform/config.py -> 向上两级
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_BGE_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
DEFAULT_CHROMA_DIR = PROJECT_ROOT / "storage" / "chroma_db"
DEFAULT_RAG_TOP_K = 3
DEFAULT_LLM_TIMEOUT_SECONDS = 60.0
DEFAULT_LLM_MAX_RETRIES = 2

# 加载项目根目录下的 .env（文件不存在时什么也不做）
load_dotenv(PROJECT_ROOT / ".env")


def _read_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or value == "" else value


def _read_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须为整数，当前值: {raw!r}") from exc


def _read_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须为数字，当前值: {raw!r}") from exc


def _resolve_path(value: str) -> Path:
    """相对路径基于项目根目录解析，避免受终端当前目录影响。"""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


@dataclass(frozen=True)
class AppConfig:
    """应用配置快照。"""

    deepseek_api_key: str = field(default="", repr=False)
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    deepseek_model: str = ""
    bge_model_name: str = DEFAULT_BGE_MODEL_NAME
    chroma_persist_dir: Path = DEFAULT_CHROMA_DIR
    rag_top_k: int = DEFAULT_RAG_TOP_K
    llm_timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS
    # 只对超时/临时网络错误/429/5xx 生效；401/402 不重试
    llm_max_retries: int = DEFAULT_LLM_MAX_RETRIES

    @classmethod
    def from_env(cls) -> "AppConfig":
        top_k = _read_int("RAG_TOP_K", DEFAULT_RAG_TOP_K)
        if top_k < 1:
            raise ValueError(f"RAG_TOP_K 必须大于 0，当前值: {top_k}")

        max_retries = _read_int("LLM_MAX_RETRIES", DEFAULT_LLM_MAX_RETRIES)
        if max_retries < 0:
            raise ValueError(f"LLM_MAX_RETRIES 不能小于 0，当前值: {max_retries}")

        return cls(
            deepseek_api_key=_read_str("DEEPSEEK_API_KEY", ""),
            deepseek_base_url=_read_str(
                "DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL
            ),
            deepseek_model=_read_str("DEEPSEEK_MODEL", ""),
            bge_model_name=_read_str("BGE_MODEL_NAME", DEFAULT_BGE_MODEL_NAME),
            chroma_persist_dir=_resolve_path(
                _read_str("CHROMA_PERSIST_DIR", str(DEFAULT_CHROMA_DIR))
            ),
            rag_top_k=top_k,
            llm_timeout_seconds=_read_float(
                "LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS
            ),
            llm_max_retries=max_retries,
        )


def get_config() -> AppConfig:
    """读取当前环境变量并返回配置。每次调用都会重新读取，便于测试。"""
    return AppConfig.from_env()
