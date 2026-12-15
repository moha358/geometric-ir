"""Rule-level tests of occurrence matching on small hand-built documents.

The revision pairs (test_matching_parity.py) do not exercise every guard of the rules; each
test here breaks one guard's assumption and checks that no occurrence is matched to the wrong
one. Positions are translations in mm; a fingerprint stands for a shape.
"""
import json
import subprocess
import sys

import geometric_ir as g
from geometric_ir.matching import PLACEMENT_TOLERANCE, match_documents, summarise

SHA = "0" * 64


def at(x=0.0, y=0.0, z=0.0):
    return (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1)


def part(name, fp, pos=(0, 0, 0), uuid=None):
    return ("part", name, fp, pos, uuid, [])


def solid(name, fp):
    """Geometry the parent assembly carries itself (ADR 0009): its fingerprint stands for shape and position."""
    return ("solid", name, fp, (0, 0, 0), None, [])


def asm(name, children, pos=(0, 0, 0), uuid=None):
    return ("assembly", name, None, pos, uuid, children)


def doc(*children) -> g.Document:
    """A document whose root assembly holds ``children``. One definition per fingerprint."""
    defs: dict[str, g.PartDefinition] = {}
    counter = iter(range(1000))

    def definition(fp: str) -> str:
        def_id = f"def_{fp}"
        if def_id not in defs:
            defs[def_id] = g.PartDefinition(
                def_id, fp, "", None, g.MassProperties(1, 1, (0, 0, 0), (0, 0, 0), (1, 1, 1)),
                g.TopologyCounts(0, 0, 0, 0, 0), fp.ljust(16, "0"), g.BRep(False))
        return def_id

    def build(spec) -> g.Occurrence:
        kind, name, fp, pos, uuid, kids = spec
        pid = g.PersistentId("ap242_uuid", uuid) if uuid else None
        origin = "assembly_geometry" if kind == "solid" else "component"
        kind = "part" if kind == "solid" else kind
        return g.Occurrence(f"occ_{next(counter)}", name, kind, definition(fp) if kind == "part" else None,
                            at(*pos), None, "", pid, [build(k) for k in kids], origin)

    root = build(asm("Root", list(children)))
    d = g.Document(g.Provenance("t.step", SHA, "STEP", "mm", g.Extractor("test", "0"), []), g.Observed(root, defs))
    return g.Document.from_dict(d.to_dict())  # validated


def by_name(old: g.Document, new: g.Document):
    """(old name@x, status, new name@x, rule) for every non-root decision."""
    names = {}
    for side, d in (("o", old), ("n", new)):
        for o in d.occurrences():
            names[(side, o.occ_id)] = f"{o.name}@{o.transform[12]:g}"
    return sorted((
        (names[("o", x.old)] if x.old else None, x.status, names[("n", x.new)] if x.new else None, x.rule)
        for x in match_documents(old, new) if x.rule != "root"
    ), key=lambda t: tuple("" if v is None else v for v in t))


def test_identical_siblings_are_matched_by_place():
    old = doc(part("Bolt", "a", (1,)), part("Bolt", "a", (2,)), part("Bolt", "a", (3,)))
    new = doc(part("Bolt", "a", (3,)), part("Bolt", "a", (1,)))
    assert by_name(old, new) == [
        ("Bolt@1", "matched", "Bolt@1", "exact"),
        ("Bolt@2", "removed", None, None),  # never shifted onto Bolt@3 by order
        ("Bolt@3", "matched", "Bolt@3", "exact"),
    ]


def test_exact_requires_uniqueness_both_ways():
    """Two old occurrences indistinguishable from one new one: neither may claim it."""
    old = doc(part("Bolt", "a", (1,)), part("Bolt", "a", (1,)))
    new = doc(part("Bolt", "a", (1,)))
    assert [r[1] for r in by_name(old, new)] == ["added", "ambiguous", "ambiguous"]


def test_unique_name_needs_shape_or_place_unchanged():
    old = doc(part("Cover", "a", (0,)))
    assert by_name(old, doc(part("Cover", "b", (0,)))) == [("Cover@0", "matched", "Cover@0", "unique_name")]
    assert by_name(old, doc(part("Cover", "a", (5,)))) == [("Cover@0", "matched", "Cover@5", "unique_name")]
    # both changed: the same name alone is not enough
    assert by_name(old, doc(part("Cover", "b", (5,)))) == [(None, "added", "Cover@5", None),
                                                          ("Cover@0", "ambiguous", None, None)]


def test_reused_label_among_identical_parts_is_not_matched():
    """FreeCAD numbers duplicate labels and continues from the highest suffix in use: deleting the
    last bolt and adding one elsewhere gives the new bolt the deleted bolt's label (ADR 0007)."""
    old = doc(part("Bolt", "b", (15,)), part("Bolt001", "b", (40,)), part("Bolt002", "b", (80,)),
              part("Bolt003", "b", (105,)))
    new = doc(part("Bolt", "b", (15,)), part("Bolt001", "b", (40,)), part("Bolt002", "b", (80,)),
              part("Bolt003", "b", (60,)))
    got = by_name(old, new)
    assert ("Bolt003@105", "matched", "Bolt003@60", "unique_name") not in got
    assert ("Bolt003@105", "ambiguous", None, None) in got and (None, "added", "Bolt003@60", None) in got


