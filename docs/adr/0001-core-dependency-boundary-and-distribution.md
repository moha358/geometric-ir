# ADR 0001: Pure-Python core boundary, optional native adapters, and source distribution

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
`geometric-ir` bridges CAD B-Rep kernels (`OCCT` via `OCP`), scene composition (`OpenUSD` via `usd-core`), and downstream geometric analysers, benchmark evaluators, and verification solvers (SMT, interval arithmetic, formal provers).

In `cad-to-usd-bridge`, `OCP` (conda-forge) and `usd-core` (PyPI) are installed together in a locked [pixi](https://pixi.sh) environment and verified on `linux-64`, `linux-aarch64`, and `osx-arm64`. However:
1. Requiring `OCP` (~hundreds of MB of native C++ bindings) and `usd-core` merely to parse, validate, diff, or check a `.ir.json` document would prevent lightweight verification tools, CI scripts, or theorem-prover adapters from consuming the IR cleanly.
2. As audited during `cad-to-usd-bridge` development (OCCT LGPL-2.1 with exception, OCP Apache-2.0 with open notice-packaging discussion in `CadQuery/OCP#234`, OpenUSD TOST 1.0), redistributing pre-built binaries, wheels, or Docker images that bundle OCCT/OCP/OpenUSD carries third-party license notice obligations that source-only distribution avoids.

## Options considered
1. **Pure-Python core + optional adapter modules (`occt`, `usd`), locked via `pixi` with source-only distribution.**
2. Monolithic package requiring `OCP` and `usd-core` for all imports.
3. Separate git repositories for the core schema and for the OCCT adapter from day one.

## Decision
**Option 1.**
- The core `geometric_ir` package (data model, JSON read/write, schema validation, revision occurrence matching, analytic relation inference on IR records, and verification report types) must use **pure Python only** and must never import `OCP` or `pxr` at top level.
- Native bindings live in clearly separated adapter submodules (e.g. `geometric_ir.adapters.occt`) and are tested in a locked `pixi` environment.
- Distribution is **source-only** (`git` + `pixi.lock`); this repository does not redistribute binaries, wheels, or container images of OCCT, OCP, CadQuery, or OpenUSD.
- Supported platforms will be declared only as verified in CI (`linux-64`, `linux-aarch64`, `osx-arm64`).

## Consequences
- Downstream verification and ML evaluation scripts can install and import `geometric_ir` in a plain Python environment with zero native CAD/USD dependencies.
- Full end-to-end STEP extraction tests still enjoy reproducible `pixi` environments across macOS Apple Silicon and Linux.
- No binary redistribution obligations for third-party native libraries.

## Verification
- CI must run a core-only test job (verifying `import geometric_ir`, schema validation, matching, and pure-Python analysis **without** `OCP` or `pxr` installed) alongside the full `pixi` adapter test suite.
