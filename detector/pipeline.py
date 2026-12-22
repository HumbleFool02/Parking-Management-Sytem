"""Video -> YOLOv8 -> slot logic + violation monitor -> database, frames and snapshots."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

from .camera import CameraProfile, resolve
from .logic import EMPTY, Detection, FrameResult, evaluate
from .tracking import ILLEGAL_STOP, Event, Incident, MonitorState, ViolationMonitor

log = logging.getLogger("detector")

# BGR colors
GREEN = (80, 200, 90)
RED = (60, 60, 230)
ORANGE = (0, 165, 255)
WHITE = (255, 255, 255)
BLUE = (230, 140, 40)
AMBER = (11, 158, 245)
ROSE = (133, 113, 251)


class Detector:
    def __init__(self, profile: CameraProfile, confidence: float = 0.35):
        from ultralytics import YOLO  # heavy import, only when actually detecting

        self.profile = profile
        self.confidence = confidence
        self.model = YOLO(str(resolve(profile.model)))
        self.names = self.model.names
        self.background = None
        if profile.background:
            image = cv2.imread(str(resolve(profile.background)))
            if image is not None:
                self.background = self.preprocess(image)
        self.monitor = ViolationMonitor(profile)

    def preprocess(self, frame: np.ndarray) -> np.ndarray:
        if self.profile.resize:
            frame = cv2.resize(frame, self.profile.resize)
        crop = self.profile.crop
        if crop:
            h, w = frame.shape[:2]
            frame = frame[crop.get("top", 0): h - crop.get("bottom", 0),
                          crop.get("left", 0): w - crop.get("right", 0)]
        return frame

    def detect(self, frame: np.ndarray) -> list[Detection]:
        boxes = self.model.predict(frame, conf=self.confidence, verbose=False)[0].boxes
        return [
            Detection(int(x1), int(y1), int(x2), int(y2), self.names[int(cls)], float(conf))
            for (x1, y1, x2, y2), conf, cls in zip(
                boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()
            )
        ]

    def process(self, frame: np.ndarray, now: float):
        """Run one frame. `now` is the position in the video, in seconds."""
        frame = self.preprocess(frame)
        result = evaluate(self.detect(frame), self.profile)
        state = self.monitor.update(result.vehicles, result.obstructions, now)
        operator = annotate_operator(frame.copy(), result, self.profile, state, now)
        base = self.background if self.background is not None else frame
        driver = annotate_driver(base.copy(), result, self.profile)
        return result, state, frame, operator, driver


def _label(frame, text, origin, color):
    """Text on a filled tag, readable on any background."""
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
    x, y = origin
    x = max(0, min(x, frame.shape[1] - w - 8))  # keep the whole tag inside the frame
    y = max(y, h + 6)
    cv2.rectangle(frame, (x, y - h - 6), (x + w + 8, y + 2), color, -1)
    cv2.putText(frame, text, (x + 4, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (20, 14, 10), 1, cv2.LINE_AA)


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def draw_zones(frame, profile: CameraProfile):
    if not profile.zones:
        return frame
    overlay = frame.copy()
    for zone in profile.zones:
        cv2.fillPoly(overlay, [np.array(zone.polygon, np.int32)], ROSE)
    frame = cv2.addWeighted(overlay, 0.18, frame, 0.82, 0)
    for zone in profile.zones:
        cv2.polylines(frame, [np.array(zone.polygon, np.int32)], True, ROSE, 1, cv2.LINE_AA)
        cv2.putText(frame, zone.name.upper(), zone.label_point, cv2.FONT_HERSHEY_SIMPLEX, 0.4, ROSE, 1,
                    cv2.LINE_AA)
    return frame


def draw_incident(frame, incident: Incident, now: float, color=RED, short=False):
    box = incident.box
    cv2.rectangle(frame, (box.x1, box.y1), (box.x2, box.y2), color, 2 if short else 3)
    text = _clock(incident.duration(now))
    if not short:
        text = ("NO PARKING " if incident.kind == ILLEGAL_STOP else "VIEW BLOCKED ") + text
    _label(frame, text, (box.x1, box.y1 - 4), color)


def annotate_operator(frame, result: FrameResult, profile: CameraProfile,
                      state: MonitorState | None = None, now: float = 0.0):
    frame = draw_zones(frame, profile)
    for slot in profile.slots:
        color = GREEN if result.statuses[slot.id] == EMPTY else RED
        cv2.polylines(frame, [np.array(slot.polygon, np.int32)], True, color, 2)
        cv2.putText(frame, str(slot.id), slot.label_point, cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
    for det, _ in result.parked:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), WHITE, 1)
    for det in result.moving:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), BLUE, 1)
    for det, distance in result.obstructions:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), AMBER, 2)
    if state:
        # Only box what this frame shows; a vehicle the model missed keeps its timer.
        # Just the timer on the live feed: neighbouring cars' tags would overlap otherwise.
        for incident, left in state.pending:
            if not incident.seen_at(now):
                continue
            b = incident.box
            cv2.rectangle(frame, (b.x1, b.y1), (b.x2, b.y2), AMBER, 2)
            _label(frame, _clock(incident.duration(now)), (b.x1, b.y1 - 4), AMBER)
        for incident in state.active:
            if incident.seen_at(now):
                draw_incident(frame, incident, now, short=True)
    cv2.putText(frame, f"Available: {result.available}/{len(profile.slots)}", (12, 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, GREEN, 2)
    return frame


def annotate_driver(frame, result: FrameResult, profile: CameraProfile):
    """Simplified view for drivers: only slot outlines and numbers."""
    for slot in profile.slots:
        color = GREEN if result.statuses[slot.id] == EMPTY else ORANGE
        cv2.polylines(frame, [np.array(slot.polygon, np.int32)], True, color, 2)
        cv2.putText(frame, str(slot.id), slot.label_point, cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
    return frame


def write_jpeg(path: Path, image: np.ndarray) -> None:
    """Write atomically so the web app never serves a half-written file."""
    tmp = path.with_suffix(".tmp.jpg")
    cv2.imwrite(str(tmp), image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    os.replace(tmp, path)


class AlertSink:
    """Stores violations: a snapshot on disk and a row in the alerts table."""

    def __init__(self, profile: CameraProfile, app=None, snapshots_dir: Path | None = None):
        self.profile = profile
        self.app = app
        self.dir = Path(snapshots_dir or (app.config["SNAPSHOTS_DIR"] if app else "instance/snapshots"))
        self.dir.mkdir(parents=True, exist_ok=True)
        if app:
            from parkezy.services import close_stale_alerts
            with app.app_context():
                closed = close_stale_alerts(profile.name)
            if closed:
                log.info("Closed %d alert(s) left open by the last run", closed)

    def handle(self, events: list[Event], frame: np.ndarray | None, now: float) -> None:
        for event in events:
            incident = event.incident
            started = datetime.now() - timedelta(seconds=incident.duration(now))
            if event.action == "opened":
                snapshot = self.snapshot(frame, incident, now) if frame is not None else None
                log.warning("%s (%s) since %s, snapshot %s", incident.description,
                            incident.kind, started.strftime("%H:%M:%S"), snapshot)
                if self.app:
                    from parkezy.services import open_alert
                    with self.app.app_context():
                        incident.alert_id = open_alert(
                            kind=incident.kind, message=incident.description, started_at=started,
                            camera=self.profile.name, zone=incident.zone.name if incident.zone else None,
                            snapshot=snapshot, track_id=incident.track_id,
                        ).id
            else:
                log.info("Ended: %s after %s", incident.description, _clock(incident.duration(now)))
                if self.app and incident.alert_id:
                    from parkezy.services import close_alert
                    with self.app.app_context():
                        close_alert(incident.alert_id, datetime.now())

    def snapshot(self, frame: np.ndarray, incident: Incident, now: float) -> str:
        image = draw_zones(frame.copy(), self.profile)
        draw_incident(image, incident, now)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cv2.putText(image, f"{self.profile.name} | {stamp}", (12, image.shape[0] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1, cv2.LINE_AA)
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{incident.kind}-{incident.track_id or 0}.jpg"
        write_jpeg(self.dir / name, image)
        write_jpeg(self.dir / zoom_name(name), zoom(image, incident.box))
        return name


def zoom_name(name: str) -> str:
    """The close-up saved next to a snapshot (the web app shows it as the thumbnail)."""
    return name[:-4] + "-zoom.jpg"


def zoom(image: np.ndarray, box: Detection, width: int = 640) -> np.ndarray:
    """A close-up around `box` with the frame's aspect ratio, for thumbnails."""
    h, w = image.shape[:2]
    aspect = w / h
    crop_w = min(w, max(240, 5 * (box.x2 - box.x1), 3 * (box.y2 - box.y1) * aspect))
    crop_h = crop_w / aspect
    cx, cy = (box.x1 + box.x2) / 2, (box.y1 + box.y2) / 2
    x1 = int(min(max(cx - crop_w / 2, 0), w - crop_w))
    y1 = int(min(max(cy - crop_h / 2, 0), h - crop_h))
    crop = image[y1:y1 + int(crop_h), x1:x1 + int(crop_w)]
    return cv2.resize(crop, (width, int(width / aspect)), interpolation=cv2.INTER_CUBIC)


