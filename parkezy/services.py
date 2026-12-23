"""Business logic shared by the routes, kept out of the view functions."""
import random
from datetime import datetime, timedelta

from .extensions import db
from .models import SLOT_EMPTY, SLOT_FILLED, Alert, Booking, SlotStatus


def lot_overview() -> dict:
    """Current occupancy numbers for the operator dashboard."""
    slots = SlotStatus.query.order_by(SlotStatus.slot).all()
    occupied = sum(1 for s in slots if s.status == SLOT_FILLED)
    empty = sum(1 for s in slots if s.status == SLOT_EMPTY)
    total = len(slots)
    return {
        "slots": slots,
        "total_slots": total,
        "occupied_slots": occupied,
        "empty_slots": empty,
        "occupancy_percentage": round(occupied * 100 / total, 2) if total else 0.0,
    }


def _now_hhmm() -> str:
    return datetime.now().strftime("%H:%M")


def slot_tiles() -> list[dict]:
    """Slots for the slot map: free, taken (camera sees a car) or booked (reserved right now)."""
    now = _now_hhmm()
    booked_now = {
        b.slot for b in todays_bookings().filter(Booking.start_time <= now, Booking.end_time > now)
    }
    tiles = []
    for s in SlotStatus.query.order_by(SlotStatus.slot):
        if s.status == SLOT_FILLED:
            state, label = "taken", "Taken"
        elif s.slot in booked_now:
            state, label = "booked", "Booked"
        else:
            state, label = "free", "Free"
        tiles.append({"id": s.slot, "state": state, "label": label})
    return tiles


def dashboard_stats() -> dict:
    overview = lot_overview()
    overview.pop("slots")
    now = _now_hhmm()
    bookings = todays_bookings()
    start_of_day = datetime.combine(datetime.now().date(), datetime.min.time())
    alerts_today = Alert.query.filter(Alert.date_time >= start_of_day)
    return {
        **overview,
        "bookings_today": bookings.count(),
        "bookings_upcoming": bookings.filter(Booking.start_time > now).count(),
        "open_alerts": Alert.query.filter_by(resolved=False).count(),
        "alerts_today": alerts_today.count(),
        "updated_at": datetime.now().strftime("%H:%M:%S"),
    }


def free_slots_between(start_time: str, end_time: str) -> list[int]:
    # Times are "HH:MM" strings, which sort correctly as text, so the overlap test is a string compare.
    overlapping = {
        b.slot
        for b in todays_bookings().filter(
            Booking.start_time < end_time, Booking.end_time > start_time
        )
    }
    return [s.slot for s in SlotStatus.query.order_by(SlotStatus.slot) if s.slot not in overlapping]


def end_time_for(start_time: str, duration: int) -> str:
    """HH:MM after `duration` minutes. Raises BookingError for bad input or past midnight."""
    try:
        start = datetime.strptime(start_time or "", "%H:%M")
    except ValueError:
        raise BookingError("Pick a start time.") from None
    if duration <= 0:
        raise BookingError("Pick how long you'll stay.")
    end = start + timedelta(minutes=duration)
    if end.date() != start.date():
        raise BookingError("Bookings can't run past midnight.")
    return end.strftime("%H:%M")


def detector_status(frames_dir) -> dict:
    """The detector is live if it wrote a frame in the last 15 seconds."""
    path = frames_dir / "operator.jpg"
    if not path.exists():
        return {"live": False, "age": None}
    age = datetime.now().timestamp() - path.stat().st_mtime
    return {"live": age < 15, "age": int(age)}


def todays_bookings(query=None):
    query = query or Booking.query
    start = datetime.combine(datetime.now().date(), datetime.min.time())
    return query.filter(Booking.booking_dt >= start, Booking.booking_dt < start + timedelta(days=1))


class BookingError(ValueError):
    pass


def book_slot(user_id: str, start_time: str, duration: int, vehicle_id: str | None = None) -> Booking:
    """Book a random free slot for today between start_time and start_time + duration."""
    end_time = end_time_for(start_time, duration)
    free = free_slots_between(start_time, end_time)
    if not free:
        raise BookingError("No slots are free at that time. Try a different time.")

    booking = Booking(
        user_id=user_id,
        slot=random.choice(free),  # as in the original app: any free slot, picked at random
        start_time=start_time,
        end_time=end_time,
        duration=duration,
        vehicle_id=vehicle_id,
    )
    db.session.add(booking)
    db.session.commit()
    return booking


def sync_slots(statuses: dict[int, str]) -> None:
    """Write detector output ({slot_number: "Empty"|"Filled"}) to the database."""
    existing = {s.slot: s for s in SlotStatus.query.all()}
    for slot, status in statuses.items():
        row = existing.get(int(slot))
        if row is None:
            db.session.add(SlotStatus(slot=int(slot), status=status))
        elif row.status != status:
            row.status = status
    db.session.commit()


# Violations ------------------------------------------------------------------

def open_alert(*, kind: str, message: str, started_at: datetime, camera: str | None = None,
               zone: str | None = None, slot: int | None = None, snapshot: str | None = None,
               track_id: int | None = None) -> Alert:
    alert = Alert(kind=kind, alert=message[:100], date_time=started_at, camera=camera, zone=zone,
                  slot=slot, snapshot=snapshot, track_id=track_id)
    db.session.add(alert)
    db.session.commit()
    return alert


def close_alert(alert_id: int, ended_at: datetime) -> None:
    alert = db.session.get(Alert, alert_id)
    if alert and alert.ended_at is None:
        alert.ended_at = ended_at
        db.session.commit()


def close_stale_alerts(camera: str, ended_at: datetime | None = None) -> int:
    """Close alerts a previous detector run left open (it stopped before they ended)."""
    stale = Alert.query.filter(Alert.camera == camera, Alert.kind.isnot(None), Alert.ended_at.is_(None))
    count = 0
    for alert in stale:
        alert.ended_at = ended_at or datetime.now()
        count += 1
    db.session.commit()
    return count


ALERT_FILTERS = ("open", "ongoing", "resolved", "all")


def alerts_query(status: str = "open", kind: str | None = None):
    """Violations for the log, newest first. `open` means not marked resolved yet."""
    query = Alert.query
    if status == "open":
        query = query.filter(Alert.resolved.is_(False))
    elif status == "ongoing":
        query = query.filter(Alert.kind.isnot(None), Alert.ended_at.is_(None))
    elif status == "resolved":
        query = query.filter(Alert.resolved.is_(True))
    if kind:
        query = query.filter(Alert.kind == kind)
    return query.order_by(Alert.date_time.desc(), Alert.id.desc())
