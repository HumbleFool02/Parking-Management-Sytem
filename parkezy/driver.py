"""Driver side: find a spot, book it, manage vehicles."""
from datetime import datetime, timedelta

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from .extensions import db
from .models import Booking, Vehicle, VehicleCatalog
from .services import BookingError, detector_status, end_time_for, free_slots_between, lot_overview, todays_bookings
from .services import book_slot as create_booking
from .ui import is_htmx, with_toast

bp = Blueprint("driver", __name__)

DURATIONS = [(30, "30m"), (60, "1h"), (120, "2h"), (240, "4h")]


def _json():
    return request.get_json(silent=True) or {}


def _my_vehicles():
    return Vehicle.query.filter_by(user_id=current_user.user_id).order_by(Vehicle.make).all()


def _next_start() -> str:
    """Next quarter hour from now, as the form's default arrival time."""
    now = datetime.now()
    minutes = (now.minute // 15 + 1) * 15
    start = now.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minutes)
    return start.strftime("%H:%M") if start.date() == now.date() else "23:45"


def _upcoming(user_id):
    now = datetime.now().strftime("%H:%M")
    return (todays_bookings().filter(Booking.user_id == user_id, Booking.end_time > now)
            .order_by(Booking.start_time).first())


@bp.route("/user_dashboard")
@login_required
def dashboard():
    overview = lot_overview()
    return render_template(
        "driver/home.html",
        tab="park",
        overview=overview,
        upcoming=_upcoming(current_user.user_id),
        vehicles=_my_vehicles(),
        vehicles_by_id={v.id: v for v in _my_vehicles()},
        durations=DURATIONS,
        default_start=_next_start(),
        detector=detector_status(current_app.config["FRAMES_DIR"]),
    )


@bp.route("/my/bookings")
@login_required
def bookings():
    rows = (Booking.query.filter_by(user_id=current_user.user_id)
            .order_by(Booking.booking_dt.desc(), Booking.start_time.desc()).all())
    return render_template("driver/bookings.html", tab="bookings", bookings=rows,
                           vehicles_by_id={v.id: v for v in _my_vehicles()})


@bp.route("/my/account")
@login_required
def account():
    return render_template("driver/account.html", tab="account", vehicles=_my_vehicles())


@bp.route("/partials/availability")
@login_required
def availability():
    """'N slots free then' preview under the booking form."""
    try:
        end = end_time_for(request.args.get("start_time"), int(request.args.get("duration") or 0))
        free = len(free_slots_between(request.args["start_time"], end))
        return render_template("driver/_availability.html", start=request.args["start_time"], end=end, free=free)
    except (BookingError, ValueError) as e:
        return render_template("driver/_availability.html", error=str(e))


@bp.route("/book_slot", methods=["POST"])
@login_required
def book_slot():
    form = request.form if request.form else _json()
    vehicle_id = form.get("vehicle_id") or None
    if vehicle_id and not any(v.id == vehicle_id for v in _my_vehicles()):
        vehicle_id = None  # never attach someone else's vehicle
    try:
        duration = int(form.get("duration") or 0)
        # "startTime" is what the original JavaScript client sent; the form uses "start_time".
        booking = create_booking(current_user.user_id, form.get("startTime") or form.get("start_time"),
                                 duration, vehicle_id)
    except BookingError as e:
        if is_htmx():
            return with_toast("", str(e), "danger", 422)
        return jsonify(success=False, message=str(e)), 400
    except (TypeError, ValueError):
        if is_htmx():
            return with_toast("", "Pick how long you'll stay.", "danger", 422)
        return jsonify(success=False, message="Duration must be a number of minutes."), 400

    if is_htmx():
        vehicle = db.session.get(Vehicle, vehicle_id) if vehicle_id else None
        return with_toast(render_template("driver/_upcoming.html", upcoming=booking, vehicle=vehicle),
                          f"Booked slot {booking.slot}, {booking.window}")
    return jsonify(success=True, booking_id=booking.booking_id, slot=booking.slot,
                   start_time=booking.start_time, end_time=booking.end_time, duration=booking.duration)


@bp.route("/my/bookings/<booking_id>/cancel", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.user_id != current_user.user_id:
        abort(403)
    db.session.delete(booking)
    db.session.commit()
    if is_htmx():
        return with_toast("", f"Cancelled your booking for slot {booking.slot}")
    flash(f"Cancelled your booking for slot {booking.slot}", "success")
    return redirect(url_for("driver.bookings"))


# Vehicles

@bp.route("/partials/models")
@login_required
def models_options():
    make = request.args.get("make", "")
    models = (db.session.query(VehicleCatalog.model).filter_by(make=make).distinct()
              .order_by(VehicleCatalog.model))
    return render_template("driver/_model_options.html", models=[m for (m,) in models])


@bp.route("/vehicles", methods=["POST"])
@login_required
def create_vehicle():
    make, model, plate = (str(request.form.get(k) or "").strip() for k in ("make", "model", "license"))
    if not make or not model or not plate:
        return with_toast("", "Fill in make, model and license plate.", "danger", 422)
    db.session.add(Vehicle(user_id=current_user.user_id, make=make, model=model, license=plate.upper()))
    db.session.commit()
    return with_toast(render_template("driver/_vehicles.html", vehicles=_my_vehicles()),
                      f"Added {make} {model}")


@bp.route("/vehicles/new")
@login_required
def new_vehicle():
    makes = db.session.query(VehicleCatalog.make).distinct().order_by(VehicleCatalog.make)
    return render_template("driver/vehicle_new.html", tab="account", makes=[m for (m,) in makes],
                           vehicles=_my_vehicles())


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
    if is_htmx():
        return with_toast(render_template("driver/_vehicles.html", vehicles=_my_vehicles()),
                          f"Removed {vehicle.make} {vehicle.model}")
    return jsonify(success=True, message="Vehicle deleted successfully")


# JSON API (kept for integrations and tests)

@bp.route("/get_makes")
@login_required
def get_makes():
    makes = db.session.query(VehicleCatalog.make).distinct().order_by(VehicleCatalog.make)
    return jsonify([m for (m,) in makes])


@bp.route("/get_models", methods=["POST"])
@login_required
def get_models():
    make = request.form.get("make") or _json().get("make")
    models = (db.session.query(VehicleCatalog.model).filter_by(make=make).distinct()
              .order_by(VehicleCatalog.model))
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
    return jsonify([{"id": v.id, "make": v.make, "model": v.model, "license": v.license}
                    for v in _my_vehicles()])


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
