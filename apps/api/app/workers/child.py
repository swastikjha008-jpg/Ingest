"""Isolated conversion process: `python -m app.workers.child <workdir>/job.json`.

Exit codes: 0 = result.json written, 3 = handled failure (error.json), 4 = cancelled.
Any other exit (signal, OOM, segfault) is treated by the parent as a crash.
The parent starts this process with a minimal environment: no database URL, no Supabase keys.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import uuid
from dataclasses import asdict
from pathlib import Path


def _atomic_write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def main(job_file: str) -> int:
    job = json.loads(Path(job_file).read_text())
    workdir = Path(job_file).parent

    limit_mb = int(job.get("memory_limit_mb") or 0)
    if limit_mb > 0:
        import resource

        limit = limit_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

    preload = os.environ.get("INGEST_CHILD_PRELOAD")  # test/debug hook: import a module before running
    if preload:
        importlib.import_module(preload)

    from app.pipelines.convert import Cancelled, ConversionFailure, Limits, run_conversion
    from app.pipelines.options import ConversionOptions

    cancel_file = workdir / "cancel"

    def on_stage(name: str, progress: int) -> None:
        _atomic_write(workdir / "progress.json", {"stage": name, "progress": progress})

    try:
        outcome = run_conversion(
            source=Path(job["source"]), out_dir=workdir / "out", document_id=uuid.UUID(job["document_id"]),
            filename=job["filename"], mime_type=job["mime_type"], fmt=job["fmt"],
            options=ConversionOptions.model_validate(job["options"]),
            limits=Limits(**job["limits"]), on_stage=on_stage, should_cancel=cancel_file.exists,
        )
    except Cancelled:
        return 4
    except ConversionFailure as exc:
        _atomic_write(workdir / "error.json", {"code": exc.code, "message": exc.message, "retryable": exc.retryable})
        return 3
    except MemoryError:
        _atomic_write(workdir / "error.json", {"code": "OUT_OF_MEMORY", "message": "The document needs more memory than allowed.", "retryable": False})
        return 3
    data = asdict(outcome)
    data["artifacts"] = [{"format": a.format, "path": str(a.path), "size": a.size, "sha256": a.sha256} for a in outcome.artifacts]
    _atomic_write(workdir / "result.json", data)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
