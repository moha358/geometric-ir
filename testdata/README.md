# Test data

Everything here is **synthetic** and self-made. No customer data, no third-party models. Units: mm.

## `pairs/` — revision pairs with ground truth
`<case>/{revA.step, revB.step, truth.json}` are copied unchanged from
[cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) `testdata/pairs` at commit `ff8ad87`, where
they are generated with CadQuery by `scripts/gen_revision_pairs.py` (same author, Apache-2.0). Using the same
files lets the matching parity tests compare decisions one to one ([ADR 0004](../docs/adr/0004-staged-integration-with-cad-to-usd-bridge.md)).
The case list and the meaning of `truth.json` are documented in that repository's `testdata/README.md`.

`<case>/rev{A,B}.ir.json` are extracted from the STEP files by this repository's OCCT adapter
(`pixi run gen-ir`). They are committed so that the core-only environment can run occurrence matching and the
parity tests without OCCT; `tests/test_occt_adapter.py` checks that a fresh extraction still agrees with them.

## `parity/bridge_decisions.json`
cad-to-usd-bridge's re-import decisions on every pair, with occurrences named by their ground-truth logical
ids. Recorded by `scripts/capture_bridge_parity.py`, run in a cad-to-usd-bridge checkout (commit recorded in
the file). `tests/test_matching_parity.py` requires geometric-ir's decisions to be identical.
