"""Which registered type a document is, and how that was decided."""

from typing import Literal

from docparser.contracts.base import Model

SEVERAL_DOCUMENTS = "may_contain_several_documents"


class Classification(Model):
    type: str | None  # schema id, None = unknown
    by: Literal["given", "rules", "ai", "rules_unsure", "none"]
    scores: dict[str, float] = {}  # every registered type
    pages: dict[int, str | None] = {}  # clear rules winner per page with text, None when no type is clear
    warnings: list[str] = []  # SEVERAL_DOCUMENTS
    # what the top-scoring type showed: keywords, fields_found of fields (labelled), structure (0/1)
    evidence: dict[str, int] = {}

    @property
    def clear(self) -> bool:
        """A clear decision: the type was given, or the rules found a clear winner, on one document."""
        return self.by in ("given", "rules") and SEVERAL_DOCUMENTS not in self.warnings
