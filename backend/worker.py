#!/usr/bin/env python3
"""
Video job worker — polls Postgres for pending jobs and processes them.
Run alongside the FastAPI app: python worker.py

Multiple worker instances can run in parallel safely via FOR UPDATE SKIP LOCKED.
"""
import logging
import os
import time

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

import pipeline_service as pipeline
import video_jobs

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
            job = pipeline.claim_pending_job()
            if job:
                job_id = job["job_id"]
                log.info("Claimed job %s (backend=%s)", job_id, job.get("video_backend", "fal"))
                video_jobs.run_video_job(job_id)
            else:
                time.sleep(POLL_INTERVAL)
        except Exception as exc:
            log.error("Worker loop error: %s", exc)
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
