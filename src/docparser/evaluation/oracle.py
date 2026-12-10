"""A reader that knows the truth, with a chosen error rate. It proves the scoring works without AI."""

from random import Random

from docparser.contracts.result import FieldResult, RunResult
from docparser.contracts.truth import Truth
from docparser.contracts.values import FieldType, Value
from docparser.registry.model import DocSchema, FieldSpec


def _spoiled(spec: FieldSpec, value: Value) -> Value:
    if spec.type is FieldType.table:
        return value[:-1] if len(value) > 1 else [{c.name: "x" for c in spec.columns}]
    if spec.type is FieldType.yes_no:
        return "NO" if value != "NO" else "YES"
    if spec.type is FieldType.date:
        return "1999-01-01"
    return "0.01" if spec.type is FieldType.money else "not the value"


def oracle(truth: Truth, schema: DocSchema, error_rate: float, rng: Random) -> RunResult:
    fields = {}
    for spec in schema.fields:
        if spec.name not in truth.fields:
            continue  # not labelled: not scored
        value = truth.fields[spec.name].value
        if rng.random() < error_rate:
            value = _spoiled(spec, value)
        fields[spec.name] = FieldResult(field=spec.name, type=spec.type, value=value)
    return RunResult(
        run_id=f"oracle-{truth.document_id[:12]}",
        document_id=truth.document_id,
        document_type=truth.document_type,
        schema_id=schema.key,
        system="oracle",
        fields=fields,
    )
