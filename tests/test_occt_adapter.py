"""OCCT adapter: STEP -> IR on synthetic shapes made here with CadQuery. Skipped without OCP."""
import json
import math
from pathlib import Path

import pytest

pytest.importorskip("OCP")
cq = pytest.importorskip("cadquery")

import geometric_ir as g  # noqa: E402
from geometric_ir.adapters.occt import (  # noqa: E402
    TessellationSettings, main, read_step, read_step_with_shapes, shape_fingerprint)

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ROOT / "testdata" / "pairs"


def write_part(shape, path: Path) -> Path:
    cq.exporters.export(shape, str(path), "STEP")
    return path


@pytest.fixture(scope="module")
def shapes(tmp_path_factory):
    d = tmp_path_factory.mktemp("shapes")
    files = {
        "box": write_part(cq.Workplane().box(10, 20, 30), d / "box.step"),
        "plate": write_part(cq.Workplane().box(40, 40, 10).faces(">Z").workplane().hole(10), d / "plate.step"),
        "cone": write_part(cq.Workplane().add(cq.Solid.makeCone(5, 0, 10)), d / "cone.step"),
        "sphere": write_part(cq.Workplane().add(cq.Solid.makeSphere(6, angleDegrees1=-90)), d / "sphere.step"),
        "torus": write_part(cq.Workplane().add(cq.Solid.makeTorus(10, 2)), d / "torus.step"),
    }
    pin = cq.Workplane().cylinder(20, 2)
    assy = cq.Assembly(name="Rig")
    assy.add(cq.Workplane().box(50, 30, 5), name="Base", color=cq.Color(0.2, 0.4, 0.6))
    assy.add(pin, name="PinLeft", loc=cq.Location((-10, 0, 12.5)))
    assy.add(pin, name="PinRight", loc=cq.Location((10, 0, 12.5)))
    files["rig"] = d / "rig.step"
    assy.export(str(files["rig"]))

    # The same 10 x 20 x 30 mm box, written in metres.
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    Interface_Static.SetCVal_s("write.step.unit", "M")
    try:
        w = STEPControl_Writer()
        w.Transfer(cq.Workplane().box(10, 20, 30).val().wrapped, STEPControl_AsIs)
        w.Write(str(d / "box_m.step"))
    finally:
        Interface_Static.SetCVal_s("write.step.unit", "MM")
    files["box_m"] = d / "box_m.step"
    return files


def only_definition(doc: g.Document) -> g.PartDefinition:
    (definition,) = doc.observed.definitions.values()
    return definition


def test_box(shapes):
    doc = read_step(shapes["box"])
    root = doc.observed.root
    assert root.kind == "assembly" and root.name == "box"  # a single part is wrapped in a root
    (occ,) = root.children
    d = only_definition(doc)
    assert occ.kind == "part" and occ.definition_id == d.def_id
    assert d.topology_counts == g.TopologyCounts(1, 1, 6, 12, 8)
    assert d.brep.is_closed_solid
    assert d.mass_properties.volume_mm3 == pytest.approx(6000)
    assert d.mass_properties.area_mm2 == pytest.approx(2200)
    assert d.mass_properties.bbox_min_mm == pytest.approx((-5, -10, -15))
    assert d.mass_properties.bbox_max_mm == pytest.approx((5, 10, 15))
    assert doc.provenance.source_length_unit == "mm"
    assert doc.provenance.source_file == "box.step" and len(doc.provenance.source_sha256) == 64
    for f in d.brep.faces:
        assert f.surface_type == "plane"
        # outward normals of a convex box centred on the origin point away from the centre
        assert sum(n * o for n, o in zip(f.parameters["normal"], f.parameters["origin_mm"])) > 0
    assert sorted(f.area_mm2 for f in d.brep.faces) == pytest.approx([200, 200, 300, 300, 600, 600])
    assert sorted(e.length_mm for e in d.brep.edges) == pytest.approx([10] * 4 + [20] * 4 + [30] * 4)
    assert all(e.curve_type == "line" and len(e.adjacent_faces) == 2 and not e.is_seam for e in d.brep.edges)


def test_plate_with_hole(shapes):
    d = only_definition(read_step(shapes["plate"]))
    assert d.mass_properties.volume_mm3 == pytest.approx(16000 - math.pi * 25 * 10)
    (bore,) = [f for f in d.brep.faces if f.surface_type == "cylinder"]
    assert bore.parameters["sense"] == "inward"
    assert bore.parameters["radius_mm"] == pytest.approx(5)
    assert [abs(c) for c in bore.parameters["axis_dir"]] == pytest.approx([0, 0, 1])
    assert bore.area_mm2 == pytest.approx(2 * math.pi * 5 * 10)
    seams = [e for e in d.brep.edges if e.is_seam]
    assert len(seams) == 1 and seams[0].adjacent_faces == [bore.face_id]
    circles = [e for e in d.brep.edges if e.curve_type == "circle"]
    assert len(circles) == 2 and all(e.length_mm == pytest.approx(10 * math.pi) for e in circles)
    caps = [f for f in d.brep.faces if f.surface_type == "plane" and abs(f.parameters["normal"][2]) == pytest.approx(1)]
    assert sorted(f.parameters["normal"][2] * f.parameters["origin_mm"][2] for f in caps) == pytest.approx([5, 5])


