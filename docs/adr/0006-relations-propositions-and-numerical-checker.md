# ADR 0006: Structure of inferred relations and propositions, and verdict rules of the numerical checker

- Status: **Accepted** (2026-12-14)
- Date: 2026-12-14

## Context
Until now `inferred.relations`, `inferred.features`, and `assertions` were validated only as lists of objects,
because no producer or consumer existed ("no grand upfront schema"). v0.1 completion criterion 4 adds both: an
analyser that infers face relations from the IR without OCCT, and a checker that evaluates propositions and
emits an evidence-typed verification report ([verification contract](../design/verification-contract.md)).
Several details were left open by the data model and the contract.

## Options considered
1. **Define the item structure of `inferred.relations` and `assertions` now (used by the analyser, the checker,
   and their tests); leave `inferred.features` undefined; fix the checker's verdict rules below.**
2. Also define feature candidates (e.g. `cylindrical_bore_candidate`) now.
3. Keep everything as opaque objects and let each tool define its own format.

## Decision
**Option 1.**
- **Relation** (`inferred.relations[]`): `kind` (`parallel_faces` | `perpendicular_faces` | `coaxial_faces` |
  `coplanar_faces`), `definition_id`, `subjects` (two different faces of that definition), `metrics` and
  `tolerance` (objects of numbers), `detector` (`name`, `version`). Detector `analytic_face_relations` 0.1
  compares planes by their normals and axial faces (cylinder, cone, torus) by their axes; it records
  `normal_dot` for plane pairs so that parallel faces with opposite normals stay distinguishable.
- **Proposition** (`assertions[]`): as in the contract §2, with `subjects` naming a definition and optionally
  one of its faces; references are validated. Predicates are open strings: a checker answers `unknown` for
  predicates it does not support.
- **Feature candidates** stay undefined (no producer in v0.1; roadmap v0.2).
- **Verdict rules** (validated in every report, and followed by the v0.1 checker):
  - `unknown` ⇔ `evidence_kind: "none"`, except `conflict`, which may also carry `none`.
  - `proven` requires `artifact_ref` (a checkable proof certificate). A numerical check can never be labelled
    `proven`.
  - A proposition whose `required_evidence` is stronger than what the checker provides gets `unknown`, with its
    measurements still reported, rather than a `holds` / `violated` that would overstate the evidence.
  - Results may carry an optional `reason` (why `unknown`, or what made a claim fail).
  - Checkers read `observed` only, never `inferred` ([ADR 0003](0003-epistemic-separation-and-mesh-boundary.md)).
  - A plane and an axial face are not compared for parallelism or perpendicularity (`unknown`), since
    "parallel" would then describe a plane perpendicular to the axis.
- The verification report is a separate JSON document. While the contract is experimental it is validated by
  `geometric_ir.validate_report` but not published as a JSON Schema.

## Consequences
- The analyser and the checker share no code path with OCCT; both run in the core-only environment.
- Item structure for relations and propositions is now part of `ir-0.1.schema.json` and the validator.
- Report readers can rely on the evidence rules mechanically, not only by convention.

## Verification
- `tests/test_analysis.py`, `tests/test_verification.py`: relations on the example and the revision pairs;
  verdicts and measurements on a synthetic bracket with deliberate defects (0.5° draft, 0.05 mm boss offset,
  wrong target distance); unknown cases; required-evidence handling; the checker ignores `inferred`; report
  validation rules.
- `tests/test_validate.py`: structural and consistency cases for relations and propositions, cross-checked
  against the JSON Schema.
