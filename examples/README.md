# Examples

| File | Contents |
|---|---|
| [fixture.ir.json](fixture.ir.json) | Hand-written synthetic document: an assembly with a 40 × 40 × 10 mm plate (10 mm through hole) and two instances of a 10 × 20 × 30 mm block, AP242-style occurrence UUIDs, B-Rep face/edge summaries, and tessellation provenance with one deliberately missing face, the inferred face relations of `analytic_face_relations`, and three propositions. |

The values were computed from the stated dimensions, not extracted from a CAD file: there is no source STEP
file, and `source_sha256` / `fingerprint` are placeholders. Documents produced by the OCCT adapter will replace
this as the reference once the adapter exists.

```bash
pixi run -e core geometric-ir validate examples/fixture.ir.json
```
