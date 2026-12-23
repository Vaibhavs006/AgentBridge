"""Runtime configuration, read from environment variables (and .env files).

No secrets are hard-coded. See ../.env.example for the full list.
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

logger = logging.getLogger(__name__)


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        logger.error("Invalid integer for %s=%r; using default %d", name, raw, default)
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    gemini_model: str
    complexity_threshold: int
    data_dir: Path
    max_slice_chars: int
    max_prompt_slice_chars: int
    llm_timeout_seconds: int
    clone_timeout_seconds: int
    max_llm_batches: int = 20
    gemini_fallback_model: str | None = None
    labels_dir: Path = PROJECT_DIR / "eval" / "labels"


def get_settings() -> Settings:
    # Project-level .env first, then backend/.env; real env vars always win.
    load_dotenv(PROJECT_DIR / ".env", override=False)
    load_dotenv(BACKEND_DIR / ".env", override=False)
    data_dir = Path(os.getenv("DATA_DIR") or (PROJECT_DIR / "data")).resolve()
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL") or "gemini-3.5-flash",
        complexity_threshold=_int_env("COMPLEXITY_THRESHOLD", 20),
        data_dir=data_dir,
        max_slice_chars=_int_env("MAX_SLICE_CHARS", 6_000),
        max_prompt_slice_chars=_int_env("MAX_PROMPT_SLICE_CHARS", 60_000),
        llm_timeout_seconds=_int_env("LLM_TIMEOUT_SECONDS", 90),
        clone_timeout_seconds=_int_env("CLONE_TIMEOUT_SECONDS", 300),
        max_llm_batches=_int_env("MAX_LLM_BATCHES", 20),
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-lite-latest").strip() or None,
    )
