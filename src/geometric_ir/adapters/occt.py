"""OCCT adapter: read a STEP file through OCCT XDE into a geometric-ir document.

Needs ``OCP`` (provided by the pixi ``default`` environment). Reading behaviour follows
cad-to-usd-bridge's STEP reader so that occurrence matching keeps parity with it (ADR 0004):
lengths are converted to millimetres on transfer, occurrence names come from the STEP NAUO
(falling back to the product name), AP242 occurrence UUIDs are taken from the file text when
their NAUO id is unique, and the shape fingerprint uses the same rounded properties.

Face and edge IDs (``f0``, ``e0``, ...) are the 0-based indices of OCCT's indexed maps of unique
faces / edges of a definition's shape: stable within one read, not across revisions.

Usage: ``python -m geometric_ir.adapters.occt model.step -o model.ir.json``
"""
from __future__ import annotations

import argparse
import hashlib
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import OCP
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GeomAbs import GeomAbs_CurveType, GeomAbs_SurfaceType
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.STEPConstruct import STEPConstruct, STEPConstruct_Tool
from OCP.StepRepr import StepRepr_NextAssemblyUsageOccurrence
from OCP.StepShape import StepShape_SolidModel
from OCP.TColStd import TColStd_SequenceOfAsciiString
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_AttributeIterator, TDF_Label, TDF_LabelSequence, TDF_Tool
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import (
    TopAbs_COMPOUND,
    TopAbs_COMPSOLID,
    TopAbs_EDGE,
    TopAbs_EXTERNAL,
    TopAbs_FACE,
    TopAbs_FORWARD,
    TopAbs_INTERNAL,
    TopAbs_REVERSED,
    TopAbs_SHELL,
    TopAbs_SOLID,
    TopAbs_VERTEX,
)
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Iterator, TopoDS_Shape
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.XCAFDoc import XCAFDoc_ColorType, XCAFDoc_DocumentTool

from .. import __version__
from ..model import (
    IDENTITY,
    BRep,
    Discretisation,
    DiscretisationSettings,
    DiscretisedDefinition,
    Document,
    EdgeRecord,
    Extractor,
    FacePatch,
    FaceRecord,
    MassProperties,
    Matrix4,
    Observed,
    Occurrence,
    PartDefinition,
    PersistentId,
    Provenance,
    TopologyCounts,
)

EXTRACTOR_NAME = "geometric-ir-occt"
UUID_SCHEME = "ap242_uuid"

# STEP SI / conversion-based length unit names, as OCCT reports them, to the units in the IR.
_UNIT_NAMES = {
    "millimetre": "mm", "millimeter": "mm", "metre": "m", "meter": "m", "centimetre": "cm",
    "centimeter": "cm", "micrometre": "um", "micrometer": "um", "inch": "in", "foot": "ft",
}


class StepReadError(RuntimeError):
    pass


@dataclass(frozen=True)
class TessellationSettings:
    """BRepMesh settings; the defaults are cad-to-usd-bridge's."""

    linear_deflection_mm: float = 0.1
    angular_deflection_rad: float = 0.5


# -- small OCCT helpers ------------------------------------------------------------------------


def _entry(label: TDF_Label) -> str:
    s = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, s)
    return s.ToCString()


def _name(label: TDF_Label) -> str:
    """The label's name, or "". Not through TDF_Label::FindAttribute: its Python binding crashes the
    process when the label has no such attribute (OCP 7.9.3)."""
    it = TDF_AttributeIterator(label)
    while it.More():
        attr = it.Value()
        if isinstance(attr, TDataStd_Name):
            return attr.Get().ToExtString()
        it.Next()
    return ""


def _color(color_tool, label: TDF_Label) -> tuple[float, float, float] | None:
    c = Quantity_Color()
    for kind in (XCAFDoc_ColorType.XCAFDoc_ColorSurf, XCAFDoc_ColorType.XCAFDoc_ColorGen):
        if color_tool.GetColor_s(label, kind, c):
            return (c.Red(), c.Green(), c.Blue())
    return None


