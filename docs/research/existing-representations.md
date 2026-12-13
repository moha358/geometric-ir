# Existing Representations and Positioning

`geometric-ir` sits alongside established CAD, scene, and machine-learning formats. This note records what existing representations already cover and why `geometric-ir` is scoped as a small auxiliary layer rather than a competing format.

## Comparison

| Representation | Primary role | What it preserves well | What is missing for cross-stage workflows |
|---|---|---|---|
| **STEP (AP203 / AP214 / AP242)** | Standard CAD data exchange | Exact B-Rep geometry/topology, assembly structure (`NAUO`), colours, optional AP242 persistent UUIDs and PMI | Hard to query directly without a CAD kernel; does not record post-import tessellation errors, downstream USD prim correspondence, or inferred geometric relations |
| **OCCT XDE (`TDocStd_Document`)** | In-memory C++ CAD kernel document | Full B-Rep topology, shape sharing, locations, colours, names | In-process native object graph; label entries (`0:1:1:3`) are not stable across revisions; requires `OCP` / C++ bindings everywhere it is read |
| **OpenUSD** | Composable 3D scene description for DCCs and simulation | Layer composition (`subLayers`, `over`, `references`), instancing, materials, transforms, custom metadata | Represents shapes as polygonal meshes (or Subdivision surfaces), not exact B-Rep analytic surfaces or face-adjacency graphs |
| **B-Rep ML formats (e.g. ABC metadata, UV-Net / BRepNet graphs)** | Deep learning feature extraction on single solids | Face-adjacency graphs, sampled UV grids, surface-type labels on single parts | Typically single-part focused (no multi-level assembly occurrences, persistent IDs, or revision diffing); no provenance for USD scene layers or verification contracts |

## Positioning of `geometric-ir`
1. **Keep each native format for its strength:** STEP remains the CAD source of truth; OCCT performs B-Rep evaluation and meshing; OpenUSD handles layered scene composition and DCC edits.
2. **Bridge the gaps between them:**
   - Map STEP/XDE occurrences and definitions to stable downstream paths with explicit matching evidence.
   - Expose B-Rep analytic surface parameters and face-adjacency graphs in plain JSON so pure-Python analysers and verification tools can inspect CAD intent without linking OCCT.
   - Record conversion loss (missing face triangulations, chordal deflection, area deviation) next to the B-Rep faces that produced them.
   - Enforce a clean boundary between `observed` CAD facts, `inferred` features/relations, and `asserted` verification propositions.
