"""Follow vehicles across frames and turn what they do into violations.

Pure Python like logic.py, so it can be unit tested without a model or a video.
Times are seconds of video, so a recording gives the same result every run.

Two kinds of violation:
- illegal stop: a vehicle stays still inside a no-parking zone for longer than
  the zone allows;
- obstruction: a vehicle is so close to the camera that it blocks the view, for
  longer than `obstruction.min_seconds`.

Each violation is an incident with a start and an end. The monitor reports when
an incident opens (once it passes its time limit) and when it closes (the
vehicle drives off, or the view clears), so one parked car is one alert, not
one alert per frame.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

from .camera import CameraProfile, Point, Tracking, Zone
from .logic import Detection, point_in_polygon

ILLEGAL_STOP = "illegal_stop"
OBSTRUCTION = "obstruction"


def iou(a: Detection, b: Detection) -> float:
    w = min(a.x2, b.x2) - max(a.x1, b.x1)
    h = min(a.y2, b.y2) - max(a.y1, b.y1)
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - inter
    return inter / union if union else 0.0


def distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


@dataclass
class Track:
    id: int
    box: Detection
    first_seen: float
    last_seen: float
    # Where the vehicle stopped, and since when. Reset whenever it moves.
    anchor: Point = (0, 0)
    still_since: float = 0.0

    def __post_init__(self):
        self.anchor = self.box.center
        self.still_since = self.first_seen

    def still_for(self, now: float) -> float:
        return now - self.still_since


class Tracker:
    """Greedy IoU tracker that tolerates missed detections.

    The stock YOLO model flickers on far-away cars, so a track survives
    `max_missing_seconds` without a match before it is dropped.
    """

    def __init__(self, settings: Tracking | None = None):
        self.settings = settings or Tracking()
        self.tracks: dict[int, Track] = {}
        self._ids = itertools.count(1)

    def update(self, detections: list[Detection], now: float) -> list[Track]:
        """Match this frame's detections to tracks. Returns the tracks seen in this frame."""
        pairs = sorted(
            ((iou(t.box, d), tid, i) for tid, t in self.tracks.items() for i, d in enumerate(detections)),
            reverse=True,
        )
        used_tracks, used_dets, seen = set(), set(), []
        for score, tid, i in pairs:
            if score < self.settings.min_iou:
                break
            if tid in used_tracks or i in used_dets:
                continue
            used_tracks.add(tid)
            used_dets.add(i)
            track = self.tracks[tid]
            track.box, track.last_seen = detections[i], now
            if distance(track.box.center, track.anchor) > self.settings.stationary_px:
                track.anchor, track.still_since = track.box.center, now
            seen.append(track)

        for i, det in enumerate(detections):
            if i not in used_dets:
                track = Track(next(self._ids), det, first_seen=now, last_seen=now)
                self.tracks[track.id] = track
                seen.append(track)

        for tid in [tid for tid, t in self.tracks.items()
                    if now - t.last_seen > self.settings.max_missing_seconds]:
            del self.tracks[tid]
        return seen


@dataclass
class Incident:
    kind: str
    key: tuple
    started_at: float  # video seconds when the vehicle stopped or the view got blocked
    box: Detection
    zone: Zone | None = None
    track_id: int | None = None
    distance: float | None = None
    last_seen: float = 0.0
    opened: bool = False  # passed its time limit and was reported
    alert_id: int | None = None  # set by whoever stores the alert

    def duration(self, now: float) -> float:
        return max(0.0, now - self.started_at)

    def seen_at(self, now: float) -> bool:
        """Was the vehicle detected in the frame at `now`?"""
        return self.last_seen == now

    @property
    def description(self) -> str:
        if self.kind == ILLEGAL_STOP:
            return f"{self.box.label.capitalize()} stopped in {self.zone.name}"
        return "Vehicle blocking the camera view"


@dataclass
class Event:
    action: str  # "opened" or "closed"
    incident: Incident
    at: float


@dataclass
class MonitorState:
    """What the monitor knows after a frame, for drawing on it."""

    events: list[Event] = field(default_factory=list)
    # Vehicles stopped in a zone, still under the time limit: (incident, seconds left).
    pending: list[tuple[Incident, float]] = field(default_factory=list)
    active: list[Incident] = field(default_factory=list)


class ViolationMonitor:
    def __init__(self, profile: CameraProfile):
        self.profile = profile
        self.tracker = Tracker(profile.tracking)
        self.incidents: dict[tuple, Incident] = {}

    def update(self, vehicles: list[Detection], obstructions: list[tuple[Detection, float]],
               now: float) -> MonitorState:
        state = MonitorState()
        live_keys = set()

        seen_ids = set()
        for track in self.tracker.update(vehicles, now):
            seen_ids.add(track.id)
            zone = self._zone_for(track.box)
            if zone is None:
                continue
            key = (ILLEGAL_STOP, track.id)
            incident = self.incidents.get(key)
            if incident and (incident.zone is not zone or incident.started_at != track.still_since):
                # It moved: that stop is over, and any new one starts from now.
                self._close(key, incident, now, state)
                incident = None
            if incident is None:
                incident = Incident(ILLEGAL_STOP, key, track.still_since, track.box,
                                    zone=zone, track_id=track.id)
                self.incidents[key] = incident
            incident.box, incident.last_seen = track.box, now
            live_keys.add(key)

        if obstructions:
            det, dist = min(obstructions, key=lambda o: o[1])
            key = (OBSTRUCTION,)
            incident = self.incidents.get(key)
            if incident is None:
                incident = Incident(OBSTRUCTION, key, now, det)
                self.incidents[key] = incident
            incident.box, incident.distance, incident.last_seen = det, dist, now
            live_keys.add(key)

        # Keep incidents whose vehicle the model missed for a moment; close the rest.
        grace = self.profile.tracking.max_missing_seconds
        for key, incident in list(self.incidents.items()):
            if incident.kind == ILLEGAL_STOP:
                # Close it when the vehicle is lost, or is seen outside the zone.
                gone = incident.track_id not in self.tracker.tracks or incident.track_id in seen_ids
                if key not in live_keys and gone:
                    self._close(key, incident, now, state)
                    continue
            elif key not in live_keys and now - incident.last_seen > grace:
                self._close(key, incident, now, state)
                continue

            limit = self._limit(incident)
            # Open it on a frame that shows the vehicle, so the snapshot does too.
            if not incident.opened and incident.duration(now) >= limit and incident.seen_at(now):
                incident.opened = True
                state.events.append(Event("opened", incident, now))
            if incident.opened:
                state.active.append(incident)
            elif incident.kind == ILLEGAL_STOP:
                state.pending.append((incident, limit - incident.duration(now)))
        return state

    def close_all(self, now: float) -> list[Event]:
        state = MonitorState()
        for key, incident in list(self.incidents.items()):
            self._close(key, incident, now, state)
        return state.events

    def _close(self, key, incident: Incident, now: float, state: MonitorState) -> None:
        del self.incidents[key]
        if incident.opened:
            state.events.append(Event("closed", incident, now))

    def _limit(self, incident: Incident) -> float:
        if incident.kind == ILLEGAL_STOP:
            return incident.zone.max_stop_seconds
        return self.profile.obstruction.min_seconds

    def _zone_for(self, det: Detection) -> Zone | None:
        for zone in self.profile.zones:
            if point_in_polygon(det.center, zone.polygon):
                return zone
        return None
