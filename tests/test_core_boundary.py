"""The core package stays pure Python (ADR 0001).

These tests run in every environment. In the `core` pixi environment (GEOMETRIC_IR_CORE_ONLY=1)
they also assert that the native libraries are genuinely not installed, so the core test suite
is known to pass without them.
"""
import ast
import importlib.util
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import geometric_ir

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "geometric_ir"
ADAPTERS = PACKAGE / "adapters"
NATIVE = ("OCP", "pxr", "cadquery")
#: Must not be loaded by `import geometric_ir` either.
NOT_LOADED = NATIVE + ("jsonschema",)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                module = node.module or ""
            else:
                # Resolve relative imports against the importing module's package.
                pkg = path.parent.relative_to(PACKAGE.parent).parts
                module = ".".join(pkg[: len(pkg) - (node.level - 1)] + ((node.module,) if node.module else ()))
            names.add(module)
            # `from geometric_ir import adapters` imports a submodule, not just an attribute.
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def _core_modules() -> list[Path]:
    return sorted(p for p in PACKAGE.rglob("*.py") if ADAPTERS not in p.parents and p.parent != ADAPTERS)


def test_core_modules_exist():
    assert PACKAGE / "__init__.py" in _core_modules()


@pytest.mark.parametrize("path", _core_modules(), ids=lambda p: str(p.relative_to(PACKAGE)))
def test_core_imports_only_the_standard_library(path):
    """Anywhere in a core module, not just at top level: the rule is easier to audit that way.

    Stricter than ADR 0001 requires (no OCP / pxr): the core has no third-party imports at all,
    which also keeps test-only tools such as jsonschema out of it (ADR 0005)."""
    bad = set()
    for name in _imported_modules(path):
        top = name.split(".")[0]
        if name == "geometric_ir.adapters" or name.startswith("geometric_ir.adapters."):
            bad.add(name)
        elif top != "geometric_ir" and top not in sys.stdlib_module_names and top != "__future__":
            bad.add(name)
    assert not bad, f"{path.relative_to(ROOT)} imports {sorted(bad)}"


def test_import_does_not_load_native_libraries():
    code = (
        "import sys, geometric_ir; "
        f"loaded = [m for m in {NOT_LOADED!r} if m in sys.modules]; "
        "print(','.join(loaded))"
    )
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert out.stdout.strip() == ""


def test_version_matches_pyproject():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert geometric_ir.__version__ == meta["project"]["version"]


def test_schema_version():
    assert geometric_ir.SCHEMA_VERSION == "0.3"


@pytest.mark.skipif(os.environ.get("GEOMETRIC_IR_CORE_ONLY") != "1", reason="only in the core-only environment")
@pytest.mark.parametrize("module", NATIVE)
def test_core_environment_has_no_native_libraries(module):
    assert importlib.util.find_spec(module) is None, f"{module} is installed in the core-only environment"
