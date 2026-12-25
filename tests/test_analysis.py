"""Analytic face relations (detector analytic_face_relations 0.1), on IR documents only."""
import copy
import math
import subprocess
import sys
from pathlib import Path

import pytest

import geometric_ir as g
from conftest import EXAMPLE
from geometric_ir.analysis import DETECTOR, RelationTolerance, annotate, definition_relations, infer_relations

ROOT = Path(__file__).resolve().parents[1]
BRACKET = ROOT / "testdata" / "analysis" / "bracket.ir.json"


def kinds(relations):
    out: dict[str, int] = {}
    for r in relations:
        out[r.kind] = out.get(r.kind, 0) + 1
    return out


def find(relations, a, b):
    hits = [r for r in relations if set(r.subjects) == {a, b}]
    assert len(hits) == 1, hits
    return hits[0]


def test_box_relations():
    block = g.load(EXAMPLE).observed.definitions["def_0"]
    rel = definition_relations(block)
    assert kinds(rel) == {"parallel_faces": 3, "perpendicular_faces": 12}
    ends = find(rel, "f0", "f1")  # normals -x and +x, origins at x = -5 and +5
    assert ends.kind == "parallel_faces"
    assert ends.metrics == {"angle_error_rad": 0.0, "signed_distance_mm": -10.0, "normal_dot": -1.0}
    assert ends.tolerance == {"angle_rad": 1e-6, "distance_mm": 1e-4}
    assert ends.detector == DETECTOR and ends.definition_id == "def_0"


def test_single_cylinder_has_no_coaxial_partner():
    plate = g.load(EXAMPLE).observed.definitions["def_1"]
    assert kinds(definition_relations(plate)) == {"parallel_faces": 3, "perpendicular_faces": 12}


def test_coplanar_faces():
    doc = g.load(EXAMPLE)
    block = copy.deepcopy(doc.observed.definitions["def_0"])
    block.brep.face("f1").parameters = {"origin_mm": (-5, 3, 7), "normal": (-1, 0, 0)}  # same plane as f0
    r = find(definition_relations(block), "f0", "f1")
    assert r.kind == "coplanar_faces" and r.metrics["signed_distance_mm"] == 0.0 and r.metrics["normal_dot"] == 1.0


def test_coaxial_bearing_faces():
    """The bearing of the gearbox pair has an inner and an outer cylinder on one axis."""
    doc = g.load(ROOT / "testdata" / "pairs" / "gearbox" / "revA.ir.json")
    bearing = next(d for d in doc.observed.definitions.values() if d.name == "Bearing")
    coaxial = [r for r in definition_relations(bearing) if r.kind == "coaxial_faces"]
    assert len(coaxial) == 1
    a, b = (bearing.brep.face(f) for f in coaxial[0].subjects)
    assert {a.parameters["sense"], b.parameters["sense"]} == {"inward", "outward"}
    assert coaxial[0].metrics["axis_distance_mm"] <= 1e-9


@pytest.mark.parametrize("tilt,parallel", [(1e-7, True), (1e-5, False)])
def test_angle_tolerance(tilt, parallel):
    block = copy.deepcopy(g.load(EXAMPLE).observed.definitions["def_0"])
    block.brep.face("f1").parameters["normal"] = (math.cos(tilt), math.sin(tilt), 0.0)
    r = [x for x in definition_relations(block) if set(x.subjects) == {"f0", "f1"}]
    assert (len(r) == 1 and r[0].kind == "parallel_faces") is parallel
    if parallel:
        assert r[0].metrics["angle_error_rad"] == pytest.approx(tilt, rel=1e-6)


def test_axis_offset_beyond_distance_tolerance_is_not_coaxial():
    bracket = g.load(BRACKET)
    (d,) = bracket.observed.definitions.values()
    loose = definition_relations(d, RelationTolerance(distance_mm=0.1))
    tight = definition_relations(d, RelationTolerance())
    assert kinds(tight).get("coaxial_faces", 0) == 0  # the boss is 0.05 mm off the bore
    assert kinds(loose)["coaxial_faces"] == 1


def test_annotate_replaces_own_relations_and_keeps_others(tmp_path):
    doc = g.load(EXAMPLE)
    other = g.Relation("parallel_faces", "def_0", ("f2", "f3"), {}, {}, g.Tool("someone_else", "1"))
    doc.inferred.relations = [other] + doc.inferred.relations[:2]
    annotate(doc)
    assert doc.inferred.relations[0] is other
    assert len(doc.inferred.relations) == 1 + len(infer_relations(doc))
    assert g.loads(g.dumps(doc)).inferred.relations == doc.inferred.relations  # validates and round-trips


def test_committed_relations_are_reproduced():
    doc = g.load(BRACKET)
    committed = doc.inferred.relations
    doc.inferred = None
    assert annotate(doc).inferred.relations == committed


def test_inferred_relations_never_enter_observed():
    doc = g.load(EXAMPLE)
    before = doc.observed.to_dict()
    annotate(doc)
    assert doc.observed.to_dict() == before


def test_cli_analyse(tmp_path):
    out = tmp_path / "fixture.ir.json"
    r = subprocess.run([sys.executable, "-m", "geometric_ir", "analyse", str(EXAMPLE), "-o", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout == f"wrote {out}: 30 relations, 1 bore candidates\n"
    assert g.load(out).inferred.relations == g.load(EXAMPLE).inferred.relations
