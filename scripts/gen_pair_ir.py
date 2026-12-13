"""Extract IR documents for the revision pairs: testdata/pairs/<case>/rev{A,B}.step -> .ir.json.

The committed .ir.json files let the core-only environment run occurrence matching and the
parity tests without OCCT. tests/test_occt_adapter.py checks that a fresh extraction still
gives the same documents. Usage: pixi run gen-ir
"""
import sys
from pathlib import Path

from geometric_ir import dump
from geometric_ir.adapters.occt import read_step

PAIRS = Path(__file__).resolve().parents[1] / "testdata" / "pairs"


def main() -> int:
    steps = sorted(PAIRS.glob("*/rev*.step"))
    for step in steps:
        dump(read_step(step), step.with_suffix(".ir.json"))
    print(f"wrote {len(steps)} documents under {PAIRS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