def _shape_color(color_tool, shape: TopoDS_Shape) -> tuple[float, float, float] | None:
    c = Quantity_Color()
    for kind in (XCAFDoc_ColorType.XCAFDoc_ColorSurf, XCAFDoc_ColorType.XCAFDoc_ColorGen):
        if color_tool.GetColor(shape, kind, c):
            return (c.Red(), c.Green(), c.Blue())
    return None


def _matrix(location) -> Matrix4:
    """TopLoc_Location -> 16 values, row-major, row-vector convention (translation in row 3)."""
    t = location.Transformation()
    r = [[t.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)]  # OCCT: column-vector convention
    tr = t.TranslationPart()
    return (r[0][0], r[1][0], r[2][0], 0.0,
            r[0][1], r[1][1], r[2][1], 0.0,
            r[0][2], r[1][2], r[2][2], 0.0,
            tr.X(), tr.Y(), tr.Z(), 1.0)


def _indexed(shape: TopoDS_Shape, kind) -> TopTools_IndexedMapOfShape:
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, kind, m)
    return m


def _xyz(p) -> tuple[float, float, float]:
    return (p.X(), p.Y(), p.Z())


def _neg(v: tuple[float, float, float]) -> tuple[float, float, float]:
    return (-v[0], -v[1], -v[2])


# -- AP242 occurrence UUIDs and NAUO names (same rules as cad-to-usd-bridge) -------------------

_UUID_RE = re.compile(r"V[45]_UUID_ATTRIBUTE\s*\(\s*'([0-9a-fA-F-]{36})'\s*,\s*\(\s*\(\s*#(\d+)\s*\)", re.I)
_NAUO_RE = re.compile(r"#(\d+)\s*=\s*NEXT_ASSEMBLY_USAGE_OCCURRENCE\s*\(\s*'([^']*)'\s*,\s*'([^']*)'", re.I)


def _occurrence_uuids(text: str, warnings: list[str]) -> dict[str, str]:
    """NAUO id attribute -> UUID, from V4/V5_UUID_ATTRIBUTE entities that point at a NAUO.

    OCCT 7.9 has no classes for these AP242 entities, so they are taken from the file text. Only
    NAUO ids that are unique in the file are used: the id links the text to the NAUO entities
    that OCCT maps to XDE components.
    """
    if "UUID_ATTRIBUTE" not in text.upper():
        return {}
    nauo_ids = {int(n): i for n, i, _ in _NAUO_RE.findall(text)}
    counts: dict[str, int] = {}
    for i in nauo_ids.values():
        counts[i] = counts.get(i, 0) + 1
    result: dict[str, str] = {}
    for uuid, ent in _UUID_RE.findall(text):
        nid = nauo_ids.get(int(ent))
        if nid is None:
            continue  # a UUID on something other than an occurrence: not used in v0.1
        if counts[nid] > 1:
            warnings.append(f"UUID {uuid} ignored: NAUO id '{nid}' is not unique in the file")
            continue
        result[nid] = uuid.lower()
    return result


def _nauo_by_component(reader: STEPCAFControl_Reader, shapes) -> dict[str, tuple[str, str]]:
    """XDE component label entry -> (NAUO id, NAUO name), through STEPCAFControl_Reader::FindInstance."""
    ws = reader.Reader().WS()
    model = reader.Reader().StepModel()
    tool = STEPConstruct_Tool(ws)
    label_map = reader.GetShapeLabelMap()
    out: dict[str, tuple[str, str]] = {}
    for i in range(1, model.NbEntities() + 1):
        ent = model.Entity(i)
        if not isinstance(ent, StepRepr_NextAssemblyUsageOccurrence):
            continue
        label = STEPCAFControl_Reader.FindInstance_s(ent, shapes, tool, label_map)
        if not label.IsNull():
            out[_entry(label)] = (ent.Id().ToCString(), ent.Name().ToCString() if ent.Name() else "")
    return out


