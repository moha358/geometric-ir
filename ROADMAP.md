# Roadmap

Milestones are defined by completion criteria, not dates. Scope and non-goals: [docs/scope.md](docs/scope.md).

## Current: v0.1 — Core IR, OCCT adapter, and dual-consumer verification
**Design complete (2026-12-14):**
- Scope, positioning against existing formats, and limitations ([docs/scope.md](docs/scope.md), [docs/research/existing-representations.md](docs/research/existing-representations.md), [docs/known-limitations.md](docs/known-limitations.md)).
- v0.1 IR data model and provenance schema ([docs/design/data-model.md](docs/design/data-model.md)).
- Experimental minimal contract for geometric propositions and verification reports ([docs/design/verification-contract.md](docs/design/verification-contract.md)).
- Architecture decisions on dependency boundaries, licensing, epistemic separation, and staged integration ([docs/adr/](docs/adr/README.md)).

**Implementation progress (2026-12-14):** package skeleton, locked `core` (no `OCP`/`pxr`) and `default` (OCCT + OpenUSD) pixi environments, core dependency-boundary tests, adapter smoke test, and CI workflow. Pure-Python data model, strict `.ir.json` reading/writing, schema validation and published JSON Schema ([ADR 0005](docs/adr/0005-schema-validation.md)): criterion 1 is met locally on `osx-arm64`. OCCT adapter and IR occurrence matching with decision-level parity against cad-to-usd-bridge on its nine synthetic pairs: criteria 2 and 3 are met locally on `osx-arm64` (the missing-triangulation path of criterion 2 is exercised only by the validator and the hand-written example: no synthetic shape fails to triangulate yet). Independent relation analyser and experimental numerical checker with evidence-typed reports, on IR only ([ADR 0006](docs/adr/0006-relations-propositions-and-numerical-checker.md)): criterion 4 is met locally on `osx-arm64`. CI runs the core-only and adapter test suites on `linux-64`, `linux-aarch64` and `osx-arm64` and passes on all three (criterion 5), so criteria 1–4 also hold on every supported platform. All five criteria are met; released as `v0.1.0` on 2026-12-15 (source release only, not published to PyPI).

**Implementation criteria for v0.1 completion:**
1. Pure-Python `geometric_ir` core package reads, writes, and schema-validates `.ir.json` files without `OCP` or `usd-core` installed.
2. OCCT adapter extracts assembly hierarchy, part definitions, B-Rep topology and analytic surface summaries, AP242 occurrence UUIDs, and per-face tessellation provenance (including missing faces and approximation errors).
3. Occurrence-level revision matching runs directly on IR documents and reproduces zero mis-inheritance and identical retention metrics on the [cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) synthetic revision pairs.
4. At least one independent geometric/topological analyser consumes the same IR (without calling OCCT) to infer candidate relations (e.g. parallel/coaxial faces) and emit an evidence-typed check report.
5. CI passes on supported platforms (`linux-64`, `linux-aarch64`, `osx-arm64`) using synthetic, self-made test assets.

## Next: v0.2 — Downstream bridge migration and richer relation extraction
- **Done (2026-12-15):** `cad-to-usd-bridge` uses `geometric-ir` (pinned to `v0.1.1`) for STEP ingestion, provenance reporting, and occurrence matching. Its tests and edit-retention evaluation are unchanged, and on all nine synthetic pairs its decisions, part maps, and USD output are identical to before ([ADR 0004](docs/adr/0004-staged-integration-with-cad-to-usd-bridge.md); cad-to-usd-bridge [ADR 0008](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0008-read-and-match-through-geometric-ir.md), merged in [#1](https://github.com/moha358/cad-to-usd-bridge/pull/1)). geometric-ir v0.1.1 added `match_occurrences` and `read_step_with_shapes` for it; the bridge now pins v0.1.3 ([its ADR 0011](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0011-solids-written-directly-in-an-assembly.md)).
- **Done (2026-12-15):** USD ↔ IR correspondence. cad-to-usd-bridge writes the IR document of every import next to its USD.
  - The IR's discretisation describes the USD meshes, because geometric-ir meshes them with the converter's settings.
  - The USD links to the IR: occurrence prims carry their `occ_id`, prototypes their `definition_id`, and each triangle the index of its B-Rep face.
  - `cad2usd locate` maps the results of `geometric-ir check` to prims and triangles ([its ADR 0010](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0010-link-usd-to-geometric-ir.md), [#3](https://github.com/moha358/cad-to-usd-bridge/pull/3)).
- Evaluate real-CAD exported STEP revision pairs (with and without AP242 persistent UUIDs). Started with FreeCAD 26.3: six revision pairs, generated in cad-to-usd-bridge and evaluated in its CI. They showed that a CAD system can reuse a deleted part's label among identical parts, which matching rule 3 now holds instead of matching ([ADR 0007](docs/adr/0007-unique-names-among-identical-parts.md), v0.1.2). FreeCAD writes no AP242 occurrence UUIDs. A first commercial export pair (Onshape, part deletions only, evaluated locally because it is not redistributable) showed that an assembly can carry its main parts as solids of its own; these are now read as parts ([ADR 0009](docs/adr/0009-assembly-level-solids-as-parts.md), v0.1.3). Commercial pairs with moved, edited or replaced parts, or with AP242 UUIDs, are still missing.
- **Done (unreleased):** cylindrical bore candidates, with `geometric-ir bores` as their consumer ([ADR 0010](docs/adr/0010-cylindrical-bore-candidates.md)); synthetic shapes only.
- Further inferred B-Rep feature candidates (countersinks, planar mating faces) and graph export helpers.

## Later
- Pluggable verification backends consuming the verification contract (interval/numerical bounds, SMT, and formal proof witnesses where appropriate).
- Synthetic benchmark problem adapters consuming and validating against `geometric-ir`.

## Not planned
- Replacing STEP AP242, OCCT XDE, or OpenUSD as a general-purpose 3D storage or rendering format.
- Persistent naming of B-Rep faces and edges across arbitrary CAD topology edits (Topological Naming Problem).
- Embedding heavy native dependencies (`OCP`, `usd-core`) in the core IR package.
- Binary, Docker, or wheel redistribution of OCCT, OCP, or OpenUSD ([ADR 0001](docs/adr/0001-core-dependency-boundary-and-distribution.md)).
