"""Which vendor answers a model, with that vendor's ledger and per-document allowance.

The model's name picks the vendor (gemini-... is Gemini, anything else OpenAI). Each vendor spends against its own
ledger file and cap, so a Gemini comparison never draws on the OpenAI budget. gpt-6-luna's runtime is built exactly
as `runtime.make_runtime` builds it, so its requests, recordings and colours do not change.
"""

from decimal import Decimal
from typing import Literal

from docparser.ai.ledger import Ledger, home
from docparser.ai.recording import RecordingProvider
from docparser.ai.runtime import PER_DOCUMENT_USD, AIRuntime

Vendor = Literal["openai", "gemini"]
# Set from the budget the owner approved for the Gemini comparison (2026-12-11); raise it only on their word.
GEMINI_CAP_USD = Decimal("5.50")


def vendor(model: str) -> Vendor:
    return "gemini" if model.startswith("gemini-") else "openai"


def per_document_usd(model: str) -> Decimal:
    if vendor(model) == "gemini":
        from docparser.ai.gemini_provider import PER_DOCUMENT_USD as GEMINI_PER_DOCUMENT_USD

        return GEMINI_PER_DOCUMENT_USD
    return PER_DOCUMENT_USD


def ledger_for(model: str) -> Ledger:
    if vendor(model) == "gemini":
        return Ledger(home() / "ledger-gemini.jsonl", cap=GEMINI_CAP_USD)
    return Ledger()


def runtime(provider: Literal["replay", "live"], model: str) -> AIRuntime:
    """replay answers from recordings only; live asks the model's vendor for what is not recorded and records it."""
    if provider == "replay":
        return AIRuntime(RecordingProvider(None), model, per_document_usd=per_document_usd(model))
    from dotenv import load_dotenv

    load_dotenv()
    if vendor(model) == "gemini":
        from docparser.ai.gemini_provider import GeminiProvider

        inner = GeminiProvider(ledger_for(model))
    else:
        from docparser.ai.openai_provider import OpenAIProvider

        inner = OpenAIProvider(ledger_for(model))
    return AIRuntime(RecordingProvider(inner), model, per_document_usd=per_document_usd(model))
