"""Geometry that an assembly carries itself is read as parts (ADR 0009), on synthetic STEP files."""
import pytest

pytest.importorskip("OCP")
cq = pytest.importorskip("cadquery")

from assembly_solids import write  # noqa: E402

from geometric_ir.adapters.occt import read_step, read_step_with_shapes  # noqa: E402
from geometric_ir.matching import match_documents  # noqa: E402


def box(x, size=10.0):
    return cq.Workplane().box(size, size, size).translate((x, 0, 0))


BOLT = cq.Workplane().cylinder(10, 2)


def parts(doc):
    return [(o.name, o.origin) for o in doc.occurrences() if o.kind == "part"]


def test_each_solid_of_the_root_is_a_part(tmp_path):
    face = cq.Face.makePlane(5, 5, (0, 50, 0))
    path = write(tmp_path / "a.step", [("Bolt", BOLT, (0, 0, 40))],
                 [("Cover", box(0)), ("", box(30, 8)), ("Cover", box(60, 6))], [face], color=(1, 0, 0))
    doc, shapes = read_step_with_shapes(path)
    assert parts(doc) == [("Bolt", "component"), ("Cover", "assembly_geometry"), ("Solid", "assembly_geometry"),
                          ("Cover", "assembly_geometry"), ("Geometry", "assembly_geometry")]
    own = [doc.observed.definitions[o.definition_id] for o in doc.occurrences() if o.origin == "assembly_geometry"]
    assert [d.mass_properties.volume_mm3 for d in own] == pytest.approx([1000, 512, 216, 0], abs=1e-6)
    assert [d.mass_properties.center_of_mass_mm[0] for d in own[:3]] == pytest.approx([0, 30, 60], abs=1e-6)
    assert own[3].mass_properties.area_mm2 == pytest.approx(25)
    assert [d.color for d in own] == [pytest.approx((1, 0, 0)), None, None, None]
    assert set(shapes) == set(doc.observed.definitions) == set(doc.discretisation.definitions)
    assert doc.provenance.warnings == ["Root: the assembly carries geometry of its own, read as 3 solid(s) "
                                       "and one part for the geometry that is not a solid"]


def test_subassembly_with_its_own_solids(tmp_path):
    doc = read_step(write(tmp_path / "a.step", [("Bolt", BOLT, (0, 0, 40))], [("Cover", box(0))], owner="Sub"), None)
    (sub,) = doc.observed.root.children
    assert (sub.name, sub.kind) == ("Sub", "assembly")
    assert [(c.name, c.origin) for c in sub.children] == [("Bolt", "component"), ("Cover", "assembly_geometry")]


def test_product_with_several_solids_stays_one_part(tmp_path):
    two = cq.Workplane(cq.Compound.makeCompound([box(0).val(), box(30).val()]))
    doc = read_step(write(tmp_path / "a.step", [("Pair", two, (0, 0, 0))], []), None)
    assert parts(doc) == [("Pair", "component")]
    assert doc.provenance.warnings == []


def test_revision_of_an_assembly_with_its_own_solids(tmp_path):
    """Deleted, edited, renamed, reused, unnamed and unchanged solids, and a component that becomes a solid.
    All but two solids change their place in the file."""
    old = write(tmp_path / "old.step", [("Nut", box(0, 3), (0, 0, 40)), ("Screw", box(0, 4), (0, 0, 60))], [
        ("Deleted", box(0)), ("Edited", box(20)), ("Old name", box(40)), ("Reused", box(60)),
        ("", box(80)), ("", box(100)), ("Same", box(120))])
    new = write(tmp_path / "new.step", [("Nut", box(0, 3), (0, 0, 40))], [
        ("Same", box(120)), ("", box(100)), ("", box(80)), ("Reused", box(200)), ("New name", box(40)),
        ("Edited", box(20, 11)), ("Screw", box(0, 4).translate((0, 0, 60)))])
    a, b = read_step(old, None), read_step(new, None)
    names = {o.occ_id: o.name for o in a.occurrences()}

    def x(doc, occ_id):
        occ = next(o for o in doc.occurrences() if o.occ_id == occ_id)
        return round(doc.observed.definitions[occ.definition_id].mass_properties.center_of_mass_mm[0])

    decisions = [d for d in match_documents(a, b) if d.rule != "root"]
    assert sorted((names[d.old], d.name, d.rule) for d in decisions if d.status == "matched") == [
        ("Nut", "Nut", "exact"), ("Old name", "New name", "renamed"), ("Same", "Same", "exact"),
        ("Solid", "Solid", "exact"), ("Solid", "Solid", "exact")]
    assert all(x(a, d.old) == x(b, d.new) for d in decisions if d.status == "matched")
    assert {d.name: d.status for d in decisions if d.status in ("removed", "ambiguous")} == {
        "Deleted": "removed", "Edited": "ambiguous", "Reused": "ambiguous", "Screw": "ambiguous"}
    assert sorted(d.name for d in decisions if d.status == "added") == ["Edited", "Reused", "Screw"]