def test_moved_member_of_identical_parts_is_held_even_with_a_unique_name():
    """The other side of ADR 0007: a bolt that really moved is held, not matched. Holding is the
    measured cost (over-hold), mis-inheritance is not acceptable."""
    old = doc(part("Bolt", "b", (15,)), part("Bolt001", "b", (40,)))
    new = doc(part("Bolt", "b", (15,)), part("Bolt001", "b", (55,)))
    assert ("Bolt001@40", "ambiguous", None, None) in by_name(old, new)


def test_identical_parts_with_unique_names_still_match_in_place():
    """Shape changed in place, renamed in place, or untouched: placement is the evidence."""
    old = doc(part("Bolt", "b", (15,)), part("Bolt001", "b", (40,)))
    new = doc(part("Bolt", "b", (15,)), part("Bolt001", "c", (40,)))
    assert ("Bolt001@40", "matched", "Bolt001@40", "unique_name") in by_name(old, new)


def test_a_part_with_its_own_shape_may_move_under_a_unique_name():
    """Only identical siblings make a name weak: a unique shape that moves is still matched."""
    old = doc(part("Shaft", "e", (0,)), part("Bolt", "b", (1,)), part("Bolt001", "b", (2,)))
    new = doc(part("Shaft", "e", (9,)), part("Bolt", "b", (1,)), part("Bolt001", "b", (2,)))
    assert ("Shaft@0", "matched", "Shaft@9", "unique_name") in by_name(old, new)


def test_unique_name_requires_the_name_to_be_unique_on_both_sides():
    old = doc(part("Pin", "a", (0,)))
    new = doc(part("Pin", "b", (0,)), part("Pin", "c", (9,)))
    assert [r[1] for r in by_name(old, new)] == ["added", "added", "ambiguous"]


def test_renamed_part():
    old = doc(part("Bracket", "a", (4,)))
    new = doc(part("Bracket-2", "a", (4,)))
    assert by_name(old, new) == [("Bracket@4", "matched", "Bracket-2@4", "renamed")]


def test_renamed_not_used_while_the_old_name_survives():
    """'A' still exists (changed) in the new revision, so the same-bodied 'B' is not taken as A renamed."""
    old = doc(part("A", "d", (1,)))
    new = doc(part("B", "d", (1,)), part("A", "e", (7,)))
    assert ("A@1", "ambiguous", None, None) in by_name(old, new)


def test_renamed_not_used_when_the_new_name_existed_before():
    """'B' existed before, so a part now called 'B' with A's body is not A renamed."""
    old = doc(part("A", "d", (1,)), part("B", "e", (2,)))
    new = doc(part("B", "d", (1,)))
    decisions = by_name(old, new)
    assert all(status != "matched" for _, status, _, _ in decisions)


def test_renamed_requires_uniqueness_both_ways():
    old = doc(part("A", "d", (1,)), part("C", "d", (1,)))
    new = doc(part("B", "d", (1,)))
    assert all(status != "matched" for _, status, _, _ in by_name(old, new))


def test_uuid_takes_precedence_over_every_other_signal():
    old = doc(part("Nut", "a", (0,), uuid="u1"), part("Nut", "a", (5,), uuid="u2"))
    new = doc(part("Nut", "a", (5,), uuid="u1"), part("Nut", "a", (0,), uuid="u2"))  # swapped places
    assert by_name(old, new) == [("Nut@0", "matched", "Nut@5", "uuid"), ("Nut@5", "matched", "Nut@0", "uuid")]


def test_missing_uuid_is_removed_without_fallback():
    old = doc(part("Nut", "a", (0,), uuid="u1"))
    new = doc(part("Nut", "a", (0,), uuid="u9"))  # same name, shape and place, new identity
    assert by_name(old, new) == [(None, "added", "Nut@0", None), ("Nut@0", "removed", None, None)]


def test_duplicate_uuid_in_new_revision_is_ambiguous():
    old = doc(part("Nut", "a", (0,), uuid="u1"))
    new = doc(part("Nut", "a", (0,), uuid="u1"), part("Nut", "a", (3,), uuid="u1"))
    assert ("Nut@0", "ambiguous", None, None) in by_name(old, new)


def test_kinds_never_match_each_other():
    old = doc(part("Unit", "a"))
    new = doc(asm("Unit", [part("Inner", "a")]))
    assert all(status != "matched" for _, status, _, _ in by_name(old, new))


