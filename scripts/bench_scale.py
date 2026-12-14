"""Scaling benchmark: how long each stage takes as parts get more faces and assemblies more parts.

    pixi run bench                     # generate the models, measure, write docs/performance.{md,json}
    pixi run bench -- --quick          # smaller sizes only (a few seconds)

The models are synthetic and made here with CadQuery (written to out/bench/, not committed):

    holes_<k>      one plate with k x k through holes        faces grow as k^2
    distinct_<n>   an assembly of n parts, each its own shape  definitions and occurrences grow
    shared_<n>     an assembly of n occurrences of one bolt    occurrences grow, one definition

Each case runs in a fresh process, so the peak memory (max RSS) belongs to that case alone.
Timings depend on the machine; the report records which one. Not run in CI.
"""
from __future__ import annotations

import json
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "bench"
DOCS = ROOT / "docs"

FULL = [("holes", 10), ("holes", 20), ("holes", 30), ("holes", 40),
        ("distinct", 100), ("distinct", 300), ("distinct", 1000),
        ("shared", 100), ("shared", 1000), ("shared", 5000)]
QUICK = [("holes", 10), ("distinct", 100), ("shared", 100)]


def generate(kind: str, n: int, path: Path) -> None:
    import cadquery as cq

    if kind == "holes":
        size = 10 * n + 10
        shape = cq.Workplane().box(size, size, 5).faces(">Z").workplane().rarray(10, 10, n, n).hole(3)
        cq.exporters.export(shape, str(path))
        return
    assy = cq.Assembly(name="Bench")
    side = int(n ** 0.5) + 1
    bolt = cq.Workplane().cylinder(10, 2)
    for i in range(n):
        if kind == "distinct":  # every part a different box: its own definition
            part = cq.Workplane().box(5 + (i % 7), 5 + (i % 11) * 0.5, 2 + i * 0.01)
            assy.add(part, name=f"P{i}", loc=cq.Location((20 * (i % side), 20 * (i // side), 0)))
        else:  # the same object every time: one shared definition
            assy.add(bolt, name=f"B{i}", loc=cq.Location((10 * (i % side), 10 * (i // side), 0)))
    assy.export(str(path))


def measure(kind: str, n: int) -> dict:
    """One case, in this process."""
    from geometric_ir import dumps, loads
    from geometric_ir.adapters.occt import read_step
    from geometric_ir.analysis import annotate
    from geometric_ir.matching import match_documents

    path = OUT / f"{kind}_{n}.step"
    if not path.is_file():
        OUT.mkdir(parents=True, exist_ok=True)
        generate(kind, n, path)
    t = {}
    s = time.perf_counter()
    doc = read_step(path, tessellation=None)
    t["read_s"] = time.perf_counter() - s
    s = time.perf_counter()
    doc = read_step(path)
    t["read_with_tessellation_s"] = time.perf_counter() - s
    s = time.perf_counter()
    text = dumps(doc)
    t["write_json_s"] = time.perf_counter() - s
    s = time.perf_counter()
    again = loads(text)
    t["read_and_validate_json_s"] = time.perf_counter() - s
    s = time.perf_counter()
    annotate(again)
    t["analyse_s"] = time.perf_counter() - s
    s = time.perf_counter()
    match_documents(doc, again)
    t["match_s"] = time.perf_counter() - s
    defs = doc.observed.definitions.values()
    return {
        "case": f"{kind}_{n}",
        "step_kb": path.stat().st_size // 1024,
        "ir_kb": len(text.encode()) // 1024,
        "definitions": len(doc.observed.definitions),
        "occurrences": sum(1 for _ in doc.occurrences()),
        "faces": sum(len(d.brep.faces) for d in defs),
        "max_faces_per_definition": max((len(d.brep.faces) for d in defs), default=0),
        "relations": len(again.inferred.relations),
        **{k: round(v, 3) for k, v in t.items()},
        "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1 << 20 if sys.platform == "darwin" else 1 << 10),
    }


def machine() -> dict:
    import OCP

    from geometric_ir import __version__

    cpu = platform.processor() or platform.machine()
    if sys.platform == "darwin":
        cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip() or cpu
    return {"platform": f"{platform.system()} {platform.release()} {platform.machine()}", "cpu": cpu,
            "python": platform.python_version(), "ocp": OCP.__version__, "geometric_ir": __version__}


COLUMNS = [("case", "case"), ("faces", "faces"), ("max_faces_per_definition", "max faces / def"),
           ("definitions", "defs"), ("occurrences", "occs"), ("step_kb", "STEP kB"), ("ir_kb", "IR kB"),
           ("read_s", "read s"), ("read_with_tessellation_s", "read + mesh s"), ("write_json_s", "write JSON s"),
           ("read_and_validate_json_s", "load + validate s"), ("analyse_s", "analyse s"), ("match_s", "match s"),
           ("peak_rss_mb", "peak MB")]


def render(results: list[dict], info: dict) -> str:
    md = ["# Performance (scaling on synthetic models)", "",
          "Generated by `pixi run bench` (`scripts/bench_scale.py`); timings depend on the machine and are not",
          "checked in CI. Each case runs in a fresh process; times are one run, in seconds.", "",
          f"Machine: {info['cpu']}, {info['platform']}; Python {info['python']}, OCP {info['ocp']}, "
          f"geometric-ir {info['geometric_ir']}.", "",
          "Models (CadQuery, made by the script): `holes_k` is one plate with k×k through holes (faces grow as k²);",
          "`distinct_n` is an assembly of n parts, each its own shape; `shared_n` is n occurrences of one bolt.", "",
          "Stages: `read` is STEP → validated IR without tessellation; `read + mesh` adds the per-face",
          "discretisation; `write JSON` / `load + validate` are `dumps` / `loads`; `analyse` is the face-relation",
          "analyser (all face pairs per definition); `match` is occurrence matching of the document against",
          "itself. `peak MB` is the process's peak resident memory, OCP and CadQuery included (about 400 MB",
          "before any model is read).", "",
          "| " + " | ".join(h for _, h in COLUMNS) + " |",
          "|" + "---|" * len(COLUMNS)]
    for r in results:
        md.append("| " + " | ".join(f"`{r[k]}`" if k == "case" else str(r[k]) for k, _ in COLUMNS) + " |")
    md.append("")
    return "\n".join(md)


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--case":
        print(json.dumps(measure(argv[1], int(argv[2]))))
        return 0
    cases = QUICK if "--quick" in argv else FULL
    results = []
    for kind, n in cases:
        out = subprocess.run([sys.executable, __file__, "--case", kind, str(n)], capture_output=True, text=True)
        if out.returncode:
            print(out.stderr, file=sys.stderr)
            return 1
        r = json.loads(out.stdout.strip().splitlines()[-1])
        print(json.dumps(r))
        results.append(r)
    info = machine()
    if "--quick" not in argv:
        (DOCS / "performance.json").write_text(json.dumps({"machine": info, "cases": results}, indent=2) + "\n")
        (DOCS / "performance.md").write_text(render(results, info))
        print("wrote docs/performance.md, docs/performance.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
