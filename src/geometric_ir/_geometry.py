"""Vector helpers shared by the analyser and the checker (IEEE 754 float64, no tolerances here)."""
from __future__ import annotations

import math
from collections.abc import Sequence

Vec = Sequence[float]

#: Surface types whose parameters carry an axis (axis_dir and a point on the axis).
AXIAL = {"cylinder": "axis_origin_mm", "cone": "apex_mm", "torus": "center_mm"}


def sub(a: Vec, b: Vec) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a: Vec) -> float:
    return math.sqrt(dot(a, a))


def line_angle(a: Vec, b: Vec) -> float:
    """Angle in [0, pi/2] between the lines spanned by two direction vectors (sign ignored)."""
    return math.atan2(norm(cross(a, b)), abs(dot(a, b)))


def point_line_distance(p: Vec, origin: Vec, direction: Vec) -> float:
    return norm(cross(sub(p, origin), direction)) / norm(direction)


def axis_distance(p1: Vec, d1: Vec, p2: Vec, d2: Vec) -> float:
    """Largest distance of either axis point from the other axis: zero only for the same line."""
    return max(point_line_distance(p2, p1, d1), point_line_distance(p1, p2, d2))


def axis_of(parameters: dict) -> tuple[Vec, Vec] | None:
    """(point on axis, axis direction) of an axial face's parameters, else None."""
    for key in AXIAL.values():
        if key in parameters and "axis_dir" in parameters:
            return parameters[key], parameters["axis_dir"]
    return None
