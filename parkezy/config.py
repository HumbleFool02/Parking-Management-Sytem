"""Application settings, read from environment variables (see .env.example)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


class Config:
    APP_TITLE = os.getenv("PARKEZY_APP_TITLE", "ParkEzy")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{INSTANCE_DIR / 'parkezy.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Show the demo accounts on the sign-in page.
    SHOW_DEMO_LOGINS = os.getenv("PARKEZY_SHOW_DEMO_LOGINS", "1") == "1"
    # Where the detector drops its latest annotated frames for the dashboard.
    FRAMES_DIR = Path(os.getenv("PARKEZY_FRAMES_DIR", INSTANCE_DIR / "frames"))
    # One picture per violation, taken when it is raised.
    SNAPSHOTS_DIR = Path(os.getenv("PARKEZY_SNAPSHOTS_DIR", INSTANCE_DIR / "snapshots"))


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
