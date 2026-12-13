"""geometric-ir: correspondence, provenance and geometric assertions across CAD, USD and verifiers.

The core package is pure Python. It must never import ``OCP`` (OCCT) or ``pxr`` (OpenUSD);
native bindings live only in ``geometric_ir.adapters`` submodules (ADR 0001).
"""

__version__ = "0.1.0.dev0"
SCHEMA_VERSION = "0.1"

__all__ = ["SCHEMA_VERSION", "__version__"]
