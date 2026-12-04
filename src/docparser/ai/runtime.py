"""The one gate every AI engine calls through: provider, model, a per-document cap and a circuit breaker.

A call that is skipped or fails returns None and leaves a note saying why; the run goes on without it. Spend is
counted from token counts at list prices, so a replayed run reports the same cost as the paid one.
"""

from decimal import Decimal
from pathlib import Path
from typing import Literal

from docparser.ai.prices import actual_usd, worst_case_usd
from docparser.ai.recording import RecordingProvider
from docparser.ai.types import AIError, AIRequest, AIResponse, BudgetExceeded, NoRecording, Provider

PER_DOCUMENT_USD = Decimal("0.002")  # twice the hard baseline's cost per document
BREAKER_FAILURES = 3  # consecutive timeout/unavailable answers -> no more calls this run
PROMPTS = Path(__file__).parents[3] / "prompts"


class AIRuntime:
    def __init__(self, provider: Provider, model: str, *, per_document_usd: Decimal = PER_DOCUMENT_USD):
        self.provider = provider
        self.model = model
        self.per_document_usd = per_document_usd
        # added to the cap for this document only, such as a schema draft's allowance
        self.extra_usd = Decimal(0)
        self.spent_usd = Decimal(0)
        self.notes: list[str] = []
        self.by_task: dict[str, int] = {}  # this document's requests per task
        self.cost_by_task: dict[str, Decimal] = {}
        self.calls = 0  # requests handed to the provider this run, replayed or paid
        self._failures = 0

    def start_document(self) -> None:
        self.spent_usd = Decimal(0)
        self.extra_usd = Decimal(0)
        self.notes = []
        self.by_task, self.cost_by_task = {}, {}

    def ask(self, request: AIRequest) -> AIResponse | None:
        if self._failures >= BREAKER_FAILURES:
            self.notes.append(f"AI stopped after {BREAKER_FAILURES} failed calls in a row")
            return None
        if self.spent_usd + worst_case_usd(request) > self.per_document_usd + self.extra_usd:
            self.notes.append("document AI budget reached")
            return None
        self.calls += 1
        self.by_task[request.task] = self.by_task.get(request.task, 0) + 1
        before = self.spent_usd
        try:
            return self._ask(request)
        finally:
            spent = self.spent_usd - before
            self.cost_by_task[request.task] = self.cost_by_task.get(request.task, Decimal(0)) + spent

    def _ask(self, request: AIRequest) -> AIResponse | None:
        try:
            response = self.provider.complete(request)
        except NoRecording:
            self.notes.append("not recorded")
            return None
        except BudgetExceeded:
            self.notes.append("project spending cap reached")
            return None
        except AIError as error:
            self.spent_usd += actual_usd(
                request.model, error.input_tokens, error.cached_input_tokens, error.output_tokens
            )
            self._failures = self._failures + 1 if error.kind in {"timeout", "unavailable"} else 0
            self.notes.append(f"AI call failed ({error.kind})")
            return None
        self._failures = 0
        self.spent_usd += actual_usd(
            request.model, response.input_tokens, response.cached_input_tokens, response.output_tokens
        )
        return response


def make_runtime(provider: Literal["replay", "openai"], model: str) -> AIRuntime:
    """replay answers from recordings only; openai asks for what is not recorded and records it."""
    if provider == "replay":
        return AIRuntime(RecordingProvider(None), model)
    from dotenv import load_dotenv

    from docparser.ai.ledger import Ledger
    from docparser.ai.openai_provider import OpenAIProvider

    load_dotenv()
    return AIRuntime(RecordingProvider(OpenAIProvider(Ledger())), model)


def prompt(name: str, version: str) -> str:
    """prompts/<name>.<version>.md"""
    return (PROMPTS / f"{name}.{version}.md").read_text(encoding="utf-8")
