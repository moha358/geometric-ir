# ADR 0010: Cylindrical bore candidates, and the face extents they need

- Status: Accepted (2026-12-25)
- Date: 2026-12-25

## Context
[ADR 0008](0008-move-hole-candidates-to-v0.2.md) moved hole candidates to v0.2: `inferred.features` is to be defined together with a detector and a consumer.

The question behind it is practical: before a hole is moved, which holes in other parts are on the same axis? Coaxiality does not show that a designer requires it, so the answer is a list of candidates to check, never a constraint.

A cylindrical face with `sense: "inward"` is not yet a hole. A slot end or a concave fillet is inward too, and one hole can be several faces. The IR (schema 0.2) records the axis, radius and sense of a cylinder, but not how far around the axis the face goes, or where along the axis it lies. Without these, a consumer cannot tell a full turn from a partial one, or two holes through opposite walls from one long hole.

## Options considered
1. **Topology only, no schema change.** Call a group of inward faces full when it has no straight edge on its boundary. A partial face bounded only by curves passes this test, and there is still no position along the axis.
2. **Record the extent of cylindrical faces under `observed`, and detect in the pure-Python core.** The schema changes.
3. **Detect in the OCCT adapter**, with access to the kernel. It could also classify through and blind holes. Detection could then not be repeated on an IR document, which is what the relation analyser does.

## Decision
**Option 2.**

**Observed (`schema_version` `"0.3"`)**
- `cylinder` parameters get `angle_span_rad`, `axial_min_mm` and `axial_max_mm`, from the face's parameter bounds in OCCT. The axial values are measured from `axis_origin_mm` along `axis_dir`.
- They are bounds: on a face with a slanted or curved end, the range reaches the farthest point of that end.
- The three appear together or not at all. The OCCT adapter always writes them. Documents of versions `"0.1"` and `"0.2"` stay readable and do not have them.

**Detector `cylindrical_bores` 0.1 (core, no kernel)**, per part definition:
1. Take the `inward` cylindrical faces that have an extent.
2. Group faces that have the same axis line and radius (within the tolerance) and share a `line` edge. These are side-by-side pieces of one surface.
3. Keep a group only if its `angle_span_rad` values add up to 2π.
4. Join kept groups that have the same axis and radius and share an edge: pieces stacked along the axis.
5. The axial range is the union of the faces' ranges, after expressing them all from one origin and direction. `axis_dir` can be opposite between faces.

**Feature item** (`inferred.features[]`)

```json
{
  "kind": "cylindrical_bore_candidate",
  "definition_id": "def_0",
  "faces": ["f6"],
  "parameters": {
    "axis_origin_mm": [0.0, 0.0, 5.0], "axis_dir": [0.0, 0.0, -1.0], "radius_mm": 5.0,
    "axial_min_mm": 0.0, "axial_max_mm": 10.0
  },
  "tolerance": { "angle_rad": 1e-6, "distance_mm": 1e-4 },
  "detector": { "name": "cylindrical_bores", "version": "0.1" }
}
```

The validator and the published JSON Schema check this structure and its references. `kind` has this one value for now.

`geometric-ir analyse` writes the candidates into `inferred.features`.

**Consumer: `geometric-ir bores FILE`** runs the detector on `observed`, so it does not depend on what `inferred` holds.
- Places every candidate of every part occurrence in the root frame, using the occurrence transforms.
- Groups candidates whose axes coincide, and lists for each its occurrence, radius, range along the common axis and face IDs.
- Reports how many inward cylindrical faces had no extent, so an old document does not read as "no holes".
- Writes a report only. Nothing is added to `assertions`, and the checker still reads `observed` only ([ADR 0006](0006-relations-propositions-and-numerical-checker.md)).

## Consequences
- The schema changes. Readers of 0.1.3 and earlier reject `"0.3"` documents. cad-to-usd-bridge is unaffected until it pins a release with this change; matching and fingerprints do not use the new fields.
- `inferred.features` items are no longer free-form objects, so a document with other contents there stops validating. No module of this project produces any.
- "Bore" means a full inward cylinder. It includes the inside of a tube and a round pocket.
- Not detected: a bore interrupted along its whole length (a keyway or a slit), and a hole stored as a B-spline surface.
- Not classified: through or blind holes, counterbores, countersinks, threads. Coaxial bores of different radii are separate candidates.
- A full-turn face with windows, such as a bore crossed by another hole, is still one candidate.

## Verification (tests and research the decision rests on)
**Checked so far** (2026-12-25, a throwaway script on CadQuery shapes written to STEP and read back, not part of the test suite): the parameter bounds give 360° and the expected range for through, blind and cross holes; 180° for each end of a slot and for each half of a split bore; and the farthest point for a hole leaving through a slanted face. The two cross holes on opposite sides had opposite `axis_dir`.

**Automated tests** (synthetic shapes): through, blind, crossed, split around and along the axis, slot, concave fillet, boss, two holes through opposite walls and counterbore; a partial face bounded only by a spline is not reported (its span, 132.8°, matched the analytic value); coaxial bores of rotated and translated occurrences are grouped and a parallel offset one is not (`tests/test_bores_occt.py`). The detector and the consumer also run core-only on committed documents (`tests/test_bores.py`). A plate with 1,024 holes took about 1 s to detect and 1.7 s to group (one run, Apple M2 Pro).

**Not checked:** the tightness of bounds on spline-bounded faces beyond that one case, and any real CAD export.