def run(profile_path: str, *, loop: bool = True, show: bool = False, max_frames: int | None = None,
        sync_db: bool = True, frames_dir: Path | None = None, realtime: bool = True) -> None:
    profile = CameraProfile.load(profile_path)
    detector = Detector(profile)

    video = resolve(profile.video)
    if not video.exists():
        raise SystemExit(f"Video not found: {video}. See README > Demo video.")

    app = None
    if sync_db:
        from parkezy import create_app
        app = create_app()
        frames_dir = frames_dir or app.config["FRAMES_DIR"]
    frames_dir = Path(frames_dir or "instance/frames")
    frames_dir.mkdir(parents=True, exist_ok=True)
    sink = AlertSink(profile, app)

    log.info("Camera: %s | video: %s | slots: %d | no-parking zones: %d",
             profile.name, video, len(profile.slots), len(profile.zones))
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    frame_no = processed = 0
    last_statuses: dict[int, str] | None = None

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                if loop:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                break
            frame_no += 1
            if frame_no % max(profile.frame_skip, 1):
                continue

            started = time.monotonic()
            now = frame_no / fps  # video time keeps counting across loops
            result, state, clean, operator, driver = detector.process(frame, now)
            write_jpeg(frames_dir / "operator.jpg", operator)
            write_jpeg(frames_dir / "driver.jpg", driver)
            sink.handle(state.events, clean, now)

            if app and result.statuses != last_statuses:
                from parkezy.services import sync_slots
                with app.app_context():
                    sync_slots(result.statuses)
                last_statuses = dict(result.statuses)
                log.info("Slots: %s", " ".join(f"{k}:{v[0]}" for k, v in result.statuses.items()))

            if show:
                cv2.imshow("ParkEzy - operator", operator)
                cv2.imshow("ParkEzy - driver", driver)
                if cv2.waitKey(1) & 0xFF == 27:  # Esc
                    break

            processed += 1
            if max_frames and processed >= max_frames:
                break
            # Roughly real-time playback for a recorded video.
            budget = profile.frame_skip / fps - (time.monotonic() - started)
            if budget > 0 and realtime:
                time.sleep(budget)
    finally:
        cap.release()
        sink.handle(detector.monitor.close_all(frame_no / fps), None, frame_no / fps)
        if show:
            cv2.destroyAllWindows()
