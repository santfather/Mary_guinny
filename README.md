# Mary Studio

[![CI](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![Apple Silicon](https://img.shields.io/badge/runs%20on-Apple%20Silicon-black?logo=apple)

**A local AI video studio for producing short animated series on a single MacBook.**
Characters, storyboard, 3D drafts, render queue, take review and final edit in one web app.
Video is generated on-device with LTX-2.5 (MLX). No cloud GPUs are needed.

[Русская версия](README.ru.md)

The studio was built to produce a show about Guinness, a Burmese cat, and his owner Maria.
It is used for other series too, such as *The Nine Lives Band*, a cat rock band.

**Status (December 2026): a working local MVP for one user, not a production service.** What
works and what doesn't is listed in [Limitations](#limitations).

![Project overview](docs/REPORTS/ui-redesign/final/overview.png)

| Take review and side-by-side compare | Shot detail |
|---|---|
| ![Takes](docs/REPORTS/ui-redesign/final/attempts-compare.png) | ![Shot](docs/REPORTS/ui-redesign/final/shot.png) |
| **Plan from a song** | **Render queue** |
| ![Plan](docs/REPORTS/ui-redesign/final/plan.png) | ![Jobs](docs/REPORTS/ui-redesign/final/jobs.png) |

## What it does

- **Production pipeline.** Project → characters → storyboard → start frame → render job →
  takes → review (approve or reject) → final edit and export.
- **Character library.** Reference images, voices, viseme sets, locations and props, with
  content-addressed storage and provenance for every artifact.
- **Keyframes from references.** FLUX 3 Klein (mflux) composes a start frame from 1–5
  character and location references. It can also draw an end frame, which keeps faces stable
  until the last frame of the shot.
- **3D drafts in Blender.** A shot can be blocked out with a camera, people, animals and
  props. LTX then follows the depth of that draft, so staging and camera moves are explicit.
- **Motion catalog.** Free, openly licensed animations (people, cat, dog, wolf, eagle, pigeon)
  are matched to the shot prompt. A species is never replaced with another one.
- **Motion check.** Apple Vision compares the poses in a finished take with the Blender draft.
- **Image-to-video and audio-to-video.** LTX-2.5 renders a shot from an approved start frame,
  or to the project's own audio track (a2v). LTX-2.3 through ComfyUI is kept as a fallback.
- **Reliable render queue.** A PostgreSQL job queue with leases, heartbeats, a reaper,
  cancel and retry, plus recovery of a ComfyUI prompt after a worker restart.
- **Hardware-aware scheduling.** A thermal and memory admission gate reads macOS thermal
  state, power and swap pressure before each render, so long series runs don't throttle
  or swap the laptop to death.
- **Series runs.** Sequential rendering of a whole series with pause, resume,
  stop-after-current and cancel. Shots that aren't ready are skipped with a reason.
- **Export.** Vertical or horizontal video, frame-accurate trims, cuts to the beat from an EDL,
  one audio track over the whole edit, and sound effects.
- **Quick Generate**, continuation from the last frame, a plan generated from a song, and
  a live terminal monitor of render progress (`./mary.sh monitor`).

## Architecture

```mermaid
flowchart LR
    UI["React 19 + Vite UI"] -->|REST, API token| API["FastAPI backend"]
    API --> DB[("PostgreSQL<br/>metadata + job queue")]
    API --> BLOB[("Content-addressed<br/>blob storage")]
    API -->|"subprocess, no GPU job running"| BL["Blender<br/>draft + depth"]
    W["Render worker"] -->|"/api/worker/*<br/>claim, heartbeat, upload"| API
    W --> GATE["Thermal + memory gate"]
    W -->|"subprocess (default)"| LTX["LTX-2.5 MLX CLI<br/>i2v, depth control, a2v"]
    W -.->|"fallback: /prompt, /history"| COMFY["ComfyUI<br/>LTX-2.3 MLX"]
    W -->|subprocess| FLUX["FLUX 3 Klein<br/>(mflux)"]
```

The management plane (API, database, UI) is separate from the GPU plane (the MLX models and
ComfyUI). Only the worker runs the video and image models. It runs one GPU job at a time,
checks every output with `ffprobe` and records render metrics for each job. All
contracts are recorded as decisions in [docs/DECISIONS.md](docs/DECISIONS.md).

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic (12 migrations), Pydantic Settings, uv |
| Database | PostgreSQL 16, also used as the job queue |
| Frontend | React 19, TypeScript, Vite 7, Playwright for browser E2E |
| Video | LTX-2.5 distilled (MLX, Q8), with LTX-2.3 (Q4) in ComfyUI as a fallback; IC-LoRA Union Control for depth; ffmpeg |
| Images | FLUX 3 Klein (Q4) via mflux, with FLUX.2 klein as a fallback |
| 3D and motion | Blender 5.3, free motion sets, Apple Vision for pose checks |
| Platform | macOS on Apple Silicon (developed on an M3 Pro with 18 GB of unified memory) |
| Quality | GitHub Actions CI with Postgres, 782 automated checks (504 backend, 235 worker and pipeline, 43 UI), strict TS typecheck |

## Performance work

Fitting a large distilled video model into 18 GB of unified memory was the main engineering
problem. The work is tracked as a series of benchmark packages (WP-LTX-*), each with a
report, recommendations and raw CSV data in [docs/REPORTS](docs/REPORTS).

The table below is for LTX-2.3, where the BF16 work was done:

| LTX-2.3 configuration (97 frames, 576×1024) | Time | Outcome |
|---|---:|---|
| FP32, low-RAM 8+3 steps (previous default) | ~425 s | Baseline |
| **BF16 attention and FFN (default since 2026-12-07)** | **~326–361 s** | 15–17% faster, adopted after a human A/B review |
| FP16 | 578 s, +4.5 GB swap | Rejected |
| Fast 8+2 steps | 330 s | Rejected on quality |

Typical figures for the current setup, measured on the same laptop at 448×832:

| Step | Time | Peak memory |
|---|---:|---:|
| FLUX 3 Klein keyframe | 100–170 s | ~12 GB |
| LTX-2.5 silent shot, 73 frames | ~3 min | 4.5–6 GB with the 3 GB VAE decode budget (~8 GB without it) |
| LTX following a Blender draft, up to 121 frames | 5.5–10.5 min | 8–11 GB |
| Audio-to-video, measured on LTX-2.3 | 2–4.5 min | ~16 GB |

Sources: [DECISIONS §4.38](docs/DECISIONS.md) and the
[status summary](docs/REPORTS/PROJECT_STATUS_SUMMARY.md).

## Quick start

Requirements: macOS on Apple Silicon, Python 3.13, [uv](https://docs.astral.sh/uv/),
Node.js, PostgreSQL 16 and ffmpeg. Rendering also needs a local ComfyUI installation with the
LTX MLX nodes (its Python environment runs LTX-2.5 too) and the model weights. Blender is
optional and only used for 3D drafts. Weights and motion sets are not part of this repository.

```bash
# Backend
cd backend && uv sync && .venv/bin/python -m alembic upgrade head && cd ..

# UI
cd ui && npm install && cd ..

# Check the environment, then start the backend (:8000), UI (:5173) and ComfyUI (:8188)
./mary.sh doctor
./mary.sh start

# In another terminal: the worker takes one render job at a time
LTX2_COMPUTE_DTYPE=bfloat16 backend/.venv/bin/python worker/ltx_worker.py \
  --token "$(cat ~/.mary-studio/worker-token)"
```

Settings are read from `MARY_*` environment variables (see `backend/app/config.py`). The
full operations guide, covering models, 3D drafts, the monitor, the worker and series runs, is
in [docs/RUNNING.md](docs/RUNNING.md).

## Tests

```bash
make verify   # compile + backend tests + root tests + UI tests + TypeScript typecheck
```

The checks run on the CPU only: no GPU, ComfyUI or production database is needed. Backend
tests write only to a separate `mary_studio_test` database, and a guard checks that the
working database stays untouched. CI runs the same checks on every pull request.

## Limitations

- **Rendering is not covered by CI.** A green badge means the CPU checks passed. LTX-2.5 clips
  have so far been rendered with the project's MLX command-line script; the app's own render queue
  has only completed LTX-2.3 jobs. Lip sync to a ready-made voice on LTX-2.5, catalog animals and birds, and 704×1280 combined with a Blender
  draft have not been rendered yet.
- **Known quality problems.** Fast paws and legs get doubled, small props in a hand deform, and
  small faces and fur drift between frames.
- **18 GB is tight.** Only one heavy job runs at a time, and a full 1080×1920 render does not
  fit in memory. Shots are rendered smaller and scaled up on export.
- **Local and single-user.** There are no roles, no remote access and no hosted version.
- **No repeat audit.** The [November 2026 audit](docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md)
  ended with a NO-GO for regular production. Many findings are fixed, but the full audit has not
  been run again.

## Repository layout

```
backend/            FastAPI app, Alembic migrations, backend tests
ui/                 React + TypeScript single-page app, unit and Playwright tests
worker/             LTX render worker and MLX CLI, FLUX keyframes, a2v, thermal and memory gate
pipeline/           ComfyUI adapter, Blender draft script, plus the original CLI pipeline
comfyui-workflows/  ComfyUI graph templates (API format)
flux/               Isolated mflux environment for FLUX keyframes
scripts/            Runtime patch for the LTX MLX nodes, macOS helpers (thermal state, poses)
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

Model weights and third-party components (ComfyUI, LTX and its MLX ports, FLUX, Blender,
motion sets, custom nodes, ffmpeg, Rhubarb, Ollama models) are not covered by the MIT License
and are used under their own licenses. See [docs/LICENSES_MODELS.md](docs/LICENSES_MODELS.md)
and [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
