from detector.camera import CameraProfile, Obstruction, Slot
from detector.logic import EMPTY, FILLED, Detection, estimate_distance, evaluate, point_in_polygon

SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10)]


def profile(rule="box_center_in_slot", obstruction=None):
    return CameraProfile(
        name="test", video="", model="",
        slots=[Slot(1, SQUARE), Slot(2, [(20, 0), (30, 0), (30, 10), (20, 10)])],
        occupancy_rule=rule, obstruction=obstruction or Obstruction(),
    )


def test_point_in_polygon():
    assert point_in_polygon((5, 5), SQUARE)
    assert point_in_polygon((10, 5), SQUARE)  # edge counts
    assert not point_in_polygon((15, 5), SQUARE)


def test_car_center_in_slot_fills_it():
    result = evaluate([Detection(2, 2, 8, 8, "car")], profile())
    assert result.statuses == {1: FILLED, 2: EMPTY}
    assert result.available == 1


def test_non_vehicles_are_ignored():
    assert evaluate([Detection(2, 2, 8, 8, "person")], profile()).statuses[1] == EMPTY


def test_car_outside_slots_is_moving():
    result = evaluate([Detection(40, 40, 50, 50, "car")], profile())
    assert result.moving and result.available == 2


def test_slot_center_in_box_rule_can_cover_two_slots():
    result = evaluate([Detection(0, 0, 30, 10, "car")], profile("slot_center_in_box"))
    assert result.statuses == {1: FILLED, 2: FILLED}


def test_distance_is_triangle_similarity():
    assert estimate_distance(142, 1472, 142) == 1472
    assert estimate_distance(142, 1472, 0) == float("inf")


def test_close_vehicle_is_flagged_as_obstruction_not_parked():
    # Height 200px -> distance 142*1472/200 ~ 1045 < 1500
    obs = Obstruction(enabled=True, min_distance=1500)
    result = evaluate([Detection(0, 0, 10, 200, "car")], profile(obstruction=obs))
    assert len(result.obstructions) == 1
    assert result.statuses[1] == EMPTY


def test_bundled_camera_profiles_load():
    for path in ("cameras/demo.json", "cameras/main.json"):
        cam = CameraProfile.load(path)
        assert cam.slots and all(len(s.polygon) == 4 for s in cam.slots)
