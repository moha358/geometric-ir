"""Schema validation: the hand-written validator and the published JSON Schema (ADR 0005).

Each case breaks the valid example in one way and names the JSON Pointer where the validator
must report it. ``structure`` cases must also be rejected by the JSON Schema; ``consistency``
cases are rules JSON Schema cannot express, so the schema accepts them and only
``geometric_ir.validate`` catches them. Running both on every case keeps the two in step.
"""
import json
import math

import jsonschema
import pytest

import geometric_ir as g

SCHEMA = json.loads(g.json_schema_path().read_text(encoding="utf-8"))
jsonschema.Draft202012Validator.check_schema(SCHEMA)
SCHEMA_VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def _parts(pointer: str) -> list[str | int]:
    out: list[str | int] = []
    for raw in pointer.split("/")[1:]:
        p = raw.replace("~1", "/").replace("~0", "~")
        out.append(int(p) if p.isdigit() else p)
    return out


def at(doc, pointer):
    for p in _parts(pointer):
        doc = doc[p]
    return doc


def set_(pointer, value):
    def mutate(doc):
        *head, last = _parts(pointer)
        parent = doc
        for p in head:
            parent = parent[p]
        parent[last] = value
    return mutate


def delete(pointer):
    def mutate(doc):
        *head, last = _parts(pointer)
        parent = doc
        for p in head:
            parent = parent[p]
        del parent[last]
    return mutate


def apply(*mutations):
    def mutate(doc):
        for m in mutations:
            m(doc)
    return mutate


ROOT = "/observed/root"
OCC2 = f"{ROOT}/children/1"
DEF0 = "/observed/definitions/def_0"
DEF1 = "/observed/definitions/def_1"
DISC1 = "/discretisation/definitions/def_1"

