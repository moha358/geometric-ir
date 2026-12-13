# AGENTS.md — guide for contributors and coding agents

## What this project is
A lightweight intermediate representation (`geometric-ir`) that records **correspondence, semantic inferences,
and conversion provenance** between CAD B-Rep models (STEP / OCCT XDE), scene descriptions (OpenUSD), and
geometric/engineering verification tools. It does **not** replace STEP, OCCT, or OpenUSD.
Read [README.md](README.md), [docs/scope.md](docs/scope.md) and [docs/adr/](docs/adr/README.md) first.

## Architectural invariants
- **Pure-Python core.** The core IR data model, JSON serialisation, schema validation, occurrence matching,
  and verification report contract must not import `OCP` (OCCT) or `pxr` (OpenUSD). Native kernels belong strictly
  in optional adapter modules ([ADR 0001](docs/adr/0001-core-dependency-boundary-and-distribution.md)).
- **Epistemic separation.** Never mix `observed` facts (read directly from the CAD kernel), `inferred` relations
  or feature candidates (computed with tolerances), and `asserted` propositions/requirements
  ([ADR 0003](docs/adr/0003-epistemic-separation-and-mesh-boundary.md)).
- **No bulk mesh buffers in JSON.** JSON IR documents store B-Rep topology/analytic summaries and per-face
  discretisation provenance (triangle counts, missing faces, deflection, area error), not raw vertex/normal arrays
  ([ADR 0003](docs/adr/0003-epistemic-separation-and-mesh-boundary.md)).
- **Zero mis-inheritance on revision matching.** Occurrence matching across revisions must never use sibling order
  as identity evidence, and must preserve zero mis-inheritance and full parity with
  [cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) ([ADR 0004](docs/adr/0004-staged-integration-with-cad-to-usd-bridge.md)).
- **No grand upfront schema.** Only add fields that at least one real producer and one real consumer in tests use.

## Rules
- Decisions that change schema structure, dependency boundaries, or matching behaviour require an ADR in
  `docs/adr/` (copy `0000-template.md`).
- Test assets must be synthetic and self-made only. No customer data, no third-party CAD models.
- Do not overstate: write "not yet implemented" or "untested" for anything not backed by an automated check.
  Never label numerical checks or plain solver `sat`/`unsat` outputs as `proven` without a checkable proof
  ([docs/design/verification-contract.md](docs/design/verification-contract.md)).
- Keep changes scoped to the task; avoid unrelated refactoring.
- Documentation is in English (`README.ja.md` provides a concise Japanese summary).
