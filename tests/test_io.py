import json
import math

import pytest

import geometric_ir as g
from conftest import EXAMPLE


def test_example_round_trips_byte_for_byte(example_text):
    doc = g.loads(example_text)
    assert g.dumps(doc) == example_text


def test_dict_round_trip(example):
    assert g.Document.from_dict(example).to_dict() == example


def test_file_round_trip(tmp_path):
    doc = g.load(EXAMPLE)
    out = tmp_path / "copy.ir.json"
    g.dump(doc, out)
    assert g.load(out) == doc


def test_model_access():
    doc = g.load(EXAMPLE)
    occs = list(doc.occurrences())
    assert [o.occ_id for o in occs] == ["occ_0", "occ_1", "occ_2", "occ_3"]
    parts = [o for o in occs if o.kind == "part"]
    assert {o.definition_id for o in parts} == {"def_0", "def_1"}
    hole = doc.observed.definitions["def_1"].brep.face("f6")
    assert hole.surface_type == "cylinder" and hole.parameters["sense"] == "inward"
    assert hole.parameters["axis_dir"] == (0, 0, 1)
    assert occs[2].transform[12:15] == (12, 0, 25)  # translation in row 3 (row-vector convention)
    assert doc.discretisation.definitions["def_1"].faces_missing == 1


def test_optional_sections_are_omitted_and_kept(example):
    del example["discretisation"]
    doc = g.Document.from_dict(example)
    assert doc.discretisation is None and "discretisation" not in doc.to_dict()

    example["inferred"] = {"relations": [], "features": []}
    example["assertions"] = []
    assert g.Document.from_dict(example).to_dict() == example


def test_non_ascii_names_are_written_as_utf8(example):
    example["observed"]["root"]["name"] = "治具"
    text = g.dumps(g.Document.from_dict(example))
    assert '"name": "治具"' in text
    assert g.loads(text).observed.root.name == "治具"


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_non_standard_constants_are_rejected(example_text, constant):
    text = example_text.replace('"volume_mm3": 6000', f'"volume_mm3": {constant}', 1)
    assert text != example_text
    with pytest.raises(g.IRFormatError, match="non-standard"):
        g.loads(text)


def test_duplicate_keys_are_rejected(example_text):
    text = example_text.replace('"name": "Fixture",', '"name": "Fixture",\n      "name": "Other",', 1)
    with pytest.raises(g.IRFormatError, match="duplicate key 'name'"):
        g.loads(text)


def test_invalid_json_is_rejected():
    with pytest.raises(g.IRFormatError, match="invalid JSON"):
        g.loads("{")


def test_loading_an_invalid_document_raises_validation_error(example):
    example["schema_version"] = "9.9"
    with pytest.raises(g.ValidationError) as e:
        g.loads(json.dumps(example))
    assert [i.path for i in e.value.issues] == ["/schema_version"]


def test_writer_refuses_invalid_documents():
    doc = g.load(EXAMPLE)
    doc.observed.definitions["def_0"].mass_properties.volume_mm3 = math.nan
    with pytest.raises(g.ValidationError):
        g.dumps(doc)
    doc = g.load(EXAMPLE)
    doc.observed.root.children[1].definition_id = "def_9"
    with pytest.raises(g.ValidationError, match="unknown definition"):
        g.dumps(doc)
