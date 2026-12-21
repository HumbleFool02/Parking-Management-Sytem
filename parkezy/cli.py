"""`flask` commands: `flask seed` loads demo data, `flask reset-db` starts over."""
import csv
import os
from pathlib import Path

import click

from .extensions import bcrypt, db
from .models import ROLE_DRIVER, ROLE_MANAGER, SLOT_EMPTY, SlotStatus, User, Vehicle, VehicleCatalog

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


def register(app):
    @app.cli.command("seed")
    @click.option("--camera", default=lambda: os.getenv("PARKEZY_CAMERA", "cameras/demo.json"),
                  help="Camera profile whose slots to create.")
    @click.option("--password", default=lambda: os.getenv("DEMO_PASSWORD", "parkezy"),
                  help="Password for the demo accounts.")
    def seed_command(camera, password):
        """Load the vehicle catalog, demo accounts and parking slots."""
        from detector.camera import CameraProfile

        seed(len(CameraProfile.load(camera).slots), password)

    @app.cli.command("reset-db")
    @click.confirmation_option(prompt="This deletes every user, booking and slot. Continue?")
    def reset_db():
        """Drop and recreate all tables."""
        db.drop_all()
        db.create_all()
        click.echo("Database reset.")
