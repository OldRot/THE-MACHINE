# THE MACHINE — Local Node

> *"You're being watched."* — a local, Person of Interest–inspired surveillance terminal for your own computer. Everything runs on your machine: no cloud, no account, no telemetry out.

THE MACHINE watches what a desktop machine can legitimately see about **itself**: running processes, listening ports, live connections — scored for anomalies — plus a real-time camera feed with face detection and an **admin face gate**: the first enrolled face becomes the administrator; every other face stays `UNKNOWN` and the console stays locked.

![Console](docs/console.png)

## Features

- **Live system telemetry** (`machine_node.py`) — process tree with command lines and owners, listening ports and connections with owning PIDs, public-remote exposure summary, CPU/RAM/disk/uptime.
- **Anomaly scoring** — new processes, new listeners and new remote connections are diffed and scored (suspicious names/cmdlines, LOLBin spawning patterns, office-spawned shells, risky ports). Events are persisted to a local SQLite history.
- **Real face telemetry** (MediaPipe FaceLandmarker) — 478-point landmarks, head yaw/pitch/roll from the facial transformation matrix, gaze direction, expression and blink rate from blendshapes. No simulated values: when no face is visible, the fields honestly show `—`.
- **Admin face gate** — the first detected face is enrolled as ADMIN (landmark-ratio template, median of 15 frames, stored locally in `admin_template.json`). Any other face is `UNKNOWN`: the feed is blurred behind an `ACCESS DENIED` gate and God Mode refuses to engage. A 5-second session tolerance absorbs pose jitter.
- **Relevance engine** — when a high/critical anomaly correlates with an admin face, the case is escalated to `RELEVANT / FLAGGED`; otherwise cases stay `PRESENT`. At midnight the node runs its day-reset ritual: irrelevant list purged, episodic memory wiped, core program intact.
- **Operator actions API** — `POST /api/action` (`suspend` / `resume` / `terminate` / `kill` by PID, localhost only).
- **Monochrome MPOV console** — grayscale terminal UI with tracking reticle, real landmark mesh overlay, machine log and node controls (mesh `M`, scanlines `L`, God Mode `G`).

## Architecture

```
camera ──► face worker (MediaPipe) ──► /api/face ─┐
                                                    ├─► monochrome console (frontend/)
system ──► telemetry worker (psutil) ─► /api/state ┘        ▲
                │  anomaly scoring + SQLite history          │ MJPEG feed
                └────────────── /api/feed (MJPEG) ───────────┘
```

- `machine_node.py` — telemetry engine, anomaly scoring, face worker, HTTP API (`serve`, port 8798), CLI (`scan` / `watch` / `ask` / `events`).
- `machine_app.py` — desktop shell: starts both workers + APIs and opens the console in a native window (pywebview).
- `frontend/` — the MPOV terminal (boot sequence, feed, dossier, telemetry, machine log).
- `models/face_landmarker.task` — MediaPipe model (not tracked in git; see below).

## Quick start

```sh
pip install -r requirements.txt
```

Download the face model once (3.6 MB):

```
https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
→ models/face_landmarker.task
```

Run the desktop app:

```sh
python machine_app.py
```

Or run backend and frontend separately:

```sh
python machine_node.py serve            # API on 127.0.0.1:8798
python -m http.server 8777 --directory frontend --bind 127.0.0.1
```

CLI tools:

```sh
python machine_node.py scan             # one-shot system scan
python machine_node.py watch            # live terminal dashboard
python machine_node.py events           # recorded anomalies
python machine_node.py ask "what looks risky right now?"   # optional local Ollama summary
```

## Building the exe

```sh
pip install pyinstaller
pyinstaller --onedir --windowed --name TheMachine ^
  --collect-all mediapipe --collect-all cv2 ^
  --add-data "models;models" --add-data "frontend;frontend" ^
  machine_app.py
```

## Privacy & security notes

- Binds to `127.0.0.1` only. Camera frames never leave the device; nothing is uploaded anywhere.
- The admin face template (`admin_template.json`) is a landmark-ratio vector stored next to the app — treat it like a credential: anyone who can read it can match their face geometry better. It is git-ignored.
- Process actions require the target process to be owned by the same user (higher-privilege targets need an elevated terminal).
- Current boundary (honest): user-mode telemetry via psutil — no kernel driver, no ETW session yet. Kernel-level sensing (ETW providers, then a signed KMDF driver) is on the roadmap.

## Roadmap

- [ ] K0 — ETW kernel-provider events (process/thread/image-load) in an admin session
- [ ] Action buttons in the console (suspend/kill/block from the log)
- [ ] K1 — KMDF sensor driver: process/thread/image notify callbacks feeding the node

## License

MIT — see `LICENSE`.