def test_outer_cylinder_is_outward(shapes):
    doc = read_step(shapes["rig"])
    pin = next(d for d in doc.observed.definitions.values() if any(f.surface_type == "cylinder" for f in d.brep.faces))
    (side,) = [f for f in pin.brep.faces if f.surface_type == "cylinder"]
    assert side.parameters["sense"] == "outward" and side.parameters["radius_mm"] == pytest.approx(2)


def test_cone_is_canonical(shapes):
    d = only_definition(read_step(shapes["cone"]))
    (cone,) = [f for f in d.brep.faces if f.surface_type == "cone"]
    assert cone.parameters["apex_mm"] == pytest.approx((0, 0, 10))
    assert cone.parameters["axis_dir"] == pytest.approx((0, 0, -1))  # from the apex into the cone
    assert cone.parameters["semi_angle_rad"] == pytest.approx(math.atan(5 / 10))


def test_sphere_and_torus(shapes):
    sphere = only_definition(read_step(shapes["sphere"]))
    (s,) = sphere.brep.faces
    assert s.surface_type == "sphere" and s.parameters["radius_mm"] == pytest.approx(6)
    assert s.area_mm2 == pytest.approx(4 * math.pi * 36)
    assert any(e.length_mm == 0 for e in sphere.brep.edges)  # degenerated pole edges are kept, length 0

    torus = only_definition(read_step(shapes["torus"]))
    (t,) = torus.brep.faces
    assert t.surface_type == "torus"
    assert (t.parameters["major_radius_mm"], t.parameters["minor_radius_mm"]) == pytest.approx((10, 2))
    assert torus.mass_properties.volume_mm3 == pytest.approx(2 * math.pi ** 2 * 10 * 4)


def test_assembly_shared_definition_colour_and_placement(shapes):
    doc = read_step(shapes["rig"])
    root = doc.observed.root
    assert root.name == "Rig"
    by_name = {c.name: c for c in root.children}
    assert set(by_name) == {"Base", "PinLeft", "PinRight"}
    assert by_name["PinLeft"].definition_id == by_name["PinRight"].definition_id  # instancing kept
    assert len(doc.observed.definitions) == 2
    assert by_name["PinLeft"].transform[12:15] == pytest.approx((-10, 0, 12.5))
    assert by_name["PinRight"].transform[12:15] == pytest.approx((10, 0, 12.5))
    base = doc.observed.definitions[by_name["Base"].definition_id]
    colour = by_name["Base"].color or base.color
    assert colour is not None and len(colour) == 3  # linear RGB, as OCCT converts it
    assert [o.occ_id for o in doc.occurrences()] == ["occ_0", "occ_1", "occ_2", "occ_3"]


def test_source_in_metres_is_converted_to_millimetres(shapes):
    doc = read_step(shapes["box_m"])
    assert doc.provenance.source_length_unit == "m"
    d = only_definition(doc)
    assert d.mass_properties.volume_mm3 == pytest.approx(6000)
    assert d.mass_properties.bbox_max_mm == pytest.approx((5, 10, 15))


def test_tessellation_provenance(shapes):
    doc = read_step(shapes["plate"], TessellationSettings(0.05, 0.3))
    assert doc.discretisation.settings == g.DiscretisationSettings(0.05, 0.3)
    (disc,) = doc.discretisation.definitions.values()
    assert disc.faces_total == 7 and disc.faces_missing == 0
    assert disc.triangles_total == sum(p.triangles for p in disc.face_patches) > 0
    assert 0 < disc.max_deflection_mm <= 0.05 + 1e-9
    assert disc.area_rel_error < 1e-2
    # ADR 0003: no mesh buffers. Every vector in the IR is a flat array, so a mesh buffer
    # (an array of points, normals or index triples) would show up as an array of arrays.
    def nested_arrays(v, path=""):
        if isinstance(v, dict):
            return [p for k, x in v.items() for p in nested_arrays(x, f"{path}/{k}")]
        if isinstance(v, list):
            return [path] if any(isinstance(x, list) for x in v) else [
                p for i, x in enumerate(v) for p in nested_arrays(x, f"{path}/{i}")]
        return []
    assert nested_arrays(doc.to_dict()) == []


def test_without_tessellation(shapes):
    assert read_step(shapes["box"], None).discretisation is None


def test_reading_is_deterministic(shapes):
    assert g.dumps(read_step(shapes["rig"])) == g.dumps(read_step(shapes["rig"]))


