import copy
import json
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "fixture.ir.json"


@pytest.fixture
def example_text() -> str:
    return EXAMPLE.read_text(encoding="utf-8")


@pytest.fixture
def example(example_text) -> dict:
    """A fresh, mutable copy of the synthetic example document."""
    return copy.deepcopy(json.loads(example_text))
