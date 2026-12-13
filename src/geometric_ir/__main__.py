"""Command line: ``python -m geometric_ir validate FILE...`` (also installed as ``geometric-ir``).

Exit code 0 when every file is a valid IR document, 1 when any is not, 2 on usage errors.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .io import IRFormatError, parse_json
from .validate import validate


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="geometric-ir", description="Tools for geometric-ir documents.")
    ap.add_argument("--version", action="version", version=f"geometric-ir {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="check .ir.json files against schema_version 0.1")
    val.add_argument("files", nargs="+", type=Path, metavar="FILE")
    args = ap.parse_args(argv)

    failed = 0
    for path in args.files:
        try:
            issues = validate(parse_json(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, IRFormatError) as e:
            print(f"{path}: error: {e}")
            failed += 1
            continue
        if issues:
            failed += 1
            print(f"{path}: {len(issues)} issue(s)")
            for issue in issues:
                print(f"  {issue}")
        else:
            print(f"{path}: valid")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
