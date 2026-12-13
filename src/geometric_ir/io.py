"""Read and write `.ir.json` files.

Reading is strict: duplicate object keys and the non-standard JSON constants ``NaN`` /
``Infinity`` are rejected before schema validation, since either would silently change what a
consumer sees. Writing validates first, so this module never produces an invalid document.
The output is UTF-8, two-space indented, with fields in the order of the data model.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model import Document
from .validate import check


class IRFormatError(ValueError):
    """The text is not acceptable JSON for an IR document (before schema validation)."""


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise IRFormatError(f"duplicate key {key!r} in JSON object")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise IRFormatError(f"non-standard JSON constant {name} is not allowed")


def parse_json(text: str) -> Any:
    """Parse JSON text strictly (no duplicate keys, no NaN/Infinity), without schema validation."""
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicates, parse_constant=_reject_constant)
    except json.JSONDecodeError as e:
        raise IRFormatError(f"invalid JSON: {e}") from e


def loads(text: str) -> Document:
    """Parse and validate an IR document. Raises ``IRFormatError`` or ``ValidationError``."""
    return Document.from_dict(parse_json(text))


def load(path: str | Path) -> Document:
    return loads(Path(path).read_text(encoding="utf-8"))


def dumps(doc: Document) -> str:
    """Validate and serialise a document. Raises ``ValidationError`` if it is not valid."""
    data = doc.to_dict()
    check(data)
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def dump(doc: Document, path: str | Path) -> None:
    Path(path).write_text(dumps(doc), encoding="utf-8")
