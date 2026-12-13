"""Adapter environment smoke test. Not an adapter.

Checks that the pinned `default` pixi environment can:
  1. import OCP (OCCT), cadquery and pxr (OpenUSD);
  2. build a synthetic box, write it as STEP, read it back through OCCT XDE, and see its
     name and B-Rep topology (6 faces, 12 edges, 8 vertices);
  3. write a USD stage in millimetres, reopen it, and read the units back.

Exit code 0 on success, 1 on any failed check.
Usage: pixi run smoke
"""
import platform
import sys
import tempfile
from pathlib import Path

failures: list[str] = []


def check(cond: bool, msg: str) -> None:
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def step_roundtrip(tmp: Path) -> tuple[list[str], tuple[int, int, int]]:
    """Write a named 10x20x30 mm box as STEP; return (free shape names, (faces, edges, vertices))."""
    import cadquery as cq
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from OCP.TopExp import TopExp
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    path = tmp / "box.step"
    assy = cq.Assembly(name="SmokeAssembly")
    assy.add(cq.Workplane().box(10, 20, 30), name="SmokeBox")
    assy.export(str(path))

    doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise RuntimeError(f"STEP read failed: {path}")
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def name_of(label) -> str:
        attr = TDataStd_Name()
        return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""

    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    names = [name_of(roots.Value(i)) for i in range(1, roots.Length() + 1)]

    shape = tool.GetShape_s(roots.Value(1))
    counts = []
    for kind in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX):
        m = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(shape, kind, m)
        counts.append(m.Extent())
    return names, tuple(counts)


def usd_roundtrip(tmp: Path) -> float:
    from pxr import Usd, UsdGeom

    path = str(tmp / "smoke.usda")
    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageMetersPerUnit(stage, UsdGeom.LinearUnits.millimeters)
    stage.GetRootLayer().Save()
    return UsdGeom.GetStageMetersPerUnit(Usd.Stage.Open(path))


def main() -> int:
    import cadquery
    import geometric_ir
    import OCP  # noqa: F401
    from pxr import Usd

    print(f"platform {platform.system()} {platform.machine()} python {platform.python_version()}")
    print(f"geometric-ir {geometric_ir.__version__}  cadquery {cadquery.__version__}  usd {'.'.join(map(str, Usd.GetVersion()))}")

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        names, counts = step_roundtrip(tmp)
        check(names == ["SmokeAssembly"], f"STEP root name round-trips as SmokeAssembly (got {names})")
        check(counts == (6, 12, 8), f"box topology is 6 faces / 12 edges / 8 vertices (got {counts})")
        mpu = usd_roundtrip(tmp)
        check(mpu == 0.001, f"USD metersPerUnit round-trips as 0.001 (got {mpu})")

    print("SMOKE " + ("FAILED: " + "; ".join(failures) if failures else "PASSED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
