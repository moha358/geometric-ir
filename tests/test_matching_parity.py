"""Occurrence matching on IR documents keeps parity with cad-to-usd-bridge (ADR 0004).

Runs on the committed .ir.json files of testdata/pairs, so it needs no OCCT. Occurrences are
identified by the ground-truth logical ids of truth.json (parent id, name, position), never by
paths or order. Two checks:

1. Decision parity: every decision (status, old id, new id, rule, changes) equals the one
   cad-to-usd-bridge made on the same STEP files (testdata/parity/bridge_decisions.json).
2. Edit-retention metrics computed from the decisions equal the bridge's published results
   (docs/evaluation/results.md at the commit recorded in bridge_decisions.json).
"""
import copy
import json
from pathlib import Path

import pytest

import geometric_ir as g
from geometric_ir.matching import match_documents

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ROOT / "testdata" / "pairs"
BRIDGE = json.loads((ROOT / "testdata" / "parity" / "bridge_decisions.json").read_text())
CASES = sorted(BRIDGE["cases"])
ROOT_ID = "<root>"
POS_DIGITS = 3


def _truth_index(entries: list[dict]) -> dict[tuple, str]:
    idx = {}
    for e in entries:
        key = (e["parent"], e["name"], tuple(round(float(v), POS_DIGITS) + 0.0 for v in e["pos"]))
        assert key not in idx, f"ground truth is not identifiable: {key}"
        idx[key] = e["id"]
    return idx


def logical_ids(doc: g.Document, entries: list[dict]) -> dict[str, str]:
    """occ_id -> ground-truth logical id."""
    idx = _truth_index(entries)
    out = {doc.observed.root.occ_id: ROOT_ID}

    def walk(occ: g.Occurrence, parent_id: str | None) -> None:
        for c in occ.children:
            key = (parent_id, c.name, tuple(round(float(v), POS_DIGITS) + 0.0 for v in c.transform[12:15]))
            out[c.occ_id] = idx[key]
            walk(c, out[c.occ_id])

    walk(doc.observed.root, None)
    return out


def load_case(case: str):
    truth = json.loads((PAIRS / case / "truth.json").read_text())
    a = g.load(PAIRS / case / "revA.ir.json")
    b = g.load(PAIRS / case / "revB.ir.json")
    return truth, a, b


def logical_decisions(decisions, ids_a, ids_b) -> list[dict]:
    out = [{
        "status": d.status,
        "old": ids_a[d.old] if d.old else None,
        "new": ids_b[d.new] if d.new and d.status in ("matched", "added") else None,
        "rule": d.rule,
        "changes": sorted(d.changes),
    } for d in decisions]
    return sorted(out, key=lambda x: (x["old"] is None, x["old"] or "", x["new"] or ""))


def retention(decisions, ids_a, ids_b, truth) -> dict:
    """The bridge's edit-retention classification (evaluation.py), for an edit on every Rev A part."""
    a_parts = {e["id"] for e in truth["revA"] if e["kind"] == "part"}
    b_parts = {e["id"] for e in truth["revB"] if e["kind"] == "part"}
    maintainable = a_parts & set(truth["kept"]) & b_parts
    deleted = a_parts - b_parts
    carried = {ids_a[d.old]: ids_b[d.new] for d in decisions if d.status == "matched" and ids_a[d.old] in a_parts}
    held = {ids_a[d.old] for d in decisions if d.status in ("ambiguous", "removed") and ids_a[d.old] in a_parts}
    maintained = {a for a, b in carried.items() if a == b}
    return {
        "maintainable": len(maintainable),
        "maintained": len(maintained & maintainable),
        "mis_inherited": sum(1 for a, b in carried.items() if a != b),
        "held": len(held),
        "held_correct": len(held & deleted),
        "over_held": len(held & maintainable),
        "lost": len(maintainable - maintained - held),
        "dropped_unreported": len(deleted - held - set(carried)),
    }


@pytest.mark.parametrize("case", CASES)
def test_decisions_match_bridge(case):
    truth, a, b = load_case(case)
    ids_a, ids_b = logical_ids(a, truth["revA"]), logical_ids(b, truth["revB"])
    got = logical_decisions(match_documents(a, b), ids_a, ids_b)
    assert got == BRIDGE["cases"][case]["decisions"]


def test_every_occurrence_has_exactly_one_decision():
    for case in CASES:
        _, a, b = load_case(case)
        decisions = match_documents(a, b)
        olds = [d.old for d in decisions if d.old]
        news = [d.new for d in decisions if d.new]
        assert sorted(olds) == sorted(o.occ_id for o in a.occurrences()), case
        assert sorted(news) == sorted(o.occ_id for o in b.occurrences()), case


# Published by cad-to-usd-bridge (docs/evaluation/results.md, material edits, commit in bridge_decisions.json).
BRIDGE_RESULTS = {
    #               maintained, maintainable, mis, held, held_correct, over_held
    "delete_middle": (7, 7, 0, 1, 1, 0),
    "gearbox": (6, 7, 0, 2, 1, 1),
    "gearbox_uuid": (7, 7, 0, 1, 1, 0),
    "instances": (5, 5, 0, 0, 0, 0),
    "nested": (5, 5, 0, 1, 1, 0),
    "nested_uuid": (5, 5, 0, 1, 1, 0),
    "reorder": (8, 8, 0, 0, 0, 0),
    "replaced": (2, 2, 0, 1, 1, 0),
    "uuid_replaced": (1, 1, 0, 1, 1, 0),
}


def test_retention_metrics_match_bridge_results():
    totals = dict.fromkeys(("maintainable", "maintained", "mis_inherited", "held", "held_correct", "over_held",
                            "lost", "dropped_unreported"), 0)
    explicit = [0, 0]
    assert sorted(BRIDGE_RESULTS) == CASES
    for case in CASES:
        truth, a, b = load_case(case)
        ids_a, ids_b = logical_ids(a, truth["revA"]), logical_ids(b, truth["revB"])
        r = retention(match_documents(a, b), ids_a, ids_b, truth)
        got = (r["maintained"], r["maintainable"], r["mis_inherited"], r["held"], r["held_correct"], r["over_held"])
        assert got == BRIDGE_RESULTS[case], case
        for k in totals:
            totals[k] += r[k]
        if truth["explicit_ids"]:
            explicit[0] += r["maintained"]
            explicit[1] += r["maintainable"]
    assert totals["mis_inherited"] == 0
    assert (totals["maintained"], totals["maintainable"]) == (46, 47)
    assert (totals["held"], totals["held_correct"], totals["over_held"]) == (8, 7, 1)
    assert totals["lost"] == 0 and totals["dropped_unreported"] == 0
    assert explicit == [13, 13]


def _reverse_children(doc: g.Document) -> g.Document:
    doc = copy.deepcopy(doc)
    for occ in doc.occurrences():
        occ.children.reverse()
    return doc


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("which", ["old", "new", "both"])
def test_sibling_order_is_not_evidence(case, which):
    """Reversing sibling order on either side gives the same decisions, by logical id."""
    truth, a, b = load_case(case)
    ids_a, ids_b = logical_ids(a, truth["revA"]), logical_ids(b, truth["revB"])
    expected = logical_decisions(match_documents(a, b), ids_a, ids_b)
    a2 = _reverse_children(a) if which in ("old", "both") else a
    b2 = _reverse_children(b) if which in ("new", "both") else b
    assert logical_decisions(match_documents(a2, b2), ids_a, ids_b) == expected
