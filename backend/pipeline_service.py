import hashlib
import os
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

import boto3
import psycopg2.pool
from botocore.exceptions import ClientError
from dotenv import load_dotenv
from psycopg2.extras import Json

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# ── PostgreSQL ────────────────────────────────────────────────────────────────

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://aivideos:aivideos@127.0.0.1:5432/aivideos",
)

_pool = psycopg2.pool.ThreadedConnectionPool(minconn=2, maxconn=10, dsn=DATABASE_URL)


@contextmanager
def _get_conn():
    conn = _pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pool.putconn(conn)


def _init_db() -> None:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id  TEXT PRIMARY KEY,
                    data        JSONB        NOT NULL,
                    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
                    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS video_jobs (
                    job_id      TEXT PRIMARY KEY,
                    session_id  TEXT         REFERENCES sessions(session_id),
                    data        JSONB        NOT NULL,
                    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
                    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
                )
            """)


_init_db()

# ── R2 (S3-compatible) ────────────────────────────────────────────────────────

R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
R2_BUCKET = os.getenv("R2_BUCKET_NAME")

_s3 = boto3.client(
    "s3",
    endpoint_url=f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
    aws_access_key_id=R2_ACCESS_KEY_ID,
    aws_secret_access_key=R2_SECRET_ACCESS_KEY,
    region_name="auto",
)

# ── R2 key helpers ────────────────────────────────────────────────────────────

def _image_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/images/{filename}"


def _video_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/videos/{filename}"


def _upload_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/{filename}"


# ── Distributed session lock (PostgreSQL advisory lock) ───────────────────────

def _lock_id(session_id: str) -> int:
    """Stable positive int64 derived from session_id for pg_advisory_lock."""
    return int(hashlib.sha256(session_id.encode()).hexdigest()[:15], 16) % (2 ** 62)


@contextmanager
def session_lock(session_id: str):
    lid = _lock_id(session_id)
    conn = _pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (lid,))
        yield
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (lid,))
        conn.commit()
    except Exception:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (lid,))
            conn.commit()
        except Exception:
            pass
        raise
    finally:
        _pool.putconn(conn)


# ── Session CRUD ──────────────────────────────────────────────────────────────

def create_session(
    brief: str,
    num_scenes: int,
    brand_style: Optional[str] = None,
) -> dict:
    session_id = str(uuid.uuid4())
    session = {
        "session_id": session_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "brief": brief,
        "num_scenes": num_scenes,
        "brand_style": brand_style,
        "product_image_filename": None,
        "product_image_mime": None,
        "product_fal_url": None,
        "jewellery_type": None,
        "jewellery_type_display": None,
        "product_description": None,
        "global_style": None,
        "video_title": None,
        "overall_mood": None,
        "scenes": [],
        "status": "draft",
        "video_backend": "veo",
    }
    save_session(session)
    return session


def get_session(session_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT data FROM sessions WHERE session_id = %s",
                (session_id,),
            )
            row = cur.fetchone()
    return row[0] if row else None


def save_session(session: dict) -> None:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessions (session_id, data)
                VALUES (%s, %s)
                ON CONFLICT (session_id) DO UPDATE
                    SET data = EXCLUDED.data,
                        updated_at = NOW()
                """,
                (session["session_id"], Json(session)),
            )


# ── File uploads (R2) ─────────────────────────────────────────────────────────

def save_upload(session_id: str, filename: str, data: bytes) -> str:
    _s3.put_object(Bucket=R2_BUCKET, Key=_upload_key(session_id, filename), Body=data)
    return filename


def get_upload_bytes(session_id: str, filename: str) -> Optional[bytes]:
    try:
        resp = _s3.get_object(Bucket=R2_BUCKET, Key=_upload_key(session_id, filename))
        return resp["Body"].read()
    except ClientError:
        return None


# ── Scene images (R2) ─────────────────────────────────────────────────────────

def save_scene_image(
    session_id: str,
    scene_id: str,
    generation_count: int,
    image_bytes: bytes,
    mime_type: str,
) -> str:
    ext = "png" if "png" in mime_type else "jpg"
    filename = f"{scene_id}_gen{generation_count}.{ext}"
    _s3.put_object(
        Bucket=R2_BUCKET,
        Key=_image_key(session_id, filename),
        Body=image_bytes,
        ContentType=mime_type,
    )
    return filename


