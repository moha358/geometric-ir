# ADR 0009: Solids written directly in an assembly become parts

- Status: **Accepted** (2026-12-16)
- Date: 2026-12-15

## Context
The adapter assumes that an assembly's geometry comes from its component occurrences (`NAUO`s). STEP also lets an assembly product carry geometry of its own. A commercial CAD export does this (Onshape via HOOPS Exchange, AP242, not redistributable): its root assembly has 73 component occurrences and, in its own shape representation, 19 solids. These 19 are the main parts of the product, and 14 of them have a name on their `MANIFOLD_SOLID_BREP`.

OCCT returns the 19 solids as one extra component, a compound without a usable name. The IR therefore holds one part occurrence called `=>[0:1:1:16]` with 11,408 faces. Three things go wrong when the next revision is matched:
- One of the 19 solids (818 faces) was deleted. The compound's shape changed, so the whole compound is reported `removed` and `added`. The deletion itself is not reported, and edits on the 18 other solids would be lost.
- The compound's name is an XDE label entry. It became `=>[0:1:1:15]` in the new revision because other parts were deleted.
- One screw is a component occurrence in the old file and a solid of the root assembly in the new file, at the same position. It is reported `removed`.

Splitting the compound is not enough by itself. Such solids have no placement in the file: their coordinates are already in the assembly's frame, so every one gets the identity `transform`. Matching rule 3 (`unique_name`) accepts an unchanged placement as evidence, and between two identity transforms that is always true. Its guard for identical parts ([ADR 0007](0007-unique-names-among-identical-parts.md)) does not help, because the fingerprint includes the centre of mass: equal solids at different positions have different fingerprints. With the current rules, a deleted solid `Bolt` and a new solid `Bolt` in another hole are matched, which is a mis-inheritance.

## Options considered
1. **One part occurrence per solid, marked as a solid, with stricter matching.**
2. One part occurrence per solid, with the matching rules unchanged. Reused names are mis-inherited, as shown above.
3. One part occurrence per solid, with each solid moved to a local frame (for example at its centre of mass) and a matching `transform`. The current rules would then apply. But the placement would be computed by the adapter and stored under `observed` as if it had been read from the file ([ADR 0003](0003-epistemic-separation-and-mesh-boundary.md)).
4. Keep the compound as one part and add a warning. This is the smallest change, but revisions of such files cannot be evaluated per part.

## Decision
**Option 1.**

**Reading (OCCT adapter)**
- The split applies only to geometry that an assembly product carries itself, at any level of the tree. A product without components stays one part, however many solids it has: that is how it was authored.
- Each solid becomes a `part` occurrence under that assembly, with the identity `transform`, no `persistent_id`, and its own definition. Equal solids are not merged into a shared definition.
- The name is the solid's own STEP name, taken from the STEP entity that OCCT's transfer process links to the shape. A solid without one is called `Solid`. Names are never numbered by file order, because order is not identity evidence.
- Geometry that is not a solid (free shells, curves, points) stays together in one part called `Geometry`, so that nothing is dropped silently.
- A provenance warning states which assembly was split and into how many solids.

**Data model**
- `Occurrence` gets a field `origin`: `"component"` (a STEP component occurrence) or `"assembly_geometry"` (geometry of the assembly itself). The root is `"component"`.
- Unknown fields are rejected, so this changes the schema. `schema_version` becomes `"0.2"`. Documents with version `"0.1"` stay readable, with `origin` taken as `"component"`.

**Matching**
- Rule 3 (`unique_name`) is not used for occurrences with origin `"assembly_geometry"`, because an unchanged placement is not evidence for them.
- Rules 2 (`exact`) and 4 (`renamed`) are unchanged. Both need the same fingerprint, which contains the solid's position in the assembly, to six significant digits.
- Occurrences of different origin are not matched to each other.

## Consequences
- In the export above, the deleted solid is reported as `removed` and the 18 others are matched.
- **A solid whose shape or position changed is held, even when its name is unique.** For files that keep their main parts in the root assembly, every edited main part loses its automatic match. The file does not distinguish an edited solid from a different one that reuses the name. This is the main cost of the decision, accepted because zero mis-inheritance comes first. A weaker rule (for example, accepting an overlapping bounding box) would keep more edits, but needs its own evidence and its own ADR.
- A part that changes between component and assembly geometry, such as the screw above, is not matched. It is held as `ambiguous` when the name survives. Recognising it needs a comparison in the assembly's frame, which would be a separate decision.
- Documents and USD files get more parts. A revision imported before this change holds the compound, so its first re-import reports the compound as `removed` and the solids as `added`.
- cad-to-usd-bridge needs a change before it pins this version: its part map must store `origin`, because it rebuilds the previous revision from that map.
- Files in which no assembly carries its own geometry give the same occurrences, definitions and decisions as before. Only `schema_version` and `origin` differ.

## Verification
- `tests/test_assembly_solids.py`, on synthetic STEP files whose assembly has components and solids of its own (`tests/assembly_solids.py` puts them together from two OCCT exports):
  - reading: solid names, an unnamed solid, a colour on one solid, a free face, and a subassembly with its own solid; a product with two solids stays one part;
  - a revision pair with a deleted, an edited, a renamed and an unchanged solid, a reused name at another position, two unnamed solids in swapped file order, and a component that becomes a solid. Every match is checked by position.
- `tests/test_matching.py`: with the rule 3 condition removed, the reused-name test and the revision pair fail. With `origin` ignored, the test on components and solids fails.
- `tests/test_validate.py`: version `"0.1"` documents are read and upgraded.
- On the 29 STEP files of `testdata/` and the benchmark, the documents differ from before only in `schema_version` and `origin`. `tests/test_matching_parity.py` passes unchanged.
- cad-to-usd-bridge's tests, which include its evaluation of the FreeCAD pairs, pass with this version in place of its pinned one (run locally, not in CI).
- The commercial export, evaluated locally: of the 19 solids, 18 are matched by `exact` and the deleted one is `removed`. All 70 unchanged components are matched by `exact`. No match joins parts at different positions. The two screws that share a name are held, because one of them became a solid of the assembly.
