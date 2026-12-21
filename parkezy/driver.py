"""Driver side: bookings and vehicles."""
from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file
from flask_login import current_user, login_required

from .extensions import db
from .models import Booking, Vehicle, VehicleCatalog
from .services import BookingError, book_slot as create_booking

bp = Blueprint("driver", __name__)


def _json():
    return request.get_json(silent=True) or {}


@bp.route("/user_dashboard")
@login_required
def dashboard():
    bookings = (
        Booking.query.filter_by(user_id=current_user.user_id)
        .order_by(Booking.booking_dt.desc())
        .all()
    )
    return render_template("user_dashboard.html", bookings=bookings, name=current_user.name)


@bp.route("/book_slot", methods=["POST"])
@login_required
def book_slot():
    data = _json()
    try:
        duration = int(data.get("duration") or 0)
        booking = create_booking(current_user.user_id, data.get("startTime"), duration)
    except BookingError as e:
        return jsonify(success=False, message=str(e)), 400
    except (TypeError, ValueError):
        return jsonify(success=False, message="Duration must be a number of minutes."), 400
    return jsonify(
        success=True,
        booking_id=booking.booking_id,
        slot=booking.slot,
        start_time=booking.start_time,
        end_time=booking.end_time,
        duration=booking.duration,
    )


@bp.route("/get_makes")
@login_required
def get_makes():
    makes = db.session.query(VehicleCatalog.make).distinct().order_by(VehicleCatalog.make)
    return jsonify([m for (m,) in makes])


@bp.route("/get_models", methods=["POST"])
@login_required
def get_models():
    make = request.form.get("make") or _json().get("make")
    models = (
        db.session.query(VehicleCatalog.model)
        .filter_by(make=make)
        .distinct()
        .order_by(VehicleCatalog.model)
    )
    return jsonify([m for (m,) in models])


@bp.route("/add_vehicle", methods=["POST"])
@login_required
def add_vehicle():
    data = _json()
    make, model, license_ = (str(data.get(k) or "").strip() for k in ("make", "model", "license"))
    if not make or not model or not license_:
        return jsonify(success=False, message="Fill in make, model and license plate."), 400
    db.session.add(Vehicle(user_id=current_user.user_id, make=make, model=model, license=license_.upper()))
    db.session.commit()
    return jsonify(success=True, message="Vehicle added successfully")


@bp.route("/get_vehicles")
@login_required
def get_vehicles():
    vehicles = Vehicle.query.filter_by(user_id=current_user.user_id).all()
    return jsonify(
        [{"id": v.id, "make": v.make, "model": v.model, "license": v.license} for v in vehicles]
    )


@bp.route("/delete_vehicle/<vehicle_id>", methods=["DELETE"])
@login_required
def delete_vehicle(vehicle_id):
    vehicle = db.session.get(Vehicle, vehicle_id)
    if not vehicle:
        return jsonify(success=False, message="Vehicle not found"), 404
    if vehicle.user_id != current_user.user_id:
        return jsonify(success=False, message="Unauthorized"), 403
    db.session.delete(vehicle)
    db.session.commit()
    return jsonify(success=True, message="Vehicle deleted successfully")


@bp.route("/frames/<name>.jpg")
@login_required
def frame(name):
    """Latest annotated camera frame written by the detector.

    "operator" shows detections and alerts (managers only); "driver" shows slot outlines.
    """
    if name not in {"operator", "driver"} or (name == "operator" and not current_user.is_manager):
        abort(404)
    path = current_app.config["FRAMES_DIR"] / f"{name}.jpg"
    if not path.exists():
        abort(404)
    return send_file(path, mimetype="image/jpeg", max_age=0)
