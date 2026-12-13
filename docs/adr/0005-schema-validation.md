# ADR 0005: Schema validation with the standard library, plus a published JSON Schema

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
v0.1 requires the core package to read, write, and schema-validate `.ir.json` documents without native
libraries ([ADR 0001](0001-core-dependency-boundary-and-distribution.md)). Consumers in other languages and
tools also need a machine-readable description of the format.

The usual Python choice, `jsonschema`, depends (since 4.18) on `referencing` and `rpds-py`, a compiled Rust
extension. Making it a runtime dependency would add a native wheel to every install of the core, which
ADR 0001 is meant to keep light. JSON Schema also cannot express several rules the data model relies on:
unique IDs, references between sections (occurrence → definition, edge → face, face patch → face), unit-length
direction vectors, and counts that must agree with the lists they summarise.

## Options considered
1. **Hand-written validator in the standard library, plus a published JSON Schema file; `jsonschema` used only
   in tests to keep the two in step.**
2. `jsonschema` as a runtime dependency of the core, plus hand-written consistency checks.
3. Hand-written validator only, no published schema.

## Decision
**Option 1.**
- `geometric_ir.validate` checks structure (types, required fields, enums, ranges, no unknown fields) and
  consistency (the rules above) using the standard library only. Issues are reported with JSON Pointer paths.
- `src/geometric_ir/schema/ir-0.1.schema.json` (JSON Schema draft 2020-12) describes the structure and ships
  in the package (`geometric_ir.json_schema_path()`). It does not describe the consistency rules.
- `jsonschema` is a test-only dependency. The test suite runs every invalid-document case through both: a
  structural error must be rejected by both, a consistency-only error must be rejected by the validator and
  accepted by the schema. One deliberate difference is tested explicitly: the schema counts `2.0` as an
  integer, the validator does not, so integer fields always read back as Python `int`.
- Unknown fields are rejected at every level. This enforces [ADR 0003](0003-epistemic-separation-and-mesh-boundary.md)
  mechanically: inferred fields cannot be added to `observed`, and vertex, normal or index buffers cannot be
  added anywhere.
- Reading also rejects duplicate JSON object keys and the non-standard constants `NaN` / `Infinity`; writing
  validates first and never emits an invalid document.

## Consequences
- The core keeps zero third-party runtime dependencies; a test enforces that core modules import only the
  standard library.
- Two descriptions of the structure must be kept in step by hand. The cross-check tests make drift visible but
  only for the cases they cover.
- Adding a field means touching the validator, the schema, the model, and the tests: intended friction, in line
  with "no grand upfront schema".

## Verification
- `tests/test_validate.py`: the synthetic example is valid for both; 57 single-fault cases (33 structural, 24 consistency) with the expected
  JSON Pointer and layer (structure / consistency).
- `tests/test_core_boundary.py`: core modules import only the standard library; `import geometric_ir` loads
  neither native libraries nor `jsonschema`.
