# ParkEzy

Camera-based parking management. ParkEzy turns an ordinary camera into a parking
sensor: YOLOv8 finds vehicles in the video, virtual slot outlines decide which
spaces are taken, and a Flask web app shows operators the live lot and lets
drivers book a space.

> Status: being revamped. A redesigned UI, violation alerts and a demo GIF are on the way.

## How it works

```
camera / video ──► YOLOv8 ──► slot logic ──────────► database ──► web app
                               │  virtual slots         ▲          ├─ operator dashboard
                               │  obstruction check     │          └─ driver booking
                               └─ annotated frames ─────┘
```

1. **Detect.** Each sampled frame goes through YOLOv8 (`weights/yolov8s.pt` by default).
2. **Match to slots.** Each camera has a profile in `cameras/` with the slot polygons.
   A slot is *Filled* when a car sits in it, otherwise *Empty*.
3. **Check for obstructions.** Using triangle similarity, `distance = focal length × real height / height in pixels`,
   a vehicle that is too close to the camera is flagged: it blocks the view or is stopped where it shouldn't be.
4. **Publish.** Slot status goes to the database, and annotated frames feed the dashboards.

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

## Project layout

```
parkezy/            Flask app (auth, operator, driver blueprints, models, services)
  templates/ static/
  data/vehicle_catalog.csv   make / model list for the "add vehicle" form
detector/           YOLOv8 pipeline (camera profiles, slot logic, frame annotation)
cameras/            camera profiles: video, preprocessing, slot polygons, thresholds
scripts/            helper scripts (demo asset download)
tests/              pytest suite for the app and the slot logic
data/  weights/     videos and model weights (gitignored)
```

## Camera profiles

| Profile | Video | Slots | Rule |
|---|---|---|---|
| `cameras/demo.json` | `data/parking1.mp4` (downloaded by the script) | 12, street-side angle | car center inside the slot |
| `cameras/main.json` | `data/main.mp4` (original footage, add your own) | 4, bird's-eye | slot center inside the car box, obstruction check on |

Pick one with `PARKEZY_CAMERA=cameras/main.json` in `.env`, or `--camera`. To use a
custom-trained model, drop the weights in `weights/` and set `"model"` in the profile.

## Configuration

All settings come from environment variables (see `.env.example`):

| Variable | Default | |
|---|---|---|
| `SECRET_KEY` | dev value | Set a real one outside local demos |
| `DATABASE_URL` | `sqlite:///instance/parkezy.db` | Any SQLAlchemy URL (MySQL, Postgres) |
| `PARKEZY_CAMERA` | `cameras/demo.json` | Camera profile |
| `DEMO_PASSWORD` | `parkezy` | Password for the seeded demo accounts |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Tech stack

Python, Flask, SQLAlchemy, Flask-Login, YOLOv8 (Ultralytics), OpenCV, SQLite / MySQL / Postgres, Docker.
