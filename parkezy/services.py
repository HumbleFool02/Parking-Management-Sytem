"""Business logic shared by the routes, kept out of the view functions."""
import random
from datetime import datetime, timedelta

from .extensions import db
from .models import SLOT_EMPTY, SLOT_FILLED, Booking, SlotStatus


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


def todays_bookings(query=None):
    query = query or Booking.query
    start = datetime.combine(datetime.now().date(), datetime.min.time())
    return query.filter(Booking.booking_dt >= start, Booking.booking_dt < start + timedelta(days=1))


class BookingError(ValueError):
    pass


def book_slot(user_id: str, start_time: str, duration: int) -> Booking:
    """Book a random free slot for today between start_time and start_time + duration."""
    try:
        start = datetime.strptime(start_time, "%H:%M")
    except (TypeError, ValueError):
        raise BookingError("Start time must look like HH:MM.")
    if duration <= 0:
        raise BookingError("Duration must be more than 0 minutes.")
    end = start + timedelta(minutes=duration)
    if end.date() != start.date():
        raise BookingError("Bookings can't run past midnight.")
    end_time = end.strftime("%H:%M")

    overlapping = {
        b.slot
        for b in todays_bookings().filter(
            Booking.start_time < end_time, Booking.end_time > start_time
        )
    }
    free = [s.slot for s in SlotStatus.query.all() if s.slot not in overlapping]
    if not free:
        raise BookingError("No slots are free at that time.")

    booking = Booking(
        user_id=user_id,
        slot=random.choice(free),
        start_time=start_time,
        end_time=end_time,
        duration=duration,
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