class _SolidNames:
    """Names of the STEP solids (MANIFOLD_SOLID_BREP, ...), looked up by the shape they became."""

    def __init__(self, reader: STEPCAFControl_Reader):
        process = reader.Reader().WS().TransferReader().TransientProcess()
        model = reader.Reader().StepModel()
        self._shapes = TopTools_IndexedMapOfShape()
        self._names: dict[int, str] = {}
        for i in range(1, model.NbEntities() + 1):
            ent = model.Entity(i)
            if isinstance(ent, StepShape_SolidModel):
                shape = STEPConstruct.FindShape_s(process, ent)
                if not shape.IsNull():
                    name = ent.Name().ToCString() if ent.Name() else ""
                    self._names.setdefault(self._shapes.Add(shape.Located(TopLoc_Location())), name)

    def get(self, solid: TopoDS_Shape) -> str:
        return self._names.get(self._shapes.FindIndex(solid.Located(TopLoc_Location())), "")


def _solids_and_rest(shape: TopoDS_Shape) -> tuple[list[TopoDS_Shape], list[TopoDS_Shape]]:
    """The solids in ``shape`` (through nested compounds), and its other non-empty members."""
    if shape.ShapeType() == TopAbs_SOLID:
        return [shape], []
    if shape.ShapeType() not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
        return [], [shape]
    solids: list[TopoDS_Shape] = []
    rest: list[TopoDS_Shape] = []
    it = TopoDS_Iterator(shape)
    while it.More():
        s, r = _solids_and_rest(it.Value())
        solids += s
        rest += r
        it.Next()
    return solids, rest


def _compound(members: list[TopoDS_Shape]) -> TopoDS_Shape:
    out, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(out)
    for m in members:
        builder.Add(out, m)
    return out


def _source_length_unit(reader: STEPCAFControl_Reader, warnings: list[str]) -> str:
    lengths, angles, solid_angles = (TColStd_SequenceOfAsciiString() for _ in range(3))
    reader.Reader().FileUnits(lengths, angles, solid_angles)
    names = {lengths.Value(i).ToCString().strip().lower() for i in range(1, lengths.Length() + 1)}
    units = {_UNIT_NAMES.get(n) for n in names}
    if len(units) == 1 and None not in units:
        return units.pop()
    if names:
        warnings.append(f"source length unit not recognised as a single known unit: {sorted(names)}")
    return "unknown"


# -- part definition summary -------------------------------------------------------------------


def _g(v: float) -> str:
    """6 significant digits; tiny values collapse to 0 so float noise does not change the hash."""
    return "0" if abs(v) < 1e-6 else f"{v:.6g}"


def shape_fingerprint(shape: TopoDS_Shape) -> str:
    """cad-to-usd-bridge's shape fingerprint (fingerprint.py), unchanged: one matching signal only."""
    vp, sp = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, vp)
    BRepGProp.SurfaceProperties_s(shape, sp)
    com = vp.CentreOfMass()
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, False)
    x0, y0, z0, x1, y1, z1 = box.Get() if not box.IsVoid() else (0, 0, 0, 0, 0, 0)
    parts = [
        _g(vp.Mass()), _g(sp.Mass()),
        _g(com.X()), _g(com.Y()), _g(com.Z()),
        _g(x1 - x0), _g(y1 - y0), _g(z1 - z0),
        str(_indexed(shape, TopAbs_FACE).Extent()), str(_indexed(shape, TopAbs_EDGE).Extent()),
        str(_indexed(shape, TopAbs_VERTEX).Extent()),
    ]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def _mass_properties(shape: TopoDS_Shape) -> MassProperties:
    vp, sp = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, vp)
    BRepGProp.SurfaceProperties_s(shape, sp)
    com = vp.CentreOfMass() if abs(vp.Mass()) > 0 else sp.CentreOfMass()
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)  # exact geometry, no tolerance enlargement
    if box.IsVoid():
        lo = hi = (0.0, 0.0, 0.0)
    else:
        x0, y0, z0, x1, y1, z1 = box.Get()
        lo, hi = (x0, y0, z0), (x1, y1, z1)
    return MassProperties(vp.Mass(), sp.Mass(), _xyz(com), lo, hi)


_ORIENTATION = {TopAbs_FORWARD: "forward", TopAbs_REVERSED: "reversed",
                TopAbs_INTERNAL: "internal", TopAbs_EXTERNAL: "external"}
_CURVE = {GeomAbs_CurveType.GeomAbs_Line: "line", GeomAbs_CurveType.GeomAbs_Circle: "circle",
          GeomAbs_CurveType.GeomAbs_Ellipse: "ellipse", GeomAbs_CurveType.GeomAbs_BSplineCurve: "bspline"}


