"""Camera profiles: everything the detector needs to know about one camera.

A profile is a JSON file in cameras/ holding the video source, the frame
preprocessing, the parking-slot polygons, the no-parking zones and the
violation settings.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

Point = tuple[int, int]


@dataclass
class Slot:
    id: int
    polygon: list[Point]
    label_at: Point | None = None

    @property
    def center(self) -> Point:
        # Midpoint of the first and third corners, as in the original detector.
        (x1, y1), (x2, y2) = self.polygon[0], self.polygon[2]
        return (x1 + x2) // 2, (y1 + y2) // 2

    @property
    def label_point(self) -> Point:
        if self.label_at:
            return self.label_at
        xs, ys = zip(*self.polygon)
        return min(xs), min(ys) - 6


@dataclass
class Zone:
    """An area where vehicles may pass but not stop, such as a fire lane or loading bay.

    A vehicle that stays still inside it for `max_stop_seconds` is an illegal stop.
    """

    name: str
    polygon: list[Point]
    max_stop_seconds: float = 30

    @property
    def label_point(self) -> Point:
        xs, ys = zip(*self.polygon)
        return min(xs) + 4, min(ys) - 6


@dataclass
class Tracking:
    """How vehicles are followed from frame to frame."""

    # A vehicle counts as stopped while its center stays within this many pixels.
    stationary_px: float = 20
    # Keep a vehicle that the model misses for up to this many seconds.
    max_missing_seconds: float = 3
    # Boxes that overlap at least this much (intersection over union) are the same vehicle.
    min_iou: float = 0.3


@dataclass
class Obstruction:
    """Triangle-similarity distance check: d = f * R / r.

    A car whose estimated distance from the camera is below `min_distance` is
    too close to the lens: it blocks the view or is stopped where it shouldn't be.
    """

    enabled: bool = False
    focal_length_px: float = 1472
    object_height: float = 142
    min_distance: float = 1500
    calibration_offset: float = 0
    # Raise an alert only after the view stays blocked this long.
    min_seconds: float = 2


@dataclass
class CameraProfile:
    name: str
    video: str
    model: str
    slots: list[Slot]
    resize: tuple[int, int] | None = None
    crop: dict | None = None
    frame_skip: int = 5
    background: str | None = None
    occupancy_rule: str = "box_center_in_slot"
    vehicle_classes: list[str] = field(default_factory=lambda: ["car"])
    large_vehicle_classes: list[str] = field(default_factory=lambda: ["bus", "truck", "motorcycle"])
    obstruction: Obstruction = field(default_factory=Obstruction)
    zones: list[Zone] = field(default_factory=list)
    tracking: Tracking = field(default_factory=Tracking)

    @classmethod
    def load(cls, path: str | Path) -> "CameraProfile":
        path = resolve(path)
        raw = json.loads(path.read_text())
        raw["slots"] = [
            Slot(
                id=s["id"],
                polygon=[tuple(p) for p in s["polygon"]],
                label_at=tuple(s["label_at"]) if s.get("label_at") else None,
            )
            for s in raw["slots"]
        ]
        raw["obstruction"] = Obstruction(**(raw.get("obstruction") or {}))
        raw["zones"] = [
            Zone(name=z["name"], polygon=[tuple(p) for p in z["polygon"]],
                 max_stop_seconds=z.get("max_stop_seconds", 30))
            for z in raw.get("zones") or []
        ]
        raw["tracking"] = Tracking(**(raw.get("tracking") or {}))
        if raw.get("resize"):
            raw["resize"] = tuple(raw["resize"])
        if raw["occupancy_rule"] not in RULES:
            raise ValueError(f"occupancy_rule must be one of {sorted(RULES)}")
        return cls(**raw)


RULES = {
    # A slot is taken when the detected car's center lies inside the slot polygon.
    # Works for angled street-level cameras.
    "box_center_in_slot",
    # A slot is taken when the slot's center lies inside the car's bounding box.
    # The original ParkEzy rule, for small slots seen from above.
    "slot_center_in_box",
}


def resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else ROOT / path
