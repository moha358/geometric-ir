"""Propositions, the numerical checker, and verification reports (experimental contract)."""
import copy
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

import geometric_ir as g
from conftest import EXAMPLE
from geometric_ir.verification import (
    CHECKER,
    VerificationReport,
    VerificationResult,
    aggregate,
    check_document,
    check_proposition,
    dumps_report,
    load_report,
    loads_report,
)

ROOT = Path(__file__).resolve().parents[1]
BRACKET = ROOT / "testdata" / "analysis" / "bracket.ir.json"
BRACKET_REPORT = ROOT / "testdata" / "analysis" / "bracket.report.json"

EXPECTED = {
    "closed": "holds",
    "base_faces_parallel": "holds",
    "end_faces_parallel": "violated",  # 0.5 degree draft against a 0.1 degree tolerance
    "end_square_to_bottom": "holds",
    "base_thickness": "holds",
    "overall_height": "holds",
    "overall_height_wrong_target": "violated",
    "bore_coaxial_with_boss_tight": "violated",  # boss 0.05 mm off, tolerance 0.01 mm
    "bore_coaxial_with_boss_loose": "holds",  # tolerance 0.1 mm
    "mounting_hole_coaxial_with_bore": "violated",
    "base_faces_parallel_proven": "unknown",  # needs a proof certificate
    "min_wall": "unknown",  # predicate not supported
}


def bracket_report() -> VerificationReport:
    return check_document(g.load(BRACKET), hashlib.sha256(BRACKET.read_bytes()).hexdigest())


def test_bracket_verdicts_and_measurements():
    results = {r.proposition_id: r for r in bracket_report().results}
    assert {k: r.verdict for k, r in results.items()} == EXPECTED
    assert results["end_faces_parallel"].metrics["measured_angle_rad"] == pytest.approx(math.radians(0.5), rel=1e-9)
    assert results["bore_coaxial_with_boss_tight"].metrics["axis_distance_mm"] == pytest.approx(0.05, abs=1e-9)
    assert results["mounting_hole_coaxial_with_bore"].metrics["axis_distance_mm"] == pytest.approx(22, abs=1e-9)
    assert results["overall_height_wrong_target"].metrics["deviation_mm"] == pytest.approx(0.1, abs=1e-9)
    for r in results.values():
        assert r.evidence_kind == ("none" if r.verdict == "unknown" else "numerically_verified")
        assert r.checker == CHECKER
        assert set(r.trust_boundary) == {"extraction", "idealisation", "arithmetic"}
    assert "proven" in results["base_faces_parallel_proven"].reason


def test_committed_report_is_reproduced():
    assert dumps_report(bracket_report()) == BRACKET_REPORT.read_text(encoding="utf-8")
    assert load_report(BRACKET_REPORT).ir_sha256 == hashlib.sha256(BRACKET.read_bytes()).hexdigest()


def test_checker_ignores_inferred_relations():
    """ADR 0003: verdicts come from observed facts. Removing or falsifying inferred relations
    must not change any result."""
    doc = g.load(BRACKET)
    baseline = [r.to_dict() for r in check_document(doc, "0" * 64).results]
    doc.inferred = None
    assert [r.to_dict() for r in check_document(doc, "0" * 64).results] == baseline
    doc = g.load(BRACKET)
    for r in doc.inferred.relations:
        r.kind, r.metrics = "coaxial_faces", {"axis_distance_mm": 0.0}
    assert [r.to_dict() for r in check_document(doc, "0" * 64).results] == baseline


def test_example_propositions_hold():
    report = check_document(g.load(EXAMPLE))
    assert [r.verdict for r in report.results] == ["holds", "holds", "holds"]
    assert report.ir_sha256 == hashlib.sha256(EXAMPLE.read_bytes()).hexdigest()  # canonical file


def prop(predicate, subjects, **parameters):
    return g.Proposition("p", predicate, [g.Subject(d, f) for d, f in subjects], parameters, [])


@pytest.mark.parametrize("proposition,reason", [
    (prop("faces_parallel", [("def_0", "f0")], tolerance_rad=1e-6), "needs 2 face"),
    (prop("faces_parallel", [("def_0", "f0"), ("def_0", "f1")]), "'tolerance_rad'"),
    (prop("faces_parallel", [("def_0", "f0"), ("def_0", "f1")], tolerance_rad=-1), "non-negative"),
    (prop("faces_parallel", [("def_0", "f0"), ("def_0", "f1")], tolerance_rad=True), "non-negative"),
    (prop("axes_coaxial", [("def_0", "f0"), ("def_1", "f6")], angle_tolerance_rad=1, distance_tolerance_mm=1),
     "axis"),
    (prop("planar_distance_within", [("def_1", "f0"), ("def_1", "f6")],
          target_distance_mm=1, tolerance_mm=1, angle_tolerance_rad=1), "two plane faces"),
    (prop("solid_closed", [("def_1", "f0")]), "without a face"),
    (prop("faces_touching", [("def_0", "f0"), ("def_0", "f1")]), "not supported"),
])
def test_undecidable_propositions_are_unknown(proposition, reason):
    r = check_proposition(g.load(EXAMPLE), proposition)
    assert (r.verdict, r.evidence_kind) == ("unknown", "none")
    assert reason in r.reason