# (id, mutation, pointer the validator must report, layer)
CASES = [
    # -- cylinder extent and bore candidates (ADR 0010) --
    ("zero angle span", set_(f"{DEF1}/brep/faces/6/parameters/angle_span_rad", 0), f"{DEF1}/brep/faces/6/parameters/angle_span_rad", "structure"),
    ("angle span over a full turn", set_(f"{DEF1}/brep/faces/6/parameters/angle_span_rad", 7.0), f"{DEF1}/brep/faces/6/parameters/angle_span_rad", "structure"),
    ("extent partly given", delete(f"{DEF1}/brep/faces/6/parameters/axial_max_mm"), f"{DEF1}/brep/faces/6/parameters", "structure"),
    ("axial range reversed", set_(f"{DEF1}/brep/faces/6/parameters/axial_min_mm", 11), f"{DEF1}/brep/faces/6/parameters/axial_min_mm", "consistency"),
    ("unknown feature kind", set_("/inferred/features/0/kind", "hole"), "/inferred/features/0/kind", "structure"),
    ("feature without faces", set_("/inferred/features/0/faces", []), "/inferred/features/0/faces", "structure"),
    ("feature of an unknown face", set_("/inferred/features/0/faces", ["f99"]), "/inferred/features/0/faces/0", "consistency"),
    ("feature of an unknown definition", set_("/inferred/features/0/definition_id", "def_9"), "/inferred/features/0/definition_id", "consistency"),
    ("feature without detector", delete("/inferred/features/0/detector"), "/inferred/features/0", "structure"),
    # -- top level and provenance --
    ("schema_version", set_("/schema_version", "1.0"), "/schema_version", "structure"),
    ("missing provenance", delete("/provenance"), "", "structure"),
    ("unknown top-level section", set_("/meshes", {}), "/meshes", "structure"),
    ("source_file is a path", set_("/provenance/source_file", "/home/user/model.step"),
     "/provenance/source_file", "structure"),
    ("sha256 upper case", lambda d: d["provenance"].update(source_sha256=d["provenance"]["source_sha256"].upper()),
     "/provenance/source_sha256", "structure"),
    ("warning is a number", set_("/provenance/warnings/0", 3), "/provenance/warnings/0", "structure"),
    ("extractor without version", delete("/provenance/extractor/version"), "/provenance/extractor", "structure"),
    # -- assembly tree --
    ("bad kind", set_(f"{OCC2}/kind", "component"), f"{OCC2}/kind", "structure"),
    ("transform has 12 values", set_(f"{OCC2}/transform", [0] * 12), f"{OCC2}/transform", "structure"),
    ("colour out of range", set_(f"{OCC2}/color", [1.2, 0, 0]), f"{OCC2}/color/0", "structure"),
    ("boolean is not a number", set_(f"{OCC2}/transform/0", True), f"{OCC2}/transform/0", "structure"),
    ("persistent_id without value", set_(f"{OCC2}/persistent_id", {"scheme": "ap242_uuid"}),
     f"{OCC2}/persistent_id", "structure"),
    ("duplicate occ_id", set_(f"{OCC2}/occ_id", "occ_1"), f"{OCC2}/occ_id", "consistency"),
    ("unknown definition", set_(f"{OCC2}/definition_id", "def_9"), f"{OCC2}/definition_id", "consistency"),
    ("part without definition", set_(f"{OCC2}/definition_id", None), f"{OCC2}/definition_id", "consistency"),
    ("assembly with definition", set_(f"{ROOT}/definition_id", "def_0"), f"{ROOT}/definition_id", "consistency"),
    ("unknown origin", set_(f"{OCC2}/origin", "body"), f"{OCC2}/origin", "structure"),
    ("missing origin", delete(f"{OCC2}/origin"), OCC2, "structure"),
    ("own geometry on an assembly", set_(f"{ROOT}/origin", "assembly_geometry"), f"{ROOT}/origin", "consistency"),
    ("own geometry with an identifier", apply(
        set_(f"{OCC2}/origin", "assembly_geometry"),
        set_(f"{OCC2}/persistent_id", {"scheme": "ap242_uuid", "value": "x"})), f"{OCC2}/persistent_id", "consistency"),
    ("part with children", lambda d: at(d, OCC2)["children"].append(json.loads(json.dumps(at(d, f"{ROOT}/children/2")))
                                                                     | {"occ_id": "occ_9"}),
     f"{OCC2}/children", "consistency"),
    ("unused definition", set_(f"{ROOT}/children/0/definition_id", "def_0"), DEF1, "consistency"),
    # -- part definitions --
    ("def_id differs from key", set_(f"{DEF0}/def_id", "def_7"), f"{DEF0}/def_id", "consistency"),
    ("fingerprint length", set_(f"{DEF0}/fingerprint", "abc"), f"{DEF0}/fingerprint", "structure"),
    ("negative face count", set_(f"{DEF0}/topology_counts/faces", -1), f"{DEF0}/topology_counts/faces", "structure"),
    ("face count disagrees with brep", set_(f"{DEF0}/topology_counts/faces", 7),
     f"{DEF0}/topology_counts/faces", "consistency"),
    ("edge count disagrees with brep", set_(f"{DEF0}/topology_counts/edges", 11),
     f"{DEF0}/topology_counts/edges", "consistency"),
    ("bbox min above max", set_(f"{DEF0}/mass_properties/bbox_min_mm", [6, -10, -15]),
     f"{DEF0}/mass_properties/bbox_min_mm", "consistency"),
    ("negative area", set_(f"{DEF0}/mass_properties/area_mm2", -1), f"{DEF0}/mass_properties/area_mm2", "structure"),
    # -- B-Rep faces and edges --
    ("unknown surface type", set_(f"{DEF0}/brep/faces/0/surface_type", "nurbs"),
     f"{DEF0}/brep/faces/0/surface_type", "structure"),
    ("plane missing normal", delete(f"{DEF0}/brep/faces/0/parameters/normal"),
     f"{DEF0}/brep/faces/0/parameters", "structure"),
    ("plane given cylinder parameter", set_(f"{DEF0}/brep/faces/0/parameters/radius_mm", 3),
     f"{DEF0}/brep/faces/0/parameters/radius_mm", "structure"),
    ("cylinder with zero radius", set_(f"{DEF1}/brep/faces/6/parameters/radius_mm", 0),
     f"{DEF1}/brep/faces/6/parameters/radius_mm", "structure"),
    ("cylinder sense", set_(f"{DEF1}/brep/faces/6/parameters/sense", "concave"),
     f"{DEF1}/brep/faces/6/parameters/sense", "structure"),
    ("bspline carries parameters", set_(f"{DEF1}/brep/faces/6/surface_type", "bspline"),
     f"{DEF1}/brep/faces/6/parameters/axis_origin_mm", "structure"),
    ("normal not unit length", set_(f"{DEF0}/brep/faces/0/parameters/normal", [-2, 0, 0]),
     f"{DEF0}/brep/faces/0/parameters/normal", "consistency"),
    ("bad orientation", set_(f"{DEF0}/brep/faces/0/orientation", "flipped"),
     f"{DEF0}/brep/faces/0/orientation", "structure"),
    ("duplicate face_id", set_(f"{DEF0}/brep/faces/1/face_id", "f0"), f"{DEF0}/brep/faces/1/face_id", "consistency"),
    ("duplicate edge_id", set_(f"{DEF0}/brep/edges/1/edge_id", "e0"), f"{DEF0}/brep/edges/1/edge_id", "consistency"),
    ("edge refers to unknown face", set_(f"{DEF0}/brep/edges/0/adjacent_faces/0", "f99"),
     f"{DEF0}/brep/edges/0/adjacent_faces/0", "consistency"),
    ("bad curve type", set_(f"{DEF0}/brep/edges/0/curve_type", "arc"), f"{DEF0}/brep/edges/0/curve_type", "structure"),
    # -- ADR 0003: nothing inferred in `observed`, no mesh buffers anywhere --
    ("relations inside observed", set_("/observed/relations", []), "/observed/relations", "structure"),
    ("feature tag on a face", set_(f"{DEF1}/brep/faces/6/feature", "bore"), f"{DEF1}/brep/faces/6/feature", "structure"),
    ("vertex buffer in a definition", set_(f"{DEF0}/vertices", [[0, 0, 0]]), f"{DEF0}/vertices", "structure"),
    ("normal buffer in a face patch", set_(f"{DISC1}/face_patches/0/normals", [[0, 0, 1]]),
     f"{DISC1}/face_patches/0/normals", "structure"),
    ("index buffer in discretisation", set_(f"{DISC1}/indices", [0, 1, 2]), f"{DISC1}/indices", "structure"),
    # -- discretisation provenance --
    ("zero linear deflection", set_("/discretisation/settings/linear_deflection_mm", 0),
     "/discretisation/settings/linear_deflection_mm", "structure"),
    ("discretised unknown definition", lambda d: d["discretisation"]["definitions"].update(
        def_9=d["discretisation"]["definitions"]["def_0"]), "/discretisation/definitions/def_9", "consistency"),
    ("triangles_total disagrees", set_(f"{DISC1}/triangles_total", 111), f"{DISC1}/triangles_total", "consistency"),
    ("faces_missing disagrees", set_(f"{DISC1}/faces_missing", 0), f"{DISC1}/faces_missing", "consistency"),
    ("faces_total disagrees", set_(f"{DISC1}/faces_total", 8), f"{DISC1}/faces_total", "consistency"),
    ("patch for unknown face", set_(f"{DISC1}/face_patches/0/face_id", "f99"),
     f"{DISC1}/face_patches/0/face_id", "consistency"),
    ("duplicate patch", set_(f"{DISC1}/face_patches/0/face_id", "f2"), f"{DISC1}/face_patches/2/face_id", "consistency"),
    ("patches miss a face", apply(lambda d: at(d, DISC1)["face_patches"].pop(),
                                  set_(f"{DISC1}/faces_total", 6), set_(f"{DISC1}/triangles_total", 48)),
     f"{DISC1}/face_patches", "consistency"),
    ("missing face with triangles", set_(f"{DISC1}/face_patches/1/triangles", 4),
     f"{DISC1}/face_patches/1/triangles", "consistency"),
    ("missing face with deflection", set_(f"{DISC1}/face_patches/1/deflection_mm", 0.0),
     f"{DISC1}/face_patches/1/deflection_mm", "consistency"),
    ("triangulated face without deflection", set_(f"{DISC1}/face_patches/0/deflection_mm", None),
     f"{DISC1}/face_patches/0/deflection_mm", "consistency"),
    ("negative area error", set_(f"{DISC1}/area_rel_error", -0.1), f"{DISC1}/area_rel_error", "structure"),
    # -- inferred relations --
    ("relation kind", set_("/inferred/relations/0/kind", "skew_faces"), "/inferred/relations/0/kind", "structure"),
    ("relation with one subject", set_("/inferred/relations/0/subjects", ["f0"]),
     "/inferred/relations/0/subjects", "structure"),
    ("relation metric not a number", set_("/inferred/relations/0/metrics/angle_error_rad", "0"),
     "/inferred/relations/0/metrics/angle_error_rad", "structure"),
    ("negative tolerance", set_("/inferred/relations/0/tolerance/angle_rad", -1),
     "/inferred/relations/0/tolerance/angle_rad", "structure"),
    ("relation without detector", delete("/inferred/relations/0/detector"), "/inferred/relations/0", "structure"),
    ("relation as CAD fact", set_("/inferred/relations/0/authored", True), "/inferred/relations/0/authored",
     "structure"),
    ("relation to unknown face", set_("/inferred/relations/0/subjects/1", "f99"),
     "/inferred/relations/0/subjects/1", "consistency"),
    ("relation of a face with itself", set_("/inferred/relations/0/subjects/1", "f0"),
     "/inferred/relations/0/subjects", "consistency"),
    ("relation in unknown definition", set_("/inferred/relations/0/definition_id", "def_9"),
     "/inferred/relations/0/definition_id", "consistency"),
    # -- assertions (propositions) --
    ("proposition without predicate", delete("/assertions/0/predicate"), "/assertions/0", "structure"),
    ("proposition without subjects", set_("/assertions/0/subjects", []), "/assertions/0/subjects", "structure"),
    ("unknown evidence tier", set_("/assertions/0/required_evidence", "formal"),
     "/assertions/0/required_evidence", "structure"),
    ("assumption not a string", set_("/assertions/0/assumptions/0", 1), "/assertions/0/assumptions/0", "structure"),
    ("proposition carries a verdict", set_("/assertions/0/verdict", "holds"), "/assertions/0/verdict", "structure"),
    ("duplicate proposition_id", set_("/assertions/1/proposition_id", "block_ends_parallel"),
     "/assertions/1/proposition_id", "consistency"),
    ("proposition on unknown face", set_("/assertions/0/subjects/0/face_id", "f99"),
     "/assertions/0/subjects/0/face_id", "consistency"),
    ("proposition on unknown definition", set_("/assertions/0/subjects/0/definition_id", "def_9"),
     "/assertions/0/subjects/0/definition_id", "consistency"),
    # -- inferred / assertions containers --
    ("unknown inferred section", set_("/inferred", {"guesses": []}), "/inferred/guesses", "structure"),
    ("relation is not an object", set_("/inferred", {"relations": ["f0 || f1"]}), "/inferred/relations/0", "structure"),
    ("assertions not a list", set_("/assertions", {}), "/assertions", "structure"),
]


