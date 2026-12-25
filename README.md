# geometric-ir

A lightweight intermediate representation for **correspondence, provenance, and geometric assertions** across CAD B-Rep (STEP / OCCT), OpenUSD, and engineering verification tools.
[日本語の概要](README.ja.md)

> Status: **v0.1.3 (experimental)** — scope, data-model specifications, and architecture decision records (ADRs 0001–0009) are in place, together with the pure-Python data model, strict JSON reading/writing, schema validation (with a published JSON Schema), and the core-only / adapter environments. It also has an OCCT adapter (STEP → `.ir.json`) and occurrence matching between revisions, whose decisions are identical to cad-to-usd-bridge's on its nine synthetic revision pairs, and which holds rather than guesses when a CAD system reuses a deleted part's label among identical parts ([ADR 0007](docs/adr/0007-unique-names-among-identical-parts.md)). An independent analyser infers face relations (parallel, perpendicular, coplanar, coaxial) from the IR alone, and an experimental numerical checker evaluates propositions into evidence-typed verification reports. [cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) reads and matches through geometric-ir. It writes the IR document next to every USD it produces and links each prim and triangle to it, so a check made on the IR can be traced to USD prims and triangles (`cad2usd locate`, [its ADR 0010](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0010-link-usd-to-geometric-ir.md)). Solids that an assembly carries itself are read as parts ([ADR 0009](docs/adr/0009-assembly-level-solids-as-parts.md), `schema_version` 0.2). On the main branch, not yet released: cylindrical faces record their extent (`schema_version` 0.3), and full inward cylinders are inferred as bore candidates, listed across parts by `geometric-ir bores` ([ADR 0010](docs/adr/0010-cylindrical-bore-candidates.md)). Other feature candidates, and interval / SMT / formal-proof backends, are not implemented. See [ROADMAP.md](ROADMAP.md) and [known limitations](docs/known-limitations.md).

## Motivation
Industrial workflows pass 3D models across fundamentally different representations:
- **STEP AP242** for CAD exchange,
- **OCCT XDE** for in-memory B-Rep topology and assembly hierarchy,
- **OpenUSD** for DCC visualisation, digital twins, and physical simulation,
- **Solvers and checkers** for geometric and engineering verification.

Each conversion drops or approximates information: exact analytic surfaces become triangle patches, CAD units and tolerances are normalised, and occurrence IDs may or may not survive revisions. Downstream tools also add inferred relations (coaxial holes, parallel faces) or design requirements that were never explicit in the STEP file.

`geometric-ir` does **not** try to replace STEP, OCCT, or OpenUSD with another universal 3D format. Instead, it acts as an **auxiliary semantic and provenance layer** that records:
1. **What was observed** in the CAD source (assembly occurrences, part definitions, B-Rep topology graph, exact analytic surface/curve parameters, units, persistent IDs).
2. **What was lost or approximated** during discretisation (per-face tessellation counts, missing triangulations, max chordal deflection, B-Rep vs. mesh area error).
3. **What was inferred** by algorithms (candidate features and geometric relations, tagged with the detector and tolerance used).
4. **What is asserted and verified** (a minimal, solver-agnostic contract for geometric propositions and evidence-typed verification reports).

## Architecture

```mermaid
flowchart LR
    S["STEP AP203 / 214 / 242"] --> OA["OCCT Adapter (optional: OCP)"]
    OA --> IR["geometric-ir Core (pure Python / JSON)"]
    IR --> M["Revision Diff & Occurrence Matching"]
    IR --> A["Geometric & Topological Analysis"]
    IR <--> UA["USD Bridge Consumer (cad-to-usd-bridge): prims and triangles carry IR ids"]
    IR --> V["Verification Report Contract (experimental)"]
```

### Design principles
- **Epistemic separation ([ADR 0003](docs/adr/0003-epistemic-separation-and-mesh-boundary.md)):** Observed CAD data, inferred relations, and external requirements live in distinct sections of the IR and are never conflated.
- **Pure-Python core ([ADR 0001](docs/adr/0001-core-dependency-boundary-and-distribution.md)):** Reading, writing, validating, diffing, and analysing `.ir.json` documents requires no native CAD or USD libraries. Heavy bindings (`OCP`, `usd-core`) live strictly in optional adapters.
- **Provenance without bulk geometry bloat ([ADR 0003](docs/adr/0003-epistemic-separation-and-mesh-boundary.md)):** JSON IR documents keep B-Rep summaries and per-face approximation metrics while excluding raw triangle vertex/normal buffers.
- **Extracted from working consumers ([ADR 0004](docs/adr/0004-staged-integration-with-cad-to-usd-bridge.md)):** Rather than designing a speculative ontology upfront, the v0.1 schema is extracted directly from [cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) and paired with an independent geometric analyser.

## Planned Scope (v0.1)
- Versioned JSON schema (`schema_version: "0.3"`) and pure-Python data model ([docs/design/data-model.md](docs/design/data-model.md)).
- OCCT XDE adapter extracting assembly occurrences, part definitions, B-Rep face/edge summaries, and per-face tessellation provenance.
- Occurrence-level revision matching operating directly on two IR documents (preserving zero mis-inheritance across design revisions).
- Independent geometric/topological consumer operating on the same IR without re-invoking OCCT.
- Experimental minimal contract for geometric propositions and evidence-typed verification reports ([docs/design/verification-contract.md](docs/design/verification-contract.md)).

## Development
Environments are managed with [pixi](https://pixi.sh) and locked in `pixi.lock` (`linux-64`, `linux-aarch64`, `osx-arm64`):

```bash
pixi run -e core test   # pure-Python core only: no OCP, no pxr (ADR 0001)
pixi run -e core geometric-ir validate examples/fixture.ir.json
pixi run smoke          # default environment: OCCT (OCP via cadquery) + OpenUSD (usd-core)
pixi run test

# STEP -> IR (needs the default environment), then match two revisions (core only)
pixi run python -m geometric_ir.adapters.occt testdata/pairs/gearbox/revA.step -o out/revA.ir.json
pixi run -e core geometric-ir match testdata/pairs/gearbox/revA.ir.json testdata/pairs/gearbox/revB.ir.json

# Infer face relations and check the propositions of the synthetic bracket (core only; exit 1: some fail)
pixi run -e core geometric-ir analyse testdata/analysis/bracket.ir.json -o out/bracket.ir.json
pixi run -e core geometric-ir check testdata/analysis/bracket.ir.json -o out/bracket.report.json
```

## Roadmap
[ROADMAP.md](ROADMAP.md) · scope and non-goals: [docs/scope.md](docs/scope.md)

## Docs
Index: [docs/README.md](docs/README.md)

## License
Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)). Optional third-party dependencies (OCCT, OCP, CadQuery, OpenUSD) are installed via [pixi](https://pixi.sh) and are not redistributed; see [ADR 0001](docs/adr/0001-core-dependency-boundary-and-distribution.md) and [ADR 0002](docs/adr/0002-code-license.md).