def test_planes_that_are_not_parallel_violate_a_distance_claim():
    p = prop("planar_distance_within", [("def_0", "f0"), ("def_0", "f2")],
             target_distance_mm=0, tolerance_mm=100, angle_tolerance_rad=1e-6)
    r = check_proposition(g.load(EXAMPLE), p)
    assert r.verdict == "violated" and "not parallel" in r.reason


def test_perpendicular_and_axial_directions():
    doc = g.load(EXAMPLE)
    r = check_proposition(doc, prop("faces_perpendicular", [("def_1", "f0"), ("def_1", "f2")], tolerance_rad=1e-9))
    assert r.verdict == "holds"
    # a plane and an axis are not compared: "parallel" would describe a plane perpendicular to the axis
    r = check_proposition(doc, prop("faces_parallel", [("def_1", "f0"), ("def_1", "f6")], tolerance_rad=1e-9))
    assert r.verdict == "unknown" and "both be planes or both have an axis" in r.reason


@pytest.mark.parametrize("required,decided", [
    ("estimated", True), ("simulated", True), ("numerically_verified", True), ("bounded", False), ("proven", False)])
def test_required_evidence(required, decided):
    p = prop("faces_parallel", [("def_0", "f0"), ("def_0", "f1")], tolerance_rad=1e-6)
    p.required_evidence = required
    r = check_proposition(g.load(EXAMPLE), p)
    assert (r.verdict == "holds") is decided
    if not decided:
        assert r.verdict == "unknown" and r.metrics  # measurements are still reported


def result(pid, verdict, evidence="numerically_verified"):
    return VerificationResult(pid, verdict, evidence, CHECKER)


def test_aggregate():
    assert aggregate([
        result("a", "holds"), result("a", "violated"),
        result("b", "holds"), result("b", "unknown", "none"),
        result("c", "unknown", "none"),
        result("d", "violated"), result("d", "violated"),
    ]) == {"a": "conflict", "b": "holds", "c": "unknown", "d": "violated"}


def report_dict(**result_fields):
    r = {"proposition_id": "p", "verdict": "holds", "evidence_kind": "numerically_verified",
         "checker": {"name": "c", "version": "1"}, "metrics": {}, "trust_boundary": {"extraction": "x"}}
    r.update(result_fields)
    return {"schema_version": "0.1-experimental", "ir_sha256": "a" * 64, "results": [{k: v for k, v in r.items()
                                                                                       if v is not None}]}


@pytest.mark.parametrize("fields,pointer", [
    ({"evidence_kind": "proven"}, "/results/0/artifact_ref"),
    ({"verdict": "unknown"}, "/results/0/evidence_kind"),
    ({"evidence_kind": "none"}, "/results/0/evidence_kind"),
    ({"verdict": "pass"}, "/results/0/verdict"),
    ({"evidence_kind": "formal"}, "/results/0/evidence_kind"),
    ({"metrics": {"angle": "small"}}, "/results/0/metrics/angle"),
    ({"trust_boundary": {"extraction": 1}}, "/results/0/trust_boundary/extraction"),
    ({"checker": {"name": "c"}}, "/results/0/checker"),
    ({"extra": 1}, "/results/0/extra"),
])
def test_invalid_reports(fields, pointer):
    assert pointer in {i.path for i in g.validate_report(report_dict(**fields))}


def test_valid_report_variants():
    assert g.validate_report(report_dict()) == []
    assert g.validate_report(report_dict(evidence_kind="proven", artifact_ref="proofs/p.olean")) == []
    assert g.validate_report(report_dict(verdict="unknown", evidence_kind="none", reason="r")) == []
    assert g.validate_report(report_dict(verdict="conflict", evidence_kind="none")) == []
    assert g.validate_report(report_dict(metrics={"interval_mm": [0.1, 0.2]})) == []
    bad = report_dict()
    bad["schema_version"] = "0.1"
    bad["ir_sha256"] = "x"
    assert {i.path for i in g.validate_report(bad)} == {"/schema_version", "/ir_sha256"}


def test_report_round_trip():
    text = BRACKET_REPORT.read_text(encoding="utf-8")
    assert dumps_report(loads_report(text)) == text
    with pytest.raises(g.ValidationError):
        loads_report(json.dumps(report_dict(evidence_kind="proven")))


def test_cli_check(tmp_path):
    out = tmp_path / "report.json"
    r = subprocess.run([sys.executable, "-m", "geometric_ir", "check", str(BRACKET), "-o", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 1  # some propositions do not hold
    assert r.stdout == f"wrote {out}: 6 holds, 2 unknown, 4 violated\n"
    assert out.read_text(encoding="utf-8") == BRACKET_REPORT.read_text(encoding="utf-8")

    r = subprocess.run([sys.executable, "-m", "geometric_ir", "check", str(EXAMPLE)], capture_output=True, text=True)
    assert r.returncode == 0
    assert [x["verdict"] for x in json.loads(r.stdout)["results"]] == ["holds"] * 3


def test_report_is_a_separate_document_from_the_ir():
    doc = copy.deepcopy(g.load(BRACKET).to_dict())
    doc["results"] = []
    assert "/results" in {i.path for i in g.validate(doc)}
