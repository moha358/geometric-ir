# ADR 0003: Epistemic separation (`observed` / `inferred` / `asserted`) and keeping bulk mesh buffers out of JSON

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
Two recurring design mistakes plague CAD intermediate formats:
1. **Conflating facts with guesses and requirements.** STEP files typically lack feature history and design intent. If an extractor infers "these two cylinders form a coaxial bore within `1e-4 mm`" and writes it indistinguishably alongside explicit STEP B-Rep faces, downstream verifiers risk circular reasoning (treating a heuristic inference as ground-truth CAD specification).
2. **Dumping bulk triangle arrays into semantic JSON.** An assembly with tens or hundreds of thousands of triangles produces multi-megabyte JSON files that are slow to parse, noisy to diff, and duplicate what OpenUSD (`.usda`/`.usdc`) or in-memory buffers already store efficiently. Yet dropping mesh metadata completely hides which B-Rep faces failed to triangulate or suffered large chordal/area errors.

## Options considered
1. **Separate `observed`, `discretisation` (provenance metrics only), `inferred`, and `assertions` at the top level of `.ir.json`; pass bulk vertex/normal arrays in memory (or dedicated mesh formats like OpenUSD).**
2. Single unified scene graph mixing B-Rep faces, inferred features, assertions, and inline JSON vertex/index arrays.
3. Binary-only container format (e.g. HDF5 / Protobuf / SQLite) combining semantic metadata and triangle buffers.

## Decision
**Option 1.**
- Top-level `.ir.json` sections strictly distinguish:
  - `observed`: assembly tree, part definitions, mass/topology properties, and exact analytic surface/edge parameters extracted directly from the CAD source.
  - `discretisation`: tessellation settings and per-definition / per-face quality & loss provenance (`triangles`, `missing`, `deflection_mm`, `area_rel_error`), **excluding** raw vertex and normal arrays.
  - `inferred`: derived relations and feature candidates, each carrying its detector identity, version, residual metrics, and tolerance.
  - `assertions`: external propositions / design requirements to be checked ([verification contract](../design/verification-contract.md)).
- When an adapter pipeline needs triangle geometry (e.g. STEP → OCCT → OpenUSD), bulk `MeshBuffer` arrays travel in memory alongside the IR (keyed by `def_id` and `face_id`), or live in the resulting OpenUSD stage.

## Consequences
- `.ir.json` files stay compact, human-inspectable, git-diffable on small test assets, and fast to validate in pure Python.
- Downstream verification tools can enforce strict rules such as only checking `assertions` against `observed` facts rather than `inferred` heuristics.
- If a cross-process disk format for raw mesh patches is ever needed later, an optional binary sidecar can be added via a new ADR without polluting `.ir.json`.

## Verification
- Schema validation tests will verify that `observed` contains no inferred relation fields and that `.ir.json` contains no vertex/normal coordinate buffers while preserving per-face missing-triangulation and area-error metrics.
