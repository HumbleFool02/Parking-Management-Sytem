"""Operator (manager) side: live lot, bookings, violations, drivers, cameras."""
import csv
import io
import re
from datetime import datetime

from flask import Blueprint, Response, abort, current_app, jsonify, render_template, request, send_from_directory

from .auth import manager_required
from .extensions import db
from .models import ALERT_KINDS, ROLE_DRIVER, Alert, Booking, User, Vehicle
from .services import (
    ALERT_FILTERS,
    alerts_query,
    dashboard_stats,
    detector_status,
    lot_overview,
    slot_tiles,
    todays_bookings,
)
from .ui import is_htmx, with_toast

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
        "alerts": alerts_query("open").limit(3).all(),
        "alert_cursor": db.session.query(db.func.max(Alert.id)).scalar() or 0,
    }


@bp.route("/dashboard")
@manager_required
def dashboard():
    return render_template("operator/dashboard.html", active="live",
                           **_live_context(), **_bookings_context(limit=5))


@bp.route("/partials/live")
@manager_required
def live_partial():
    """KPIs, slot map, violations and detector status, polled every 2 seconds.

    `since` is the newest alert id the page has seen; a newer one pops a toast.
    """
    context = _live_context()
    body = render_template("operator/_live.html", **context)
    since = request.args.get("since", type=int)
    if since is not None and context["alert_cursor"] > since:
        newest = db.session.get(Alert, context["alert_cursor"])
        return with_toast(body, f"New violation: {newest.alert}", "danger")
    return body


@bp.route("/partials/bookings")
@manager_required
def bookings_partial():
    return render_template("operator/_bookings_list.html", **_bookings_context(limit=5))


@bp.route("/bookings")
@manager_required
def bookings():
    return render_template("operator/bookings.html", active="bookings", **_bookings_context())


def _violation_filters():
    status = request.args.get("status", "open")
    kind = request.args.get("kind") or None
    return (status if status in ALERT_FILTERS else "open"), (kind if kind in ALERT_KINDS else None)


@bp.route("/violations")
@manager_required
def violations():
    """The event log. Polled every 5 seconds for the list only."""
    status, kind = _violation_filters()
    alerts = alerts_query(status, kind).limit(200).all()
    if is_htmx():
        return render_template("operator/_violation_list.html", alerts=alerts, status=status, kind=kind)
    counts = {f: alerts_query(f, kind).count() for f in ALERT_FILTERS}
    return render_template("operator/violations.html", active="violations", alerts=alerts,
                           status=status, kind=kind, counts=counts, kinds=ALERT_KINDS)


def _csv_cell(value):
    """Stop spreadsheet apps from running a cell that starts with = + - or @ as a formula."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@bp.route("/violations.csv")
@manager_required
def violations_csv():
    status, kind = _violation_filters()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["id", "type", "description", "camera", "zone", "started", "ended",
                     "duration_seconds", "resolved", "snapshot"])
    for a in alerts_query(status, kind):
        writer.writerow([a.id, a.kind_label, _csv_cell(a.alert), _csv_cell(a.camera or ""), _csv_cell(a.zone or ""),
                         a.date_time.isoformat(sep=" ", timespec="seconds"),
                         a.ended_at.isoformat(sep=" ", timespec="seconds") if a.ended_at else "",
                         a.duration_seconds() if a.kind else "", "yes" if a.resolved else "no",
                         a.snapshot or ""])
    name = f"parkezy-violations-{datetime.now():%Y%m%d-%H%M}.csv"
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/violations/<int:alert_id>/resolve", methods=["POST"])
@manager_required
def resolve_violation(alert_id):
    alert = db.get_or_404(Alert, alert_id)
    alert.resolved = True
    db.session.commit()
    return with_toast(render_template("operator/_violation_row.html", alert=alert), "Marked as resolved")


SNAPSHOT_NAME = re.compile(r"^[\w.-]+\.jpg$")


@bp.route("/snapshots/<name>")
@manager_required
def snapshot(name):
    """The picture the detector saved when it raised a violation."""
    if not SNAPSHOT_NAME.match(name):  # plain file names only: no paths, no other file types
        abort(404)
    response = send_from_directory(current_app.config["SNAPSHOTS_DIR"], name, mimetype="image/jpeg",
                                   max_age=86400)
    response.cache_control.public = False
    response.cache_control.private = True  # evidence images: browser cache only, never shared caches
    return response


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
