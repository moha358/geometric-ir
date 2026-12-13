# Minimal Proposition and Verification Report Contract (Experimental)

Status: v0.1 experimental draft (2026-12-14). **Not a stable public API in v0.1.**

## 1. Purpose
Downstream verification tools — ranging from simple floating-point tolerances and interval arithmetic to SMT solvers, physics engines, and interactive theorem provers (such as Lean) — check geometric or engineering properties of CAD models.

If each checker invents its own pass/fail format, two failure modes appear:
1. **Conflating evidence tiers:** A floating-point check at a few sample points or an unverified solver `unsat` gets reported alongside a machine-checked formal proof as simply `"pass": true`.
2. **Hiding the extraction trust boundary:** Even a formally verified theorem over $\mathbb{R}^3$ only applies to the idealised mathematical object extracted from a floating-point STEP B-Rep under specific tolerances and assumptions.

`geometric-ir` v0.1 introduces a **minimal, solver-agnostic data contract** separating the **Proposition** (what is claimed) from the **Verification Report** (the verdict, its evidence tier, and its trust boundary).

## 2. Proposition (`Proposition`)
A proposition states a testable property over target elements in an IR document without embedding a specific solver's name:
- `proposition_id`: unique string within the document or check suite.
- `predicate`: machine-readable predicate identifier (e.g. `"faces_parallel"`, `"axes_coaxial"`, `"planar_distance_within"`, `"solid_closed"`, `"min_wall_thickness_at_least"`).
- `subjects`: list of target references in the IR (e.g. `[{ "definition_id": "def_0", "face_id": "f1" }, { "definition_id": "def_0", "face_id": "f4" }]`).
- `parameters`: predicate arguments with explicit units (e.g. `{ "target_distance_mm": 10.0, "tolerance_mm": 0.05 }`).
- `assumptions`: explicit preconditions assumed by the claim (e.g. `"rigid_body"`, `"analytic_surface_exact_as_extracted"`).
- `required_evidence` (optional): minimum acceptable evidence tier (see §3).

## 3. Evidence Tiers (`evidence_kind`)
Verdicts must never be collapsed to a bare boolean. Every verification result pairs a `verdict` with an `evidence_kind`:

| `evidence_kind` | Meaning | What qualifies (and what does **not**) |
|---|---|---|
| `proven` | Deductively established with an independently checkable proof certificate over the stated formal model | Checked proof object / kernel verification (e.g. Lean kernel check). **Plain SMT `sat`/`unsat` without a checked proof certificate does not automatically qualify.** |
| `bounded` | Rigorously enclosed over real intervals including input extraction uncertainty and outward rounding | Validated interval arithmetic or certified global optimisation covering the full domain. Standard floating-point optimisation does not qualify. |
| `numerically_verified` | Checked by deterministic floating-point evaluation or standard numerical solvers within machine/configured tolerances | Analytic parameter comparison in IEEE 754 float, standard numerical constraint checks, mesh/B-Rep property checks. |
| `simulated` | Evaluated via discrete time-stepping or continuum approximation (FEM, rigid-body / USD physics) | Must record solver settings, discretisation step/mesh, boundary conditions, and convergence note. |
| `estimated` | Heuristic, statistical, or ML/VLM inference | Approximate or probabilistic judgements without deterministic error bounds. |

## 4. Verification Report (`VerificationReport`)
- `schema_version`: `"0.1-experimental"`
- `ir_sha256`: SHA-256 digest of the inspected `.ir.json` (or `source_sha256` of the CAD input).
- `results`: list of `VerificationResult`:
  - `proposition_id`: reference to the evaluated `Proposition`.
  - `verdict`: `"holds"` | `"violated"` | `"unknown"` | `"conflict"`.
    - If multiple checkers run on the same proposition and disagree, both raw records are kept and the aggregated verdict is `"conflict"` (never silently overwritten).
  - `evidence_kind`: one of the tiers in §3 (or `"none"` when `verdict == "unknown"`).
  - `checker`: `{ "name": "...", "version": "..." }`.
  - `metrics`: observed numerical residuals or interval bounds (e.g. `{ "measured_angle_rad": 1.2e-8 }`).
  - `trust_boundary`: explicit disclosure of the gap between the CAD file and the checker's model (e.g. `{ "extraction": "occt_float64_mm", "idealisation": "exact_plane_from_step_face" }`).
  - `artifact_ref` (optional): relative path or digest pointing to a counterexample witness, interval log, or proof certificate.

## 5. Scope in v0.1
In `geometric-ir` v0.1, this contract is exercised by a pure-Python `numerically_verified` checker over `observed` B-Rep analytic face parameters (e.g. checking parallel, perpendicular, distance, and coaxial propositions on synthetic parts, including deliberate counterexamples). Pluggable interval, SMT, and formal-proof backends belong to later milestones.
