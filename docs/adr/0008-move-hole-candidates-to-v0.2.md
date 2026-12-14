# ADR 0008: Move cylindrical hole candidates from v0.1 to v0.2

- Status: **Accepted** (2026-12-15)
- Date: 2026-12-15

## Context
[scope.md](../scope.md) (decided 2026-12-14) lists "cylindrical hole candidates" among the inferred records in scope for v0.1. The rest of the project does not:
- The v0.1 completion criteria in [ROADMAP.md](../../ROADMAP.md) ask for one independent analyser that infers candidate relations. They do not ask for features. All five criteria were met and released as v0.1.0 without any feature detector.
- [ADR 0006](0006-relations-propositions-and-numerical-checker.md) defined relations and propositions. It left `inferred.features` undefined (validated only as objects), because no producer or consumer existed. This follows the "no grand upfront schema" rule.
- ROADMAP v0.2 already plans "inferred B-Rep feature candidates (cylindrical holes, countersinks, planar mating faces)".

The same scope line also names relation kinds that were never implemented under those names: `coaxial_cylinders`. The implemented kinds are `parallel_faces`, `perpendicular_faces`, `coaxial_faces` (any axial faces: cylinder, cone, torus), and `coplanar_faces`.

## Options considered
1. **Move hole candidates to v0.2** and correct the relation kinds in scope.md. The documents then agree with what v0.1 delivered and with the roadmap.
2. Implement a hole-candidate detector in v0.1.x. This defines the `inferred.features` schema before any consumer needs it, which is against the rule above. It would also turn the v0.1 release into a partial one after the fact.

## Decision
**Option 1.**
- In scope.md, v0.1 covers the inferred relations as implemented (`parallel_faces`, `perpendicular_faces`, `coaxial_faces`, `coplanar_faces`).
- Hole candidates, and `inferred.features` in general, move to v0.2. There they are defined together with a detector and a consumer, through their own ADR.
- Use case U3 (features and relations) is covered by relations in v0.1, and by features from v0.2.

## Consequences
- The v0.1 scope matches the released v0.1.x. Nothing in the code or the schema changes.
- `inferred.features` stays an undefined list of objects until v0.2.

## Verification (tests and research the decision rests on)
- `geometric_ir.validate.RELATION_KINDS` is the list of kinds in scope.md.
- No module produces `inferred.features` (data-model.md §6).
