# ParkEzy

[![CI](https://github.com/HumbleFool02/Parking-Management-Sytem/actions/workflows/ci.yml/badge.svg)](https://github.com/HumbleFool02/Parking-Management-Sytem/actions/workflows/ci.yml)

**Turn an ordinary parking-lot camera into a live occupancy sensor and a violation detector.**
YOLOv8 finds vehicles in the video. Virtual slot outlines decide which spaces are taken. A tracker
spots vehicles that stop where they shouldn't or block the camera. A Flask web app gives operators
a live control room and drivers a phone-first booking app.

![ParkEzy operator console: live camera feed, slot map, a new illegal-stop alert, then the violation log and a snapshot](docs/img/demo.gif)

## What it does

- **Live occupancy.** Each slot is a polygon on the camera image. A slot is taken when a detected
  car sits in it. Counts, the slot map and the annotated feed update every couple of seconds.
- **Illegal stops.** Draw no-parking zones (fire lane, loading bay, crosswalk). A vehicle that
  stays still inside one longer than the zone allows raises an alert.
- **Blocked camera.** A vehicle parked so close to the lens that it hides the lot is caught by
  a distance estimate from triangle similarity.
- **Evidence, not noise.** Each violation is one incident with a start, an end and a duration,
  plus a snapshot and a close-up. Operators filter, resolve and export the log as CSV.
- **Bookings.** Drivers see live availability, book a slot for a time window in a couple of
  taps, and manage their vehicles. Operators see who is due and which slots are reserved.

| Operator console | Violation log | Driver app |
|---|---|---|
| ![Live lot dashboard](docs/img/dashboard.jpg) | ![Violation log with snapshots](docs/img/violations.jpg) | ![Driver home on a phone](docs/img/driver.jpg) |

## How it works

```mermaid
flowchart LR
    cam[Camera or video] --> yolo[YOLOv8 detection]
    yolo --> slots[Slot logic<br/>virtual slots]
    yolo --> track[IoU tracker]
    track --> mon[Violation monitor<br/>no-parking zones,<br/>blocked-view check]
    slots --> db[(Database)]
    mon --> db
    mon --> snaps[Snapshots]
    slots --> frames[Annotated frames]
    mon --> frames
    db --> web[Flask + HTMX web app]
    frames --> web
    snaps --> web
    web --> op[Operator console]
    web --> drv[Driver app]
```

1. **Detect.** Each sampled frame goes through YOLOv8 (`weights/yolov8s.pt` by default).
2. **Match to slots.** Each camera has a profile in `cameras/` with the slot polygons.
   A slot is *Filled* when a car sits in it, otherwise *Empty*.
3. **Track.** A small IoU tracker follows each vehicle from frame to frame and notes how long it
   has stood still. It keeps a vehicle through a few seconds of missed detections, so a
   flickering detection doesn't restart the clock.
4. **Watch for violations.** Two kinds, each one alert per incident with a start and an end:
   - *Illegal stop:* a vehicle stays still inside a no-parking zone for longer than that zone allows.
   - *Camera blocked:* triangle similarity, `distance = focal length × real height / height in pixels`,
     says a vehicle is too close to the lens, for longer than `min_seconds`.

   When an alert opens, the detector saves the annotated frame and a close-up to
   `instance/snapshots/`. When the vehicle drives off or the view clears, the alert closes with its duration.
5. **Publish.** Slot status and alerts go to the database, and annotated frames feed the dashboards.

### Design notes

- **Incidents, not detections.** A detector that fires on every frame buries operators. The
  violation monitor turns frames into incidents with a start and an end. It only opens an alert on
  a frame that shows the vehicle, so every snapshot is usable evidence.
- **Built for a flickering model.** The stock COCO model misses distant cars now and then. Tracks
  survive short gaps, and "stopped" is measured from where the vehicle came to rest, so a
  missed frame doesn't reset the timer.
- **Video time, not wall time.** The detector measures durations in seconds of video. A recording
  gives the same alerts on every run, and the logic is unit tested without a model or a video.
- **Pure logic, thin edges.** Slot matching, tracking and the violation monitor are plain Python
  (`detector/logic.py`, `detector/tracking.py`). OpenCV and YOLO stay in `detector/pipeline.py`.
- **Config per camera.** Slots, zones, time limits and thresholds live in a JSON profile, so a
  new camera is a new file, not new code.
- **No build step to run it.** Server-rendered Flask templates with [HTMX](https://htmx.org) for
  live updates and [Tailwind CSS](https://tailwindcss.com) for styling. The CSS is prebuilt and
  fonts and scripts are bundled, so it runs offline with no CDN.

## Quick start

Requires Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-detector.txt     # web app + YOLOv8 (large download)
cp .env.example .env                          # optional, defaults work
python scripts/fetch_demo_assets.py           # demo video + YOLOv8 weights
flask seed --sample                           # demo accounts, slots, sample drivers and bookings

flask run                                     # terminal 1: http://127.0.0.1:5001
python -m detector                            # terminal 2: live detection
```

Log in as **operator / parkezy** (operator console) or **driver / parkezy** (driver app).
Once the camera feed is live, the first illegal-stop alert follows about ten seconds later.

To watch the detector without the web app: `python -m detector --show --no-db`.

### With Docker

```bash
docker compose up --build
```

Then open http://localhost:5001. (Port 5000 is taken by AirPlay Receiver on macOS.)

## The app

- **Operator (dark "control room" theme):** live KPIs, the annotated camera feed with a
  detections / driver-view toggle, a slot map (free, occupied, reserved), today's bookings,
  a searchable drivers list, and camera details with the no-parking zones and thresholds.
- **Violation log:** every alert with its close-up (click for the full frame), type, start time and
  how long it lasted or "ongoing". Filter by open / ongoing / resolved and by type, resolve with
  one click, and export to CSV. A new alert pops a toast on the live dashboard.
- **Driver (light, phone first):** live availability, the next booking, booking in a couple of
  taps with a live "N slots free then" preview, booking history with cancel, and vehicles
  picked from a make / model catalog.

## Project layout

```
parkezy/            Flask app (auth, operator, driver blueprints, models, services)
  templates/        auth/, operator/, driver/ pages and HTMX partials
  assets/app.css    Tailwind source: design tokens and components
  static/           built CSS (dist/), htmx and fonts (vendor/), app.js
  data/vehicle_catalog.csv   make / model list for the "add vehicle" form
detector/           YOLOv8 pipeline: camera profiles, slot logic, tracking and violations, annotation
cameras/            camera profiles: video, preprocessing, slots, no-parking zones, thresholds
scripts/            helper scripts (demo asset download, asset vendoring)
docs/img/           README GIF and screenshots
tests/              pytest suite for the app, slot logic, tracker and violation monitor
data/  weights/     videos and model weights (gitignored)
```

## Camera profiles

| Profile | Video | Slots | Rule |
|---|---|---|---|
| `cameras/demo.json` | `data/parking1.mp4` (downloaded by the script) | 12, street-side angle | car center inside the slot |
| `cameras/main.json` | `data/main.mp4` (original footage, add your own) | 4, bird's-eye | slot center inside the car box, obstruction check on |

Pick one with `PARKEZY_CAMERA=cameras/main.json` in `.env`, or `--camera`. To use a
custom-trained model, drop the weights in `weights/` and set `"model"` in the profile.

### Violation settings

```jsonc
"zones": [
  // Vehicles may pass through; one that stays still longer than the limit is an illegal stop.
  {"name": "Loading bay", "max_stop_seconds": 8, "polygon": [[812, 268], [958, 248], [1000, 292], [832, 330]]}
],
"obstruction": {"enabled": true, "min_distance": 1500, "min_seconds": 2, "...": "..."},
"tracking": {
  "stationary_px": 20,        // moving less than this counts as stopped
  "max_missing_seconds": 3,   // keep a vehicle the model misses for this long
  "min_iou": 0.3              // box overlap needed to call it the same vehicle
}
```

Polygons are in the coordinates of the preprocessed frame (after `resize` and `crop`). The demo
uses short limits so alerts show up within seconds; a real lot would use minutes. The demo
video is a time-lapse, so "8 seconds" there covers a much longer real stretch.

Run the detector without the web app, as fast as it can go, to try settings:
`python -m detector --no-db --once --fast`.

## Configuration

All settings come from environment variables (see `.env.example`):

| Variable | Default | |
|---|---|---|
| `SECRET_KEY` | generated once into `instance/secret_key` | Session signing key; set it to share sessions across machines |
| `PARKEZY_SECURE_COOKIES` | `0` | `1` sends the session cookie over HTTPS only |
| `DATABASE_URL` | `sqlite:///instance/parkezy.db` | Any SQLAlchemy URL (MySQL, Postgres) |
| `PARKEZY_CAMERA` | `cameras/demo.json` | Camera profile |
| `PARKEZY_SNAPSHOTS_DIR` | `instance/snapshots` | Where violation snapshots are saved |
| `DEMO_PASSWORD` | `parkezy` | Password for the seeded demo accounts |

## Changing styles

The built CSS is committed, so Node is only needed to change styles:

```bash
npm install
npm run build      # or: npm run watch
```

Tailwind only scans `parkezy/templates` and `parkezy/static/js` for class names.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite covers the web app, slot logic, tracker and violation monitor, and needs neither a
model nor a video. CI runs it on Python 3.10 and 3.12, lints with Ruff, checks that the
committed CSS matches the Tailwind source, and builds the Docker image and starts the web app.

## Roadmap

- Fine-tune a detector on bird's-eye and street-side parking footage (the stock COCO model misses
  some distant or partly hidden cars).
- RTSP camera streams and several cameras per lot.
- Zone and slot editor in the browser instead of JSON.
- Notify operators (email, SMS or webhook) when a violation opens.

## Tech stack

Python, YOLOv8 (Ultralytics), OpenCV, Flask, SQLAlchemy, Flask-Login, HTMX, Tailwind CSS,
SQLite / MySQL / Postgres, Docker, GitHub Actions.
