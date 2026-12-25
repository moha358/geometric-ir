"""In-memory data model of an `.ir.json` document (schema_version "0.3").

Field names and units follow docs/design/data-model.md. ``Document.from_dict`` validates first
(see :mod:`geometric_ir.validate`), so the classes below never hold a structurally invalid
document read from disk. ``to_dict`` writes fields in a fixed order, so reading and writing a
canonical document reproduces it byte for byte (see :mod:`geometric_ir.io`).

Numbers are kept as parsed (an ``int`` stays an ``int``); vectors and matrices are tuples.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from .validate import SCHEMA_VERSION, check

Vec3 = tuple[float, float, float]
Color = tuple[float, float, float]
Matrix4 = tuple[float, ...]  # 16 values, row-major, row-vector convention (translation in row 3)

IDENTITY: Matrix4 = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)


def _tuple(v: Any) -> Any:
    return None if v is None else tuple(v)


def _list(v: Any) -> Any:
    return None if v is None else list(v)


# -- provenance ------------------------------------------------------------------------------


@dataclass
class Extractor:
    name: str
    version: str
    kernel: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Extractor:
        return cls(d["name"], d["version"], d.get("kernel"))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "version": self.version}
        if self.kernel is not None:
            out["kernel"] = self.kernel
        return out


@dataclass
class Provenance:
    source_file: str
    source_sha256: str
    source_format: str
    source_length_unit: str
    extractor: Extractor
    warnings: list[str | dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Provenance:
        return cls(d["source_file"], d["source_sha256"], d["source_format"], d["source_length_unit"],
                   Extractor.from_dict(d["extractor"]), list(d["warnings"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "source_sha256": self.source_sha256,
            "source_format": self.source_format,
            "source_length_unit": self.source_length_unit,
            "extractor": self.extractor.to_dict(),
            "warnings": list(self.warnings),
        }


# -- observed: assembly tree -----------------------------------------------------------------


@dataclass
class PersistentId:
    scheme: str
    value: str

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> PersistentId | None:
        return None if d is None else cls(d["scheme"], d["value"])

    def to_dict(self) -> dict[str, Any]:
        return {"scheme": self.scheme, "value": self.value}


@dataclass
class Occurrence:
    """One node of the assembly tree. Sibling order is kept for output only, never as identity."""

    occ_id: str
    name: str
    kind: str  # "assembly" | "part"
    definition_id: str | None
    transform: Matrix4 = IDENTITY
    color: Color | None = None
    source_label: str = ""
    persistent_id: PersistentId | None = None
    children: list[Occurrence] = field(default_factory=list)
    #: "component" (a STEP component occurrence, or the root) or "assembly_geometry" (geometry the
    #: parent assembly carries itself, whose transform is not evidence of identity; ADR 0009).
    origin: str = "component"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Occurrence:
        return cls(d["occ_id"], d["name"], d["kind"], d["definition_id"], tuple(d["transform"]),
                   _tuple(d["color"]), d["source_label"], PersistentId.from_dict(d["persistent_id"]),
                   [cls.from_dict(c) for c in d["children"]], d.get("origin", "component"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "occ_id": self.occ_id,
            "name": self.name,
            "kind": self.kind,
            "origin": self.origin,
            "definition_id": self.definition_id,
            "transform": list(self.transform),
            "color": _list(self.color),
            "source_label": self.source_label,
            "persistent_id": None if self.persistent_id is None else self.persistent_id.to_dict(),
            "children": [c.to_dict() for c in self.children],
        }

    def walk(self) -> Iterator[Occurrence]:
        """This occurrence and all its descendants, depth first."""
        yield self
        for c in self.children:
            yield from c.walk()


# -- observed: part definitions and B-Rep summary ---------------------------------------------


@dataclass
class MassProperties:
    volume_mm3: float
    area_mm2: float
    center_of_mass_mm: Vec3
    bbox_min_mm: Vec3
    bbox_max_mm: Vec3

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MassProperties:
        return cls(d["volume_mm3"], d["area_mm2"], tuple(d["center_of_mass_mm"]),
                   tuple(d["bbox_min_mm"]), tuple(d["bbox_max_mm"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "volume_mm3": self.volume_mm3,
            "area_mm2": self.area_mm2,
            "center_of_mass_mm": list(self.center_of_mass_mm),
            "bbox_min_mm": list(self.bbox_min_mm),
            "bbox_max_mm": list(self.bbox_max_mm),
        }


@dataclass
class TopologyCounts:
    solids: int
    shells: int
    faces: int
    edges: int
    vertices: int

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TopologyCounts:
        return cls(d["solids"], d["shells"], d["faces"], d["edges"], d["vertices"])

    def to_dict(self) -> dict[str, Any]:
        return {"solids": self.solids, "shells": self.shells, "faces": self.faces,
                "edges": self.edges, "vertices": self.vertices}


@dataclass
class FaceRecord:
    face_id: str
    surface_type: str
    orientation: str
    area_mm2: float
    #: Type-specific analytic parameters in the definition frame (data-model.md §4.2);
    #: vectors are tuples. Empty for "bspline" and "other".
    parameters: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FaceRecord:
        params = {k: tuple(v) if isinstance(v, list) else v for k, v in d["parameters"].items()}
        return cls(d["face_id"], d["surface_type"], d["orientation"], d["area_mm2"], params)

    def to_dict(self) -> dict[str, Any]:
        return {
            "face_id": self.face_id,
            "surface_type": self.surface_type,
            "orientation": self.orientation,
            "area_mm2": self.area_mm2,
            "parameters": {k: list(v) if isinstance(v, tuple) else v for k, v in self.parameters.items()},
        }


@dataclass
class EdgeRecord:
    edge_id: str
    curve_type: str
    length_mm: float
    adjacent_faces: list[str] = field(default_factory=list)
    is_seam: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> EdgeRecord:
        return cls(d["edge_id"], d["curve_type"], d["length_mm"], list(d["adjacent_faces"]), d["is_seam"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "edge_id": self.edge_id,
            "curve_type": self.curve_type,
            "length_mm": self.length_mm,
            "adjacent_faces": list(self.adjacent_faces),
            "is_seam": self.is_seam,
        }


@dataclass
class BRep:
    is_closed_solid: bool
    faces: list[FaceRecord] = field(default_factory=list)
    edges: list[EdgeRecord] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> BRep:
        return cls(d["is_closed_solid"], [FaceRecord.from_dict(f) for f in d["faces"]],
                   [EdgeRecord.from_dict(e) for e in d["edges"]])

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_closed_solid": self.is_closed_solid,
            "faces": [f.to_dict() for f in self.faces],
            "edges": [e.to_dict() for e in self.edges],
        }

    def face(self, face_id: str) -> FaceRecord:
        for f in self.faces:
            if f.face_id == face_id:
                return f
        raise KeyError(face_id)


@dataclass
class PartDefinition:
    def_id: str
    name: str
    source_label: str
    color: Color | None
    mass_properties: MassProperties
    topology_counts: TopologyCounts
    fingerprint: str
    brep: BRep

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> PartDefinition:
        return cls(d["def_id"], d["name"], d["source_label"], _tuple(d["color"]),
                   MassProperties.from_dict(d["mass_properties"]), TopologyCounts.from_dict(d["topology_counts"]),
                   d["fingerprint"], BRep.from_dict(d["brep"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "def_id": self.def_id,
            "name": self.name,
            "source_label": self.source_label,
            "color": _list(self.color),
            "mass_properties": self.mass_properties.to_dict(),
            "topology_counts": self.topology_counts.to_dict(),
            "fingerprint": self.fingerprint,
            "brep": self.brep.to_dict(),
        }


@dataclass
class Observed:
    root: Occurrence
    definitions: dict[str, PartDefinition] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Observed:
        return cls(Occurrence.from_dict(d["root"]),
                   {k: PartDefinition.from_dict(v) for k, v in d["definitions"].items()})

    def to_dict(self) -> dict[str, Any]:
        return {"root": self.root.to_dict(), "definitions": {k: v.to_dict() for k, v in self.definitions.items()}}


# -- discretisation provenance (no mesh buffers: ADR 0003) ------------------------------------


@dataclass
class DiscretisationSettings:
    linear_deflection_mm: float
    angular_deflection_rad: float

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DiscretisationSettings:
        return cls(d["linear_deflection_mm"], d["angular_deflection_rad"])

    def to_dict(self) -> dict[str, Any]:
        return {"linear_deflection_mm": self.linear_deflection_mm,
                "angular_deflection_rad": self.angular_deflection_rad}


@dataclass
class FacePatch:
    face_id: str
    triangles: int
    deflection_mm: float | None  # None exactly when the face has no triangulation
    missing: bool

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FacePatch:
        return cls(d["face_id"], d["triangles"], d["deflection_mm"], d["missing"])

    def to_dict(self) -> dict[str, Any]:
        return {"face_id": self.face_id, "triangles": self.triangles,
                "deflection_mm": self.deflection_mm, "missing": self.missing}


@dataclass
class DiscretisedDefinition:
    triangles_total: int
    faces_total: int
    faces_missing: int
    max_deflection_mm: float
    area_brep_mm2: float
    area_mesh_mm2: float
    area_rel_error: float | None
    face_patches: list[FacePatch] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DiscretisedDefinition:
        return cls(d["triangles_total"], d["faces_total"], d["faces_missing"], d["max_deflection_mm"],
                   d["area_brep_mm2"], d["area_mesh_mm2"], d["area_rel_error"],
                   [FacePatch.from_dict(p) for p in d["face_patches"]])

    def to_dict(self) -> dict[str, Any]:
        return {
            "triangles_total": self.triangles_total,
            "faces_total": self.faces_total,
            "faces_missing": self.faces_missing,
            "max_deflection_mm": self.max_deflection_mm,
            "area_brep_mm2": self.area_brep_mm2,
            "area_mesh_mm2": self.area_mesh_mm2,
            "area_rel_error": self.area_rel_error,
            "face_patches": [p.to_dict() for p in self.face_patches],
        }


@dataclass
class Discretisation:
    settings: DiscretisationSettings
    definitions: dict[str, DiscretisedDefinition] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Discretisation:
        return cls(DiscretisationSettings.from_dict(d["settings"]),
                   {k: DiscretisedDefinition.from_dict(v) for k, v in d["definitions"].items()})

    def to_dict(self) -> dict[str, Any]:
        return {"settings": self.settings.to_dict(),
                "definitions": {k: v.to_dict() for k, v in self.definitions.items()}}


# -- inferred ---------------------------------------------------------------------------------


@dataclass
class Tool:
    """A named, versioned producer: a relation detector or a checker."""

    name: str
    version: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Tool:
        return cls(d["name"], d["version"])

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version}


@dataclass
class Relation:
    """A geometric relation between two faces of one definition, inferred within a tolerance.

    Never authored CAD data (ADR 0003): it records which detector found it, the residuals it
    measured, and the tolerance it accepted them with."""

    kind: str  # parallel_faces | perpendicular_faces | coaxial_faces | coplanar_faces
    definition_id: str
    subjects: tuple[str, str]
    metrics: dict[str, float]
    tolerance: dict[str, float]
    detector: Tool

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Relation:
        return cls(d["kind"], d["definition_id"], tuple(d["subjects"]), dict(d["metrics"]),
                   dict(d["tolerance"]), Tool.from_dict(d["detector"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "definition_id": self.definition_id,
            "subjects": list(self.subjects),
            "metrics": dict(self.metrics),
            "tolerance": dict(self.tolerance),
            "detector": self.detector.to_dict(),
        }


@dataclass
class Feature:
    """A candidate engineering feature made of faces of one definition (ADR 0010). Never an
    authored CAD feature."""

    kind: str  # cylindrical_bore_candidate
    definition_id: str
    faces: tuple[str, ...]
    #: axis_origin_mm, axis_dir (tuples), radius_mm, axial_min_mm, axial_max_mm; definition frame.
    parameters: dict[str, Any]
    tolerance: dict[str, float]
    detector: Tool

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Feature:
        params = {k: tuple(v) if isinstance(v, list) else v for k, v in d["parameters"].items()}
        return cls(d["kind"], d["definition_id"], tuple(d["faces"]), params, dict(d["tolerance"]),
                   Tool.from_dict(d["detector"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "definition_id": self.definition_id,
            "faces": list(self.faces),
            "parameters": {k: list(v) if isinstance(v, tuple) else v for k, v in self.parameters.items()},
            "tolerance": dict(self.tolerance),
            "detector": self.detector.to_dict(),
        }


@dataclass
class Inferred:
    """Derived relations and feature candidates."""

    relations: list[Relation] | None = None
    features: list[Feature] | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Inferred:
        rel, feat = d.get("relations"), d.get("features")
        return cls(None if rel is None else [Relation.from_dict(r) for r in rel],
                   None if feat is None else [Feature.from_dict(f) for f in feat])

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.relations is not None:
            out["relations"] = [r.to_dict() for r in self.relations]
        if self.features is not None:
            out["features"] = [f.to_dict() for f in self.features]
        return out


# -- assertions (verification-contract.md §2) -------------------------------------------------


@dataclass
class Subject:
    """A target of a proposition: a definition, or one face of it."""

    definition_id: str
    face_id: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Subject:
        return cls(d["definition_id"], d.get("face_id"))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"definition_id": self.definition_id}
        if self.face_id is not None:
            out["face_id"] = self.face_id
        return out


@dataclass
class Proposition:
    """A claim to be checked, stated without naming any checker."""

    proposition_id: str
    predicate: str
    subjects: list[Subject]
    parameters: dict[str, Any] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    required_evidence: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Proposition:
        return cls(d["proposition_id"], d["predicate"], [Subject.from_dict(s) for s in d["subjects"]],
                   dict(d["parameters"]), list(d["assumptions"]), d.get("required_evidence"))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "proposition_id": self.proposition_id,
            "predicate": self.predicate,
            "subjects": [s.to_dict() for s in self.subjects],
            "parameters": dict(self.parameters),
            "assumptions": list(self.assumptions),
        }
        if self.required_evidence is not None:
            out["required_evidence"] = self.required_evidence
        return out


# -- document ---------------------------------------------------------------------------------


@dataclass
class Document:
    provenance: Provenance
    observed: Observed
    discretisation: Discretisation | None = None
    inferred: Inferred | None = None
    assertions: list[Proposition] | None = None
    schema_version: str = SCHEMA_VERSION

    @classmethod
    def from_dict(cls, d: dict[str, Any], *, validate: bool = True) -> Document:
        """Build a document from parsed JSON. Raises ``ValidationError`` unless ``validate=False``.

        An older supported version is upgraded: the document has the current ``schema_version``.
        """
        if validate:
            check(d)
        return cls(
            provenance=Provenance.from_dict(d["provenance"]),
            observed=Observed.from_dict(d["observed"]),
            discretisation=Discretisation.from_dict(d["discretisation"]) if "discretisation" in d else None,
            inferred=Inferred.from_dict(d["inferred"]) if "inferred" in d else None,
            assertions=[Proposition.from_dict(a) for a in d["assertions"]] if "assertions" in d else None,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "schema_version": self.schema_version,
            "provenance": self.provenance.to_dict(),
            "observed": self.observed.to_dict(),
        }
        if self.discretisation is not None:
            out["discretisation"] = self.discretisation.to_dict()
        if self.inferred is not None:
            out["inferred"] = self.inferred.to_dict()
        if self.assertions is not None:
            out["assertions"] = [a.to_dict() for a in self.assertions]
        return out

    def occurrences(self) -> Iterator[Occurrence]:
        """Every occurrence in the assembly tree, depth first from the root."""
        return self.observed.root.walk()
