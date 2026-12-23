"""Pages and HTMX interactions of the redesigned UI."""
import json

import pytest

from parkezy.extensions import db
from parkezy.models import Alert, Booking, Vehicle

HX = {"HX-Request": "true"}


@pytest.mark.parametrize("path", ["/dashboard", "/partials/live", "/partials/bookings", "/bookings",
                                  "/violations", "/drivers", "/cameras"])
def test_operator_pages_render(operator, path):
    assert operator.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/user_dashboard", "/my/bookings", "/my/account", "/vehicles/new"])
def test_driver_pages_render(driver, path):
    assert driver.get(path).status_code == 200


def test_auth_pages_render(client):
    assert b"Sign in" in client.get("/login").data
    assert b"Create an account" in client.get("/register").data


def test_register_shows_field_errors(client):
    res = client.post("/register", data={"name": "", "username": "operator", "password": "x"})
    assert res.status_code == 422
    assert b"That username is taken." in res.data
    assert b"Use at least 8 characters." in res.data


def toast(res):
    return json.loads(res.headers["HX-Trigger"])["toast"]


def test_htmx_booking_returns_card_and_toast(driver):
    vehicle = driver.get("/get_vehicles").get_json()[0]
    res = driver.post("/book_slot", data={"start_time": "09:00", "duration": "60", "vehicle_id": vehicle["id"]}, headers=HX)
    assert res.status_code == 200
    assert b"09:00" in res.data and vehicle["license"].encode() in res.data
    assert toast(res)["message"].startswith("Booked slot")
    assert Booking.query.one().vehicle_id == vehicle["id"]


def test_htmx_booking_error_is_a_toast(driver):
    res = driver.post("/book_slot", data={"start_time": "23:30", "duration": "60"}, headers=HX)
    assert res.status_code == 422
    assert toast(res) == {"message": "Bookings can't run past midnight.", "level": "danger"}


def test_cannot_book_with_someone_elses_vehicle(driver, app):
    other = Vehicle(user_id="someone", make="Tata", model="Nexon", license="X1")
    db.session.add(other)
    db.session.commit()
    driver.post("/book_slot", data={"start_time": "09:00", "duration": "30", "vehicle_id": other.id}, headers=HX)
    assert Booking.query.one().vehicle_id is None


def test_availability_preview(driver):
    res = driver.get("/partials/availability?start_time=10:00&duration=120")
    assert b"10:00 \xe2\x80\x93 12:00" in res.data and b"4 slots free then" in res.data
    assert b"past midnight" in driver.get("/partials/availability?start_time=23:00&duration=120").data


def test_cancel_booking(driver):
    driver.post("/book_slot", data={"start_time": "09:00", "duration": "30"}, headers=HX)
    booking = Booking.query.one()
    res = driver.post(f"/my/bookings/{booking.booking_id}/cancel", headers=HX)
    assert res.status_code == 200 and Booking.query.count() == 0


def test_add_and_remove_vehicle_with_htmx(driver):
    assert b"<option>City</option>" in driver.get("/partials/models?make=Honda").data
    res = driver.post("/vehicles", data={"make": "Tata", "model": "Nexon", "license": "mh01zz9"}, headers=HX)
    assert b"MH01ZZ9" in res.data
    vehicle = Vehicle.query.filter_by(license="MH01ZZ9").one()
    res = driver.delete(f"/delete_vehicle/{vehicle.id}", headers=HX)
    assert b"MH01ZZ9" not in res.data
    assert toast(res)["message"] == "Removed Tata Nexon"


def test_resolve_violation(operator):
    alert = Alert(alert="Vehicle blocking camera view")
    db.session.add(alert)
    db.session.commit()
    assert b"1 open" in operator.get("/dashboard").data
    res = operator.post(f"/violations/{alert.id}/resolve", headers=HX)
    assert b"Resolved" in res.data
    assert db.session.get(Alert, alert.id).resolved


def test_driver_search(operator):
    assert b"Demo Driver" in operator.get("/drivers?q=demo", headers=HX).data
    assert b"No drivers found" in operator.get("/drivers?q=zzz", headers=HX).data


def test_drivers_cannot_resolve_violations(driver):
    assert driver.post("/violations/1/resolve").status_code == 403
