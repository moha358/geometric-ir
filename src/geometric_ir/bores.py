"""Cylindrical bore candidates (detector ``cylindrical_bores`` 0.1, ADR 0010), without a CAD kernel.

Inward cylindrical faces that together go once around an axis. Pieces side by side share a straight
edge and their angle spans add up to 2 pi; full pieces stacked along the axis share an edge. A
candidate is not an authored hole: it also covers the inside of a tube and a round pocket, and it
says nothing about through or blind, counterbores or threads. Coaxial candidates in different
parts are places to check before moving one, not design constraints.

The faces need ``angle_span_rad`` and an axial range (schema_version "0.3"). Faces without them
are skipped and counted, so that an older document does not read as "no holes".
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from . import _geometry as geo
from .model import IDENTITY, Document, FaceRecord, Feature, Matrix4, Occurrence, PartDefinition, Tool

DETECTOR = Tool("cylindrical_bores", "0.1")
KIND = "cylindrical_bore_candidate"


@dataclass(frozen=True)
class BoreTolerance:
    angle_rad: float = 1e-6
    distance_mm: float = 1e-4

    def to_dict(self) -> dict[str, float]:
        return {"angle_rad": self.angle_rad, "distance_mm": self.distance_mm}


def _same_axis(a: dict, b: dict, tol: BoreTolerance) -> bool:
    return (geo.line_angle(a["axis_dir"], b["axis_dir"]) <= tol.angle_rad
            and geo.axis_distance(a["axis_origin_mm"], a["axis_dir"],
                                  b["axis_origin_mm"], b["axis_dir"]) <= tol.distance_mm)


def _same_surface(a: dict, b: dict, tol: BoreTolerance) -> bool:
    return abs(a["radius_mm"] - b["radius_mm"]) <= tol.distance_mm and _same_axis(a, b, tol)


def _range_on(axis: dict, other: dict) -> tuple[float, float]:
    """``other``'s axial range, measured from ``axis``'s origin along ``axis``'s direction."""
    offset = geo.dot(geo.sub(other["axis_origin_mm"], axis["axis_origin_mm"]), axis["axis_dir"])
    sign = 1.0 if geo.dot(other["axis_dir"], axis["axis_dir"]) > 0 else -1.0
    ends = (offset + sign * other["axial_min_mm"], offset + sign * other["axial_max_mm"])
    return min(ends), max(ends)


def _components(items: list, linked: Callable) -> list[list]:
    """Connected components, keeping the order of ``items``."""
    root = list(range(len(items)))

    def find(i: int) -> int:
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if linked(items[i], items[j]):
                a, b = find(i), find(j)
                root[max(a, b)] = min(a, b)
    groups: dict[int, list] = {}
    for i, item in enumerate(items):
        groups.setdefault(find(i), []).append(item)
    return list(groups.values())


def _inward(definition: PartDefinition) -> list[FaceRecord]:
    return [f for f in definition.brep.faces
            if f.surface_type == "cylinder" and f.parameters["sense"] == "inward"]


def definition_bores(definition: PartDefinition, tol: BoreTolerance = BoreTolerance()) -> list[Feature]:
    faces = [f for f in _inward(definition) if "angle_span_rad" in f.parameters]
    lines: dict[str, set[str]] = {f.face_id: set() for f in faces}
    edges: dict[str, set[str]] = {f.face_id: set() for f in faces}
    for e in definition.brep.edges:
        for face_id in e.adjacent_faces:
            if face_id in edges:
                edges[face_id].add(e.edge_id)
                if e.curve_type == "line":
                    lines[face_id].add(e.edge_id)

    def side_by_side(a: FaceRecord, b: FaceRecord) -> bool:
        return bool(lines[a.face_id] & lines[b.face_id]) and _same_surface(a.parameters, b.parameters, tol)

    full = [g for g in _components(faces, side_by_side)
            if abs(sum(f.parameters["angle_span_rad"] for f in g) - 2 * math.pi) <= tol.angle_rad]

    def stacked(a: list[FaceRecord], b: list[FaceRecord]) -> bool:
        return (_same_surface(a[0].parameters, b[0].parameters, tol)
                and any(edges[x.face_id] & edges[y.face_id] for x in a for y in b))

    out = []
    for pieces in _components(full, stacked):
        group = [f for piece in pieces for f in piece]
        order = {f.face_id: i for i, f in enumerate(definition.brep.faces)}
        group.sort(key=lambda f: order[f.face_id])
        axis = group[0].parameters
        ranges = [_range_on(axis, f.parameters) for f in group]
        out.append(Feature(KIND, definition.def_id, tuple(f.face_id for f in group), {
            "axis_origin_mm": tuple(axis["axis_origin_mm"]), "axis_dir": tuple(axis["axis_dir"]),
            "radius_mm": axis["radius_mm"],
            "axial_min_mm": min(r[0] for r in ranges), "axial_max_mm": max(r[1] for r in ranges),
        }, tol.to_dict(), DETECTOR))
    out.sort(key=lambda b: int(b.faces[0][1:]) if b.faces[0][1:].isdigit() else 0)
    return out


