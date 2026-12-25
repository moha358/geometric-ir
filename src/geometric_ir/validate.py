"""Schema validation of `.ir.json` documents (schema_version "0.3", and "0.1" / "0.2"), standard library only.

Two layers, both run by :func:`validate` (ADR 0005):

* **Structure** — types, required fields, enums, ranges, and no unknown fields. The same
  structure is published as a JSON Schema (``geometric_ir/schema/ir-0.3.schema.json``) and the
  test suite checks that both accept and reject the same documents.
* **Consistency** — rules JSON Schema cannot express: unique IDs, references between sections,
  unit-length direction vectors, and counts that must agree with the lists they summarise.

Unknown fields are rejected everywhere. This keeps inferred data out of ``observed`` and bulk
mesh buffers out of the document (ADR 0003).
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

SCHEMA_VERSION = "0.3"
#: Versions that can be read. "0.1" has no ``origin`` on occurrences (ADR 0009); "0.1" and "0.2"
#: have no extent on cylindrical faces (ADR 0010).
SUPPORTED_SCHEMA_VERSIONS = ("0.1", "0.2", SCHEMA_VERSION)

#: Allowed deviation of a direction vector's length from 1.
UNIT_VECTOR_TOLERANCE = 1e-9

SURFACE_PARAMETERS: dict[str, tuple[str, ...]] = {
    "plane": ("origin_mm", "normal"),
    "cylinder": ("axis_origin_mm", "axis_dir", "radius_mm", "sense"),
    "cone": ("apex_mm", "axis_dir", "semi_angle_rad"),
    "sphere": ("center_mm", "radius_mm"),
    "torus": ("center_mm", "axis_dir", "major_radius_mm", "minor_radius_mm"),
    "bspline": (),
    "other": (),
}
#: How far a cylindrical face goes around and along its axis (ADR 0010): all three or none.
CYLINDER_EXTENT = ("angle_span_rad", "axial_min_mm", "axial_max_mm")
FEATURE_KINDS = ("cylindrical_bore_candidate",)
ORIENTATIONS = ("forward", "reversed", "internal", "external")
CURVE_TYPES = ("line", "circle", "ellipse", "bspline", "other")
OCCURRENCE_KINDS = ("assembly", "part")
OCCURRENCE_ORIGINS = ("component", "assembly_geometry")
RELATION_KINDS = ("parallel_faces", "perpendicular_faces", "coaxial_faces", "coplanar_faces")
#: Evidence tiers of the verification contract (docs/design/verification-contract.md §3), strongest first.
EVIDENCE_KINDS = ("proven", "bounded", "numerically_verified", "simulated", "estimated")
VERDICTS = ("holds", "violated", "unknown", "conflict")
REPORT_SCHEMA_VERSION = "0.1-experimental"

_SHA256 = re.compile(r"[0-9a-f]{64}")
_FINGERPRINT = re.compile(r"[0-9a-f]{16}")


@dataclass(frozen=True)
class ValidationIssue:
    """One problem found in a document. ``path`` is a JSON Pointer ("" is the document root)."""

    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path or '/'}: {self.message}"


class ValidationError(ValueError):
    """Raised when a document does not conform to the schema."""

    def __init__(self, issues: list[ValidationIssue]):
        self.issues = list(issues)
        shown = "\n".join(f"  {i}" for i in self.issues[:20])
        more = f"\n  ... and {len(self.issues) - 20} more" if len(self.issues) > 20 else ""
        super().__init__(f"{len(self.issues)} schema issue(s):\n{shown}{more}")


def _face_ids(observed: Any) -> dict[str, set[str]]:
    """definition id -> its face ids, read defensively from a possibly invalid `observed`."""
    defs = observed.get("definitions") if isinstance(observed, dict) else None
    out: dict[str, set[str]] = {}
    for key, d in (defs.items() if isinstance(defs, dict) else ()):
        brep = d.get("brep") if isinstance(d, dict) else None
        faces = brep.get("faces") if isinstance(brep, dict) else None
        out[key] = {f["face_id"] for f in faces if isinstance(f, dict) and isinstance(f.get("face_id"), str)} \
            if isinstance(faces, list) else set()
    return out


def validate_report(data: Any) -> list[ValidationIssue]:
    """Return every issue found in a parsed verification report (schema_version "0.1-experimental")."""
    v = _Validator()
    v.report(data)
    return v.issues


def validate(data: Any) -> list[ValidationIssue]:
    """Return every issue found in ``data`` (a parsed JSON document); an empty list means valid."""
    v = _Validator()
    v.document(data)
    return v.issues


def check(data: Any) -> None:
    """Raise :class:`ValidationError` if ``data`` is not a valid document."""
    issues = validate(data)
    if issues:
        raise ValidationError(issues)


def _pointer(path: str, key: str | int) -> str:
    return f"{path}/{str(key).replace('~', '~0').replace('/', '~1')}"


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


Checker = Callable[[Any, str], Any]


class _Validator:
    def __init__(self) -> None:
        self.issues: list[ValidationIssue] = []
        self.version: Any = SCHEMA_VERSION

    def err(self, path: str, message: str) -> None:
        self.issues.append(ValidationIssue(path, message))

    # -- primitive checks: each returns True when the value has the expected type ------------

    def obj(self, value: Any, path: str, fields: dict[str, Checker], optional: tuple[str, ...] = ()) -> bool:
        if not isinstance(value, dict):
            self.err(path, f"expected object, got {_type_name(value)}")
            return False
        for key in value:
            if key not in fields:
                self.err(_pointer(path, key), "unknown field")
        for key, checker in fields.items():
            if key in value:
                checker(value[key], _pointer(path, key))
            elif key not in optional:
                self.err(path, f"missing required field '{key}'")
        return True

    def array(self, value: Any, path: str, item: Checker) -> bool:
        if not isinstance(value, list):
            self.err(path, f"expected array, got {_type_name(value)}")
            return False
        for i, x in enumerate(value):
            item(x, _pointer(path, i))
        return True

    def string(self, value: Any, path: str, *, enum: tuple[str, ...] | None = None,
               pattern: re.Pattern[str] | None = None, min_length: int = 0) -> bool:
        if not isinstance(value, str):
            self.err(path, f"expected string, got {_type_name(value)}")
            return False
        if enum is not None and value not in enum:
            self.err(path, f"must be one of {list(enum)}, got {value!r}")
        elif pattern is not None and not pattern.fullmatch(value):
            self.err(path, f"does not match {pattern.pattern!r}")
        elif len(value) < min_length:
            self.err(path, f"must have at least {min_length} character(s)")
        return True

    def number(self, value: Any, path: str, *, minimum: float | None = None, maximum: float | None = None,
               exclusive_minimum: float | None = None, exclusive_maximum: float | None = None) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self.err(path, f"expected number, got {_type_name(value)}")
            return False
        if not math.isfinite(value):
            self.err(path, "must be finite")
            return False
        if minimum is not None and value < minimum:
            self.err(path, f"must be >= {minimum}, got {value}")
        if maximum is not None and value > maximum:
            self.err(path, f"must be <= {maximum}, got {value}")
        if exclusive_minimum is not None and value <= exclusive_minimum:
            self.err(path, f"must be > {exclusive_minimum}, got {value}")
        if exclusive_maximum is not None and value >= exclusive_maximum:
            self.err(path, f"must be < {exclusive_maximum}, got {value}")
        return True

    def integer(self, value: Any, path: str, *, minimum: int = 0) -> bool:
        if isinstance(value, bool) or not isinstance(value, int):
            self.err(path, f"expected integer, got {_type_name(value)}")
            return False
        if value < minimum:
            self.err(path, f"must be >= {minimum}, got {value}")
        return True

    def boolean(self, value: Any, path: str) -> bool:
        if not isinstance(value, bool):
            self.err(path, f"expected boolean, got {_type_name(value)}")
            return False
        return True

    def numbers(self, value: Any, path: str, n: int, **bounds: float) -> bool:
        if not isinstance(value, list):
            self.err(path, f"expected array of {n} numbers, got {_type_name(value)}")
            return False
        if len(value) != n:
            self.err(path, f"expected {n} numbers, got {len(value)}")
            return False
        return all([self.number(x, _pointer(path, i), **bounds) for i, x in enumerate(value)])

    def vec3(self, value: Any, path: str) -> bool:
        return self.numbers(value, path, 3)

    def unit_vec3(self, value: Any, path: str) -> bool:
        if not self.vec3(value, path):
            return False
        norm = math.sqrt(sum(x * x for x in value))
        if abs(norm - 1.0) > UNIT_VECTOR_TOLERANCE:
            self.err(path, f"must be a unit vector (length {norm!r})")
        return True

    def color(self, value: Any, path: str) -> bool:
        if value is None:
            return True
        return self.numbers(value, path, 3, minimum=0.0, maximum=1.0)

    def nullable(self, checker: Checker) -> Checker:
        return lambda value, path: value is None or checker(value, path)

    # -- document ---------------------------------------------------------------------------

    def document(self, d: Any) -> None:
        if isinstance(d, dict):
            self.version = d.get("schema_version")
        fields: dict[str, Checker] = {
            "schema_version": self.schema_version,
            "provenance": self.provenance,
            "observed": self.observed,
            "discretisation": lambda v, p: None,  # checked after `observed`, which it refers to
            "inferred": lambda v, p: None,  # these three refer to `observed`: checked after it
            "assertions": lambda v, p: None,
        }
        if not self.obj(d, "", fields, optional=("discretisation", "inferred", "assertions")):
            return
        faces = _face_ids(d.get("observed"))
        if "discretisation" in d:
            self.discretisation(d["discretisation"], "/discretisation", d.get("observed"))
        if "inferred" in d:
            self.inferred(d["inferred"], "/inferred", faces)
        if "assertions" in d:
            ids: set[str] = set()
            self.array(d["assertions"], "/assertions", lambda x, q: self.proposition(x, q, faces, ids))

    def schema_version(self, v: Any, p: str) -> None:
        if v not in SUPPORTED_SCHEMA_VERSIONS:
            self.err(p, f"unsupported schema_version {v!r} (this reader supports "
                        f"{', '.join(map(repr, SUPPORTED_SCHEMA_VERSIONS))})")

    def provenance(self, v: Any, p: str) -> None:
        def source_file(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1) and ("/" in x or "\\" in x):
                self.err(q, "must be a file name, not a path")

        def warning(x: Any, q: str) -> None:
            if not isinstance(x, (str, dict)):
                self.err(q, f"expected string or object, got {_type_name(x)}")

        self.obj(v, p, {
            "source_file": source_file,
            "source_sha256": lambda x, q: self.string(x, q, pattern=_SHA256),
            "source_format": lambda x, q: self.string(x, q, min_length=1),
            "source_length_unit": lambda x, q: self.string(x, q, min_length=1),
            "extractor": lambda x, q: self.obj(x, q, {
                "name": lambda y, r: self.string(y, r, min_length=1),
                "version": lambda y, r: self.string(y, r, min_length=1),
                "kernel": lambda y, r: self.string(y, r, min_length=1),
            }, optional=("kernel",)),
            "warnings": lambda x, q: self.array(x, q, warning),
        })

    # -- observed ---------------------------------------------------------------------------

    def observed(self, v: Any, p: str) -> None:
        if not self.obj(v, p, {"root": lambda x, q: None, "definitions": lambda x, q: None}):
            return
        def_ids: set[str] = set()
        if "definitions" in v:
            defs = v["definitions"]
            q = _pointer(p, "definitions")
            if not isinstance(defs, dict):
                self.err(q, f"expected object, got {_type_name(defs)}")
            else:
                for key, definition in defs.items():
                    self.definition(definition, _pointer(q, key), key)
                def_ids = set(defs)
        if "root" in v:
            seen: set[str] = set()
            used_defs: set[str] = set()
            self.occurrence(v["root"], _pointer(p, "root"), def_ids, seen, used_defs)
            if isinstance(v.get("definitions"), dict):
                for key in sorted(def_ids - used_defs):
                    self.err(_pointer(_pointer(p, "definitions"), key), "definition is not used by any occurrence")

    def occurrence(self, v: Any, p: str, def_ids: set[str], seen: set[str], used: set[str]) -> None:
        def occ_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1):
                if x in seen:
                    self.err(q, f"duplicate occ_id {x!r}")
                seen.add(x)

        fields: dict[str, Checker] = {
            "occ_id": occ_id,
            "name": lambda x, q: self.string(x, q),
            "kind": lambda x, q: self.string(x, q, enum=OCCURRENCE_KINDS),
            "definition_id": self.nullable(lambda x, q: self.string(x, q, min_length=1)),
            "transform": lambda x, q: self.numbers(x, q, 16),
            "color": self.color,
            "source_label": lambda x, q: self.string(x, q),
            "persistent_id": self.nullable(lambda x, q: self.obj(x, q, {
                "scheme": lambda y, r: self.string(y, r, min_length=1),
                "value": lambda y, r: self.string(y, r, min_length=1),
            })),
            "children": lambda x, q: None,  # walked below, with the shared ID sets
        }
        if self.version != "0.1":
            fields["origin"] = lambda x, q: self.string(x, q, enum=OCCURRENCE_ORIGINS)
        if not self.obj(v, p, fields):
            return
        if v.get("origin") == "assembly_geometry":
            if v.get("kind") == "assembly":
                self.err(_pointer(p, "origin"), "only a part can be an assembly's own geometry")
            if v.get("persistent_id") is not None:
                self.err(_pointer(p, "persistent_id"), "an assembly's own geometry has no occurrence identifier")
        kind, def_id, children = v.get("kind"), v.get("definition_id"), v.get("children")
        if kind == "part":
            if def_id is None and "definition_id" in v:
                self.err(_pointer(p, "definition_id"), "a part occurrence must refer to a definition")
            elif isinstance(def_id, str):
                used.add(def_id)
                if def_id not in def_ids:
                    self.err(_pointer(p, "definition_id"), f"unknown definition {def_id!r}")
            if isinstance(children, list) and children:
                self.err(_pointer(p, "children"), "a part occurrence has no children")
        elif kind == "assembly" and def_id is not None:
            self.err(_pointer(p, "definition_id"), "must be null for an assembly occurrence")
        if "children" in v:
            self.array(children, _pointer(p, "children"),
                       lambda x, q: self.occurrence(x, q, def_ids, seen, used))

    def definition(self, v: Any, p: str, key: str) -> None:
        def def_id(x: Any, q: str) -> None:
            if self.string(x, q) and x != key:
                self.err(q, f"must equal its key in observed.definitions ({key!r})")

        ok = self.obj(v, p, {
            "def_id": def_id,
            "name": lambda x, q: self.string(x, q),
            "source_label": lambda x, q: self.string(x, q),
            "color": self.color,
            "mass_properties": self.mass_properties,
            "topology_counts": lambda x, q: self.obj(x, q, {
                k: (lambda y, r: self.integer(y, r)) for k in ("solids", "shells", "faces", "edges", "vertices")
            }),
            "fingerprint": lambda x, q: self.string(x, q, pattern=_FINGERPRINT),
            "brep": self.brep,
        })
        if not ok:
            return
        counts, brep = v.get("topology_counts"), v.get("brep")
        if isinstance(counts, dict) and isinstance(brep, dict):
            for count_key, list_key in (("faces", "faces"), ("edges", "edges")):
                n, items = counts.get(count_key), brep.get(list_key)
                if isinstance(n, int) and isinstance(items, list) and n != len(items):
                    self.err(_pointer(_pointer(p, "topology_counts"), count_key),
                             f"is {n} but brep.{list_key} has {len(items)} record(s)")

    def mass_properties(self, v: Any, p: str) -> None:
        ok = self.obj(v, p, {
            "volume_mm3": lambda x, q: self.number(x, q),
            "area_mm2": lambda x, q: self.number(x, q, minimum=0),
            "center_of_mass_mm": self.vec3,
            "bbox_min_mm": self.vec3,
            "bbox_max_mm": self.vec3,
        })
        if ok:
            lo, hi = v.get("bbox_min_mm"), v.get("bbox_max_mm")
            if (isinstance(lo, list) and isinstance(hi, list) and len(lo) == len(hi) == 3
                    and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in lo + hi)
                    and any(a > b for a, b in zip(lo, hi))):
                self.err(_pointer(p, "bbox_min_mm"), "must not exceed bbox_max_mm in any axis")

    def brep(self, v: Any, p: str) -> None:
        face_ids: set[str] = set()

        def face(x: Any, q: str) -> None:
            self.face(x, q, face_ids)

        if not self.obj(v, p, {
            "is_closed_solid": self.boolean,
            "faces": lambda x, q: self.array(x, q, face),
            "edges": lambda x, q: None,  # needs the face IDs
        }):
            return
        if "edges" in v:
            edge_ids: set[str] = set()
            self.array(v["edges"], _pointer(p, "edges"), lambda x, q: self.edge(x, q, edge_ids, face_ids))

    def face(self, v: Any, p: str, face_ids: set[str]) -> None:
        def face_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1):
                if x in face_ids:
                    self.err(q, f"duplicate face_id {x!r}")
                face_ids.add(x)

        if not self.obj(v, p, {
            "face_id": face_id,
            "surface_type": lambda x, q: self.string(x, q, enum=tuple(SURFACE_PARAMETERS)),
            "orientation": lambda x, q: self.string(x, q, enum=ORIENTATIONS),
            "area_mm2": lambda x, q: self.number(x, q, minimum=0),
            "parameters": lambda x, q: None,  # depends on surface_type
        }):
            return
        if "parameters" in v and v.get("surface_type") in SURFACE_PARAMETERS:
            self.surface_parameters(v["parameters"], _pointer(p, "parameters"), v["surface_type"])
        elif "parameters" in v and not isinstance(v["parameters"], dict):
            self.err(_pointer(p, "parameters"), f"expected object, got {_type_name(v['parameters'])}")

    def surface_parameters(self, v: Any, p: str, surface_type: str) -> None:
        positive = lambda x, q: self.number(x, q, exclusive_minimum=0)  # noqa: E731
        checkers: dict[str, Checker] = {
            "origin_mm": self.vec3,
            "normal": self.unit_vec3,
            "axis_origin_mm": self.vec3,
            "axis_dir": self.unit_vec3,
            "radius_mm": positive,
            "sense": lambda x, q: self.string(x, q, enum=("outward", "inward")),
            "apex_mm": self.vec3,
            "semi_angle_rad": lambda x, q: self.number(x, q, exclusive_minimum=0, exclusive_maximum=math.pi / 2),
            "center_mm": self.vec3,
            "major_radius_mm": positive,
            "minor_radius_mm": positive,
        }
        names = SURFACE_PARAMETERS[surface_type]
        extent: tuple[str, ...] = ()
        if surface_type == "cylinder" and self.version not in ("0.1", "0.2"):
            extent = CYLINDER_EXTENT
            checkers["angle_span_rad"] = lambda x, q: self.number(
                x, q, exclusive_minimum=0, maximum=2 * math.pi + 1e-9)
            checkers["axial_min_mm"] = checkers["axial_max_mm"] = lambda x, q: self.number(x, q)
        if not self.obj(v, p, {k: checkers[k] for k in names + extent}, optional=extent):
            return
        present = [k for k in extent if k in v]
        if present and len(present) != len(extent):
            self.err(p, f"{', '.join(extent)} must appear together")
        self.ordered_range(v, p)

    def ordered_range(self, v: dict, p: str) -> None:
        lo, hi = v.get("axial_min_mm"), v.get("axial_max_mm")
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi)) and lo > hi:
            self.err(_pointer(p, "axial_min_mm"), "must not exceed axial_max_mm")

    def edge(self, v: Any, p: str, edge_ids: set[str], face_ids: set[str]) -> None:
        def edge_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1):
                if x in edge_ids:
                    self.err(q, f"duplicate edge_id {x!r}")
                edge_ids.add(x)

        def adjacent_face(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1) and x not in face_ids:
                self.err(q, f"unknown face {x!r}")

        self.obj(v, p, {
            "edge_id": edge_id,
            "curve_type": lambda x, q: self.string(x, q, enum=CURVE_TYPES),
            "length_mm": lambda x, q: self.number(x, q, minimum=0),
            "adjacent_faces": lambda x, q: self.array(x, q, adjacent_face),
            "is_seam": self.boolean,
        })

    # -- discretisation -----------------------------------------------------------------------

    def discretisation(self, v: Any, p: str, observed: Any) -> None:
        defs = observed.get("definitions") if isinstance(observed, dict) else None
        defs = defs if isinstance(defs, dict) else {}

        def per_definition(x: Any, q: str) -> None:
            if not isinstance(x, dict):
                self.err(q, f"expected object, got {_type_name(x)}")
                return
            for key, entry in x.items():
                self.discretised_definition(entry, _pointer(q, key), key, defs.get(key))

        self.obj(v, p, {
            "settings": lambda x, q: self.obj(x, q, {
                "linear_deflection_mm": lambda y, r: self.number(y, r, exclusive_minimum=0),
                "angular_deflection_rad": lambda y, r: self.number(y, r, exclusive_minimum=0),
            }),
            "definitions": per_definition,
        })

    def discretised_definition(self, v: Any, p: str, key: str, definition: Any) -> None:
        if definition is None:
            self.err(p, f"unknown definition {key!r}")
        brep = definition.get("brep") if isinstance(definition, dict) else None
        faces = brep.get("faces") if isinstance(brep, dict) else None
        known_faces = {f.get("face_id") for f in faces if isinstance(f, dict)} if isinstance(faces, list) else None
        patch_ids: set[str] = set()

        def patch(x: Any, q: str) -> None:
            def face_id(y: Any, r: str) -> None:
                if self.string(y, r, min_length=1):
                    if y in patch_ids:
                        self.err(r, f"duplicate face_id {y!r}")
                    patch_ids.add(y)
                    if known_faces is not None and y not in known_faces:
                        self.err(r, f"unknown face {y!r}")

            if not self.obj(x, q, {
                "face_id": face_id,
                "triangles": lambda y, r: self.integer(y, r),
                "deflection_mm": self.nullable(lambda y, r: self.number(y, r, minimum=0)),
                "missing": self.boolean,
            }):
                return
            missing, tris, defl = x.get("missing"), x.get("triangles"), x.get("deflection_mm")
            if missing is True and tris not in (0, None):
                self.err(_pointer(q, "triangles"), "must be 0 for a missing face")
            if missing is True and defl is not None:
                self.err(_pointer(q, "deflection_mm"), "must be null for a missing face")
            if missing is False and "deflection_mm" in x and defl is None:
                self.err(_pointer(q, "deflection_mm"), "must be a number for a triangulated face")

        ok = self.obj(v, p, {
            "triangles_total": lambda x, q: self.integer(x, q),
            "faces_total": lambda x, q: self.integer(x, q),
            "faces_missing": lambda x, q: self.integer(x, q),
            "max_deflection_mm": lambda x, q: self.number(x, q, minimum=0),
            "area_brep_mm2": lambda x, q: self.number(x, q, minimum=0),
            "area_mesh_mm2": lambda x, q: self.number(x, q, minimum=0),
            "area_rel_error": self.nullable(lambda x, q: self.number(x, q, minimum=0)),
            "face_patches": lambda x, q: self.array(x, q, patch),
        })
        patches = v.get("face_patches") if ok else None
        if not isinstance(patches, list) or not all(isinstance(x, dict) for x in patches):
            return
        expected = {
            "faces_total": len(patches),
            "faces_missing": sum(1 for x in patches if x.get("missing") is True),
        }
        triangles = [x.get("triangles") for x in patches]
        if all(isinstance(t, int) and not isinstance(t, bool) for t in triangles):
            expected["triangles_total"] = sum(triangles)  # otherwise the bad patch is already reported
        for field, n in expected.items():
            if isinstance(v.get(field), int) and v[field] != n:
                self.err(_pointer(p, field), f"is {v[field]} but face_patches give {n}")
        if known_faces is not None and patch_ids <= known_faces and len(patch_ids) != len(known_faces):
            self.err(_pointer(p, "face_patches"),
                     f"covers {len(patch_ids)} of the definition's {len(known_faces)} faces")

    # -- inferred ---------------------------------------------------------------------------

    def inferred(self, v: Any, p: str, faces: dict[str, set[str]]) -> None:
        self.obj(v, p, {
            "relations": lambda x, q: self.array(x, q, lambda y, r: self.relation(y, r, faces)),
            "features": lambda x, q: self.array(x, q, lambda y, r: self.feature(y, r, faces)),
        }, optional=("relations", "features"))

    def relation(self, v: Any, p: str, faces: dict[str, set[str]]) -> None:
        def numbers(x: Any, q: str, **bounds: float) -> None:
            if isinstance(x, dict):
                for k, y in x.items():
                    self.number(y, _pointer(q, k), **bounds)
            else:
                self.err(q, f"expected object, got {_type_name(x)}")

        def def_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1) and x not in faces:
                self.err(q, f"unknown definition {x!r}")

        if not self.obj(v, p, {
            "kind": lambda x, q: self.string(x, q, enum=RELATION_KINDS),
            "definition_id": def_id,
            "subjects": lambda x, q: None,  # needs definition_id
            "metrics": numbers,
            "tolerance": lambda x, q: numbers(x, q, minimum=0),
            "detector": self.named_tool,
        }):
            return
        if "subjects" in v:
            q = _pointer(p, "subjects")
            known = faces.get(v.get("definition_id"))  # type: ignore[arg-type]
            subjects = v["subjects"]
            if self.array(subjects, q, lambda x, r: self.string(x, r, min_length=1)):
                if len(subjects) != 2:
                    self.err(q, f"expected 2 face ids, got {len(subjects)}")
                elif subjects[0] == subjects[1]:
                    self.err(q, "the two faces must differ")
                for i, f in enumerate(subjects):
                    if known is not None and isinstance(f, str) and f not in known:
                        self.err(_pointer(q, i), f"unknown face {f!r}")

    def feature(self, v: Any, p: str, faces: dict[str, set[str]]) -> None:
        def def_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1) and x not in faces:
                self.err(q, f"unknown definition {x!r}")

        def parameters(x: Any, q: str) -> None:
            if self.obj(x, q, {
                "axis_origin_mm": self.vec3,
                "axis_dir": self.unit_vec3,
                "radius_mm": lambda y, r: self.number(y, r, exclusive_minimum=0),
                "axial_min_mm": lambda y, r: self.number(y, r),
                "axial_max_mm": lambda y, r: self.number(y, r),
            }):
                self.ordered_range(x, q)

        if not self.obj(v, p, {
            "kind": lambda x, q: self.string(x, q, enum=FEATURE_KINDS),
            "definition_id": def_id,
            "faces": lambda x, q: None,  # needs definition_id
            "parameters": parameters,
            "tolerance": lambda x, q: self.obj(x, q, {
                k: (lambda y, r: self.number(y, r, minimum=0)) for k in ("angle_rad", "distance_mm")
            }),
            "detector": self.named_tool,
        }):
            return
        if "faces" in v:
            q = _pointer(p, "faces")
            known = faces.get(v.get("definition_id"))  # type: ignore[arg-type]
            seen: set[str] = set()

            def face(x: Any, r: str) -> None:
                if not self.string(x, r, min_length=1):
                    return
                if x in seen:
                    self.err(r, f"duplicate face {x!r}")
                seen.add(x)
                if known is not None and x not in known:
                    self.err(r, f"unknown face {x!r}")

            if self.array(v["faces"], q, face) and not v["faces"]:
                self.err(q, "must name at least one face")

    def string_map(self, v: Any, p: str) -> None:
        if not isinstance(v, dict):
            self.err(p, f"expected object, got {_type_name(v)}")
            return
        for k, x in v.items():
            self.string(x, _pointer(p, k), min_length=1)

    def named_tool(self, v: Any, p: str) -> None:
        self.obj(v, p, {
            "name": lambda x, q: self.string(x, q, min_length=1),
            "version": lambda x, q: self.string(x, q, min_length=1),
        })

    # -- assertions (propositions, verification-contract.md §2) ----------------------------------

    def proposition(self, v: Any, p: str, faces: dict[str, set[str]], ids: set[str]) -> None:
        def proposition_id(x: Any, q: str) -> None:
            if self.string(x, q, min_length=1):
                if x in ids:
                    self.err(q, f"duplicate proposition_id {x!r}")
                ids.add(x)

        def subject(x: Any, q: str) -> None:
            if not self.obj(x, q, {
                "definition_id": lambda y, r: self.string(y, r, min_length=1),
                "face_id": lambda y, r: self.string(y, r, min_length=1),
            }, optional=("face_id",)):
                return
            d, f = x.get("definition_id"), x.get("face_id")
            if isinstance(d, str) and d not in faces:
                self.err(_pointer(q, "definition_id"), f"unknown definition {d!r}")
            elif isinstance(d, str) and isinstance(f, str) and f not in faces[d]:
                self.err(_pointer(q, "face_id"), f"unknown face {f!r}")

        def subjects(x: Any, q: str) -> None:
            if self.array(x, q, subject) and not x:
                self.err(q, "must name at least one subject")

        self.obj(v, p, {
            "proposition_id": proposition_id,
            "predicate": lambda x, q: self.string(x, q, min_length=1),
            "subjects": subjects,
            "parameters": self.opaque_object,
            "assumptions": lambda x, q: self.array(x, q, lambda y, r: self.string(y, r, min_length=1)),
            "required_evidence": lambda x, q: self.string(x, q, enum=EVIDENCE_KINDS),
        }, optional=("required_evidence",))

    # -- verification report (verification-contract.md §4) ---------------------------------------

    def report(self, d: Any) -> None:
        def version(x: Any, q: str) -> None:
            if x != REPORT_SCHEMA_VERSION:
                self.err(q, f"unsupported report schema_version {x!r} (expected {REPORT_SCHEMA_VERSION!r})")

        self.obj(d, "", {
            "schema_version": version,
            "ir_sha256": lambda x, q: self.string(x, q, pattern=_SHA256),
            "results": lambda x, q: self.array(x, q, self.result),
        })

    def result(self, v: Any, p: str) -> None:
        def metrics(x: Any, q: str) -> None:
            if isinstance(x, dict):
                for k, y in x.items():
                    if isinstance(y, list):
                        self.array(y, _pointer(q, k), lambda z, r: self.number(z, r))
                    else:
                        self.number(y, _pointer(q, k))
            else:
                self.err(q, f"expected object, got {_type_name(x)}")

        if not self.obj(v, p, {
            "proposition_id": lambda x, q: self.string(x, q, min_length=1),
            "verdict": lambda x, q: self.string(x, q, enum=VERDICTS),
            "evidence_kind": lambda x, q: self.string(x, q, enum=EVIDENCE_KINDS + ("none",)),
            "checker": self.named_tool,
            "metrics": metrics,
            "trust_boundary": self.string_map,
            "artifact_ref": lambda x, q: self.string(x, q, min_length=1),
            "reason": lambda x, q: self.string(x, q, min_length=1),
        }, optional=("artifact_ref", "reason")):
            return
        verdict, evidence = v.get("verdict"), v.get("evidence_kind")
        if verdict == "unknown" and evidence not in (None, "none"):
            self.err(_pointer(p, "evidence_kind"), "must be 'none' when the verdict is 'unknown'")
        if evidence == "none" and verdict in ("holds", "violated"):
            self.err(_pointer(p, "evidence_kind"), f"a '{verdict}' verdict needs evidence")
        if evidence == "proven" and "artifact_ref" not in v:
            # verification-contract.md §3: 'proven' needs an independently checkable proof object.
            self.err(_pointer(p, "artifact_ref"), "'proven' requires a reference to a checkable proof certificate")

    def opaque_object(self, v: Any, p: str) -> None:
        if not isinstance(v, dict):
            self.err(p, f"expected object, got {_type_name(v)}")
