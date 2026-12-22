"""`flask` commands: `flask seed` loads demo data, `flask reset-db` starts over."""
import csv
import os
from datetime import datetime, timedelta
from pathlib import Path

import click

from .extensions import bcrypt, db
from .models import ROLE_DRIVER, ROLE_MANAGER, SLOT_EMPTY, Booking, SlotStatus, User, Vehicle, VehicleCatalog

CATALOG_CSV = Path(__file__).parent / "data" / "vehicle_catalog.csv"

DEMO_USERS = [
    # (username, name, role)
    ("operator", "Demo Operator", ROLE_MANAGER),
    ("driver", "Demo Driver", ROLE_DRIVER),
]


def load_catalog() -> int:
    if VehicleCatalog.query.first():
        return 0
    with open(CATALOG_CSV, newline="") as f:
        rows = [VehicleCatalog(**row) for row in csv.DictReader(f)]
    db.session.add_all(rows)
    return len(rows)


def seed(slot_count: int, password: str) -> None:
    added = load_catalog()
    click.echo(f"Vehicle catalog: {added or 'already loaded'}")

    for username, name, role in DEMO_USERS:
        if not User.query.filter_by(username=username).first():
            db.session.add(
                User(
                    username=username,
                    name=name,
                    privilege=role,
                    password=bcrypt.generate_password_hash(password).decode(),
                )
            )
            click.echo(f"User: {username} ({'operator' if role == ROLE_MANAGER else 'driver'})")
    db.session.flush()

    driver = User.query.filter_by(username="driver").first()
    if driver and not Vehicle.query.filter_by(user_id=driver.user_id).first():
        db.session.add(Vehicle(user_id=driver.user_id, make="Honda", model="City", license="MH01-AB1234"))

    for n in range(1, slot_count + 1):
        if not db.session.get(SlotStatus, n):
            db.session.add(SlotStatus(slot=n, status=SLOT_EMPTY))
    db.session.commit()
    click.echo(f"Slots: {slot_count}")


# Made-up drivers for a lived-in demo: (username, name, make, model, plate)
SAMPLE_DRIVERS = [
    ("asha", "Asha Menon", "Hyundai", "Creta", "MH02-CD4521"),
    ("rahul", "Rahul Desai", "Maruti Suzuki", "Baleno", "MH04-EF9087"),
    ("neha", "Neha Kulkarni", "Tata", "Nexon", "MH12-GH3310"),
]
# (driver index, slot, minutes from now, duration); index 0 is the demo driver
SAMPLE_BOOKINGS = [(0, 3, -20, 90), (1, 9, -5, 120), (2, 6, 30, 60), (3, 11, 60, 45), (1, 2, 150, 60)]


def seed_sample(password: str, now: datetime | None = None) -> int:
    """Add a few drivers and today's bookings around the current time. Returns bookings added.

    Bookings are only added to a day that has none, so running it twice is harmless.
    """
    from .services import todays_bookings

    users = [User.query.filter_by(username="driver").first()]
    for username, name, make, model, plate in SAMPLE_DRIVERS:
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username, name=name, privilege=ROLE_DRIVER,
                        password=bcrypt.generate_password_hash(password).decode())
            db.session.add(user)
            db.session.flush()
            db.session.add(Vehicle(user_id=user.user_id, make=make, model=model, license=plate))
        users.append(user)
    db.session.flush()

    now = (now or datetime.now()).replace(second=0, microsecond=0)
    if todays_bookings().count():
        db.session.commit()
        return 0
    slots = {s.slot for s in SlotStatus.query}
    added = 0
    for index, slot, offset, minutes in SAMPLE_BOOKINGS:
        start = now + timedelta(minutes=offset)
        end = start + timedelta(minutes=minutes)
        user = users[index]
        if user is None or slot not in slots or start.date() != now.date() or end.date() != now.date():
            continue  # skip bookings that would cross midnight
        vehicle = Vehicle.query.filter_by(user_id=user.user_id).first()
        db.session.add(Booking(user_id=user.user_id, slot=slot, start_time=f"{start:%H:%M}",
                               end_time=f"{end:%H:%M}", duration=minutes,
                               vehicle_id=vehicle.id if vehicle else None))
        added += 1
    db.session.commit()
    return added


def register(app):
    @app.cli.command("seed")
    @click.option("--camera", default=lambda: os.getenv("PARKEZY_CAMERA", "cameras/demo.json"),
                  help="Camera profile whose slots to create.")
    @click.option("--password", default=lambda: os.getenv("DEMO_PASSWORD", "parkezy"),
                  help="Password for the demo accounts.")
    @click.option("--sample", is_flag=True, help="Also add sample drivers and today's bookings.")
    def seed_command(camera, password, sample):
        """Load the vehicle catalog, demo accounts and parking slots."""
        from detector.camera import CameraProfile

        seed(len(CameraProfile.load(camera).slots), password)
        if sample:
            click.echo(f"Sample bookings: {seed_sample(password)}")

    @app.cli.command("reset-db")
    @click.confirmation_option(prompt="This deletes every user, booking and slot. Continue?")
    def reset_db():
        """Drop and recreate all tables."""
        db.drop_all()
        db.create_all()
        click.echo("Database reset.")