def get_image_bytes(session_id: str, filename: str) -> Optional[bytes]:
    try:
        resp = _s3.get_object(Bucket=R2_BUCKET, Key=_image_key(session_id, filename))
        return resp["Body"].read()
    except ClientError:
        return None


def get_image_presigned_url(
    session_id: str,
    filename: str,
    download: bool = False,
) -> str:
    params: dict = {"Bucket": R2_BUCKET, "Key": _image_key(session_id, filename)}
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return _s3.generate_presigned_url("get_object", Params=params, ExpiresIn=3600)


# ── Video clips (R2) ──────────────────────────────────────────────────────────

def save_video_clip(session_id: str, scene_id: str, video_bytes: bytes) -> str:
    filename = f"{scene_id}_clip.mp4"
    _s3.put_object(
        Bucket=R2_BUCKET,
        Key=_video_key(session_id, filename),
        Body=video_bytes,
        ContentType="video/mp4",
    )
    return filename


def get_video_presigned_url(
    session_id: str,
    filename: str,
    download: bool = False,
) -> str:
    params: dict = {"Bucket": R2_BUCKET, "Key": _video_key(session_id, filename)}
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return _s3.generate_presigned_url("get_object", Params=params, ExpiresIn=3600)


# ── ffmpeg stitching: download clips from R2, stitch locally, upload result ───

def stitch_video_clips(
    session_id: str,
    clip_filenames: list[str],
    clip_durations: list[int] | None = None,
) -> str:
    durations = clip_durations or [3] * len(clip_filenames)
    n = len(clip_filenames)

    with tempfile.TemporaryDirectory() as tmpdir:
        local_clips = []
        for fname in clip_filenames:
            local_path = os.path.join(tmpdir, fname)
            _s3.download_file(R2_BUCKET, _video_key(session_id, fname), local_path)
            local_clips.append(local_path)

        out_path = os.path.join(tmpdir, "final_video.mp4")

        cmd = ["ffmpeg", "-y"]
        for path in local_clips:
            cmd += ["-i", path]

        trim_parts = ";".join(
            f"[{i}:v]trim=end={dur},setpts=PTS-STARTPTS[v{i}]"
            for i, dur in enumerate(durations)
        )
        concat_in = "".join(f"[v{i}]" for i in range(n))
        filter_complex = f"{trim_parts};{concat_in}concat=n={n}:v=1[vout]"

        cmd += [
            "-filter_complex",
            filter_complex,
            "-map", "[vout]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            out_path,
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-2000:]}")

        out_filename = "final_video.mp4"
        with open(out_path, "rb") as f:
            _s3.put_object(
                Bucket=R2_BUCKET,
                Key=_video_key(session_id, out_filename),
                Body=f.read(),
                ContentType="video/mp4",
            )

    return out_filename


# ── Video job tracking (PostgreSQL) ──────────────────────────────────────────

def job_create(job_id: str, data: dict) -> None:
    session_id = data.get("session_id")
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO video_jobs (job_id, session_id, data)
                VALUES (%s, %s, %s)
                """,
                (job_id, session_id, Json(data)),
            )


def job_update(job_id: str, **kwargs) -> None:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT data FROM video_jobs WHERE job_id = %s FOR UPDATE",
                (job_id,),
            )
            row = cur.fetchone()
            job = dict(row[0]) if row else {}
            job.update(kwargs)
            cur.execute(
                "UPDATE video_jobs SET data = %s, updated_at = NOW() WHERE job_id = %s",
                (Json(job), job_id),
            )


def job_get(job_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT data FROM video_jobs WHERE job_id = %s",
                (job_id,),
            )
            row = cur.fetchone()
    return dict(row[0]) if row else None


def claim_pending_job() -> Optional[dict]:
    """
    Atomically claim one pending job (FOR UPDATE SKIP LOCKED).
    Sets status to 'running' and returns the job data, or None if queue is empty.
    Safe to call from multiple worker processes simultaneously.
    """
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_id, data
                FROM video_jobs
                WHERE (data->>'status') = 'pending'
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            """)
            row = cur.fetchone()
            if not row:
                return None
            job_id, data = row
            data = dict(data)
            data["status"] = "running"
            cur.execute(
                "UPDATE video_jobs SET data = %s, updated_at = NOW() WHERE job_id = %s",
                (Json(data), job_id),
            )
    return data
