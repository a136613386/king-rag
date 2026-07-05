import os

from app.documents.worker_runner import run_index_worker


def main() -> None:
    worker_id = os.getenv("WORKER_ID") or None
    idle_poll_interval_seconds = float(os.getenv("WORKER_IDLE_POLL_INTERVAL_SECONDS", "2"))
    lock_seconds = int(os.getenv("WORKER_LOCK_SECONDS", "120"))
    backoff_base_seconds = int(os.getenv("WORKER_BACKOFF_BASE_SECONDS", "30"))
    run_index_worker(
        worker_id=worker_id,
        idle_poll_interval_seconds=idle_poll_interval_seconds,
        lock_seconds=lock_seconds,
        backoff_base_seconds=backoff_base_seconds,
    )


if __name__ == "__main__":
    main()
