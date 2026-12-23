import re
import stat

import pytest

from parkezy import config as config_module
from parkezy import create_app
from parkezy.admin import _csv_cell
from parkezy.cli import seed
from parkezy.config import TestConfig
from parkezy.extensions import db


class CsrfConfig(TestConfig):
    WTF_CSRF_ENABLED = True


@pytest.fixture
def csrf_client():
    app = create_app(CsrfConfig)
    with app.app_context():
        seed(slot_count=2, password="secret1")
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def token_from(html: bytes) -> str:
    return re.search(rb'name="csrf_token" value="([^"]+)"', html).group(1).decode()


def test_posts_need_a_csrf_token(csrf_client):
    assert csrf_client.post("/login", data={"username": "driver", "password": "secret1"}).status_code == 400
    token = token_from(csrf_client.get("/login").data)
    res = csrf_client.post("/login", data={"username": "driver", "password": "secret1", "csrf_token": token})
    assert res.status_code == 302
    # htmx sends the token as a header (see base.html)
    assert csrf_client.post("/book_slot", data={"start_time": "09:00", "duration": "60"}).status_code == 400
    res = csrf_client.post("/book_slot", data={"start_time": "09:00", "duration": "60"},
                           headers={"X-CSRFToken": token, "HX-Request": "true"})
    assert res.status_code == 200


def test_pages_embed_the_htmx_csrf_header(csrf_client):
    assert b'hx-headers=\'{"X-CSRFToken": "' in csrf_client.get("/login").data


def test_logout_is_post_only(driver):
    assert driver.get("/logout").status_code == 405
    assert driver.post("/logout").status_code == 302


def test_security_headers(client):
    headers = client.get("/login").headers
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


def test_session_cookie_flags(app):
    assert app.config["SESSION_COOKIE_HTTPONLY"] and app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_short_passwords_are_refused(client):
    res = client.post("/register", data={"name": "A", "username": "short", "password": "1234567"})
    assert res.status_code == 422 and b"at least 8 characters" in res.data


def test_generated_secret_key_is_private_and_stable(tmp_path, monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(config_module, "INSTANCE_DIR", tmp_path)
    first = config_module._secret_key()
    assert len(first) == 64 and config_module._secret_key() == first
    assert stat.S_IMODE((tmp_path / "secret_key").stat().st_mode) == 0o600
    monkeypatch.setenv("SECRET_KEY", "from-env")
    assert config_module._secret_key() == "from-env"


@pytest.mark.parametrize("value, safe", [("=1+1", "'=1+1"), ("@SUM(A1)", "'@SUM(A1)"), ("Fire lane", "Fire lane")])
def test_csv_cells_cannot_become_formulas(value, safe):
    assert _csv_cell(value) == safe


def test_snapshots_are_not_publicly_cached(operator, app, tmp_path):
    app.config["SNAPSHOTS_DIR"] = tmp_path
    (tmp_path / "a.jpg").write_bytes(b"x")
    cache = operator.get("/snapshots/a.jpg").headers["Cache-Control"]
    assert "private" in cache and "public" not in cache
