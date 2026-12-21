"""Video -> YOLOv8 -> slot logic -> database + annotated frames."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import cv2
import numpy as np

from .camera import CameraProfile, resolve
from .logic import EMPTY, Detection, FrameResult, evaluate

log = logging.getLogger("detector")

# BGR colors
GREEN = (80, 200, 90)
RED = (60, 60, 230)
ORANGE = (0, 165, 255)
WHITE = (255, 255, 255)
BLUE = (230, 140, 40)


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

    def process(self, frame: np.ndarray) -> tuple[FrameResult, np.ndarray, np.ndarray]:
        frame = self.preprocess(frame)
        result = evaluate(self.detect(frame), self.profile)
        operator = annotate_operator(frame.copy(), result, self.profile)
        base = self.background if self.background is not None else frame
        driver = annotate_driver(base.copy(), result, self.profile)
        return result, operator, driver


def annotate_operator(frame, result: FrameResult, profile: CameraProfile):
    for slot in profile.slots:
        color = GREEN if result.statuses[slot.id] == EMPTY else RED
        cv2.polylines(frame, [np.array(slot.polygon, np.int32)], True, color, 2)
        cv2.putText(frame, str(slot.id), slot.label_point, cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
    for det, _ in result.parked:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), WHITE, 1)
    for det in result.moving:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), BLUE, 1)
    for det, distance in result.obstructions:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), RED, 3)
        cv2.putText(frame, f"OBSTRUCTION {distance:.0f}", (det.x1, max(det.y1 - 6, 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, RED, 2)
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


def run(profile_path: str, *, loop: bool = True, show: bool = False, max_frames: int | None = None,
        sync_db: bool = True, frames_dir: Path | None = None) -> None:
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

    log.info("Camera: %s | video: %s | slots: %d", profile.name, video, len(profile.slots))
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
            result, operator, driver = detector.process(frame)
            write_jpeg(frames_dir / "operator.jpg", operator)
            write_jpeg(frames_dir / "driver.jpg", driver)

            if app and result.statuses != last_statuses:
                from parkezy.services import sync_slots
                with app.app_context():
                    sync_slots(result.statuses)
                last_statuses = dict(result.statuses)
                log.info("Slots: %s", " ".join(f"{k}:{v[0]}" for k, v in result.statuses.items()))
            if result.obstructions:
                log.warning("Obstruction: %d vehicle(s) too close to the camera", len(result.obstructions))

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
            if budget > 0 and loop:
                time.sleep(budget)
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()
