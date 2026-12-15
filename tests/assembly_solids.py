"""Synthetic STEP files whose root assembly has components and geometry of its own (ADR 0009).

CadQuery and OCCT write every solid of an assembly as a component, so the file is put together
from two exports: an assembly, and a bare compound whose representation is then related to the
owning assembly's. The product entities of the second export are dropped. Commercial exports have this layout.
"""
import re
from pathlib import Path

import cadquery as cq
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

_ENTITY = re.compile(r"#(\d+)\s*=\s*(.*?);\s*(?=#\d+\s*=|\Z)", re.S)
_PRODUCT_DATA = ("PRODUCT", "APPLICATION_", "SHAPE_DEFINITION_REPRESENTATION",
                 "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION")


def _split(path: Path) -> tuple[str, dict[int, str]]:
    head, rest = path.read_text().split("DATA;", 1)
    body = rest.split("ENDSEC;", 1)[0].strip() + "\n"
    return head, {int(n): e.strip() for n, e in _ENTITY.findall(body)}


def write(path: Path, components: list[tuple[str, object, tuple]], solids: list[tuple[str, object]],
          extra: list[object] = (), color: tuple[float, float, float] | None = None, owner: str = "Root") -> Path:
    """``components``: (name, workplane, position). ``solids``: (name, workplane) in the owner's frame.
    ``extra``: other shapes (e.g. a face) in the owner's own geometry. ``color``: of the first solid.
    ``owner``: "Root", or "Sub" to put everything in a subassembly placed once."""
    assy = cq.Assembly(name="Root")
    target = assy if owner == "Root" else cq.Assembly(name=owner)
    for name, shape, at in components:
        target.add(shape, name=name, loc=cq.Location(at))
    if target is not assy:
        assy.add(target, name=owner, loc=cq.Location((100, 0, 0)))
    assy.export(str(path), exportType="STEP")
    if not solids and not extra:
        return path
    head, ents = _split(path)
    own = path.with_suffix(".own.step")
    # One representation for all solids; by default OCCT writes a compound as an assembly.
    Interface_Static.SetIVal_s("write.step.assembly", 0)
    try:
        writer = STEPControl_Writer()
        writer.Transfer(cq.Compound.makeCompound([s.val() for _, s in solids] + list(extra)).wrapped,
                        STEPControl_AsIs)
        writer.Write(str(own))
    finally:
        Interface_Static.SetIVal_s("write.step.assembly", 2)
    _, more = _split(own)
    own.unlink()

    offset = max(ents) + 10
    names = iter(n for n, _ in solids)
    representations = []
    for n, e in more.items():
        if e.startswith(_PRODUCT_DATA):
            continue
        e = re.sub(r"#(\d+)", lambda m: f"#{int(m.group(1)) + offset}", e)
        if e.startswith("MANIFOLD_SOLID_BREP"):
            e = re.sub(r"\('[^']*'", lambda m: f"('{next(names)}'", e, count=1)
        if re.match(r"(ADVANCED_BREP_|MANIFOLD_SURFACE_|GEOMETRICALLY_BOUNDED_\w+_)?SHAPE_REPRESENTATION\s*\(", e):
            representations.append(n + offset)
        ents[n + offset] = e
    assert next(names, None) is None, "a solid was not written as a MANIFOLD_SOLID_BREP"

    # The owner's representation: its PRODUCT -> formation -> definition -> shape -> SHAPE_DEFINITION_REPRESENTATION.
    def users(kind: str, ref: int) -> int:
        return next(n for n, e in ents.items() if re.match(kind + r"\s*\(", e) and re.search(rf"#{ref}\b", e))

    at = next(n for n, e in ents.items() if re.match(rf"PRODUCT\s*\(\s*'{owner}'", e))
    for kind in ("PRODUCT_DEFINITION_FORMATION", "PRODUCT_DEFINITION", "PRODUCT_DEFINITION_SHAPE"):
        at = users(kind, at)
    root_rep = int(re.findall(r"#(\d+)", ents[users("SHAPE_DEFINITION_REPRESENTATION", at)])[1])
    for rep in representations:
        ents[max(ents) + 1] = f"SHAPE_REPRESENTATION_RELATIONSHIP('','',#{root_rep},#{rep})"
    if color is not None:
        first = next(n for n, e in ents.items() if n > offset and e.startswith("MANIFOLD_SOLID_BREP"))
        n = max(ents) + 1
        context = re.findall(r"#(\d+)", ents[representations[0]])[-1]
        ents |= {
            n: f"COLOUR_RGB('',{color[0]:.6f},{color[1]:.6f},{color[2]:.6f})",
            n + 1: f"FILL_AREA_STYLE_COLOUR('',#{n})", n + 2: f"FILL_AREA_STYLE('',(#{n + 1}))",
            n + 3: f"SURFACE_STYLE_FILL_AREA(#{n + 2})", n + 4: f"SURFACE_SIDE_STYLE('',(#{n + 3}))",
            n + 5: f"SURFACE_STYLE_USAGE(.BOTH.,#{n + 4})", n + 6: f"PRESENTATION_STYLE_ASSIGNMENT((#{n + 5}))",
            n + 7: f"STYLED_ITEM('color',(#{n + 6}),#{first})",
            n + 8: f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(#{n + 7}),#{context})",
        }
    path.write_text(head + "DATA;\n" + "".join(f"#{n} = {e};\n" for n, e in ents.items())
                    + "ENDSEC;\nEND-ISO-10303-21;\n")
    return path
