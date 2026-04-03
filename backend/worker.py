#!/usr/bin/env python3
"""
Job worker — polls Postgres for pending image and video jobs and processes them.
Run alongside the FastAPI app: python worker.py

Multiple worker instances are safe via FOR UPDATE SKIP LOCKED.
"""
import logging
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from app import db  # noqa: E402
from app.workers.image import run_image_job  # noqa: E402
from app.workers.video import run_video_job  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [worker] %(message)s",
)
log = logging.getLogger(__name__)

POLL_INTERVAL = 3


def main() -> None:
    log.info("Worker started — polling every %ds", POLL_INTERVAL)
    while True:
        try:
            job = db.claim_pending_image_job()
            if job:
                log.info("Claimed image job %s", job["job_id"])
                run_image_job(job["job_id"])
                continue

            job = db.claim_pending_video_job()
            if job:
                log.info("Claimed video job %s (backend=%s)", job["job_id"], job["video_backend"])
                run_video_job(job["job_id"])
                continue

            time.sleep(POLL_INTERVAL)
        except Exception as exc:
            log.error("Worker loop error: %s", exc)
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
