"""The service's AI runtime: replay first; OpenAI only when DOCPARSER_PAID_AI is on, under the ledger ceiling. The
service never prompts before spending, so the per-document cap and the ceiling are the guard."""

import logging
import os

from docparser.ai.recording import RecordingProvider
from docparser.ai.runtime import AIRuntime
from docparser.service.settings import Settings
from docparser.service.stores import make_ledger, make_recordings


def make_service_runtime(s: Settings) -> AIRuntime:
    inner = None
    if s.paid_ai and not os.environ.get("OPENAI_API_KEY", "").strip():
        # without a key the OpenAI client cannot even be made; replay still works, so fail soft, not the whole run
        logging.getLogger("docparser").warning("paid AI is on but OPENAI_API_KEY is empty: replay only")
    elif s.paid_ai:
        from docparser.ai.openai_provider import OpenAIProvider

        inner = OpenAIProvider(make_ledger(s))
    return AIRuntime(RecordingProvider(inner, store=make_recordings(s)), s.model)
