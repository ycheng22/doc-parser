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
    model: str = "gemini-4-hydrogen"
    lease_seconds: int = 300
    # public mode (the live demo): no uploads or approvals, a per-address limit and a daily cap on AI runs
    public: bool = False
    ip_salt: str = ""
    ai_per_ip: int = 3
    ai_window_seconds: int = 300
    ai_per_day: int = 200
    documents_bucket: str | None = None  # saved documents in Cloud Storage; unset = the home folder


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
        "public": _on("DOCPARSER_PUBLIC"),
        "cors_origins": [o.strip() for o in env("DOCPARSER_CORS_ORIGINS", "").split(",") if o.strip()],
    }
    for name, key in (
        ("DATABASE_URL", "database_url"),
        ("DOCPARSER_SERVICE_CEILING_USD", "ceiling_usd"),
        ("DOCPARSER_STORES", "stores"),
        ("DOCPARSER_MODEL", "model"),
        ("DOCPARSER_LEASE_SECONDS", "lease_seconds"),
        ("DOCPARSER_IP_SALT", "ip_salt"),
        ("DOCPARSER_AI_PER_DAY", "ai_per_day"),
        ("DOCPARSER_DOCUMENTS_BUCKET", "documents_bucket"),
    ):
        if env(name, "").strip():
            found[key] = env(name).strip()
    settings = Settings(**found)
    if settings.public and not settings.ip_salt:
        raise ValueError("DOCPARSER_IP_SALT is required in public mode")
    return settings
