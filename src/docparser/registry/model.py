"""What a schema file may contain. A schema holds data only, never code."""

import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import model_validator

from docparser.checks.signatures import REQUIRED, problems
from docparser.contracts.base import Model
from docparser.contracts.values import FieldType

CHECK_NAMES = set(REQUIRED)


class ColumnSpec(Model):
    """labels name the column; a money column may instead be split into money-out and money-in columns."""

    name: str
    type: FieldType
    labels: list[str] = []
    out_labels: list[str] = []
    in_labels: list[str] = []

    @model_validator(mode="after")
    def _direction(self) -> "ColumnSpec":
        if (self.out_labels or self.in_labels) and self.type is not FieldType.money:
            raise ValueError(f"column '{self.name}': only money columns have out and in labels")
        return self


class FieldSpec(Model):
    name: str
    type: FieldType
    question: str
    labels: list[str] = []
    pattern: str | None = None
    required: bool = False
    must_not_miss: bool = False
    semantic: bool = False
    custom: bool = False
    columns: list[ColumnSpec] = []

    @model_validator(mode="after")
    def _consistent(self) -> "FieldSpec":
        is_table = self.type is FieldType.table
        if is_table and not self.columns:
            raise ValueError(f"field '{self.name}': a table needs columns")
        if not is_table and self.columns:
            raise ValueError(f"field '{self.name}': only tables have columns")
        if any(c.type is FieldType.table for c in self.columns):
            raise ValueError(f"field '{self.name}': a column cannot be a table")
        if self.pattern is not None:
            try:
                re.compile(self.pattern)
            except re.error as error:
                raise ValueError(f"field '{self.name}': invalid pattern ({error})") from error
        return self


class CheckSpec(Model):
    use: str
    args: dict[str, str | list[str]]
    constants: dict[str, str] = {}

    @model_validator(mode="after")
    def _constants(self) -> "CheckSpec":
        for name, text in self.constants.items():
            if name in self.args:
                raise ValueError(f"check '{self.use}': constant '{name}' collides with an argument")
            try:
                number = Decimal(text)
            except InvalidOperation as error:
                raise ValueError(f"check '{self.use}': constant '{name}' is not a decimal") from error
            if not number.is_finite():  # "Infinity" and "NaN" parse, but no check can use them
                raise ValueError(f"check '{self.use}': constant '{name}' is not a finite number")
        return self


class DocSchema(Model):
    id: str
    version: int
    title: str
    keywords: list[str]
    fields: list[FieldSpec]
    checks: list[CheckSpec] = []
    origin: Literal["registry", "draft", "approved"] = "registry"

    @property
    def key(self) -> str:
        return f"{self.id}.v{self.version}"

    def field(self, name: str) -> FieldSpec:
        return next(f for f in self.fields if f.name == name)

    @model_validator(mode="after")
    def _references(self) -> "DocSchema":
        for owner, names in [("schema", [f.name for f in self.fields])] + [
            (f.name, [c.name for c in f.columns]) for f in self.fields
        ]:
            for name, count in Counter(names).items():
                if count > 1:
                    raise ValueError(f"'{name}' appears twice in {owner}")
        types = reference_types(self.fields)
        for check in self.checks:
            if found := problems(check.use, check.args, check.constants, types):
                raise ValueError(found[0])  # a check that could fail at run time for want of an input
        return self


def reference_types(fields: list[FieldSpec]) -> dict[str, str]:
    """What each name a check may use refers to: "field" -> its type, "table.column" -> the column's type."""
    found = {f.name: f.type.value for f in fields}
    return found | {f"{f.name}.{c.name}": c.type.value for f in fields for c in f.columns}
