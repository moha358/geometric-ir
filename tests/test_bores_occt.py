"""Bore candidates on synthetic CadQuery shapes written to STEP and read back. Skipped without OCP."""
import pytest

pytest.importorskip("OCP")
cq = pytest.importorskip("cadquery")

from geometric_ir.adapters.occt import read_step  # noqa: E402
from geometric_ir.bores import coaxial_groups, infer_bores  # noqa: E402


def box():
    return cq.Workplane().box(40, 30, 10)


def drilled(diameter=10, depth=None):
    return box().faces(">Z").workplane().hole(diameter, depth)


def read(shape, tmp_path):
    path = tmp_path / "s.step"
    cq.exporters.export(shape, str(path), "STEP")
    return read_step(path)


def bores(shape, tmp_path):
    """(radius, axial length, number of faces) of every candidate."""
    return sorted((round(b.parameters["radius_mm"], 6),
                   round(b.parameters["axial_max_mm"] - b.parameters["axial_min_mm"], 6), len(b.faces))
                  for b in infer_bores(read(shape, tmp_path)))


def split(shape, plane):
    """``shape`` cut in two by a coordinate plane and fused again without merging the faces."""
    halves = [shape.intersect(cq.Workplane(plane).rect(200, 200).extrude(d), clean=False) for d in (100, -100)]
    return halves[0].union(halves[1], clean=False)


CASES = {
    "through": (lambda: drilled(), [(5, 10, 1)]),
    "blind": (lambda: drilled(depth=4), [(5, 4, 1)]),
    "split around the axis": (lambda: split(drilled(), "XZ"), [(5, 10, 2)]),
    "split along the axis": (lambda: split(drilled(), "XY"), [(5, 10, 2)]),
    "slot": (lambda: box().faces(">Z").workplane().slot2D(20, 8).cutThruAll(), []),
    "concave fillet": (lambda: box().cut(cq.Workplane().box(20, 30, 5).translate((10, 0, 2.5))).faces(">Z[-2]")
                       .edges("<X").fillet(2), []),
    "boss": (lambda: box().faces(">Z").workplane().circle(5).extrude(5), []),
    "opposite walls": (lambda: cq.Workplane().box(40, 30, 30).cut(cq.Workplane().box(30, 40, 20))
                       .cut(cq.Workplane().circle(3).extrude(30, both=True)), [(3, 5, 1), (3, 5, 1)]),
    "counterbore": (lambda: box().faces(">Z").workplane().cboreHole(6, 10, 4), [(3, 6, 1), (5, 4, 1)]),
}


@pytest.mark.parametrize("case", CASES)
def test_synthetic_shapes(case, tmp_path):
    make, expected = CASES[case]
    assert bores(make(), tmp_path) == expected


def test_crossed_holes(tmp_path):
    """A bore crossed by another has windows but still goes once around."""
    shape = drilled(8).cut(cq.Workplane("YZ").circle(2).extrude(30, both=True))
    assert [(r, n) for r, _, n in bores(shape, tmp_path)] == [(2, 1), (2, 1), (4, 1)]


def test_partial_face_with_curved_boundary_is_not_a_bore(tmp_path):
    """A hole cylinder grazing a round bar leaves a face bounded only by a spline."""
    bar = cq.Workplane("YZ").circle(10).extrude(20, both=True)
    shape = bar.cut(cq.Workplane("XY", origin=(0, 12, -20)).circle(5).extrude(40))
    doc = read(shape, tmp_path)
    (d,) = doc.observed.definitions.values()
    inward = [f for f in d.brep.faces if f.surface_type == "cylinder" and f.parameters["sense"] == "inward"]
    assert inward and all(e.curve_type != "line" for e in d.brep.edges
                          if {f.face_id for f in inward} & set(e.adjacent_faces))
    assert infer_bores(doc) == []


def test_coaxial_bores_across_placed_parts(tmp_path):
    assy = cq.Assembly(name="Rig")
    plate = drilled(6)
    assy.add(plate, name="Lower", loc=cq.Location((0, 0, 0)))
    assy.add(plate, name="Upper", loc=cq.Location((0, 0, 25), (1, 0, 0), 180))  # flipped: axis reversed
    assy.add(plate, name="Side", loc=cq.Location((0.5, 0, 50)))  # parallel, 0.5 mm off
    path = tmp_path / "rig.step"
    assy.export(str(path))
    groups = coaxial_groups(read_step(path))
    assert [sorted(b["name"] for b in g["bores"]) for g in groups] == [["Lower", "Upper"], ["Side"]]
    spans = sorted((round(b["axial_min_mm"], 6), round(b["axial_max_mm"], 6)) for b in groups[0]["bores"])
    assert spans[1][0] - spans[0][1] == pytest.approx(15)  # the gap between the two plates