def test_uuids_are_read_as_persistent_ids():
    doc = read_step(PAIRS / "gearbox_uuid" / "revA.step")
    parts = [o for o in doc.occurrences() if o.kind == "part"]
    assert parts and all(o.persistent_id and o.persistent_id.scheme == "ap242_uuid" for o in parts)
    assert len({o.persistent_id.value for o in parts}) == len(parts)
    assert doc.observed.root.persistent_id is None


def test_cli(shapes, tmp_path, capsys):
    out = tmp_path / "box.ir.json"
    assert main([str(shapes["box"]), "-o", str(out), "--no-tessellation"]) == 0
    assert "wrote" in capsys.readouterr().out
    assert g.load(out).discretisation is None
    assert main([str(tmp_path / "missing.step")]) == 1


def _close(a, b, path="") -> list[str]:
    """Differences between two JSON values; floats compared with a relative tolerance of 1e-9."""
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return [f"{path}: keys {sorted(a.keys() ^ b.keys())}"]
        return [d for k in a for d in _close(a[k], b[k], f"{path}/{k}")]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} != {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _close(x, y, f"{path}/{i}")]
    if isinstance(a, float) or isinstance(b, float):
        ok = isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
        return [] if ok else [f"{path}: {a!r} != {b!r}"]
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


@pytest.mark.parametrize("step", sorted(PAIRS.glob("*/rev*.step")), ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_committed_pair_documents_are_up_to_date(step):
    """The core-only parity tests read committed .ir.json files; a fresh extraction must agree."""
    committed = json.loads(step.with_suffix(".ir.json").read_text(encoding="utf-8"))
    fresh = read_step(step).to_dict()
    assert _close(fresh, committed) == [], "re-run `pixi run gen-ir` and review the diff"


def test_committed_bracket_observed_is_up_to_date():
    """The analysis example's observed data still comes out of the adapter unchanged (the
    inferred relations and the report are checked in the core-only tests)."""
    step = ROOT / "testdata" / "analysis" / "bracket.step"
    committed = json.loads(step.with_suffix(".ir.json").read_text(encoding="utf-8"))
    fresh = read_step(step).to_dict()
    for key in ("schema_version", "provenance", "observed", "discretisation"):
        assert _close(fresh[key], committed[key]) == [], f"{key}: re-run `pixi run gen-analysis`"


def test_read_step_with_shapes(shapes):
    """The shapes come keyed by definition_id, and are the shapes the IR summarises."""
    doc, by_def = read_step_with_shapes(shapes["rig"], None)
    assert doc.to_dict() == read_step(shapes["rig"], None).to_dict()
    assert set(by_def) == set(doc.observed.definitions)
    for def_id, shape in by_def.items():
        assert shape_fingerprint(shape) == doc.observed.definitions[def_id].fingerprint


def test_negative_face_area_is_stored_as_a_magnitude_with_a_warning():
    """A face whose boundary runs against its orientation has a negative signed area in OCCT.
    STEP reading repairs a simple planar one, so the face is built here in memory."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.Geom import Geom_Plane
    from OCP.gp import gp_Pln, gp_Pnt
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopoDS import TopoDS_Face

    from geometric_ir.adapters.occt import _brep, _indexed, _mass_properties, _unsign_face_areas

    clockwise = BRepBuilderAPI_MakePolygon(gp_Pnt(0, 0, 0), gp_Pnt(0, 10, 0), gp_Pnt(10, 10, 0),
                                           gp_Pnt(10, 0, 0), True).Wire()
    face, builder = TopoDS_Face(), BRep_Builder()
    builder.MakeFace(face, Geom_Plane(gp_Pln()), 1e-7)
    builder.Add(face, clockwise)
    mass, brep = _mass_properties(face), _brep(face, _indexed(face, TopAbs_FACE), _indexed(face, TopAbs_EDGE))
    assert brep.faces[0].area_mm2 == pytest.approx(-100) and mass.area_mm2 == pytest.approx(-100)

    warning = _unsign_face_areas("Sliver", mass, brep)
    assert brep.faces[0].area_mm2 == pytest.approx(100) and mass.area_mm2 == pytest.approx(100)
    assert warning.startswith("Sliver: 1 face(s) (f0) had a negative area")
    assert _unsign_face_areas("Sliver", mass, brep) is None  # nothing left to correct


def test_face_areas_are_untouched_when_none_is_negative(shapes):
    from geometric_ir.adapters.occt import _unsign_face_areas

    doc = read_step(shapes["plate"], None)
    d = only_definition(doc)
    before = d.to_dict()
    assert _unsign_face_areas(d.name, d.mass_properties, d.brep) is None
    assert d.to_dict() == before and doc.provenance.warnings == []


def test_label_without_a_name_is_read_as_empty():
    """TDF_Label::FindAttribute crashes the process here (OCP 7.9.3), so a regression ends the test run."""
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document

    from geometric_ir.adapters.occt import _name

    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    named, unnamed = doc.Main().NewChild(), doc.Main().NewChild()
    TDataStd_Name.Set_s(named, TCollection_ExtendedString("Bolt"))
    assert (_name(named), _name(unnamed)) == ("Bolt", "")
