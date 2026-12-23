"""Database models.

Table names match the original MySQL schema (parkeasy.sql) so existing data
can still be imported, but keys and types are fixed so the app works on SQLite.
"""
import uuid
from datetime import datetime

from flask_login import UserMixin

from .extensions import db

ROLE_MANAGER = "MNG"
ROLE_DRIVER = "USR"

SLOT_EMPTY = "Empty"
SLOT_FILLED = "Filled"


def short_id(length: int) -> str:
    return uuid.uuid4().hex[:length]


class User(db.Model, UserMixin):
    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)
    # Random public id: bookings, vehicles and sessions refer to this, not to the numeric `id`.
    user_id = db.Column(db.String(10), unique=True, nullable=False, default=lambda: short_id(10))
    name = db.Column(db.String(100), nullable=False)
    privilege = db.Column(db.String(3), nullable=False, default=ROLE_DRIVER)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

    @property
    def is_manager(self) -> bool:
        return self.privilege == ROLE_MANAGER


class SlotStatus(db.Model):
    __tablename__ = "slotStatus"

    slot = db.Column(db.Integer, primary_key=True, autoincrement=False)
    status = db.Column(db.String(20), nullable=False, default=SLOT_EMPTY)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)


class SessionLog(db.Model):
    """One row per login, closed on logout."""

    __tablename__ = "sessionStatus"

    id = db.Column(db.String(8), primary_key=True, default=lambda: short_id(8))
    user_id = db.Column(db.String(10), nullable=False, index=True)
    login = db.Column(db.DateTime, nullable=False, default=datetime.now)
    logout = db.Column(db.DateTime)


class Booking(db.Model):
    __tablename__ = "bookStatus"

    booking_id = db.Column(db.String(8), primary_key=True, default=lambda: short_id(6))
    user_id = db.Column(db.String(10), nullable=False, index=True)
    booking_dt = db.Column(db.DateTime, nullable=False, default=datetime.now)
    slot = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.String(5), nullable=False)  # "HH:MM"
    end_time = db.Column(db.String(5), nullable=False)
    duration = db.Column(db.Integer, nullable=False)  # minutes
    vehicle_id = db.Column(db.String(8))

    @property
    def window(self) -> str:
        return f"{self.start_time}\u2013{self.end_time}"


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.String(8), primary_key=True, default=lambda: short_id(6))
    user_id = db.Column(db.String(10), nullable=False, index=True)
    make = db.Column(db.String(50), nullable=False)
    model = db.Column(db.String(50), nullable=False)
    license = db.Column(db.String(20), nullable=False)


class VehicleCatalog(db.Model):
    """Make / model / variant list used by the "add vehicle" form."""

    __tablename__ = "vehicleDatabase"

    id = db.Column(db.Integer, primary_key=True)
    make = db.Column(db.String(50), index=True)
    model = db.Column(db.String(50))
    variant = db.Column(db.String(50))


ALERT_ILLEGAL_STOP = "illegal_stop"
ALERT_OBSTRUCTION = "obstruction"
ALERT_KINDS = {ALERT_ILLEGAL_STOP: "Illegal stop", ALERT_OBSTRUCTION: "Camera blocked"}


class Alert(db.Model):
    """One violation seen by the detector: from when it started until it ended."""

    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    date_time = db.Column(db.DateTime, nullable=False, default=datetime.now)  # when it started
    alert = db.Column(db.String(100), nullable=False)
    slot = db.Column(db.Integer)
    resolved = db.Column(db.Boolean, nullable=False, default=False)
    kind = db.Column(db.String(20))
    zone = db.Column(db.String(60))
    camera = db.Column(db.String(80))
    ended_at = db.Column(db.DateTime)  # empty while it's still going on
    snapshot = db.Column(db.String(80))  # file name in SNAPSHOTS_DIR
    track_id = db.Column(db.Integer)

    @property
    def ongoing(self) -> bool:
        return self.kind is not None and self.ended_at is None

    @property
    def snapshot_zoom(self) -> str | None:
        """Close-up of the vehicle saved next to the snapshot (see detector/pipeline.py)."""
        return self.snapshot[:-4] + "-zoom.jpg" if self.snapshot else None

    @property
    def kind_label(self) -> str:
        return ALERT_KINDS.get(self.kind, "Alert")

    def duration_seconds(self, now: datetime | None = None) -> int | None:
        if self.kind is None:
            return None
        end = self.ended_at or now or datetime.now()
        return max(0, int((end - self.date_time).total_seconds()))


# Columns added after the first release, as (table, column, SQL type).
# create_all() never alters an existing table, so add them by hand.
ADDED_COLUMNS = [
    ("bookStatus", "vehicle_id", "VARCHAR(8)"),
    ("alerts", "resolved", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("alerts", "kind", "VARCHAR(20)"),
    ("alerts", "zone", "VARCHAR(60)"),
    ("alerts", "camera", "VARCHAR(80)"),
    ("alerts", "ended_at", "TIMESTAMP"),
    ("alerts", "snapshot", "VARCHAR(80)"),
    ("alerts", "track_id", "INTEGER"),
]


def upgrade_schema() -> None:
    inspector = db.inspect(db.engine)
    for table, column, sql_type in ADDED_COLUMNS:
        if not inspector.has_table(table):
            continue
        if column not in {c["name"] for c in inspector.get_columns(table)}:
            db.session.execute(db.text(f'ALTER TABLE "{table}" ADD COLUMN {column} {sql_type}'))
    db.session.commit()
