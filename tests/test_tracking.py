import pytest

from detector.camera import CameraProfile, Obstruction, Tracking, Zone
from detector.logic import Detection
from detector.tracking import ILLEGAL_STOP, OBSTRUCTION, Tracker, ViolationMonitor, iou

LANE = Zone("Fire lane", [(0, 0), (100, 0), (100, 100), (0, 100)], max_stop_seconds=10)


def car(x, y, size=20):
    return Detection(x, y, x + size, y + size, "car")


def monitor(**obstruction):
    profile = CameraProfile(name="test", video="", model="", slots=[], zones=[LANE],
                            obstruction=Obstruction(**obstruction),
                            tracking=Tracking(stationary_px=5, max_missing_seconds=3, min_iou=0.3))
    return ViolationMonitor(profile)


def run(mon, frames):
    """frames: list of (time, vehicles, obstructions). Returns (time, action, kind) events."""
    events = []
    for now, vehicles, obstructions in frames:
        state = mon.update(vehicles, obstructions, now)
        events += [(now, e.action, e.incident.kind) for e in state.events]
    return events


def test_iou():
    assert iou(car(0, 0), car(0, 0)) == 1
    assert iou(car(0, 0), car(50, 50)) == 0
    assert 0 < iou(car(0, 0), car(10, 0)) < 1


def test_tracker_keeps_ids_and_tolerates_missed_frames():
    tracker = Tracker(Tracking(max_missing_seconds=2))
    first = tracker.update([car(10, 10)], 0)[0]
    assert tracker.update([], 1) == []  # missed for a second
    again = tracker.update([car(12, 10)], 1.5)[0]
    assert again.id == first.id
    tracker.update([], 4)  # gone for 2.5 s
    assert tracker.tracks == {}


def test_stop_in_zone_raises_one_alert_after_the_limit():
    mon = monitor()
    frames = [(t, [car(40, 40)], []) for t in range(0, 15)]
    events = run(mon, frames)
    assert events == [(10, "opened", ILLEGAL_STOP)]
    assert mon.incidents[(ILLEGAL_STOP, 1)].description == "Car stopped in Fire lane"


def test_alert_closes_when_the_vehicle_leaves():
    mon = monitor()
    frames = [(t, [car(40, 40)], []) for t in range(0, 12)]
    frames += [(t, [], []) for t in range(12, 17)]  # drove off: last seen at 11 s, dropped once 3 s have passed
    assert run(mon, frames) == [(10, "opened", ILLEGAL_STOP), (15, "closed", ILLEGAL_STOP)]


def test_moving_through_the_zone_is_fine():
    mon = monitor()
    frames = [(t, [car(t * 6, 40)], []) for t in range(0, 15)]  # 6 px a second, overlaps frame to frame
    assert run(mon, frames) == []


def test_stopping_outside_the_zone_is_fine():
    mon = monitor()
    assert run(mon, [(t, [car(300, 300)], []) for t in range(0, 30)]) == []


def test_short_detection_gaps_do_not_reset_the_timer():
    mon = monitor()
    frames = [(t, [car(40, 40)] if t % 3 else [], []) for t in range(0, 13)]  # missed every 3rd frame
    assert run(mon, frames) == [(11, "opened", ILLEGAL_STOP)]  # first seen at 1 s


def test_alert_opens_only_on_a_frame_that_shows_the_vehicle():
    mon = monitor()
    frames = [(t, [car(40, 40)], []) for t in range(0, 9)] + [(10, [], []), (11, [car(40, 40)], [])]
    assert run(mon, frames) == [(11, "opened", ILLEGAL_STOP)]


def test_blocked_view_needs_to_last():
    mon = monitor(enabled=True, min_seconds=2)
    blocker = (car(0, 0, 400), 800.0)
    brief = [(0, [], [blocker]), (1, [], []), (5, [], [])]
    assert run(mon, brief) == []
    mon = monitor(enabled=True, min_seconds=2)
    long = [(t, [], [blocker]) for t in range(0, 4)] + [(t, [], []) for t in range(4, 9)]
    assert run(mon, long) == [(2, "opened", OBSTRUCTION), (7, "closed", OBSTRUCTION)]


def test_close_all_ends_open_incidents():
    mon = monitor()
    run(mon, [(t, [car(40, 40)], []) for t in range(0, 11)])
    assert [e.action for e in mon.close_all(11)] == ["closed"]
    assert mon.incidents == {}


def test_profiles_load_zones():
    profile = CameraProfile.load("cameras/demo.json")
    assert [z.name for z in profile.zones] == ["Loading bay", "Crosswalk"]
    assert profile.zones[0].max_stop_seconds == 8
    assert CameraProfile.load("cameras/main.json").obstruction.min_seconds == 2


def test_zoom_keeps_the_frame_shape():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from detector.pipeline import zoom, zoom_name

    frame = np.zeros((500, 1020, 3), np.uint8)
    for box in (car(990, 470, 30), car(0, 0, 10), Detection(0, 0, 1020, 500, "bus")):
        assert zoom(frame, box).shape == (313, 640, 3)
    assert zoom_name("a-1.jpg") == "a-1-zoom.jpg"
