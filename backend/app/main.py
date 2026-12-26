from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.artifacts import router as artifacts_router
from app.api.attempts import router as attempts_router
from app.api.blockouts import router as blockouts_router
from app.api.characters import router as characters_router
from app.api.compositions import router as compositions_router
from app.api.continuation import router as continuation_router
from app.api.ref_keyframes import router as ref_keyframes_router
from app.api.exports import router as exports_router
from app.api.video_imports import router as video_imports_router
from app.api.jobs import router as jobs_router
from app.api.library import router as library_router
from app.api.lipsync import router as lipsync_router
from app.api.motions import router as motions_router
from app.api.mouth_animation import router as mouth_animation_router
from app.api.mouth_calibrations import router as mouth_calibrations_router
from app.api.presets import router as presets_router
from app.api.presets import worker_router as presets_worker_router
from app.api.quick_generations import router as quick_generations_router
from app.api.production_plans import router as production_plans_router
from app.api.projects import router as projects_router
from app.api.reference_assets import router as reference_assets_router
from app.api.render_agent import router as render_agent_router
from app.api.scene_plans import router as scene_plans_router
from app.api.series import router as series_router
from app.api.series_runs import (
    project_router as series_runs_project_router,
    run_router as series_runs_router,
    worker_router as series_runs_worker_router,
)
from app.api.session import router as session_router
from app.api.shots import router as shots_router
from app.api.shot_audio import router as shot_audio_router
from app.api.viseme_set import router as viseme_set_router
from app.api.voice import router as voice_router
from app.api.worker import router as worker_router
from app.auth import SecurityMiddleware, parse_csv
from app.config import Settings
from app.db import build_engine
from app.lifecycle import reaper_loop
from app.motion_notes import sync_quietly
from app.version import build_info, started_at


def _resolve_api_token(settings: Settings) -> str:
    token = (settings.api_token or "").strip()
    if not token and settings.api_token_file.is_file():
        try:
            token = settings.api_token_file.read_text("utf-8").strip()
        except OSError as error:
            raise RuntimeError(
                f"MARY_API_TOKEN is required; cannot read {settings.api_token_file}: {error}"
            ) from error
    if not token:
        raise RuntimeError(
            "MARY_API_TOKEN is required (env MARY_API_TOKEN or "
            "~/.mary-studio/api-token). Worker API is disabled without "
            "MARY_WORKER_TOKEN; no default token is accepted."
        )
    if len(token) < 16 or token == "change-me":
        raise RuntimeError(
            "MARY_API_TOKEN is too weak; use at least 16 random characters "
            "(e.g. python -c 'import secrets; print(secrets.token_urlsafe(32))')"
        )
    return token


def _resolve_worker_token(settings: Settings, api_token: str) -> str:
    token = (settings.worker_token or "").strip()
    if token and (len(token) < 16 or token == "change-me"):
        raise RuntimeError(
            "MARY_WORKER_TOKEN is too weak; use at least 16 random characters "
            "or leave it empty to disable the worker API (503)."
        )
    if token and token == api_token:
        raise RuntimeError("MARY_API_TOKEN and MARY_WORKER_TOKEN must be different")
    return token


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    api_token = _resolve_api_token(resolved)
    worker_token = _resolve_worker_token(resolved, api_token)
    resolved.api_token = api_token
    resolved.worker_token = worker_token

    engine = build_engine(resolved)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task: asyncio.Task[object] | None = None
        if resolved.reaper_enabled:
            task = asyncio.create_task(
                reaper_loop(
                    engine,
                    resolved.reaper_interval_s,
                    grace_s=resolved.lease_recovery_grace_s,
                )
            )
        notes: asyncio.Task[None] | None = None
        if resolved.motion_notes_dir is not None:
            notes = asyncio.create_task(
                asyncio.to_thread(sync_quietly, resolved.motion_notes_dir, resolved.motion_library_root)
            )
        try:
            yield
        finally:
            if notes is not None:
                await notes
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        title="Mary Studio API", version="0.1.0", lifespan=lifespan
    )
    app.state.settings = resolved
    app.state.started_at = started_at()
    app.state.build_info = build_info()
    app.state.engine = engine

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response
    app.add_middleware(
        SecurityMiddleware,
        api_token=api_token,
        allowed_hosts=parse_csv(resolved.allowed_hosts),
        allowed_origins=parse_csv(resolved.allowed_origins),
        session_cookie=resolved.session_cookie_name,
        session_ttl=resolved.session_ttl_seconds,
    )
    app.include_router(session_router)
    app.include_router(artifacts_router)
    app.include_router(projects_router)
    app.include_router(characters_router)
    app.include_router(voice_router)
    app.include_router(reference_assets_router)
    app.include_router(library_router)
    app.include_router(shots_router)
    app.include_router(continuation_router)
    app.include_router(ref_keyframes_router)
    app.include_router(blockouts_router)
    app.include_router(motions_router)
    app.include_router(shot_audio_router)
    app.include_router(lipsync_router)
    app.include_router(mouth_calibrations_router)
    app.include_router(mouth_animation_router)
    app.include_router(viseme_set_router)
    app.include_router(attempts_router)
    app.include_router(compositions_router)
    app.include_router(scene_plans_router)
    app.include_router(exports_router)
    app.include_router(video_imports_router)
    app.include_router(production_plans_router)
    app.include_router(presets_router)
    app.include_router(quick_generations_router)
    app.include_router(render_agent_router)
    app.include_router(series_router)
    app.include_router(series_runs_project_router)
    app.include_router(series_runs_router)
    app.include_router(jobs_router)
    app.include_router(worker_router)
    app.include_router(series_runs_worker_router)
    app.include_router(presets_worker_router)

    @app.get("/api/health")
    @app.get("/health")
    def health(request: Request) -> JSONResponse:
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse(
                status_code=503, content={"status": "degraded", "database": "unavailable"}
            )
        return JSONResponse(content={"status": "ok", "database": "ok"})

    @app.get("/api/version")
    def version(request: Request) -> dict[str, object]:
        return {
            "version": "0.1.0",
            "api": request.app.state.build_info["api"],
            "build_sha": request.app.state.build_info["build_sha"],
            "dirty": request.app.state.build_info["dirty"],
            "started_at": request.app.state.started_at,
        }

    return app


app = create_app()
