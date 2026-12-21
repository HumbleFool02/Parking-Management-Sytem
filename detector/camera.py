"""Camera profiles: everything the detector needs to know about one camera.

A profile is a JSON file in cameras/ holding the video source, the frame
preprocessing, the parking-slot polygons and the obstruction settings.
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