def test_example_is_valid_for_both(example):
    assert g.validate(example) == []
    assert list(SCHEMA_VALIDATOR.iter_errors(example)) == []


@pytest.mark.parametrize("name,mutate,pointer,layer", CASES, ids=[c[0] for c in CASES])
def test_invalid_document(example, name, mutate, pointer, layer):
    mutate(example)
    issues = g.validate(example)
    assert pointer in {i.path for i in issues}, f"expected an issue at {pointer!r}, got {[str(i) for i in issues]}"
    schema_errors = list(SCHEMA_VALIDATOR.iter_errors(example))
    if layer == "structure":
        assert schema_errors, "the JSON Schema should reject this structural error too"
    else:
        assert not schema_errors, f"JSON Schema rejects a consistency-only case: {schema_errors[0].message}"


def test_integral_float_is_not_an_integer(example):
    """Known, deliberate difference: JSON Schema counts 2.0 as an integer, the validator does not,
    so that integer fields always read back as Python ints."""
    example["discretisation"]["definitions"]["def_0"]["face_patches"][0]["triangles"] = 2.0
    assert [i.path for i in g.validate(example)] == ["/discretisation/definitions/def_0/face_patches/0/triangles"]
    assert list(SCHEMA_VALIDATOR.iter_errors(example)) == []


