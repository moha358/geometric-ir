"""geometric-ir: correspondence, provenance and geometric assertions across CAD, USD and verifiers.

The core package is pure Python. It must never import ``OCP`` (OCCT) or ``pxr`` (OpenUSD);
native bindings live only in ``geometric_ir.adapters`` submodules (ADR 0001).
"""

from .io import IRFormatError, dump, dumps, load, loads
from .model import (
    IDENTITY,
    BRep,
    Discretisation,
    DiscretisationSettings,
    DiscretisedDefinition,
    Document,
    EdgeRecord,
    Extractor,
    FacePatch,
    FaceRecord,
    Feature,
    Inferred,
    MassProperties,
    Observed,
    Occurrence,
    PartDefinition,
    PersistentId,
    Proposition,
    Provenance,
    Relation,
    Subject,
    Tool,
    TopologyCounts,
)
from .validate import SCHEMA_VERSION, ValidationError, ValidationIssue, check, validate, validate_report

__version__ = "0.1.3"


def json_schema_path():
    """Path-like resource of the published JSON Schema for schema_version 0.3 (structure only)."""
    from importlib.resources import files

    return files(__name__) / "schema" / "ir-0.3.schema.json"


__all__ = [
    "IDENTITY", "SCHEMA_VERSION", "BRep", "Discretisation", "DiscretisationSettings", "DiscretisedDefinition",
    "Document", "EdgeRecord", "Extractor", "FacePatch", "FaceRecord", "Feature", "IRFormatError", "Inferred",
    "MassProperties", "Observed", "Occurrence", "PartDefinition", "PersistentId", "Proposition", "Provenance",
    "Relation", "Subject", "Tool", "TopologyCounts", "ValidationError", "ValidationIssue", "__version__", "check",
    "dump", "dumps", "json_schema_path", "load", "loads", "validate", "validate_report",
]
