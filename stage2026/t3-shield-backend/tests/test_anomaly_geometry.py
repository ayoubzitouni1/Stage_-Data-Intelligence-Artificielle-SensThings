"""Geometry helpers — pure functions, no infrastructure."""

from app.services.anomaly.events import Position
from app.services.anomaly.geometry import (
    angle_diff_deg,
    distance_m,
    heading_deg,
    point_in_polygon,
    speed_mps,
)

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]


def test_distance():
    assert distance_m(Position(x=0, y=0), Position(x=3, y=4)) == 5.0


def test_speed():
    assert speed_mps(Position(x=0, y=0), Position(x=10, y=0), 5.0) == 2.0
    assert speed_mps(Position(x=0, y=0), Position(x=10, y=0), 0.0) is None


def test_heading():
    assert heading_deg(Position(x=0, y=0), Position(x=1, y=0)) == 0.0
    assert heading_deg(Position(x=0, y=0), Position(x=0, y=1)) == 90.0
    assert heading_deg(Position(x=0, y=0), Position(x=0, y=0)) is None


def test_angle_diff_wraps():
    assert angle_diff_deg(10, 350) == 20.0
    assert angle_diff_deg(0, 180) == 180.0
    assert angle_diff_deg(90, 90) == 0.0


def test_point_in_polygon():
    assert point_in_polygon(Position(x=5, y=5), SQUARE)
    assert not point_in_polygon(Position(x=15, y=5), SQUARE)
    assert not point_in_polygon(Position(x=-1, y=-1), SQUARE)
