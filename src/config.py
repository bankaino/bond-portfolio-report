"""Application settings loaded from .env."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"

# significant weekly price move threshold, in percent
SIGNIFICANT_MOVE_PCT = 1.5


@dataclass(frozen=True)
class Settings:
    api_key: str
    base_url: str
    model: str


def load_settings() -> Settings:
    """Read LLM credentials from .env; raise a clear error if the key is missing."""
    load_dotenv(PROJECT_ROOT / ".env")

    api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    if not api_key:
        raise RuntimeError(
            "API key not found. Copy .env.example to .env and set OPENROUTER_API_KEY."
        )

    return Settings(
        api_key=api_key,
        base_url=os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
        model=os.getenv("LLM_MODEL", "nvidia/nemotron-3-super-120b-a12b:free"),
    )
