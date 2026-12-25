"""Analytic face relations inferred from an IR document, without any CAD kernel.

Detector ``analytic_face_relations`` 0.1 compares pairs of faces of the same part definition,
using only the analytic parameters in ``observed`` (data-model.md §4.2):

* planes: ``coplanar_faces`` (parallel and on the same plane), else ``parallel_faces``, else
  ``perpendicular_faces``; parallel includes opposite normals (two sides of a plate).
* axial faces (cylinder, cone, torus): ``coaxial_faces`` when the axes are parallel and each
  axis point lies on the other axis.

Each relation carries its residuals (``metrics``) and the tolerance that accepted them. The
results go to ``inferred.relations``: they are candidates, never CAD facts (ADR 0003). Faces are
treated as their underlying surfaces; trims and face extents are not considered.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations

from . import _geometry as geo
from .bores import DETECTOR as BORE_DETECTOR
from .bores import BoreTolerance, infer_bores
from .model import Document, Inferred, PartDefinition, Relation, Tool

DETECTOR = Tool("analytic_face_relations", "0.1")


@dataclass(frozen=True)
class RelationTolerance:
    angle_rad: float = 1e-6
    distance_mm: float = 1e-4

    def to_dict(self) -> dict[str, float]:
        return {"angle_rad": self.angle_rad, "distance_mm": self.distance_mm}


def _clean(x: float) -> float:
    """Drop the sign of zero so output is stable."""
    return x + 0.0


def definition_relations(definition: PartDefinition, tol: RelationTolerance = RelationTolerance()) -> list[Relation]:
    out: list[Relation] = []
    tolerance = tol.to_dict()

    def add(kind: str, a, b, metrics: dict[str, float]) -> None:
        out.append(Relation(kind, definition.def_id, (a.face_id, b.face_id),
                            {k: _clean(v) for k, v in metrics.items()}, dict(tolerance), DETECTOR))

    planes = [f for f in definition.brep.faces if f.surface_type == "plane"]
    for a, b in combinations(planes, 2):
        na, nb = a.parameters["normal"], b.parameters["normal"]
        angle = geo.line_angle(na, nb)
        if angle <= tol.angle_rad:
            distance = geo.dot(geo.sub(b.parameters["origin_mm"], a.parameters["origin_mm"]), na)
            kind = "coplanar_faces" if abs(distance) <= tol.distance_mm else "parallel_faces"
            add(kind, a, b, {"angle_error_rad": angle, "signed_distance_mm": distance,
                             "normal_dot": geo.dot(na, nb)})
        elif abs(math.pi / 2 - angle) <= tol.angle_rad:
            add("perpendicular_faces", a, b, {"angle_error_rad": math.pi / 2 - angle})

    axial = [(f, geo.axis_of(f.parameters)) for f in definition.brep.faces if f.surface_type in geo.AXIAL]
    for (a, (pa, da)), (b, (pb, db)) in combinations(axial, 2):
        angle = geo.line_angle(da, db)
        if angle > tol.angle_rad:
            continue
        distance = geo.axis_distance(pa, da, pb, db)
        if distance <= tol.distance_mm:
            add("coaxial_faces", a, b, {"angle_error_rad": angle, "axis_distance_mm": distance})
    return out


def infer_relations(doc: Document, tol: RelationTolerance = RelationTolerance()) -> list[Relation]:
    """Relations for every definition, in definition then face order (deterministic)."""
    return [r for d in doc.observed.definitions.values() for r in definition_relations(d, tol)]


def annotate(doc: Document, tol: RelationTolerance = RelationTolerance()) -> Document:
    """Replace the relations of this detector and the bore candidates (ADR 0010) in ``doc.inferred``
    with a fresh run; entries of other detectors are kept."""
    inferred = doc.inferred or Inferred()
    kept = [r for r in (inferred.relations or []) if r.detector.name != DETECTOR.name]
    inferred.relations = kept + infer_relations(doc, tol)
    features = [f for f in (inferred.features or []) if f.detector.name != BORE_DETECTOR.name]
    inferred.features = features + infer_bores(doc, BoreTolerance(tol.angle_rad, tol.distance_mm))
    doc.inferred = inferred
    return doc
