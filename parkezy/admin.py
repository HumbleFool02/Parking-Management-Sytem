"""Operator (manager) side: lot overview, bookings, users."""
from datetime import datetime

from flask import Blueprint, jsonify, render_template
from flask_login import current_user

from .auth import manager_required
from .models import ROLE_DRIVER, User, Vehicle
from .services import lot_overview, todays_bookings

bp = Blueprint("admin", __name__)


@bp.route("/dashboard")
@manager_required
def dashboard():
    overview = lot_overview()
    return render_template(
        "dashboard.html",
        slot_statuses=overview.pop("slots"),
        bookings=todays_bookings().all(),
        name=current_user.name,
        **overview,
    )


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

