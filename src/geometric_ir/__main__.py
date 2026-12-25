"""Command line (also installed as ``geometric-ir``).

    geometric-ir validate FILE...     exit 0 when every file is a valid IR document, else 1
    geometric-ir match OLD NEW        occurrence matching between two revisions, as JSON
    geometric-ir analyse IN -o OUT    add inferred face relations and bore candidates
    geometric-ir bores FILE           coaxial cylindrical bore candidates across parts, as JSON
    geometric-ir check IN [-o OUT]    verification report for the document's assertions;
                                      exit 0 only when every proposition holds

Exit code 2 on usage errors. STEP extraction needs OCCT and lives in the adapter:
``python -m geometric_ir.adapters.occt``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import __version__
from .analysis import RelationTolerance, annotate
from .bores import coaxial_groups, skipped_faces
from .io import IRFormatError, dump, load, parse_json
from .matching import match_documents, summarise
from .validate import ValidationError, validate
from .verification import check_document, dumps_report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="geometric-ir", description="Tools for geometric-ir documents.")
    ap.add_argument("--version", action="version", version=f"geometric-ir {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    val = sub.add_parser("validate", help="check .ir.json files against schema_version 0.3 (or 0.1 / 0.2)")
    val.add_argument("files", nargs="+", type=Path, metavar="FILE")
    mat = sub.add_parser("match", help="match the occurrences of two revisions (JSON on stdout)")
    mat.add_argument("old", type=Path)
    mat.add_argument("new", type=Path)
    ana = sub.add_parser("analyse", help="infer face relations and bore candidates into inferred")
    ana.add_argument("input", type=Path)
    ana.add_argument("-o", "--output", type=Path, required=True)
    ana.add_argument("--angle-tolerance", type=float, default=RelationTolerance.angle_rad, metavar="RAD")
    ana.add_argument("--distance-tolerance", type=float, default=RelationTolerance.distance_mm, metavar="MM")
    bor = sub.add_parser("bores", help="list coaxial cylindrical bore candidates across parts (JSON on stdout)")
    bor.add_argument("input", type=Path)
    chk = sub.add_parser("check", help="check the document's assertions (verification report as JSON)")
    chk.add_argument("input", type=Path)
    chk.add_argument("-o", "--output", type=Path, help="write the report here instead of stdout")
    args = ap.parse_args(argv)
    if args.command == "match":
        return _match(args.old, args.new)
    if args.command == "analyse":
        if args.angle_tolerance < 0 or args.distance_tolerance < 0:
            ap.error("tolerances must not be negative")
        return _analyse(args.input, args.output, RelationTolerance(args.angle_tolerance, args.distance_tolerance))
    if args.command == "bores":
        return _bores(args.input)
    if args.command == "check":
        return _check(args.input, args.output)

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


def _analyse(src: Path, out: Path, tol: RelationTolerance) -> int:
    try:
        doc = load(src)
    except (OSError, UnicodeDecodeError, IRFormatError, ValidationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    annotate(doc, tol)
    dump(doc, out)
    skipped = skipped_faces(doc)
    note = f" ({skipped} inward cylindrical faces have no extent)" if skipped else ""
    print(f"wrote {out}: {len(doc.inferred.relations)} relations, {len(doc.inferred.features)} bore candidates{note}")
    return 0


def _bores(src: Path) -> int:
    try:
        doc = load(src)
    except (OSError, UnicodeDecodeError, IRFormatError, ValidationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps({
        "file": src.name, "skipped_faces_without_extent": skipped_faces(doc), "groups": coaxial_groups(doc),
    }, indent=2, ensure_ascii=False))
    return 0


def _check(src: Path, out: Path | None) -> int:
    try:
        data = src.read_bytes()
        doc = load(src)
    except (OSError, UnicodeDecodeError, IRFormatError, ValidationError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    report = check_document(doc, hashlib.sha256(data).hexdigest())
    text = dumps_report(report)
    if out:
        out.write_text(text, encoding="utf-8")
        counts: dict[str, int] = {}
        for r in report.results:
            counts[r.verdict] = counts.get(r.verdict, 0) + 1
        print(f"wrote {out}: " + ", ".join(f"{n} {v}" for v, n in sorted(counts.items())) if counts else
              f"wrote {out}: no propositions")
    else:
        print(text, end="")
    return 0 if all(r.verdict == "holds" for r in report.results) else 1


if __name__ == "__main__":
    sys.exit(main())