def test_unit_vector_tolerance(example):
    normal = f"{DEF0}/brep/faces/0/parameters/normal"
    set_(normal, [-(1 + 1e-12), 0, 0])(example)
    assert g.validate(example) == []
    set_(normal, [-(1 + 1e-6), 0, 0])(example)
    assert [i.path for i in g.validate(example)] == [normal]


def test_non_finite_number_in_memory(example):
    example["observed"]["definitions"]["def_0"]["mass_properties"]["volume_mm3"] = math.inf
    assert [str(i) for i in g.validate(example)] == [f"{DEF0}/mass_properties/volume_mm3: must be finite"]


def test_minimal_document_without_definitions_or_discretisation(example):
    doc = {
        "schema_version": "0.3",
        "provenance": example["provenance"],
        "observed": {"root": {**example["observed"]["root"], "children": []}, "definitions": {}},
    }
    assert g.validate(doc) == []
    assert list(SCHEMA_VALIDATOR.iter_errors(doc)) == []


def test_non_object_document():
    assert [str(i) for i in g.validate([])] == ["/: expected object, got array"]
    with pytest.raises(g.ValidationError, match="1 schema issue"):
        g.check([])


EXTENT = ("angle_span_rad", "axial_min_mm", "axial_max_mm")


def _without_extent(doc, version):
    """``doc`` as an older version could hold it: no cylinder extent, no bore candidates."""
    doc = json.loads(json.dumps(doc))
    doc["schema_version"] = version
    for d in doc["observed"]["definitions"].values():
        for f in d["brep"]["faces"]:
            for k in EXTENT:
                f["parameters"].pop(k, None)
    doc["inferred"].pop("features", None)
    return doc


