from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

from app.core.config import get_settings
from app.documents.indexing import utcnow

WORKER_STATUS_FILE = "index_worker_status.json"
DEFAULT_WORKER_STALE_SECONDS = 15


def worker_status_path() -> Path:
    root = Path(get_settings().upload_root).parent / "runtime"
    root.mkdir(parents=True, exist_ok=True)
    return root / WORKER_STATUS_FILE


def write_worker_status(payload: dict[str, object]) -> None:
    path = worker_status_path()
    snapshot = dict(payload)
    snapshot["last_heartbeat_at"] = utcnow().isoformat()
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def read_worker_status() -> dict[str, object] | None:
    path = worker_status_path()
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def get_worker_health_snapshot(*, now: datetime | None = None, stale_seconds: int = DEFAULT_WORKER_STALE_SECONDS) -> dict[str, object]:
    now = now or utcnow()
    payload = read_worker_status()
    if payload is None:
        return {
            "status": "OFFLINE",
            "state": "OFFLINE",
            "is_stale": True,
            "stale_seconds": stale_seconds,
            "worker_id": "",
            "current_job_id": "",
            "current_stage": "",
            "last_result_status": "",
            "last_error": "",
            "last_heartbeat_at": None,
        }

    heartbeat_text = str(payload.get("last_heartbeat_at") or "").strip()
    heartbeat_at = datetime.fromisoformat(heartbeat_text) if heartbeat_text else None
    is_stale = heartbeat_at is None or heartbeat_at < now - timedelta(seconds=stale_seconds)

    state = str(payload.get("state") or "UNKNOWN").upper()
    if is_stale:
        status = "OFFLINE"
    elif state == "BUSY":
        status = "BUSY"
    elif state == "ERROR":
        status = "ERROR"
    else:
        status = "ONLINE"

    return {
        "status": status,
        "state": state,
        "is_stale": is_stale,
        "stale_seconds": stale_seconds,
        "worker_id": str(payload.get("worker_id") or ""),
        "pid": int(payload.get("pid") or 0),
        "hostname": str(payload.get("hostname") or ""),
        "current_job_id": str(payload.get("current_job_id") or ""),
        "current_stage": str(payload.get("current_stage") or ""),
        "last_result_status": str(payload.get("last_result_status") or ""),
        "last_error": str(payload.get("last_error") or ""),
        "last_heartbeat_at": heartbeat_text or None,
    }
