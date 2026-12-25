# v0.1 Data Model and Provenance Specification

Status: v0.1 draft specification (2026-12-14).

## 1. Conventions and Canonical Units
To avoid unit-mismatch bugs across consumers while keeping full traceability to the source file:
- **Length:** millimetres (`mm`). Source files in metres, inches, etc. are converted on ingestion, and the original unit declared in the STEP file is recorded in `provenance.source_length_unit`.
- **Angle:** radians (`rad`).
- **Transforms:** 4x4 row-major matrices using the **row-vector convention** (`p' = p * M`, translation in row 3) — matching OpenUSD and `cad-to-usd-bridge` so occurrences map without silent transposition bugs.
- **Colours:** linear RGB `[r, g, b]` in `[0.0, 1.0]`.
- **Vectors and axes:** unit vectors `[x, y, z]` in the part definition's local coordinate frame unless explicitly noted as world-frame.

## 2. Top-Level Document Structure (`schema_version: "0.3"`)
Every `.ir.json` document separates provenance, observed CAD content, inferred relations, and optional assertions into distinct top-level keys ([ADR 0003](../adr/0003-epistemic-separation-and-mesh-boundary.md)):

```json
{
  "schema_version": "0.3",
  "provenance": { ... },
  "observed": {
    "root": { ... },
    "definitions": { ... }
  },
  "discretisation": { ... },
  "inferred": {
    "relations": [ ... ],
    "features": [ ... ]
  },
  "assertions": [ ... ]
}
```

`discretisation`, `inferred`, and `assertions` may be empty or omitted when an adapter only extracts B-Rep structure. Consumers must never treat entries under `inferred` as explicit CAD authoring data.

## 3. Provenance (`provenance`)
Records where the IR came from and what extracted it:
- `source_file`: basename of the input file (no host-specific absolute paths by default).
- `source_sha256`: hex SHA-256 digest of the input file bytes.
- `source_format`: e.g. `"STEP"`.
- `source_length_unit`: unit string detected before normalisation (e.g. `"mm"`, `"m"`, `"in"`, or `"unknown"`).
- `extractor`: `{ "name": "geometric-ir-occt", "version": "...", "kernel": "OCCT 7.x" }`.
- `warnings`: list of structured or human-readable warnings emitted during reading (e.g. duplicate NAUO IDs causing an AP242 UUID to be ignored).

## 4. Observed Assembly and B-Rep Summary (`observed`)

### 4.1 Assembly tree (`Occurrence`)
- `occ_id`: deterministic local identifier within this document (e.g. `"occ_0"`, `"occ_1"`). Not assumed stable across revisions.
- `name`: occurrence name (from STEP `NAUO` name, falling back to product definition name, never raw sequential `NAUO` numeric IDs).
- `kind`: `"assembly"` | `"part"`.
- `origin`: `"component"` (a STEP component occurrence, or the root) | `"assembly_geometry"` (geometry that the parent assembly product carries itself). Each solid of an assembly's own geometry is one part with its own definition, named after the STEP solid, or `Solid` when that has no name. The rest of that geometry is one part called `Geometry`. Such a part has no `persistent_id`, and its `transform` is normally the identity ([ADR 0009](../adr/0009-assembly-level-solids-as-parts.md)).
- `definition_id`: key into `observed.definitions` when `kind == "part"`, else `null`.
- `transform`: 16-element row-major 4x4 matrix relative to parent (`mm`).
- `color`: `[r, g, b]` occurrence-level override or `null`.
- `source_label`: XDE label entry (e.g. `"0:1:1:2"`) for within-run traceability.
- `persistent_id`: explicit persistent identifier from the source CAD file if present (e.g. `{ "scheme": "ap242_uuid", "value": "..." }`), else `null`.
- `children`: list of child `Occurrence` objects (sibling order is preserved from the file for deterministic serialisation, **never** used as identity evidence).

### 4.2 Part definitions (`PartDefinition`)
Each shared STEP product with geometry appears once under `observed.definitions[def_id]`:
- `def_id`: local definition identifier within one read (e.g. `"def_0"`).
- `name`: product name.
- `source_label`: XDE shape label entry.
- `color`: definition-level `[r, g, b]` or `null`.
- `mass_properties`:
  - `volume_mm3`, `area_mm2`
  - `center_of_mass_mm`: `[x, y, z]`
  - `bbox_min_mm`: `[x0, y0, z0]`, `bbox_max_mm`: `[x1, y1, z1]`
