from parkezy.models import SLOT_FILLED
from parkezy.services import sync_slots


def test_login_routes_by_role(client):
    assert client.post("/login", data={"username": "operator", "password": "secret1"}).location.endswith("/dashboard")
    client.post("/logout")
    assert client.post("/login", data={"username": "driver", "password": "secret1"}).location.endswith("/user_dashboard")


def test_bad_login_shows_error(client):
    res = client.post("/login", data={"username": "operator", "password": "nope"})
    assert res.status_code == 200
    assert b"Login failed" in res.data


def test_register_then_login(client):
    res = client.post("/register", data={"name": "Asha", "username": "asha", "password": "longpass"})
    assert res.status_code == 302
    assert client.post("/login", data={"username": "asha", "password": "longpass"}).status_code == 302


def test_pages_render(operator):
    assert operator.get("/dashboard").status_code == 200


def test_driver_cannot_open_operator_pages(driver):
    assert driver.get("/dashboard").status_code == 403
    assert driver.get("/refresh").status_code == 403
    assert driver.get("/user_dashboard").status_code == 200


def test_refresh_reflects_detector_output(operator, app):
    sync_slots({1: SLOT_FILLED, 2: SLOT_FILLED})
    data = operator.get("/refresh").get_json()
    assert data["total_slots"] == 4
    assert data["occupied_slots"] == 2
    assert data["empty_slots"] == 2
    assert data["occupancy_percentage"] == 50.0


def test_booking_assigns_free_slot_and_rejects_when_full(driver):
    slots = set()
    for _ in range(4):
        res = driver.post("/book_slot", json={"startTime": "10:00", "duration": 60})
        assert res.status_code == 200, res.get_json()
        slots.add(res.get_json()["slot"])
    assert slots == {1, 2, 3, 4}
    full = driver.post("/book_slot", json={"startTime": "10:30", "duration": 30})
    assert full.status_code == 400
    # A later, non-overlapping window is free again.
    assert driver.post("/book_slot", json={"startTime": "11:00", "duration": 30}).status_code == 200


def test_booking_validation(driver):
    assert driver.post("/book_slot", json={"startTime": "nope", "duration": 30}).status_code == 400
    assert driver.post("/book_slot", json={"startTime": "23:30", "duration": 60}).status_code == 400
    assert driver.post("/book_slot", json={"startTime": "10:00", "duration": 0}).status_code == 400


def test_vehicle_crud(driver):
    makes = driver.get("/get_makes").get_json()
    assert "Porsche" in makes
    assert driver.post("/get_models", data={"make": "Porsche"}).get_json()
    assert driver.post("/add_vehicle", json={"make": "Porsche", "model": "718", "license": "mh01ab1"}).status_code == 200
    vehicles = driver.get("/get_vehicles").get_json()
    added = next(v for v in vehicles if v["model"] == "718")
    assert added["license"] == "MH01AB1"
    assert driver.delete(f"/delete_vehicle/{added['id']}").status_code == 200


def test_operator_sees_driver_vehicles(operator):
    users = operator.get("/get_users").get_json()
    driver_id = next(u["id"] for u in users if u["name"] == "Demo Driver")
    assert operator.get(f"/get_user_vehicles/{driver_id}").get_json()[0]["make"] == "Honda"


def test_seed_sample_adds_drivers_and_bookings(app):
    from datetime import datetime

    from parkezy.cli import seed_sample
    from parkezy.models import Booking, User

    added = seed_sample("secret1", now=datetime.now().replace(hour=10, minute=0))
    assert User.query.filter_by(username="asha").first()
    # The test lot has 4 slots, so only bookings for slots 1-4 are made.
    assert added == Booking.query.count() == 2
    assert seed_sample("secret1", now=datetime.now().replace(hour=23, minute=50)) == 0  # past midnight


def test_seed_sample_runs_once_a_day(app):
    from datetime import datetime

    from parkezy.cli import seed_sample

    noon = datetime.now().replace(hour=12, minute=0)
    assert seed_sample("secret1", now=noon) == 2
    assert seed_sample("secret1", now=noon) == 0
