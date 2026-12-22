# ParkEzy

Camera-based parking management. ParkEzy turns an ordinary camera into a parking
sensor: YOLOv8 finds vehicles in the video, virtual slot outlines decide which
spaces are taken, and a Flask web app shows operators the live lot and lets
drivers book a space.

It also watches for violations: a vehicle that stops in a no-parking zone, or one that
blocks the camera's view, raises an alert with a snapshot and lands in an event log.

> Status: being revamped. A demo GIF is on the way.

## How it works

```
camera / video ──► YOLOv8 ──┬─► slot logic ───────────────► database ──► web app
                            │     virtual slots                ▲          ├─ operator dashboard
                            │                                  │          ├─ violation log
                            └─► tracker ──► violation monitor ─┤          └─ driver booking
                                  no-parking zones,            │
                                  blocked-view check ──► snapshots + annotated frames
```

1. **Detect.** Each sampled frame goes through YOLOv8 (`weights/yolov8s.pt` by default).
2. **Match to slots.** Each camera has a profile in `cameras/` with the slot polygons.
   A slot is *Filled* when a car sits in it, otherwise *Empty*.
3. **Track.** A small IoU tracker follows each vehicle from frame to frame and notes how long it
   has stood still. It keeps a vehicle through a few seconds of missed detections, so a
   flickering detection doesn't restart the clock.
4. **Watch for violations.** Two kinds, each one alert per incident with a start and an end:
   - *Illegal stop:* a vehicle stays still inside a no-parking zone (fire lane, loading bay,
     crosswalk) for longer than that zone allows.
   - *Camera blocked:* triangle similarity, `distance = focal length × real height / height in pixels`,
     says a vehicle is too close to the lens, for longer than `min_seconds`.

   When an alert opens, the detector saves the annotated frame and a close-up to
   `instance/snapshots/`. When the vehicle drives off or the view clears, the alert closes with its duration.
5. **Publish.** Slot status and alerts go to the database, and annotated frames feed the dashboards.

## Quick start

Requires Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-detector.txt     # web app + YOLOv8 (large download)
cp .env.example .env                          # optional, defaults work
python scripts/fetch_demo_assets.py           # demo video + YOLOv8 weights
flask seed                                    # demo accounts, vehicle catalog, slots

flask run                                     # terminal 1: http://127.0.0.1:5001
python -m detector                            # terminal 2: live detection
```

Log in as **operator / parkezy** (operator dashboard) or **driver / parkezy** (booking).

To watch the detector without the web app: `python -m detector --show --no-db`.

### With Docker

```bash
docker compose up --build
```

Then open http://localhost:5001. (Port 5000 is taken by AirPlay Receiver on macOS.)

## The app

- **Operator (dark "control room" theme):** live KPIs, the annotated camera feed with a
  detections / driver-view toggle, a slot map (free, occupied, reserved), today's bookings,
  a searchable drivers list and camera details. Everything updates on its own every few seconds.
- **Violation log:** every alert with its snapshot (click for the full frame), type, start time and
  how long it lasted or "ongoing". Filter by open / ongoing / resolved and by type, resolve with
  one click, and export to CSV. A new alert pops a toast on the live dashboard.
- **Driver (light, phone first):** live availability, the next booking, booking in a couple of
  taps with a live "N slots free then" preview, booking history with cancel, and vehicles
  picked from a make / model catalog.

Server-rendered Flask templates with [HTMX](https://htmx.org) for live updates and
[Tailwind CSS](https://tailwindcss.com) for styling. Fonts and scripts are bundled, so it runs
offline with no CDN.

## Project layout

```
parkezy/            Flask app (auth, operator, driver blueprints, models, services)
  templates/        auth/, operator/, driver/ pages and HTMX partials
  assets/app.css    Tailwind source: design tokens and components
  static/           built CSS (dist/), htmx and fonts (vendor/), app.js
  data/vehicle_catalog.csv   make / model list for the "add vehicle" form
detector/           YOLOv8 pipeline: camera profiles, slot logic, tracking and violations, annotation
cameras/            camera profiles: video, preprocessing, slots, no-parking zones, thresholds
scripts/            helper scripts (demo asset download)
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
| `SECRET_KEY` | dev value | Set a real one outside local demos |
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

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Tech stack

Python, Flask, SQLAlchemy, Flask-Login, YOLOv8 (Ultralytics), OpenCV, SQLite / MySQL / Postgres, Docker.