def infer_bores(doc: Document, tol: BoreTolerance = BoreTolerance()) -> list[Feature]:
    return [b for d in doc.observed.definitions.values() for b in definition_bores(d, tol)]


def skipped_faces(doc: Document) -> int:
    """Inward cylindrical faces (per definition) that have no extent and so were not considered."""
    return sum(1 for d in doc.observed.definitions.values() for f in _inward(d)
               if "angle_span_rad" not in f.parameters)


# -- placement in the root frame ---------------------------------------------------------------


def _compose(child: Matrix4, parent: Matrix4) -> Matrix4:
    """Row-vector convention: child first, then parent."""
    return tuple(sum(child[r * 4 + k] * parent[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4))


def _apply(m: Matrix4, v, w: float) -> tuple[float, float, float]:
    return tuple(v[0] * m[c] + v[1] * m[4 + c] + v[2] * m[8 + c] + w * m[12 + c] for c in range(3))


def _placed(occ: Occurrence, matrix: Matrix4, bore: Feature) -> dict:
    p = bore.parameters
    direction = _apply(matrix, p["axis_dir"], 0.0)
    scale = geo.norm(direction)  # STEP placements are rigid; a uniform scale is still handled
    return {
        "occ_id": occ.occ_id, "name": occ.name, "definition_id": bore.definition_id, "faces": list(bore.faces),
        "radius_mm": p["radius_mm"] * scale,
        "axis_origin_mm": _apply(matrix, p["axis_origin_mm"], 1.0),
        "axis_dir": tuple(x / scale for x in direction),
        "axial_min_mm": p["axial_min_mm"] * scale, "axial_max_mm": p["axial_max_mm"] * scale,
    }


def coaxial_groups(doc: Document, tol: BoreTolerance = BoreTolerance()) -> list[dict]:
    """Every candidate of every part occurrence in the root frame, grouped by common axis.

    A candidate joins the first group whose first member has the same axis, so tolerances do not
    accumulate along a chain. Ranges are measured along that first member's axis."""
    by_definition: dict[str, list[Feature]] = {}
    for b in infer_bores(doc, tol):
        by_definition.setdefault(b.definition_id, []).append(b)
    placed: list[dict] = []

    def visit(occ: Occurrence, parent: Matrix4) -> None:
        matrix = _compose(occ.transform, parent)
        if occ.kind == "part":
            placed.extend(_placed(occ, matrix, b) for b in by_definition.get(occ.definition_id, []))
        for c in occ.children:
            visit(c, matrix)

    visit(doc.observed.root, IDENTITY)
    groups: list[list[dict]] = []
    for item in placed:
        for g in groups:
            if _same_axis(g[0], item, tol):
                g.append(item)
                break
        else:
            groups.append([item])

    out = []
    for g in groups:
        axis = g[0]
        bores = []
        for item in g:
            lo, hi = _range_on(axis, item)
            entry = {k: item[k] for k in ("occ_id", "name", "definition_id", "faces", "radius_mm")}
            bores.append({**entry, "axial_min_mm": lo + 0.0, "axial_max_mm": hi + 0.0})
        out.append({"axis_origin_mm": list(axis["axis_origin_mm"]), "axis_dir": list(axis["axis_dir"]),
                    "bores": bores})
    return out