def _face_record(face, face_id: str) -> FaceRecord:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    orientation = _ORIENTATION[face.Orientation()]
    flip = face.Orientation() == TopAbs_REVERSED
    s = BRepAdaptor_Surface(face, True)  # includes the face's location: definition frame
    t = s.GetType()
    S = GeomAbs_SurfaceType
    if t == S.GeomAbs_Plane:
        pos = s.Plane().Position()
        # The surface normal is X x Y: the main direction for a right-handed frame, opposite otherwise.
        normal = _xyz(pos.Direction()) if pos.Direct() != flip else _neg(_xyz(pos.Direction()))
        return FaceRecord(face_id, "plane", orientation, props.Mass(),
                          {"origin_mm": _xyz(pos.Location()), "normal": normal})
    if t == S.GeomAbs_Cylinder:
        cyl = s.Cylinder()
        pos = cyl.Position()
        outward = pos.Direct() != flip  # the parametric normal points away from the axis when direct
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)  # u: angle, v: length along the axis (ADR 0010)
        return FaceRecord(face_id, "cylinder", orientation, props.Mass(), {
            "axis_origin_mm": _xyz(pos.Location()), "axis_dir": _xyz(pos.Direction()),
            "radius_mm": cyl.Radius(), "sense": "outward" if outward else "inward",
            "angle_span_rad": min(u1 - u0, 2 * math.pi), "axial_min_mm": v0 + 0.0, "axial_max_mm": v1 + 0.0})
    if t == S.GeomAbs_Cone:
        cone = s.Cone()
        angle = cone.SemiAngle()
        axis = _xyz(cone.Position().Direction())
        # Canonical form: axis_dir points from the apex into the cone, semi-angle positive.
        return FaceRecord(face_id, "cone", orientation, props.Mass(), {
            "apex_mm": _xyz(cone.Apex()), "axis_dir": axis if angle > 0 else _neg(axis),
            "semi_angle_rad": abs(angle)})
    if t == S.GeomAbs_Sphere:
        sph = s.Sphere()
        return FaceRecord(face_id, "sphere", orientation, props.Mass(),
                          {"center_mm": _xyz(sph.Location()), "radius_mm": sph.Radius()})
    if t == S.GeomAbs_Torus:
        tor = s.Torus()
        return FaceRecord(face_id, "torus", orientation, props.Mass(), {
            "center_mm": _xyz(tor.Location()), "axis_dir": _xyz(tor.Position().Direction()),
            "major_radius_mm": tor.MajorRadius(), "minor_radius_mm": tor.MinorRadius()})
    kind = "bspline" if t == S.GeomAbs_BSplineSurface else "other"
    return FaceRecord(face_id, kind, orientation, props.Mass(), {})


def _brep(shape: TopoDS_Shape, faces: TopTools_IndexedMapOfShape, edges: TopTools_IndexedMapOfShape) -> BRep:
    face_records = [_face_record(TopoDS.Face(faces.FindKey(i)), f"f{i - 1}") for i in range(1, faces.Extent() + 1)]

    # Edge -> adjacent faces, and seam edges (used twice by the same face), from one walk over each
    # face's edges. Not through TopExp::MapShapesAndAncestors + BRep_Tool::IsClosed: iterating the
    # ancestor lists from Python costs ~1 ms per edge, and IsClosed scans every edge of a planar face
    # on each call, which is quadratic on a face with many holes (docs/performance.md).
    adjacent_faces: dict[int, set[int]] = {}
    seams: set[int] = set()
    for i in range(1, faces.Extent() + 1):
        uses: dict[int, int] = {}
        exp = TopExp_Explorer(faces.FindKey(i), TopAbs_EDGE)
        while exp.More():
            k = edges.FindIndex(exp.Current())
            if k:
                uses[k] = uses.get(k, 0) + 1
                adjacent_faces.setdefault(k, set()).add(i)
            exp.Next()
        seams.update(k for k, n in uses.items() if n > 1)
    edge_records = []
    for i in range(1, edges.Extent() + 1):
        edge = TopoDS.Edge(edges.FindKey(i))
        adjacent = adjacent_faces.get(i, set())
        seam = i in seams
        if BRep_Tool.Degenerated_s(edge):
            curve, length = "other", 0.0
        else:
            curve = _CURVE.get(BRepAdaptor_Curve(edge).GetType(), "other")
            lp = GProp_GProps()
            BRepGProp.LinearProperties_s(edge, lp)
            length = lp.Mass()
        edge_records.append(EdgeRecord(f"e{i - 1}", curve, length, [f"f{k - 1}" for k in sorted(adjacent)], seam))

    shells = _indexed(shape, TopAbs_SHELL)
    closed = (_indexed(shape, TopAbs_SOLID).Extent() > 0 and shells.Extent() > 0
              and all(BRep_Tool.IsClosed_s(shells.FindKey(i)) for i in range(1, shells.Extent() + 1)))
    return BRep(closed, face_records, edge_records)


