"""The service's AI runtime: replay first; a paid call only when DOCPARSER_PAID_AI is on, under the ledger ceiling. The
model's name picks the vendor (gemini-... is Gemini, anything else OpenAI). The service never prompts before
spending, so the per-document cap and the ceiling are the guard."""

import logging
import os

from docparser.ai.providers import per_document_usd, vendor
from docparser.ai.recording import RecordingProvider
from docparser.ai.runtime import AIRuntime
from docparser.service.settings import Settings
from docparser.service.stores import make_ledger, make_recordings

KEY_VARIABLES = {"openai": "OPENAI_API_KEY", "gemini": "GEME_API_KEY"}


def make_service_runtime(s: Settings) -> AIRuntime:
    inner = None
    which = vendor(s.model)
    key_variable = KEY_VARIABLES[which]
    if s.paid_ai and not os.environ.get(key_variable, "").strip():
        # without a key the client cannot even be made; replay still works, so fail soft, not the whole run
        logging.getLogger("docparser").warning("paid AI is on but %s is empty: replay only", key_variable)
    elif s.paid_ai:
        if which == "gemini":
            from docparser.ai.gemini_provider import GeminiProvider

            inner = GeminiProvider(make_ledger(s))
        else:
            from docparser.ai.openai_provider import OpenAIProvider

            inner = OpenAIProvider(make_ledger(s))
    return AIRuntime(
        RecordingProvider(inner, store=make_recordings(s)),
        s.model,
        per_document_usd=per_document_usd(s.model),
    )