- `topology_counts`: `{ "solids": int, "shells": int, "faces": int, "edges": int, "vertices": int }`
- `fingerprint`: 16-char hex digest of rounded global mass/bounding-box/topology properties (compatible with `cad-to-usd-bridge`'s shape fingerprint, used only as one matching signal alongside name and placement).
- `brep` (face and edge IDs are the 0-based indices of the unique faces / edges of the definition's shape, in OCCT's indexed-map order):
  - `is_closed_solid`: boolean (`true` when every shell is closed and orientable as reported by the kernel).
  - `faces`: list of `FaceRecord`:
    - `face_id`: snapshot-local ID (`"f0"`, `"f1"`, …).
    - `surface_type`: `"plane"` | `"cylinder"` | `"cone"` | `"sphere"` | `"torus"` | `"bspline"` | `"other"`.
    - `orientation`: `"forward"` | `"reversed"` | `"internal"` | `"external"`.
    - `area_mm2`: exact B-Rep face area reported by the kernel, as a magnitude. The kernel's integral is signed: a face whose boundary runs against its orientation comes out negative. The adapter stores its absolute value, raises the definition's `area_mm2` to the sum of face magnitudes, and adds a provenance warning naming the faces.
    - `parameters`: type-specific canonical analytic parameters in the definition frame ( Accounting for face orientation where outward normal matters ):
      - `plane`: `{ "origin_mm": [x, y, z], "normal": [nx, ny, nz] }` (`normal` is the outward face normal, i.e. geometric plane normal flipped when `orientation == "reversed"`).
      - `cylinder`: `{ "axis_origin_mm": [x, y, z], "axis_dir": [dx, dy, dz], "radius_mm": r, "sense": "outward" | "inward", "angle_span_rad": s, "axial_min_mm": a, "axial_max_mm": b }` (`inward` indicates a concave cylindrical face such as a bore/hole). The last three are the face's parameter bounds: how far it goes around the axis, and its range along `axis_dir` measured from `axis_origin_mm` (the farthest point, on a slanted or curved end). They appear together or not at all; documents upgraded from `"0.1"` / `"0.2"` do not have them ([ADR 0010](../adr/0010-cylindrical-bore-candidates.md)).
      - `cone`: `{ "apex_mm": [x, y, z], "axis_dir": [dx, dy, dz], "semi_angle_rad": a }`.
      - `sphere`: `{ "center_mm": [x, y, z], "radius_mm": r }`.
      - `torus`: `{ "center_mm": [x, y, z], "axis_dir": [dx, dy, dz], "major_radius_mm": R, "minor_radius_mm": r }`.
      - `bspline` / `other`: `{}` (summary only in v0.1).
  - `edges`: list of `EdgeRecord`:
    - `edge_id`: snapshot-local ID (`"e0"`, `"e1"`, …).
    - `curve_type`: `"line"` | `"circle"` | `"ellipse"` | `"bspline"` | `"other"`.
    - `length_mm`: arc length.
    - `adjacent_faces`: list of incident `face_id`s (forming the face-adjacency multigraph).
    - `is_seam`: boolean (e.g. periodic seam edge on a full cylinder).

## 5. Discretisation Provenance (`discretisation`)
When tessellation is run, `discretisation` records settings and per-face approximation quality **without** dumping raw vertex/normal buffers into the JSON ([ADR 0003](../adr/0003-epistemic-separation-and-mesh-boundary.md)):
- `settings`: `{ "linear_deflection_mm": float, "angular_deflection_rad": float }`.
- `definitions[def_id]`:
  - `triangles_total`: int
  - `faces_total`: int
  - `faces_missing`: int
  - `max_deflection_mm`: float
  - `area_brep_mm2`: float
  - `area_mesh_mm2`: float
  - `area_rel_error`: float | null
  - `face_patches`: list of `{ "face_id": "f0", "triangles": int, "deflection_mm": float | null, "missing": bool }`, one per B-Rep face of the definition (`deflection_mm` is `null` exactly when `missing` is `true`, and a missing face has `triangles: 0`)

In-memory mesh buffers (`MeshBuffer` keyed by `def_id` and `face_id` triangle ranges) are passed directly in Python when piping `OCCT Adapter -> USD Writer` in a single process.

## 6. Inferred Relations and Features (`inferred`)
Computed over `observed` data by named, versioned detectors with explicit tolerances:
- `relations`: entries such as:
  - `kind`: `"parallel_faces"` | `"perpendicular_faces"` | `"coaxial_faces"` | `"coplanar_faces"`
  - `definition_id`: `def_id` (or occurrence-qualified pair for assembly-level checks)
  - `subjects`: `["f0", "f3"]`
  - `metrics`: e.g. `{ "angle_error_rad": 0.0, "signed_distance_mm": 12.0 }`
  - `tolerance`: `{ "angle_rad": 1e-6, "distance_mm": 1e-4 }`
  - `detector`: `{ "name": "analytic_face_relations", "version": "0.1" }`

  Implemented in `geometric_ir.analysis` (`geometric-ir analyse`). Planes are compared by normals: `coplanar_faces` when parallel and on the same plane, else `parallel_faces` (opposite normals included, `normal_dot` tells them apart), else `perpendicular_faces`. Axial faces (cylinder, cone, torus) are `coaxial_faces` when their axes are parallel and each axis point lies on the other axis. Metrics: `angle_error_rad` always; `signed_distance_mm` (along the first face's normal) and `normal_dot` for parallel / coplanar; `axis_distance_mm` for coaxial. Default tolerance `{ "angle_rad": 1e-6, "distance_mm": 1e-4 }`. Faces are treated as their underlying surfaces; trims are not considered ([ADR 0006](../adr/0006-relations-propositions-and-numerical-checker.md)).
- `features`: candidate engineering features, always marked as candidates rather than authored CAD features. One kind is defined ([ADR 0010](../adr/0010-cylindrical-bore-candidates.md)):
  - `kind`: `"cylindrical_bore_candidate"`
  - `definition_id`, `faces`: the `inward` cylindrical faces that together go once around the axis
  - `parameters`: `axis_origin_mm`, `axis_dir`, `radius_mm`, `axial_min_mm`, `axial_max_mm` (definition frame)
  - `tolerance`: `{ "angle_rad": 1e-6, "distance_mm": 1e-4 }`; `detector`: `{ "name": "cylindrical_bores", "version": "0.1" }`

  Implemented in `geometric_ir.bores` and written by `geometric-ir analyse`. `geometric-ir bores FILE` runs the same detector on `observed`, places the candidates of every part occurrence in the root frame and groups them by common axis.

## 6a. Assertions (`assertions`)
Propositions as defined in the [verification contract](verification-contract.md) §2: `proposition_id`, `predicate`, `subjects` (`{ "definition_id": ..., "face_id": ... }`, face optional), `parameters`, `assumptions`, optional `required_evidence`. Verification reports are separate documents, never stored in the IR.

## 7. Cross-Revision Occurrence Matching on IR
Matching an old IR document (`rev_a.ir.json`, or a saved part-map projection) against a new IR document (`rev_b.ir.json`) runs in pure Python per matched parent assembly, in strict evidence order:
1. **`uuid`**: 1:1 match on `persistent_id` (`ap242_uuid`). When the new revision carries UUIDs, a missing old UUID is immediately classified `removed` without falling back to weaker signals.
2. **`exact`**: same kind, name, `fingerprint`, and local `transform` (within `1e-4 mm`), unique both ways.
3. **`unique_name`**: name appears once among old siblings and once among new siblings, and at least one of `fingerprint` or `transform` is unchanged. Among identical parts (a `fingerprint` shared by two or more part siblings on either side) the `transform` must be unchanged: CAD systems number duplicate labels and may reuse a deleted part's label ([ADR 0007](../adr/0007-unique-names-among-identical-parts.md)).
4. **`renamed`**: parts only; same `fingerprint` and `transform`, unique both ways, and neither the old nor new name survives among siblings.

Occurrences of different `origin` are never matched to each other. Rule 3 is not used for `"assembly_geometry"`: its `transform` is not read from the file as a placement, so an unchanged one says nothing. A solid of an assembly whose shape or position changed is therefore held ([ADR 0009](../adr/0009-assembly-level-solids-as-parts.md)).

Unmatched old occurrences with surviving same-name or same-fingerprint candidates are classified `ambiguous`; those without candidates are `removed`. Sibling order is never consulted.

Implemented in `geometric_ir.matching` (`geometric-ir match OLD NEW`). The two roots are always matched (rule `root`); descendants of an `ambiguous` or `removed` occurrence are `removed` with it, and unmatched new occurrences and their descendants are `added`. Placement is compared entry by entry on the 16 transform values within `1e-4`. Matched occurrences report `changes` (`renamed`, `moved`, `shape_changed`). Each occurrence of either document appears in exactly one decision. Siblings with identical signals are told apart by object identity, never by position.

**Parity.** On the nine synthetic revision pairs of cad-to-usd-bridge, every decision (status, rule, changes, and which occurrence is matched to which) is identical to cad-to-usd-bridge's, and the edit-retention metrics computed from the decisions equal its published results: 0 mis-inherited, 46/47 maintained, 13/13 with explicit IDs, 8 held (7 correct, 1 over-hold) ([testdata](../../testdata/README.md)). The rule of ADR 0007 (v0.1.2) changes none of these decisions; it differs from cad-to-usd-bridge's own matching up to its v0.2 only on cases outside the nine pairs.

**Consumers that keep their own records.** `match_occurrences(old_root, new_root, old_fingerprints, new_fingerprints)` runs the same matching on two occurrence trees, with each part's fingerprint looked up by its `definition_id`. `match_documents` is this function applied to two documents. cad-to-usd-bridge rebuilds its previous import from its part map, using prim paths as `occ_id`. It reads the new revision with `geometric_ir.adapters.occt.read_step_with_shapes`, which returns the document together with each definition's OCCT shape, for meshing. The shapes are not part of the IR and are never serialised. It also writes the document of every import next to its USD. It links prims to `occ_id` / `definition_id`, and each mesh triangle to its face index (`face_id` `f<i>`), so verification results on the document can be located in the USD. These ids belong to one read and are not stable across revisions ([cad-to-usd-bridge ADR 0010](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0010-link-usd-to-geometric-ir.md)).

## 8. Validation
`geometric_ir.validate` implements this specification ([ADR 0005](../adr/0005-schema-validation.md)); the structural part is also published as JSON Schema in `src/geometric_ir/schema/ir-0.3.schema.json`. Version `"0.1"` documents (no `origin`) and `"0.2"` documents (no cylinder extent) are still read and are written back as `"0.3"`; in a `"0.1"` document every occurrence becomes a `"component"`. A synthetic example document is in [`examples/fixture.ir.json`](../../examples/fixture.ir.json).

**Structure** (validator and JSON Schema): types, required fields, and enums as listed above; no unknown fields at any level; numbers finite; `source_file` is a base name; `source_sha256` is 64 lower-case hex digits and `fingerprint` 16; colours within `[0, 1]`; `transform` has 16 numbers; areas, lengths, counts, and deflections are non-negative; radii and tessellation settings are positive; `semi_angle_rad` lies in `(0, π/2)`; `angle_span_rad` lies in `(0, 2π]`; each `surface_type` has exactly its listed `parameters` (none for `bspline` / `other`).

**Consistency** (validator only):
- `occ_id` is unique in the document; `def_id` equals its key in `observed.definitions`.
- `origin: "assembly_geometry"` is used only on parts without a `persistent_id`.
- A `part` occurrence refers to an existing definition and has no children; an `assembly` occurrence has `definition_id: null`. Every definition is used by at least one occurrence.
- `face_id` and `edge_id` are unique within their definition; `adjacent_faces` refer to faces of the same definition.
- `normal` and `axis_dir` have unit length within `1e-9`.
- `bbox_min_mm` does not exceed `bbox_max_mm` in any axis.
- `topology_counts.faces` / `.edges` equal the number of `brep.faces` / `brep.edges` records.
- `inferred.relations` name an existing definition and two different faces of it; `assertions` have unique `proposition_id`s and subjects that name existing definitions and faces.
- `inferred.features` name an existing definition and distinct faces of it.
- `axial_min_mm` does not exceed `axial_max_mm`.
- `discretisation.definitions` keys are existing definitions; `face_patches` cover each face of the definition exactly once; `faces_total`, `faces_missing`, and `triangles_total` equal the corresponding counts and sum over `face_patches`.

Reading rejects duplicate JSON object keys and `NaN` / `Infinity`. Writing validates first.
