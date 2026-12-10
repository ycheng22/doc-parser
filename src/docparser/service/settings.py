"""The service's settings, read once from the environment (and .env when present)."""

import os
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from docparser.ai.ledger import home

ROOT = Path(__file__).parents[3]


class Settings(BaseModel):
    database_url: str = "postgresql://docparser:docparser@localhost:5432/docparser"
    home: Path
    paid_ai: bool = False
    ceiling_usd: Decimal = Decimal("0.05")
    inline_jobs: bool = False
    cors_origins: list[str] = []
    stores: Literal["file", "postgres"] = "file"
    repo_schemas: Path = ROOT / "schemas"
    samples: Path = ROOT / "samples"
    model: str = "gpt-6-luna"
    lease_seconds: int = 300


def _on(name: str) -> bool:
    return os.environ.get(name, "").strip().casefold() in {"on", "1", "true", "yes"}


@lru_cache
def get_settings() -> Settings:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    env = os.environ.get
    found: dict = {
        "home": home(),
        "paid_ai": _on("DOCPARSER_PAID_AI"),
        "inline_jobs": _on("DOCPARSER_INLINE_JOBS"),
        "cors_origins": [o.strip() for o in env("DOCPARSER_CORS_ORIGINS", "").split(",") if o.strip()],
    }
    for name, key in (
        ("DATABASE_URL", "database_url"),
        ("DOCPARSER_SERVICE_CEILING_USD", "ceiling_usd"),
        ("DOCPARSER_STORES", "stores"),
        ("DOCPARSER_MODEL", "model"),
        ("DOCPARSER_LEASE_SECONDS", "lease_seconds"),
    ):
        if env(name, "").strip():
            found[key] = env(name).strip()
    return Settings(**found)
