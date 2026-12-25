"""Cylindrical bore candidates (detector cylindrical_bores 0.1, ADR 0010), on IR documents only."""
import json
import math
from pathlib import Path

import geometric_ir as g
from geometric_ir.__main__ import main
from geometric_ir.bores import coaxial_groups, definition_bores, infer_bores, skipped_faces

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "fixture.ir.json"
BRACKET = ROOT / "testdata" / "analysis" / "bracket.ir.json"


def test_committed_candidates_are_reproduced():
    for path in (EXAMPLE, BRACKET):
        doc = g.load(path)
        assert doc.inferred.features == infer_bores(doc) != []


def test_bracket_has_three_bores_and_the_boss_is_not_one():
    doc = g.load(BRACKET)
    assert sorted(b.parameters["radius_mm"] for b in infer_bores(doc)) == [3, 3, 5]


def plate():
    return g.load(EXAMPLE).observed.definitions["def_1"]


def test_partial_face_is_not_a_bore():
    d = plate()
    d.brep.face("f6").parameters["angle_span_rad"] = math.pi
    assert definition_bores(d) == []


def test_face_without_extent_is_counted_not_guessed():
    doc = g.load(EXAMPLE)
    for k in ("angle_span_rad", "axial_min_mm", "axial_max_mm"):
        del doc.observed.definitions["def_1"].brep.face("f6").parameters[k]
    assert infer_bores(doc) == [] and skipped_faces(doc) == 1


def test_bores_command(capsys):
    assert main(["bores", str(EXAMPLE)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["skipped_faces_without_extent"] == 0
    (group,) = out["groups"]
    assert [b["faces"] for b in group["bores"]] == [["f6"]]
    assert coaxial_groups(g.load(EXAMPLE)) == out["groups"]
