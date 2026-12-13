# ADR 0004: Staged integration with `cad-to-usd-bridge`

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
[cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) (v0.2) is already public, reproducible via anonymous `git clone` + `pixi install --locked`, and passing CI across `linux-64`, `linux-aarch64`, and `osx-arm64` with zero mis-inherited edits across all synthetic revision pairs.

Ultimately, `cad-to-usd-bridge` should consume `geometric-ir` so that STEP ingestion, provenance reporting, and cross-revision occurrence matching are shared with geometric analysis and verification tools rather than duplicated. However, wiring `cad-to-usd-bridge` `main` to an unpublished local path (`../geometric-ir`) during early IR development would break external clones and CI on `cad-to-usd-bridge`.

## Options considered
1. **Staged integration:** Develop and verify `geometric-ir` v0.1 standalone first (proving both an independent geometric analyser and full parity on the revision-matching benchmark), publish/tag `geometric-ir` v0.1, and only then migrate `cad-to-usd-bridge` onto the pinned release.
2. Immediate coupling: Edit `cad-to-usd-bridge` immediately to import from `../geometric-ir` during v0.1 prototyping.
3. Merge `geometric-ir` inside `cad-to-usd-bridge` as an internal subpackage first and split repositories later.

## Decision
**Option 1.**
1. Build and validate `geometric-ir` v0.1 in its own repository first, exercising the IR through **two independent consumers** in `geometric-ir`'s own test suite:
   - Consumer A: Cross-revision occurrence matching and conversion-provenance parity tests verifying zero mis-inheritance and identical retention scores on synthetic revision pairs.
   - Consumer B: Pure-Python geometric/topological relation inference and experimental verification-report checks operating solely on `.ir.json`.
2. Keep `cad-to-usd-bridge` `main` self-contained and unbroken until `geometric-ir` v0.1 is public and tagged.
3. Migrate `cad-to-usd-bridge` on a dedicated branch (`v0.3` / IR integration) pointing to a pinned public commit/tag of `geometric-ir`, gated on zero regression in `pixi run test` and `pixi run eval`.

## Consequences
- `cad-to-usd-bridge` remains usable and reproducible for external users at every point.
- `geometric-ir` is forced to prove genuine multi-consumer generality in v0.1 rather than becoming a 1:1 private helper for USD export.
- Slight temporary duplication of STEP-reading and occurrence-matching logic until the v0.2 handoff migration completes.

## Verification
- Parity tests in `geometric-ir` v0.1 must check zero mis-inheritance and matching decisions across all revision-pair scenarios (explicit UUIDs, exact, unique-name with move/deform, rename, middle deletion of identical siblings, ambiguous hold).
