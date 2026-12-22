"""Operator (manager) side: live lot, bookings, violations, drivers, cameras."""
from datetime import datetime

from flask import Blueprint, current_app, jsonify, render_template, request

from .auth import manager_required
from .extensions import db
from .models import ROLE_DRIVER, Alert, Booking, User, Vehicle
from .services import (dashboard_stats, detector_status, lot_overview, slot_tiles,
                       todays_bookings)
from .ui import with_toast

bp = Blueprint("admin", __name__)


def _people(bookings):
    """Map user_id -> User and vehicle_id -> Vehicle for a list of bookings."""
    users = {u.user_id: u for u in User.query.filter(User.user_id.in_({b.user_id for b in bookings}))}
    vehicles = {v.id: v for v in Vehicle.query.filter(Vehicle.id.in_({b.vehicle_id for b in bookings if b.vehicle_id}))}
    return users, vehicles


def _bookings_context(limit=None):
    query = todays_bookings().order_by(Booking.start_time.desc())
    bookings = query.limit(limit).all() if limit else query.all()
    users, vehicles = _people(bookings)
    return {"bookings": bookings, "users": users, "vehicles": vehicles}


def _live_context():
    return {
        "stats": dashboard_stats(),
        "tiles": slot_tiles(),
        "detector": detector_status(current_app.config["FRAMES_DIR"]),
    }


@bp.route("/dashboard")
@manager_required
def dashboard():
    alerts = Alert.query.order_by(Alert.resolved, Alert.date_time.desc()).limit(3).all()
    return render_template("operator/dashboard.html", active="live", alerts=alerts,
                           **_live_context(), **_bookings_context(limit=5))


@bp.route("/partials/live")
@manager_required
def live_partial():
    """KPIs, slot map and detector status, polled every 2 seconds."""
    return render_template("operator/_live.html", **_live_context())


@bp.route("/partials/bookings")
@manager_required
def bookings_partial():
    return render_template("operator/_bookings_list.html", **_bookings_context(limit=5))


@bp.route("/bookings")
@manager_required
def bookings():
    return render_template("operator/bookings.html", active="bookings", **_bookings_context())


@bp.route("/violations")
@manager_required
def violations():
    alerts = Alert.query.order_by(Alert.resolved, Alert.date_time.desc()).all()
    return render_template("operator/violations.html", active="violations", alerts=alerts)


@bp.route("/violations/<int:alert_id>/resolve", methods=["POST"])
@manager_required
def resolve_violation(alert_id):
    alert = db.get_or_404(Alert, alert_id)
    alert.resolved = True
    db.session.commit()
    return with_toast(render_template("operator/_violation_row.html", alert=alert), "Marked as resolved")


@bp.route("/drivers")
@manager_required
def drivers():
    query = (request.args.get("q") or "").strip()
    users = User.query.filter_by(privilege=ROLE_DRIVER)
    if query:
        users = users.filter(User.name.ilike(f"%{query}%") | User.username.ilike(f"%{query}%"))
    users = users.order_by(User.name).all()
    vehicles = {}
    for v in Vehicle.query.filter(Vehicle.user_id.in_([u.user_id for u in users])):
        vehicles.setdefault(v.user_id, []).append(v)
    template = "operator/_drivers_table.html" if request.headers.get("HX-Request") else "operator/drivers.html"
    return render_template(template, active="drivers", drivers=users, vehicles=vehicles, q=query)


@bp.route("/cameras")
@manager_required
def cameras():
    import os

    from detector.camera import CameraProfile

    path = os.getenv("PARKEZY_CAMERA", "cameras/demo.json")
    try:
        camera, error = CameraProfile.load(path), None
    except (OSError, ValueError, KeyError) as e:
        camera, error = None, str(e)
    return render_template("operator/cameras.html", active="cameras", camera=camera, camera_path=path,
                           error=error, detector=detector_status(current_app.config["FRAMES_DIR"]))


# JSON API (used by tests and handy for integrations)

@bp.route("/refresh")
@manager_required
def refresh_parking_lot_overview():
    overview = lot_overview()
    slots = overview.pop("slots")
    return jsonify(
        slot_statuses=[{"slot": s.slot, "status": s.status} for s in slots],
        last_updated_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        **overview,
    )


@bp.route("/get_users")
@manager_required
def get_users():
    users = User.query.filter_by(privilege=ROLE_DRIVER).order_by(User.name).all()
    return jsonify([{"id": u.user_id, "name": u.name} for u in users])


@bp.route("/get_user_vehicles/<user_id>")
@manager_required
def get_user_vehicles(user_id):
    vehicles = Vehicle.query.filter_by(user_id=user_id).all()
    return jsonify(
        [{"serialNo": v.id, "make": v.make, "model": v.model, "license": v.license} for v in vehicles]
    )