def _unsign_face_areas(name: str, mass: MassProperties, brep: BRep) -> str | None:
    """Make face areas magnitudes, in place; returns a warning if any face area was negative.

    OCCT's surface integral is signed: a face whose boundary runs against the face's orientation
    gets a negative area (seen on a sliver B-spline face of a commercial CAD export that STEP
    reading did not repair). The definition's area is the signed sum over its faces, so it is
    corrected by twice the negative part: the sum of the magnitudes. The shape fingerprint keeps
    the kernel's signed total (cad-to-usd-bridge compatibility).
    """
    negative = [f for f in brep.faces if f.area_mm2 < 0]
    if not negative:
        return None
    total = sum(-f.area_mm2 for f in negative)
    for f in negative:
        f.area_mm2 = -f.area_mm2
    mass.area_mm2 += 2 * total
    ids = ", ".join(f.face_id for f in negative[:5]) + (", ..." if len(negative) > 5 else "")
    return (f"{name}: {len(negative)} face(s) ({ids}) had a negative area ({total:.3g} mm2 in all): "
            "the boundary runs against the face orientation; stored as magnitudes")


def _tessellate(shape: TopoDS_Shape, faces: TopTools_IndexedMapOfShape, area_brep: float,
                settings: TessellationSettings) -> DiscretisedDefinition:
    """Per-face tessellation provenance. Triangles are counted and measured here, then dropped (ADR 0003)."""
    BRepMesh_IncrementalMesh(shape, settings.linear_deflection_mm, False, settings.angular_deflection_rad, True)
    patches: list[FacePatch] = []
    mesh_area = 0.0
    for i in range(1, faces.Extent() + 1):
        face = TopoDS.Face(faces.FindKey(i))
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None or tri.NbTriangles() == 0:
            patches.append(FacePatch(f"f{i - 1}", 0, None, True))
            continue
        trsf = loc.Transformation()
        pts = [tri.Node(k).Transformed(trsf) for k in range(1, tri.NbNodes() + 1)]
        for j in range(1, tri.NbTriangles() + 1):
            a, b, c = (pts[k - 1] for k in tri.Triangle(j).Get())
            ux, uy, uz = b.X() - a.X(), b.Y() - a.Y(), b.Z() - a.Z()
            vx, vy, vz = c.X() - a.X(), c.Y() - a.Y(), c.Z() - a.Z()
            mesh_area += 0.5 * math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2)
        patches.append(FacePatch(f"f{i - 1}", tri.NbTriangles(), tri.Deflection(), False))
    triangulated = [p.deflection_mm for p in patches if not p.missing]
    return DiscretisedDefinition(
        triangles_total=sum(p.triangles for p in patches),
        faces_total=len(patches),
        faces_missing=sum(p.missing for p in patches),
        max_deflection_mm=max(triangulated, default=0.0),
        area_brep_mm2=area_brep,
        area_mesh_mm2=mesh_area,
        area_rel_error=abs(mesh_area - area_brep) / area_brep if area_brep > 0 else None,
        face_patches=patches,
    )


# -- STEP -> Document ----------------------------------------------------------------------------


def read_step(path: str | Path, tessellation: TessellationSettings | None = TessellationSettings()) -> Document:
    """Read a STEP file into a validated IR document. ``tessellation=None`` skips discretisation."""
    return read_step_with_shapes(path, tessellation)[0]


