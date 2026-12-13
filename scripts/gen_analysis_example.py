"""Generate the analysis example: a synthetic bracket with deliberate defects, its IR with inferred
relations and propositions, and the verification report.

    testdata/analysis/bracket.step         CadQuery, synthetic
    testdata/analysis/bracket.ir.json      OCCT adapter + analytic_face_relations + assertions
    testdata/analysis/bracket.report.json  numerical checker

Bracket (mm): base 60 x 40 x 10 (z 0..10) whose +X end face has a 0.5 degree draft; a boss of
diameter 20 up to z = 25, deliberately offset by 0.05 in X from a diameter 10 bore through the
part on the Z axis; two diameter 6 mounting holes at x = -22 and x = +22.

Usage: pixi run gen-analysis
"""
import math
import sys
from pathlib import Path

import cadquery as cq

from geometric_ir import Proposition, Subject, dump
from geometric_ir.adapters.occt import read_step
from geometric_ir.analysis import annotate
from geometric_ir.verification import check_document, dumps_report

OUT = Path(__file__).resolve().parents[1] / "testdata" / "analysis"
DRAFT_RAD = math.radians(0.5)
BOSS_OFFSET_MM = 0.05
ASSUMPTIONS = ["rigid_body", "analytic_surface_exact_as_extracted"]


def make_bracket() -> cq.Workplane:
    top_x = 30 - 10 * math.tan(DRAFT_RAD)
    base = cq.Workplane("XZ").polyline([(-30, 0), (30, 0), (top_x, 10), (-30, 10)]).close().extrude(20, both=True)
    holes = base.faces(">Z").workplane(centerOption="ProjectedOrigin", origin=(0, 0, 0)) \
        .pushPoints([(-22, 0), (22, 0)]).hole(6)
    boss = holes.faces(">Z").workplane(centerOption="ProjectedOrigin", origin=(0, 0, 0)) \
        .center(BOSS_OFFSET_MM, 0).circle(10).extrude(15)
    return boss.faces(">Z").workplane(centerOption="ProjectedOrigin", origin=(0, 0, 0)).hole(10)


def find(definition, label, pred):
    hits = [f for f in definition.brep.faces if pred(f)]
    if len(hits) != 1:
        raise RuntimeError(f"{label}: expected one face, found {len(hits)}")
    return hits[0].face_id


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    step = OUT / "bracket.step"
    cq.exporters.export(make_bracket(), str(step), "STEP")

    doc = read_step(step)
    (d,) = doc.observed.definitions.values()

    def plane(n, z=None):
        return lambda f: (f.surface_type == "plane" and all(abs(a - b) < 1e-9 for a, b in zip(f.parameters["normal"], n))
                          and (z is None or abs(f.parameters["origin_mm"][2] - z) < 1e-9))

    def cyl(r, sense, x=None):
        return lambda f: (f.surface_type == "cylinder" and abs(f.parameters["radius_mm"] - r) < 1e-9
                          and f.parameters["sense"] == sense
                          and (x is None or abs(f.parameters["axis_origin_mm"][0] - x) < 1e-6))

    bottom = find(d, "bottom", plane((0, 0, -1)))
    base_top = find(d, "base top", plane((0, 0, 1), 10))
    boss_top = find(d, "boss top", plane((0, 0, 1), 25))
    end_minus_x = find(d, "-X end", plane((-1, 0, 0)))
    drafted = find(d, "drafted +X end", lambda f: f.surface_type == "plane" and f.parameters["normal"][0] > 0.99
                   and abs(f.parameters["normal"][0] - 1) > 1e-9)
    bore = find(d, "bore", cyl(5, "inward"))
    boss = find(d, "boss", cyl(10, "outward"))
    left_hole = find(d, "left hole", cyl(3, "inward", -22))

    def face(f):
        return Subject(d.def_id, f)

    def prop(pid, predicate, faces, **parameters):
        return Proposition(pid, predicate, [face(f) for f in faces], parameters, list(ASSUMPTIONS))

    doc.assertions = [
        Proposition("closed", "solid_closed", [Subject(d.def_id)], {}, list(ASSUMPTIONS)),
        prop("base_faces_parallel", "faces_parallel", [bottom, base_top], tolerance_rad=1e-6),
        prop("end_faces_parallel", "faces_parallel", [end_minus_x, drafted], tolerance_rad=math.radians(0.1)),
        prop("end_square_to_bottom", "faces_perpendicular", [bottom, end_minus_x], tolerance_rad=1e-6),
        prop("base_thickness", "planar_distance_within", [bottom, base_top],
             target_distance_mm=10.0, tolerance_mm=0.05, angle_tolerance_rad=1e-6),
        prop("overall_height", "planar_distance_within", [bottom, boss_top],
             target_distance_mm=25.0, tolerance_mm=0.01, angle_tolerance_rad=1e-6),
        prop("overall_height_wrong_target", "planar_distance_within", [bottom, boss_top],
             target_distance_mm=24.9, tolerance_mm=0.05, angle_tolerance_rad=1e-6),
        prop("bore_coaxial_with_boss_tight", "axes_coaxial", [bore, boss],
             angle_tolerance_rad=1e-6, distance_tolerance_mm=0.01),
        prop("bore_coaxial_with_boss_loose", "axes_coaxial", [bore, boss],
             angle_tolerance_rad=1e-6, distance_tolerance_mm=0.1),
        prop("mounting_hole_coaxial_with_bore", "axes_coaxial", [left_hole, bore],
             angle_tolerance_rad=1e-6, distance_tolerance_mm=0.01),
        Proposition("base_faces_parallel_proven", "faces_parallel", [face(bottom), face(base_top)],
                    {"tolerance_rad": 1e-6}, list(ASSUMPTIONS), required_evidence="proven"),
        prop("min_wall", "min_wall_thickness_at_least", [bore, left_hole], min_thickness_mm=2.0),
    ]
    annotate(doc)
    ir = OUT / "bracket.ir.json"
    dump(doc, ir)
    import hashlib
    report = check_document(doc, hashlib.sha256(ir.read_bytes()).hexdigest())
    (OUT / "bracket.report.json").write_text(dumps_report(report), encoding="utf-8")
    for r in report.results:
        print(f"{r.verdict:9} {r.evidence_kind:21} {r.proposition_id}")
    print(f"{len(doc.inferred.relations)} inferred relations; wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
