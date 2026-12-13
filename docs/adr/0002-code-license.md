# ADR 0002: License of this project's code

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
`geometric-ir` is intended to be consumed by `cad-to-usd-bridge` (Apache-2.0) as well as external researchers and tool builders working with OCCT (LGPL-2.1 with exception), OCP / CadQuery (Apache-2.0), OpenUSD (TOST 1.0), and formal verification ecosystems (such as Lean / Mathlib, Apache-2.0).

## Options considered
| Option | For | Against |
|---|---|---|
| Apache-2.0 | Explicit patent grant; matches `cad-to-usd-bridge`, OCP, CadQuery, and Lean 4 ecosystems | Requires preserving `LICENSE` and `NOTICE` |
| MIT | Minimal text | No explicit patent grant |
| LGPL / GPL | — | Unnecessary for pure-Python IR and dynamic optional OCCT usage; restricts downstream adoption |

## Decision
**Apache-2.0.** With source-only distribution and no redistributed third-party libraries ([ADR 0001](0001-core-dependency-boundary-and-distribution.md)), this repository licenses all of its own code and specifications under Apache-2.0. **This is not legal advice.** Re-audit before introducing any binary, wheel, or container redistribution.

## Consequences
- `LICENSE` (Apache-2.0) and `NOTICE` are placed at the repository root.
- Seamless license compatibility with `cad-to-usd-bridge` and Apache-2.0 verification ecosystems.
