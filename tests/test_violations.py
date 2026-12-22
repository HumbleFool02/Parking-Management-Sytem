from datetime import datetime, timedelta

import pytest

from parkezy.extensions import db
from parkezy.models import ALERT_ILLEGAL_STOP, ALERT_OBSTRUCTION, Alert, upgrade_schema
from parkezy.services import alerts_query, close_alert, close_stale_alerts, open_alert
from parkezy.ui import format_duration

HX = {"HX-Request": "true"}


def stop(minutes_ago=5, ended=False, **kw):
    started = datetime.now() - timedelta(minutes=minutes_ago)
    alert = open_alert(kind=kw.pop("kind", ALERT_ILLEGAL_STOP), message=kw.pop("message", "Car stopped in Fire lane"),
                       started_at=started, camera="test", zone="Fire lane", **kw)
    if ended:
        close_alert(alert.id, started + timedelta(seconds=90))
    return alert


@pytest.mark.parametrize("seconds, text", [(None, ""), (45, "45s"), (185, "3m 05s"), (3720, "1h 02m")])
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


def test_open_and_close_alert(app):
    alert = stop()
    assert alert.ongoing and alert.duration_seconds() >= 300
    close_alert(alert.id, alert.date_time + timedelta(seconds=90))
    assert not alert.ongoing and alert.duration_seconds() == 90


def test_old_alerts_without_a_kind_still_work(app):
    alert = Alert(alert="Vehicle blocking camera view")
    db.session.add(alert)
    db.session.commit()
    assert not alert.ongoing and alert.duration_seconds() is None and alert.kind_label == "Alert"


def test_close_stale_alerts_only_touches_that_camera(app):
    mine, other = stop(), stop()
    other.camera = "other"
    db.session.commit()
    assert close_stale_alerts("test") == 1
    assert not mine.ongoing and other.ongoing


def test_alert_filters(app):
    ongoing, ended, resolved = stop(), stop(ended=True), stop(ended=True, kind=ALERT_OBSTRUCTION)
    resolved.resolved = True
    db.session.commit()
    ids = lambda q: [a.id for a in q]  # noqa: E731
    assert set(ids(alerts_query("open"))) == {ongoing.id, ended.id}
    assert ids(alerts_query("ongoing")) == [ongoing.id]
    assert ids(alerts_query("resolved")) == [resolved.id]
    assert len(ids(alerts_query("all"))) == 3
    assert ids(alerts_query("all", ALERT_OBSTRUCTION)) == [resolved.id]


def test_violation_log_page(operator):
    stop(snapshot="20260101-120000-illegal_stop-3.jpg")
    stop(ended=True, kind=ALERT_OBSTRUCTION, message="Vehicle blocking the camera view")
    page = operator.get("/violations").data
    assert b"Car stopped in Fire lane" in page and b"Ongoing" in page
    assert b"/snapshots/20260101-120000-illegal_stop-3.jpg" in page
    assert b"lasted 1m 30s" in page
    only_blocked = operator.get("/violations?status=all&kind=obstruction", headers=HX).data
    assert b"blocking the camera" in only_blocked and b"Fire lane" not in only_blocked


def test_violation_csv(operator):
    stop(ended=True)
    res = operator.get("/violations.csv?status=all")
    assert res.mimetype == "text/csv"
    lines = res.data.decode().splitlines()
    assert lines[0].startswith("id,type,description")
    assert "Illegal stop,Car stopped in Fire lane,test,Fire lane" in lines[1]
    assert lines[1].split(",")[7] == "90"


def test_snapshot_route(operator, app, tmp_path):
    app.config["SNAPSHOTS_DIR"] = tmp_path
    (tmp_path / "shot.jpg").write_bytes(b"\xff\xd8jpeg")
    assert operator.get("/snapshots/shot.jpg").data == b"\xff\xd8jpeg"
    assert operator.get("/snapshots/missing.jpg").status_code == 404
    assert operator.get("/snapshots/..%2Fparkezy.db").status_code == 404


def test_drivers_cannot_see_snapshots(driver):
    assert driver.get("/snapshots/shot.jpg").status_code == 403


def test_new_alert_pops_a_toast_on_the_dashboard(operator):
    page = operator.get("/dashboard").data
    assert b'id="alert-cursor" name="since" value="0"' in page
    alert = stop()
    res = operator.get("/partials/live?since=0", headers=HX)
    assert "Car stopped in Fire lane" in res.headers["HX-Trigger"]
    assert f'value="{alert.id}"'.encode() in res.data
    assert "HX-Trigger" not in operator.get(f"/partials/live?since={alert.id}", headers=HX).headers


def test_cameras_page_lists_zones(operator):
    page = operator.get("/cameras").data
    assert b"No-parking zones" in page and b"Loading bay" in page


def test_upgrade_adds_alert_columns(app):
    db.session.execute(db.text("DROP TABLE alerts"))
    db.session.execute(db.text(
        "CREATE TABLE alerts (id INTEGER PRIMARY KEY, date_time DATETIME NOT NULL, alert VARCHAR(100) NOT NULL, slot INTEGER)"))
    db.session.commit()
    upgrade_schema()
    columns = {c["name"] for c in db.inspect(db.engine).get_columns("alerts")}
    assert {"resolved", "kind", "zone", "camera", "ended_at", "snapshot", "track_id"} <= columns
    assert stop().id
