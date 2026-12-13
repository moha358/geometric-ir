"""Verification reports and a numerical checker for propositions (experimental contract).

See docs/design/verification-contract.md. A :class:`VerificationReport` pairs every verdict with
an evidence tier and the trust boundary between the CAD file and the checked model; it is a
separate JSON document from the IR (``schema_version: "0.1-experimental"``).

:func:`check_document` is the v0.1 checker. It evaluates the document's ``assertions`` against
``observed`` analytic face parameters only, never against ``inferred`` relations (ADR 0003), in
IEEE 754 float64: its evidence tier is ``numerically_verified``. Faces are treated as their
underlying surfaces (planes and axes), not as trimmed, bounded faces.

Supported predicates (others give ``unknown``):

==========================  ============================  ==============================================
predicate                   subjects                      parameters
==========================  ============================  ==============================================
``faces_parallel``          2 planes, or 2 axial faces    ``tolerance_rad``
``faces_perpendicular``     2 planes, or 2 axial faces    ``tolerance_rad``
``axes_coaxial``            2 axial faces                 ``angle_tolerance_rad``, ``distance_tolerance_mm``
``planar_distance_within``  2 planes                      ``target_distance_mm``, ``tolerance_mm``,
                                                          ``angle_tolerance_rad``
``solid_closed``            1 definition (no face)        none
==========================  ============================  ==============================================

Planes are compared by their normals, axial faces (cylinder, cone, torus) by their axes; sign is
ignored. A plane and an axial face are not compared (``unknown``): "parallel" would mean the plane
normal along the axis, which is a plane perpendicular to it.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import _geometry as geo
from .io import dumps, parse_json
from .model import Document, FaceRecord, Proposition, Tool
from .validate import EVIDENCE_KINDS, REPORT_SCHEMA_VERSION, ValidationError, validate_report

CHECKER = Tool("geometric_ir.numeric_checker", "0.1")
EVIDENCE = "numerically_verified"


@dataclass
class VerificationResult:
    proposition_id: str
    verdict: str  # holds | violated | unknown | conflict
    evidence_kind: str  # an evidence tier, or "none" for unknown
    checker: Tool
    metrics: dict[str, Any] = field(default_factory=dict)
    trust_boundary: dict[str, str] = field(default_factory=dict)
    artifact_ref: str | None = None
    reason: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> VerificationResult:
        return cls(d["proposition_id"], d["verdict"], d["evidence_kind"], Tool.from_dict(d["checker"]),
                   dict(d["metrics"]), dict(d["trust_boundary"]), d.get("artifact_ref"), d.get("reason"))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "proposition_id": self.proposition_id,
            "verdict": self.verdict,
            "evidence_kind": self.evidence_kind,
            "checker": self.checker.to_dict(),
            "metrics": dict(self.metrics),
            "trust_boundary": dict(self.trust_boundary),
        }
        if self.artifact_ref is not None:
            out["artifact_ref"] = self.artifact_ref
        if self.reason is not None:
            out["reason"] = self.reason
        return out


@dataclass
class VerificationReport:
    ir_sha256: str
    results: list[VerificationResult] = field(default_factory=list)
    schema_version: str = REPORT_SCHEMA_VERSION

    @classmethod
    def from_dict(cls, d: dict[str, Any], *, validate: bool = True) -> VerificationReport:
        if validate:
            issues = validate_report(d)
            if issues:
                raise ValidationError(issues)
        return cls(d["ir_sha256"], [VerificationResult.from_dict(r) for r in d["results"]], d["schema_version"])

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "ir_sha256": self.ir_sha256,
                "results": [r.to_dict() for r in self.results]}


def dumps_report(report: VerificationReport) -> str:
    data = report.to_dict()
    issues = validate_report(data)
    if issues:
        raise ValidationError(issues)
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def loads_report(text: str) -> VerificationReport:
    return VerificationReport.from_dict(parse_json(text))


def load_report(path: str | Path) -> VerificationReport:
    return loads_report(Path(path).read_text(encoding="utf-8"))


def aggregate(results: Iterable[VerificationResult]) -> dict[str, str]:
    """Verdict per proposition over the records of one or more checkers.

    Disagreeing ``holds`` / ``violated`` records give ``conflict``; the records themselves are
    never merged or overwritten. Without a decisive record the verdict is ``unknown``."""
    seen: dict[str, set[str]] = {}
    for r in results:
        seen.setdefault(r.proposition_id, set()).add(r.verdict)
    out = {}
    for pid, verdicts in seen.items():
        decisive = verdicts & {"holds", "violated"}
        if "conflict" in verdicts or len(decisive) == 2:
            out[pid] = "conflict"
        else:
            out[pid] = decisive.pop() if decisive else "unknown"
    return out


# -- the numerical checker ---------------------------------------------------------------------


class _Unknown(Exception):
    """The checker cannot decide this proposition; the message says why."""


def _directions(a: FaceRecord, b: FaceRecord) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Normals of two planes, or axes of two axial faces."""
    if a.surface_type == b.surface_type == "plane":
        return a.parameters["normal"], b.parameters["normal"]
    axes = [geo.axis_of(f.parameters) for f in (a, b)]
    if None in axes:
        raise _Unknown(f"faces {a.face_id} ({a.surface_type}) and {b.face_id} ({b.surface_type}) "
                       "must both be planes or both have an axis")
    return axes[0][1], axes[1][1]


