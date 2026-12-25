# Scope

Status: decided 2026-12-14, amended 2026-12-15 ([ADR 0008](adr/0008-move-hole-candidates-to-v0.2.md)). Changes require an ADR.

## What this project is for
Providing a small, machine-readable intermediate representation (`geometric-ir`) that preserves **element correspondence, approximation provenance, and epistemic provenance (`observed` vs. `inferred` vs. `asserted`)** between CAD B-Rep files (STEP via OCCT XDE), OpenUSD scenes, and downstream geometric or engineering checkers.

It is an **auxiliary semantic layer**, not a replacement for STEP AP242, OCCT XDE, or OpenUSD ([existing representations](research/existing-representations.md)).

## Use cases
| # | Situation | Gap in single-purpose formats | What `geometric-ir` provides |
|---|---|---|---|
| U1 | Converting CAD to OpenUSD and re-importing design revisions | USD stores tessellated meshes and scene prims, losing B-Rep summaries and occurrence matching signals unless stored in ad-hoc sidecars | A structured occurrence/definition IR and evidence-based revision diff independent of any specific DCC |
| U2 | Auditing tessellation quality and missing geometry | Mesh formats record triangles, not which B-Rep face failed to triangulate or deviated from exact surface area | Per-definition and per-face discretisation provenance (`faces_missing`, `max_deflection_mm`, `area_rel_error`) |
| U3 | Extracting geometric features and relations (holes, coaxial axes, parallel faces) | STEP files exported from CAD rarely include feature history; inferred relations get mixed up with explicit CAD facts | Separate `observed` B-Rep analytic parameters and `inferred` relation records tagged with detector and tolerance |
| U4 | Running lightweight geometric checks or AI/ML evaluations without a CAD kernel | Loading `OCP` or `usd-core` in every downstream verifier or benchmark runner is heavy and brittle | Pure-Python core model and JSON schema readable anywhere ([ADR 0001](adr/0001-core-dependency-boundary-and-distribution.md)) |
| U5 | Checking engineering or geometric requirements across different solvers | Solvers emit incompatible pass/fail logs without distinguishing numerical heuristics from formal proofs | An experimental minimal proposition & verification report contract with explicit evidence tiers ([verification contract](design/verification-contract.md)) |

## In scope (v0.1)
- Versioned JSON schema (`schema_version: "0.3"`) and pure-Python data classes (`geometric_ir`).
- Source provenance: input filename, SHA-256 digest, original length unit, kernel/adapter version, read warnings.
- Assembly hierarchy (`Occurrence`) and shared shapes (`PartDefinition`) with canonical units (`mm`, `rad`, linear RGB, row-vector 4x4 matrices) and AP242 occurrence UUIDs when present.
- Observed B-Rep topology and analytic summaries per part definition: solid/shell/face/edge/vertex counts, closedness flags, analytic surface types (`plane`, `cylinder`, `cone`, `sphere`, `torus`, `bspline`, `other`) with canonical parameters, face orientations, and face-adjacency edges.
- Per-face and per-definition tessellation provenance without embedding bulk triangle vertex arrays in JSON ([ADR 0003](adr/0003-epistemic-separation-and-mesh-boundary.md)).
- Inferred geometric relations (`parallel_faces`, `perpendicular_faces`, `coaxial_faces`, `coplanar_faces`) kept strictly separate from observed records. Feature candidates were moved to v0.2 ([ADR 0008](adr/0008-move-hole-candidates-to-v0.2.md)); cylindrical bore candidates are the first ([ADR 0010](adr/0010-cylindrical-bore-candidates.md)).
- Occurrence-level revision matching across two IR documents (preserving zero mis-inheritance).
- Experimental minimal contract for geometric propositions and verification reports (`experimental`, non-stable in v0.1).

## Out of scope
| Item | Why |
|---|---|
| Replacing STEP, OCCT, or OpenUSD | Each solves exchange, B-Rep kernel operations, or scene composition far better than a new format could |
| Exact NURBS trim curves, knot vectors, and full B-Rep reconstruction from JSON | `geometric-ir` is not a lossless CAD archive; keep the source STEP file for exact B-Rep kernel operations |
| Embedding bulk mesh vertex/normal arrays in `.ir.json` | Bloats JSON and slows validation; pass bulk mesh buffers in memory or in OpenUSD ([ADR 0003](adr/0003-epistemic-separation-and-mesh-boundary.md)) |
| Persistent naming of faces and edges across CAD revisions (Topological Naming Problem) | Unsolved in general for STEP imports without CAD history; face/edge IDs are scoped to a single read snapshot, while cross-revision identity is at **part occurrence** granularity |
| CAD formats other than STEP in v0.1 | Focus; STEP is open and well-supported by OCCT XDE |
| Full theorem prover or FEM solver implementations | Belong in dedicated verification projects; v0.1 defines only the minimal proposition/report interface |
| Binary, Docker, or wheel redistribution of OCCT, OCP, or OpenUSD | Source + `pixi.lock` only ([ADR 0001](adr/0001-core-dependency-boundary-and-distribution.md)) |
| Windows support | Not yet tested in CI; not claimed |