def _as_0_1(doc):
    def strip(occ):
        del occ["origin"]
        for c in occ["children"]:
            strip(c)
    doc = _without_extent(doc, "0.1")
    strip(doc["observed"]["root"])
    return doc


def test_version_0_1_is_read_and_upgraded(example):
    """0.1 had no origin: every occurrence came from a component."""
    old = _as_0_1(example)
    assert g.validate(old) == []
    assert g.Document.from_dict(old).to_dict() == g.Document.from_dict(_without_extent(example, "0.3")).to_dict()


def test_version_0_2_is_read_without_extent(example):
    old = _without_extent(example, "0.2")
    assert g.validate(old) == []
    assert g.Document.from_dict(old).to_dict()["schema_version"] == "0.3"


def test_extent_is_an_unknown_field_in_version_0_2(example):
    old = _without_extent(example, "0.2")
    old["observed"]["definitions"]["def_1"]["brep"]["faces"][6]["parameters"]["angle_span_rad"] = 1.0
    assert [i.path for i in g.validate(old)] == [f"{DEF1}/brep/faces/6/parameters/angle_span_rad"]


def test_origin_is_an_unknown_field_in_version_0_1(example):
    old = _as_0_1(example)
    old["observed"]["root"]["origin"] = "component"
    assert [i.path for i in g.validate(old)] == ["/observed/root/origin"]
