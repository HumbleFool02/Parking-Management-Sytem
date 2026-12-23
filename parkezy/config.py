"""Application settings, read from environment variables (see .env.example)."""
import os
import secrets
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


def _secret_key() -> str:
    """SECRET_KEY from the environment, else one generated once and kept in instance/secret_key."""
    if os.getenv("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = INSTANCE_DIR / "secret_key"
    try:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        # Owner-only file, shared by every worker and restart. O_EXCL: the first process wins.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    for _ in range(50):  # another worker may still be writing it
        key = path.read_text().strip()
        if key:
            return key
        time.sleep(0.02)
    raise RuntimeError(f"{path} is empty; delete it or set SECRET_KEY")


class Config:
    APP_TITLE = os.getenv("PARKEZY_APP_TITLE", "ParkEzy")
    SECRET_KEY = _secret_key()
    # Session cookie: not readable by JS, not sent on cross-site requests, HTTPS-only when asked.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("PARKEZY_SECURE_COOKIES", "0") == "1"
    # The app takes no uploads, so cap request bodies at 1 MB.
    MAX_CONTENT_LENGTH = 1024 * 1024
    # CSRF tokens last for the whole session instead of expiring after an hour.
    WTF_CSRF_TIME_LIMIT = None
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
