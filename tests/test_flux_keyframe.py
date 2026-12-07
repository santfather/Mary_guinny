"""§4.35: ref_keyframe в воркере — скачивание референсов, mflux подпроцессом, отмена."""

from __future__ import annotations

import hashlib
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "worker", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from client import ClaimedJob  # noqa: E402
from flux_keyframe import FluxSettings, build_command, render_ref_keyframe  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


class FakeApi:
    def __init__(self, cancel: bool = False) -> None:
        self.cancel = cancel
        self.downloads: list[str] = []
        self.uploaded: list[tuple[str, bytes, str]] = []
        self.completed: dict[str, object] | None = None
        self.failed: tuple[str, bool] | None = None

    def download(self, url: str, destination: Path) -> str:
        self.downloads.append(url)
        data = url.encode()
        destination.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def heartbeat(self, job_id, worker_name, *, progress=None, stage=None, lease_seconds=None):
        return {"status": "cancel_requested" if self.cancel and stage == "flux" else "running"}

    def upload_artifact(self, job_id, worker_name, kind, source, mime_type):
        self.uploaded.append((kind, Path(source).read_bytes(), mime_type))
        return {"id": "artifact-1"}

    def complete(self, job_id, worker_name, **kwargs):
        self.completed = kwargs
        return {"status": "completed"}

    def fail(self, job_id, worker_name, error_code, *, retryable=False, message=None):
        self.failed = (error_code, retryable)
        return {"status": "failed", "error_code": error_code}


def _fake_mflux(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "mflux"
    script.write_text(f"#!{sys.executable}\nimport sys, time\nargs = sys.argv[1:]\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def _job(urls: list[str]) -> ClaimedJob:
    return ClaimedJob(
        job_id="job-1",
        attempt_id="attempt-1",
        kind="ref_keyframe",
        inputs={
            "prompt": "two cats",
            "references": [
                {"content_url": url, "sha256": hashlib.sha256(url.encode()).hexdigest()}
                for url in urls
            ],
            "image_width": 960,
            "image_height": 576,
            "steps": 4,
            "seed": 7,
        },
        output_prefix="x/",
    )


WRITE_PNG = (
    "out = args[args.index('--output') + 1]\n"
    f"open(out, 'wb').write({PNG!r})\n"
    "assert args[args.index('--image-paths') + 1].endswith('ref_1.png')\n"
)


def test_renders_uploads_and_completes(tmp_path) -> None:
    api = FakeApi()
    settings = FluxSettings(mflux_bin=_fake_mflux(tmp_path, WRITE_PNG), heartbeat_s=0.05)
    result = render_ref_keyframe(api, _job(["/a", "/b"]), "w1", settings)
    assert result["status"] == "completed"
    assert api.downloads == ["/a", "/b"]
    assert api.uploaded == [("keyframe", PNG, "image/png")]
    assert api.completed is not None
    assert api.completed["workflow_version"] == "flux2-klein-ref-v1"
    assert api.completed["seed"] == 7
    assert api.completed["parameters"]["reference_count"] == 2


def test_sha_mismatch_fails_without_running(tmp_path) -> None:
    api = FakeApi()
    job = _job(["/a"])
    job.inputs["references"][0]["sha256"] = "0" * 64
    settings = FluxSettings(mflux_bin=_fake_mflux(tmp_path, "raise SystemExit(3)"))
    render_ref_keyframe(api, job, "w1", settings)
    assert api.failed == ("reference_sha256_mismatch", False)


def test_mflux_error_is_retryable(tmp_path) -> None:
    api = FakeApi()
    settings = FluxSettings(mflux_bin=_fake_mflux(tmp_path, "raise SystemExit(3)"))
    render_ref_keyframe(api, _job(["/a"]), "w1", settings)
    assert api.failed == ("flux_failed", True)


def test_cancel_kills_process(tmp_path) -> None:
    api = FakeApi(cancel=True)
    settings = FluxSettings(
        mflux_bin=_fake_mflux(tmp_path, "time.sleep(30)"), heartbeat_s=0.05
    )
    render_ref_keyframe(api, _job(["/a"]), "w1", settings)
    assert api.failed == ("cancelled_by_user", False)


def test_build_command_keeps_reference_order(tmp_path) -> None:
    settings = FluxSettings(mflux_bin=Path("/bin/mflux"))
    command = build_command(
        settings,
        images=[Path("1.png"), Path("2.png")],
        prompt="p",
        width=960,
        height=576,
        steps=4,
        seed=1,
        output=Path("o.png"),
    )
    start = command.index("--image-paths") + 1
    assert command[start : start + 2] == ["1.png", "2.png"]
    assert command[command.index("--base-model") + 1] == "flux2-klein-4b"