def _param(p: Proposition, name: str) -> float:
    value = p.parameters.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise _Unknown(f"parameter {name!r} must be a non-negative number")
    return float(value)


def _faces(doc: Document, p: Proposition, n: int) -> list[FaceRecord]:
    if len(p.subjects) != n or any(s.face_id is None for s in p.subjects):
        raise _Unknown(f"{p.predicate} needs {n} face subject(s)")
    return [doc.observed.definitions[s.definition_id].brep.face(s.face_id) for s in p.subjects]


def _evaluate(doc: Document, p: Proposition) -> tuple[bool, dict[str, Any], str | None]:
    """(holds, metrics, reason) or raises _Unknown."""
    if p.predicate in ("faces_parallel", "faces_perpendicular"):
        a, b = _faces(doc, p, 2)
        tol = _param(p, "tolerance_rad")
        angle = geo.line_angle(*_directions(a, b))
        if p.predicate == "faces_parallel":
            return angle <= tol, {"measured_angle_rad": angle}, None
        error = abs(math.pi / 2 - angle)
        return error <= tol, {"angle_error_rad": error}, None

    if p.predicate == "axes_coaxial":
        a, b = _faces(doc, p, 2)
        axes = [geo.axis_of(f.parameters) for f in (a, b)]
        if None in axes:
            raise _Unknown("axes_coaxial needs two faces with an axis (cylinder, cone, torus)")
        (pa, da), (pb, db) = axes
        angle = geo.line_angle(da, db)
        distance = geo.axis_distance(pa, da, pb, db)
        holds = angle <= _param(p, "angle_tolerance_rad") and distance <= _param(p, "distance_tolerance_mm")
        return holds, {"measured_angle_rad": angle, "axis_distance_mm": distance}, None

    if p.predicate == "planar_distance_within":
        a, b = _faces(doc, p, 2)
        if a.surface_type != "plane" or b.surface_type != "plane":
            raise _Unknown("planar_distance_within needs two plane faces")
        target, tol, angle_tol = (_param(p, k) for k in ("target_distance_mm", "tolerance_mm", "angle_tolerance_rad"))
        angle = geo.line_angle(a.parameters["normal"], b.parameters["normal"])
        distance = abs(geo.dot(geo.sub(b.parameters["origin_mm"], a.parameters["origin_mm"]), a.parameters["normal"]))
        metrics = {"measured_angle_rad": angle, "distance_mm": distance, "deviation_mm": distance - target}
        if angle > angle_tol:
            return False, metrics, "the planes are not parallel within angle_tolerance_rad"
        return abs(distance - target) <= tol, metrics, None

    if p.predicate == "solid_closed":
        if len(p.subjects) != 1 or p.subjects[0].face_id is not None:
            raise _Unknown("solid_closed needs one definition subject without a face")
        closed = doc.observed.definitions[p.subjects[0].definition_id].brep.is_closed_solid
        return closed, {}, None

    raise _Unknown(f"predicate {p.predicate!r} is not supported by {CHECKER.name} {CHECKER.version}")


def trust_boundary(doc: Document) -> dict[str, str]:
    e = doc.provenance.extractor
    kernel = f", {e.kernel}" if e.kernel else ""
    return {
        "extraction": f"{e.name} {e.version}{kernel}; float64; millimetres "
                      f"(source unit: {doc.provenance.source_length_unit})",
        "idealisation": "faces as their underlying analytic surfaces (planes, axes) as extracted; "
                        "trims and face extents not considered",
        "arithmetic": "IEEE 754 double precision, no outward rounding",
    }


def check_proposition(doc: Document, p: Proposition) -> VerificationResult:
    boundary = trust_boundary(doc)
    try:
        holds, metrics, reason = _evaluate(doc, p)
    except _Unknown as e:
        return VerificationResult(p.proposition_id, "unknown", "none", CHECKER, {}, boundary, reason=str(e))
    if p.required_evidence is not None and EVIDENCE_KINDS.index(p.required_evidence) < EVIDENCE_KINDS.index(EVIDENCE):
        return VerificationResult(p.proposition_id, "unknown", "none", CHECKER, metrics, boundary,
                                  reason=f"requires '{p.required_evidence}' evidence; this checker provides '{EVIDENCE}'")
    return VerificationResult(p.proposition_id, "holds" if holds else "violated", EVIDENCE, CHECKER,
                              metrics, boundary, reason=reason)


def check_document(doc: Document, ir_sha256: str | None = None) -> VerificationReport:
    """Check every proposition in ``doc.assertions``. ``ir_sha256`` defaults to the digest of the
    document's canonical serialisation (the same bytes ``geometric_ir.dump`` writes)."""
    digest = ir_sha256 or hashlib.sha256(dumps(doc).encode("utf-8")).hexdigest()
    return VerificationReport(digest, [check_proposition(doc, p) for p in doc.assertions or []])
