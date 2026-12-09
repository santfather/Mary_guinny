# Mary Studio

[![CI](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![Apple Silicon](https://img.shields.io/badge/runs%20on-Apple%20Silicon-black?logo=apple)

**A local AI video studio for producing short animated series on a single MacBook.**
Characters, storyboard, render queue, take review and final edit in one web app. Video is
generated on-device with LTX-2.3 (MLX) through ComfyUI. No cloud GPUs are needed.

[Русская версия](README.ru.md)

The studio was built to produce a show about Guinness, a Burmese cat, and his owner Maria.
It is used for other series too, such as *The Nine Lives Band*, a cat rock band.

![Project overview](docs/REPORTS/ui-redesign/final/overview.png)

| Take review and side-by-side compare | Shot detail |
|---|---|
| ![Takes](docs/REPORTS/ui-redesign/final/attempts-compare.png) | ![Shot](docs/REPORTS/ui-redesign/final/shot.png) |
| **Plan from a song** | **Render queue** |
| ![Plan](docs/REPORTS/ui-redesign/final/plan.png) | ![Jobs](docs/REPORTS/ui-redesign/final/jobs.png) |

## What it does

- **Production pipeline.** Project → characters → storyboard → start frame → render job →
  takes → review (approve or reject) → final edit and export to 1080×1920.
- **Character library.** Reference images, voices, viseme sets, locations and props, with
  content-addressed storage and provenance for every artifact.
- **Start frames from references.** FLUX.2 klein (mflux) composes a keyframe from 2–5
  character and location references.
- **Image-to-video and audio-to-video.** LTX-2.3 MLX renders a shot from an approved start
  frame, or to the project's own audio track (a2v).
- **Reliable render queue.** A PostgreSQL job queue with leases, heartbeats, a reaper,
  cancel and retry, plus recovery of a ComfyUI prompt after a worker restart.
- **Hardware-aware scheduling.** A thermal and memory admission gate reads macOS thermal
  state, power and swap pressure before each render, so long series runs don't throttle
  or swap the laptop to death.
- **Series runs.** Sequential rendering of a whole series with pause, resume,
  stop-after-current and cancel. Shots that aren't ready are skipped with a reason.
- **Quick Generate**, continuation from the last frame, a plan generated from a song, and
  a live terminal monitor of render progress (`./mary.sh monitor`).

## Architecture

```mermaid
flowchart LR
    UI["React 19 + Vite UI"] -->|REST, API token| API["FastAPI backend"]
    API --> DB[("PostgreSQL<br/>metadata + job queue")]
    API --> BLOB[("Content-addressed<br/>blob storage")]
    W["Render worker"] -->|"/api/worker/*<br/>claim, heartbeat, upload"| API
    W --> GATE["Thermal + memory gate"]
    W -->|"/prompt, /history"| COMFY["ComfyUI<br/>LTX-2.3 MLX (Metal)"]
    W -->|subprocess| FLUX["FLUX.2 klein<br/>(mflux)"]
```

The management plane (API, database, UI) is separate from the GPU plane (ComfyUI and the
MLX models). The worker is the only process that talks to the GPU. It runs one GPU job at
a time, checks every output with `ffprobe` and records render metrics for each job. All
contracts are recorded as decisions in [docs/DECISIONS.md](docs/DECISIONS.md).

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic (12 migrations), Pydantic Settings, uv |
| Database | PostgreSQL 16, also used as the job queue |
| Frontend | React 19, TypeScript, Vite 7, Playwright for browser E2E |
| Video | LTX-2.3 distilled (MLX, Q4) in ComfyUI; FLUX.2 klein 4B via mflux; ffmpeg |
| Platform | macOS on Apple Silicon (developed on an M3 Pro with 18 GB of unified memory) |
| Quality | GitHub Actions CI with Postgres, about 600 tests (backend, worker, UI), strict TS typecheck |

## Performance work

Fitting a large distilled video model into 18 GB of unified memory was the main engineering
problem. The work is tracked as a series of benchmark packages (WP-LTX-*), each with a
report, recommendations and raw CSV data in [docs/REPORTS](docs/REPORTS).

| Configuration (97 frames, 576×1024) | Time | Outcome |
|---|---:|---|
| FP32, low-RAM 8+3 steps (previous default) | ~425 s | Baseline |
| **BF16 attention and FFN (current default)** | **~326–361 s** | 15–17% faster, adopted after a human A/B review |
| FP16 | 578 s, +4.5 GB swap | Rejected |
| Fast 8+2 steps | 330 s | Rejected on quality |

## Quick start

Requirements: macOS on Apple Silicon, Python 3.13, [uv](https://docs.astral.sh/uv/),
Node.js, PostgreSQL 16, ffmpeg, and a local ComfyUI with the LTX-2.3 MLX nodes.

```bash
# Backend
cd backend && uv sync && .venv/bin/python -m alembic upgrade head && cd ..

# UI
cd ui && npm install && cd ..

# Check the environment, then start the backend (:8000), UI (:5173) and ComfyUI (:8188)
./mary.sh doctor
./mary.sh start

# In another terminal: the worker takes one render job at a time
backend/.venv/bin/python worker/ltx_worker.py --token "$MARY_WORKER_TOKEN"
```

Settings are read from `MARY_*` environment variables (see `backend/app/config.py`). The
full operations guide, covering the monitor, series import, the worker and series runs, is
in [docs/RUNNING.md](docs/RUNNING.md).

## Tests

```bash
make verify   # compile + backend tests + root tests + UI tests + TypeScript typecheck
```

The checks run on the CPU only: no GPU, ComfyUI or production database is needed. Backend
tests write only to a separate `mary_studio_test` database, and a guard checks that the
working database stays untouched. CI runs the same checks on every pull request.

## Repository layout

```
backend/            FastAPI app, Alembic migrations, backend tests
ui/                 React + TypeScript single-page app, unit and Playwright tests
worker/             LTX render worker, FLUX keyframes, a2v, thermal and memory gate, metrics
pipeline/           ComfyUI adapter used by the worker, plus the original CLI pipeline
comfyui-workflows/  ComfyUI graph templates (API format)
flux/               Isolated mflux environment for FLUX.2 keyframes
scripts/            Runtime patch for the LTX MLX nodes, macOS thermal-state helper
tests/              Worker and pipeline tests
docs/               Architecture, decisions, reports, benchmarks
mary.sh             Service manager: doctor, start, stop, logs, live monitor
```

Large assets (renders, references, model weights, the ComfyUI runtime) live outside Git in
`storage/` and `runtime/`.

## Documentation

- [docs/README.md](docs/README.md): map of all documentation (in Russian)
- [docs/REPORTS/PROJECT_STATUS_SUMMARY.md](docs/REPORTS/PROJECT_STATUS_SUMMARY.md): current status
- [docs/DECISIONS.md](docs/DECISIONS.md): approved decisions, the source of truth for API and behaviour
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): original architecture baseline
- [docs/LEGACY_CLI.md](docs/LEGACY_CLI.md): the first version of the project, a CLI pipeline (`main.py`)
- [AGENTS.md](AGENTS.md): working rules for people and AI agents (one work package at a time, reports, approvals)

The project is developed with AI coding agents under the rules in AGENTS.md: every change
is a numbered work package with a written report, and every decision that changes
behaviour is approved by a human and recorded in DECISIONS.md.

## License

The code in this repository is released under the [MIT License](LICENSE).

Model weights and third-party components (ComfyUI, LTX-2.3 and its MLX ports, FLUX.2,
custom nodes, ffmpeg, Rhubarb, Ollama models) are not covered by the MIT License and are
used under their own licenses.
