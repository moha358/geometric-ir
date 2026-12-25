# Preserving seams and fits during tessellation

Research note, 2026-12-15. The checks and experiments below are proposals. Geometric IR v0.1.2 records per-face tessellation data but does not check mesh interfaces.

## How a continuous boundary can open

Imagine two faces sharing a circular B-Rep edge. One tessellation connects the endpoints of an arc with a single chord. The other also samples the midpoint of the arc and uses two chords. All three sample positions lie on the original curve. Between the endpoints, the two polylines separate. Checking only the distance from each vertex to the curve would miss the crack.

Two questions follow from this example.

- How far does each mesh deviate from its source over the whole surface?
- Which geometric relationships survive when the meshes are assembled?

Record whether the reference is the original B-Rep or a higher-resolution mesh. A comparison against a reference mesh inherits its approximation error. Neither a small area error nor a tessellation setting establishes a bound on the gap between two surfaces.

## When to align vertices

| Intended relationship | Candidate meshing strategy | What to check |
|---|---|---|
| Two faces share an edge within one part | Sample the edge once and reuse the ordered points and segments on both faces, reversing orientation as needed. Share vertex indices where a connected mesh is required. | Check for gaps, unmatched segments and T-junctions. Coincident positions alone can hide disconnected topology. |
| Separate parts should coincide over a fixed contact patch | Coordinate vertex positions in a common assembly frame. On a curved patch, also coordinate triangle connectivity. Keep the parts independently addressable. | Check separation and penetration across the entire trimmed patch. Different diagonals across the same four non-coplanar vertices can produce different surfaces. |
| Shaft and bore have running clearance | Preserve the specified clearance and allow relative motion. | Check the minimum clearance over the required poses. Matching vertices at the initial pose can hide interference after rotation. |
| A press fit requires interference | Preserve the specified overlap in the undeformed geometry. | Compare signed separation with the allowed interference range. Snapping the surfaces together would erase the intended fit. |

Keep **observed** shared topology separate from an **inferred** mating pair and an **asserted** fit requirement. Proximity or coaxiality alone cannot establish design intent. A checker would need the occurrence transforms, the finite contact region and the relevant mesh triangles in addition to the [IR summaries](../design/data-model.md).

## Worked example for a clearance requirement

Assume two opposed surfaces can be expressed as heights over the same fixed footprint. Measure signed clearance along their common height direction, with negative values indicating penetration. The nominal clearance is uniformly 0.10 mm. If each height error is rigorously bounded by 0.06 mm everywhere, the difference can change by up to 0.12 mm.

The resulting enclosure is **[−0.02, 0.22] mm**. It permits penetration but does not establish that penetration occurs. This calculation assumes known correspondence along the measurement direction. Arbitrary sampled mesh distances do not supply those bounds.

For a requirement of at least 0.05 mm clearance everywhere, the [verification contract](../design/verification-contract.md) would represent these hypothetical enclosures of the minimum as follows.

| Enclosed minimum (mm) | Verdict | Evidence kind |
|---|---|---|
| [0.08, 0.12] | `holds` | `bounded` |
| [0.02, 0.04] | `violated` | `bounded` |
| [−0.02, 0.22] | `unknown` | `none`, retaining the interval in metrics |

These examples assume the requirement accepts bounded evidence. A rigorous enclosure must cover the full domain, input uncertainty and rounding. A sampled maximum alone cannot certify a global upper bound. The contract reserves `proven` for a checked proof over the stated model.

## Proposed synthetic tests

1. Split a cylinder along a circular seam. Compare independent and shared edge sampling at the same deflection setting. Record maximum seam separation and unmatched edges separately.
2. Tessellate two copies of a curved contact patch with the same vertices and different diagonals. Compare the interior gap with a control using identical triangles.
3. Rotate a polygonal shaft inside a polygonal bore with known analytical clearance. Compare the initial pose with a half-segment rotation. Label sampled poses explicitly and leave the full motion range unverified unless a bound covers it.