def test_unmatched_assembly_takes_its_subtree_and_added_subtree_is_added():
    old = doc(asm("Sub", [part("P", "a", (1,)), part("Q", "b", (2,))], pos=(10,)))
    new = doc(asm("Sub2", [part("P", "a", (1,))], pos=(20,)))
    decisions = match_documents(old, new)
    assert summarise(decisions) == {"matched": 1, "ambiguous": 0, "removed": 3, "added": 2,
                                    "matched_by_rule": {"root": 1}}
    assert [d.reason for d in decisions if d.status == "removed"][1:] == ["parent occ_1 was removed"] * 2


def test_changes_are_reported_on_matched_occurrences():
    old = doc(part("Cover", "a", (0,)))
    new = doc(part("Cover", "b", (0,)))
    d = [x for x in match_documents(old, new) if x.rule == "unique_name"][0]
    assert d.changes == ["shape_changed"]


def test_placement_tolerance():
    old = doc(part("Pin", "a", (1,)), part("Pin", "a", (2,)))
    near = doc(part("Pin", "a", (1 + PLACEMENT_TOLERANCE / 2,)), part("Pin", "a", (2,)))
    far = doc(part("Pin", "a", (1 + PLACEMENT_TOLERANCE * 2,)), part("Pin", "a", (2,)))
    assert [r[1] for r in by_name(old, near)] == ["matched", "matched"]
    assert ("Pin@1", "ambiguous", None, None) in by_name(old, far)


def test_cli_match(tmp_path):
    a, b = tmp_path / "a.ir.json", tmp_path / "b.ir.json"
    g.dump(doc(part("Cover", "a", (0,)), part("Pin", "c", (3,))), a)
    g.dump(doc(part("Cover", "b", (0,))), b)
    r = subprocess.run([sys.executable, "-m", "geometric_ir", "match", str(a), str(b)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["summary"] == {"matched": 2, "ambiguous": 0, "removed": 1, "added": 0,
                              "matched_by_rule": {"root": 1, "unique_name": 1}}
    assert {"status": "removed", "name": "Pin", "old": "occ_2", "new": None,
            "reason": "no candidate in the new revision"} in out["decisions"]


def test_match_occurrences_on_trees_with_own_ids():
    """A consumer that keeps the previous revision as its own records (cad-to-usd-bridge's part map)
    rebuilds the old tree with its own occ_ids (prim paths) and fingerprints keyed its own way."""
    from geometric_ir.matching import match_occurrences

    old = doc(part("Bolt", "a", (1,)), part("Bolt", "a", (2,)), part("Cover", "c", (5,)))
    new = doc(part("Bolt", "a", (2,)), part("Lid", "c", (5,)))
    paths = {}

    def rebuild(o: g.Occurrence, parent: str) -> g.Occurrence:
        path = f"{parent}/{o.name}_{o.transform[12]:g}"
        paths[path] = o.occ_id
        return g.Occurrence(path, o.name, o.kind, path if o.kind == "part" else None, o.transform, None, "",
                            o.persistent_id, [rebuild(c, path) for c in o.children])

    old_tree = rebuild(old.observed.root, "")
    by_id = {o.occ_id: o for o in old.occurrences()}
    old_fps = {p: old.observed.definitions[by_id[i].definition_id].fingerprint
               for p, i in paths.items() if by_id[i].kind == "part"}
    new_fps = {k: d.fingerprint for k, d in new.observed.definitions.items()}
    got = [(paths.get(x.old, x.old), x.status, x.new, x.rule)
           for x in match_occurrences(old_tree, new.observed.root, old_fps, new_fps)]
    want = [(x.old, x.status, x.new, x.rule) for x in match_documents(old, new)]
    assert got == want
    assert ("/Root_0/Cover_5" in [x.old for x in match_occurrences(old_tree, new.observed.root, old_fps, new_fps)
                                  if x.rule == "renamed"])


# -- geometry an assembly carries itself (ADR 0009) ---------------------------------------------


def test_reused_name_of_an_assembly_solid_is_not_matched():
    """Bolt deleted at one hole and another Bolt added at a second one: the identity placements agree."""
    assert by_name(doc(solid("Bolt", "a")), doc(solid("Bolt", "b"))) == [
        (None, "added", "Bolt@0", None), ("Bolt@0", "ambiguous", None, None)]


def test_unchanged_renamed_and_deleted_assembly_solids():
    old = doc(solid("Cover", "a"), solid("Solid", "b"), solid("Solid", "c"), solid("Plate", "d"))
    new = doc(solid("Solid", "c"), solid("Solid", "b"), solid("Base plate", "d"))
    assert by_name(old, new) == sorted([
        ("Cover@0", "removed", None, None), ("Solid@0", "matched", "Solid@0", "exact"),
        ("Solid@0", "matched", "Solid@0", "exact"), ("Plate@0", "matched", "Base plate@0", "renamed")], key=str)


def test_component_and_assembly_solid_are_never_matched_to_each_other():
    for old, new in ((part("Bolt", "a"), solid("Bolt", "a")), (solid("Bolt", "a"), part("Bolt", "a")),
                     (part("Bolt", "a"), solid("Screw", "a"))):
        assert {d.status for d in match_documents(doc(old), doc(new)) if d.rule != "root"} == {"ambiguous", "added"}
