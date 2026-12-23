"""Pure slot-occupancy logic, kept free of OpenCV and YOLO so it can be unit tested."""
from __future__ import annotations

from dataclasses import dataclass, field

from .camera import CameraProfile, Point

EMPTY = "Empty"
FILLED = "Filled"


@dataclass
class Detection:
    x1: int
    y1: int
    x2: int
    y2: int
    label: str
    confidence: float = 1.0

    @property
    def center(self) -> Point:
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    def contains(self, point: Point) -> bool:
        x, y = point
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


@dataclass
class FrameResult:
    statuses: dict[int, str]
    parked: list[tuple[Detection, int]] = field(default_factory=list)  # (car, slot id)
    moving: list[Detection] = field(default_factory=list)  # cars not in any slot
    obstructions: list[tuple[Detection, float]] = field(default_factory=list)  # (vehicle, distance)
    vehicles: list[Detection] = field(default_factory=list)  # every vehicle not blocking the view

    @property
    def available(self) -> int:
        return sum(1 for s in self.statuses.values() if s == EMPTY)


def estimate_distance(object_height: float, focal_length: float, apparent_height: float) -> float:
    """Triangle similarity: distance = real height * focal length / height in pixels."""
    if apparent_height <= 0:
        return float("inf")
    return object_height * focal_length / apparent_height


def point_in_polygon(point: Point, polygon: list[Point]) -> bool:
    """Ray casting; points on the edge count as inside (like cv2.pointPolygonTest >= 0)."""
    x, y = point
    inside = False
    n = len(polygon)
    for i in range(n):
        (x1, y1), (x2, y2) = polygon[i], polygon[(i + 1) % n]
        # On a horizontal or sloped edge?
        if min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
            if (x2 - x1) * (y - y1) == (y2 - y1) * (x - x1):
                return True
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x <= x_cross:
                inside = not inside
    return inside


def evaluate(detections: list[Detection], profile: CameraProfile) -> FrameResult:
    """Decide which slots are taken and which vehicles block the camera."""
    result = FrameResult(statuses={slot.id: EMPTY for slot in profile.slots})
    obstruction = profile.obstruction

    for det in detections:
        is_car = any(c in det.label for c in profile.vehicle_classes)
        is_large = any(c in det.label for c in profile.large_vehicle_classes)
        if not (is_car or is_large):
            continue

        if obstruction.enabled:
            distance = (
                estimate_distance(obstruction.object_height, obstruction.focal_length_px, det.height)
                - obstruction.calibration_offset
            )
            if distance < obstruction.min_distance:
                result.obstructions.append((det, distance))
                continue

        result.vehicles.append(det)
        if not is_car:
            continue

        slot_ids = _slots_for(det, profile)
        if not slot_ids:
            result.moving.append(det)
        for slot_id in slot_ids:
            result.statuses[slot_id] = FILLED
            result.parked.append((det, slot_id))

    return result


def _slots_for(det: Detection, profile: CameraProfile) -> list[int]:
    if profile.occupancy_rule == "box_center_in_slot":
        # A car's center can only be in one slot; [:1] guards against overlapping polygons.
        return [s.id for s in profile.slots if point_in_polygon(det.center, s.polygon)][:1]
    # slot_center_in_box: a wide box can cover more than one small slot.
    return [s.id for s in profile.slots if det.contains(s.center)]