def read_step_with_shapes(path: str | Path, tessellation: TessellationSettings | None = TessellationSettings()
                          ) -> tuple[Document, dict[str, TopoDS_Shape]]:
    """``read_step``, plus the OCCT shape of each part definition, keyed by ``definition_id``.

    For consumers that need the exact geometry alongside the IR (cad-to-usd-bridge meshes it for
    USD). The shapes are live OCCT objects, are not part of the IR, and are never serialised.
    """
    path = Path(path)
    if not path.is_file():
        raise StepReadError(f"file not found: {path}")
    data = path.read_bytes()

    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)  # 1 document unit = 1 mm: OCCT converts on transfer
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise StepReadError(f"cannot read STEP file: {path}")
    if not reader.Transfer(doc):
        raise StepReadError(f"cannot transfer STEP file: {path}")

    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    warnings: list[str] = []
    unit = _source_length_unit(reader, warnings)
    uuids = _occurrence_uuids(data.decode("utf-8", errors="replace"), warnings)
    nauos = _nauo_by_component(reader, shapes)

    definitions: dict[str, PartDefinition] = {}
    def_by_label: dict[str, str] = {}
    def_shapes: dict[str, TopoDS_Shape] = {}
    own_by_label: dict[str, list[str]] = {}
    solid_names: _SolidNames | None = None
    counter = {"occ": 0}

    def next_occ_id() -> str:
        i = counter["occ"]
        counter["occ"] += 1
        return f"occ_{i}"

    def occurrence_name(comp: TDF_Label, ref: TDF_Label) -> str:
        """The NAUO name; if empty, the product name. (OCCT itself falls back to the NAUO *id*.)"""
        nauo = nauos.get(_entry(comp))
        if nauo is not None:
            return nauo[1] or _name(ref) or "Part"
        return _name(comp) or _name(ref) or "Part"

    def define(shape: TopoDS_Shape, name: str, label: str, color) -> str:
        def_id = f"def_{len(definitions)}"
        def_shapes[def_id] = shape
        faces, edges = _indexed(shape, TopAbs_FACE), _indexed(shape, TopAbs_EDGE)
        counts = TopologyCounts(_indexed(shape, TopAbs_SOLID).Extent(), _indexed(shape, TopAbs_SHELL).Extent(),
                                faces.Extent(), edges.Extent(), _indexed(shape, TopAbs_VERTEX).Extent())
        mass, brep = _mass_properties(shape), _brep(shape, faces, edges)
        warning = _unsign_face_areas(name, mass, brep)
        if warning:
            warnings.append(warning)
        definitions[def_id] = PartDefinition(def_id, name, label, color, mass, counts, shape_fingerprint(shape), brep)
        return def_id

    def definition_for(ref: TDF_Label) -> str:
        key = _entry(ref)
        if key not in def_by_label:
            def_by_label[key] = define(shapes.GetShape_s(ref), _name(ref) or "Part", key, _color(colors, ref))
        return def_by_label[key]

    def own_geometry(assembly: str, ref: TDF_Label) -> list[str]:
        """The definitions made from geometry that an assembly carries itself: one per solid, plus
        one for everything that is not a solid (ADR 0009)."""
        nonlocal solid_names
        key = _entry(ref)
        if key not in own_by_label:
            if solid_names is None:
                solid_names = _SolidNames(reader)
            shape, color = shapes.GetShape_s(ref), _color(colors, ref)
            solids, rest = _solids_and_rest(shape)
            own_by_label[key] = [define(s, solid_names.get(s) or "Solid", key, _shape_color(colors, s) or color)
                                 for s in solids]
            if rest or not solids:
                own_by_label[key].append(define(_compound(rest) if solids else shape, "Geometry", key, color))
            warnings.append(f"{assembly}: the assembly carries geometry of its own, read as {len(solids)} solid(s)"
                            + (" and one part for the geometry that is not a solid" if rest or not solids else ""))
        return own_by_label[key]

    def build(label: TDF_Label, name: str, transform: Matrix4, color, source: str, uuid: str | None) -> Occurrence:
        pid = PersistentId(UUID_SCHEME, uuid) if uuid else None
        if not shapes.IsAssembly_s(label):
            return Occurrence(next_occ_id(), name, "part", definition_for(label), transform, color, source, pid)
        occ = Occurrence(next_occ_id(), name, "assembly", None, transform, color, source, pid)
        comps = TDF_LabelSequence()
        shapes.GetComponents_s(label, comps, False)
        for i in range(1, comps.Length() + 1):
            comp = comps.Value(i)
            ref = TDF_Label()
            shapes.GetReferredShape_s(comp, ref)
            nauo = nauos.get(_entry(comp))
            if nauo is None and not shapes.IsAssembly_s(ref):  # not a component: the assembly's own geometry
                place, label_color = _matrix(shapes.GetLocation_s(comp)), _color(colors, comp)
                occ.children += [Occurrence(next_occ_id(), definitions[d].name, "part", d, place, label_color,
                                            _entry(comp), None, origin="assembly_geometry")
                                 for d in own_geometry(name, ref)]
                continue
            occ.children.append(build(ref, occurrence_name(comp, ref), _matrix(shapes.GetLocation_s(comp)),
                                      _color(colors, comp), _entry(comp), uuids.get(nauo[0]) if nauo else None))
        return occ

    roots = TDF_LabelSequence()
    shapes.GetFreeShapes(roots)
    if roots.Length() == 0:
        raise StepReadError(f"no shapes in STEP file: {path}")
    if roots.Length() == 1 and shapes.IsAssembly_s(roots.Value(1)):
        r = roots.Value(1)
        root = build(r, _name(r) or path.stem, IDENTITY, None, _entry(r), None)
    else:
        # A single part or several free shapes: wrap them in a root assembly named after the file.
        root = Occurrence(next_occ_id(), path.stem, "assembly", None, IDENTITY, None, "", None)
        for i in range(1, roots.Length() + 1):
            r = roots.Value(i)
            root.children.append(build(r, _name(r) or path.stem, IDENTITY, None, _entry(r), None))

    discretisation = None
    if tessellation is not None:
        per_def = {}
        for def_id, d in definitions.items():
            shape = def_shapes[def_id]
            per_def[def_id] = _tessellate(shape, _indexed(shape, TopAbs_FACE), d.mass_properties.area_mm2, tessellation)
            if per_def[def_id].faces_missing:
                warnings.append(f"{d.name}: {per_def[def_id].faces_missing} of {per_def[def_id].faces_total} "
                                "faces have no triangulation")
        discretisation = Discretisation(
            DiscretisationSettings(tessellation.linear_deflection_mm, tessellation.angular_deflection_rad), per_def)

    result = Document(
        provenance=Provenance(path.name, hashlib.sha256(data).hexdigest(), "STEP", unit,
                              Extractor(EXTRACTOR_NAME, __version__, f"OCCT (OCP {OCP.__version__})"), warnings),
        observed=Observed(root, definitions),
        discretisation=discretisation,
    )
    return Document.from_dict(result.to_dict()), def_shapes  # validate what was extracted


def main(argv: list[str] | None = None) -> int:
    from ..io import dump

    ap = argparse.ArgumentParser(prog="python -m geometric_ir.adapters.occt",
                                 description="Extract a geometric-ir document from a STEP file (OCCT XDE).")
    ap.add_argument("step", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="output .ir.json (default: next to the input)")
    ap.add_argument("--no-tessellation", action="store_true", help="omit the discretisation section")
    ap.add_argument("--linear-deflection", type=float, default=TessellationSettings.linear_deflection_mm, metavar="MM")
    ap.add_argument("--angular-deflection", type=float, default=TessellationSettings.angular_deflection_rad,
                    metavar="RAD")
    args = ap.parse_args(argv)
    if args.linear_deflection <= 0 or args.angular_deflection <= 0:
        ap.error("deflections must be positive")
    settings = None if args.no_tessellation else TessellationSettings(args.linear_deflection, args.angular_deflection)
    try:
        doc = read_step(args.step, settings)
    except StepReadError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    out = args.output or args.step.with_suffix(".ir.json")
    dump(doc, out)
    n_parts = sum(1 for o in doc.occurrences() if o.kind == "part")
    print(f"wrote {out}: {n_parts} part occurrences, {len(doc.observed.definitions)} definitions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
