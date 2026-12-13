"""Optional adapters to native CAD / scene libraries (not yet implemented).

Each adapter submodule may import ``OCP`` or ``pxr``. Nothing in the core package may import
an adapter at module level, so ``import geometric_ir`` works without native libraries (ADR 0001).
"""
