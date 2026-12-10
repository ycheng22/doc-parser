"""Read schema files."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from docparser.registry.model import DocSchema


class SchemaError(Exception):
    """A schema file is wrong; the message names the file and the problem."""


def read_schema(path: Path) -> DocSchema:
    """A validated schema from a file, whatever the file is called. No field in a file may be `custom`: that marks
    a question asked with --ask, which is never measured."""
    try:
        schema = DocSchema.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        raise SchemaError(f"{path.name}: {problems}") from error
    except yaml.YAMLError as error:
        raise SchemaError(f"{path.name}: {error}") from error
    if custom := [f.name for f in schema.fields if f.custom]:
        raise SchemaError(f"{path.name}: field '{custom[0]}': custom is set by --ask only")
    return schema


def load_schema(path: Path) -> DocSchema:
    schema = read_schema(path)
    if path.name != f"{schema.key}.yaml":
        raise SchemaError(f"{path.name}: file name should be {schema.key}.yaml")
    return schema


def load_registry(root: Path = Path("schemas")) -> dict[str, DocSchema]:
    schemas = [load_schema(path) for path in sorted(root.glob("*.yaml"))]
    if not schemas:
        raise SchemaError(f"no schema files in {root}")
    return {schema.key: schema for schema in schemas}
