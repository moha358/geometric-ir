"""Command line (also installed as ``geometric-ir``).

    geometric-ir validate FILE...     exit 0 when every file is a valid IR document, else 1
    geometric-ir match OLD NEW        occurrence matching between two revisions, as JSON

Exit code 2 on usage errors. STEP extraction needs OCCT and lives in the adapter:
``python -m geometric_ir.adapters.occt``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .io import IRFormatError, load, parse_json
from .matching import match_documents, summarise
from .validate import ValidationError, validate


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="geometric-ir", description="Tools for geometric-ir documents.")
    ap.add_argument("--version", action="version", version=f"geometric-ir {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="check .ir.json files against schema_version 0.1")
    val.add_argument("files", nargs="+", type=Path, metavar="FILE")
    mat = sub.add_parser("match", help="match the occurrences of two revisions (JSON on stdout)")
    mat.add_argument("old", type=Path)
    mat.add_argument("new", type=Path)
    args = ap.parse_args(argv)
    if args.command == "match":
        return _match(args.old, args.new)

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


def _match(old_path: Path, new_path: Path) -> int:
    try:
        old, new = load(old_path), load(new_path)
    except (OSError, UnicodeDecodeError, IRFormatError, ValidationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    decisions = match_documents(old, new)
    print(json.dumps({
        "old": old_path.name, "new": new_path.name, "summary": summarise(decisions),
        "decisions": [d.to_dict() for d in decisions],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
