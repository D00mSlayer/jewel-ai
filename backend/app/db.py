import hashlib
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

import psycopg2.pool

from app.config import settings

_pool = psycopg2.pool.ThreadedConnectionPool(minconn=2, maxconn=10, dsn=settings.database_url)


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


def _old_jsonb_schema_exists() -> bool:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'sessions' AND column_name = 'data'
            """)
            return cur.fetchone() is not None


def init_db() -> None:
    if _old_jsonb_schema_exists():
        with _get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS video_jobs CASCADE")
                cur.execute("DROP TABLE IF EXISTS sessions CASCADE")

    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id              TEXT PRIMARY KEY,
                    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    brief                   TEXT NOT NULL,
                    num_scenes              INT NOT NULL DEFAULT 4,
                    brand_style             TEXT,
                    mood_board              TEXT,
                    jewellery_only          BOOLEAN NOT NULL DEFAULT FALSE,
                    parse_scenes            BOOLEAN NOT NULL DEFAULT FALSE,
                    product_image_filename  TEXT,
                    product_image_mime      TEXT,
                    product_fal_url         TEXT,
                    jewellery_type          TEXT,
                    jewellery_type_display  TEXT,
                    product_description     TEXT,
                    product_match_spec      TEXT,
                    global_style            TEXT,
                    video_title             TEXT,
                    overall_mood            TEXT,
                    status                  TEXT NOT NULL DEFAULT 'draft',
                    video_backend           TEXT NOT NULL DEFAULT 'veo',
                    final_video_filename    TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS scenes (
                    session_id          TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    id                  TEXT NOT NULL,
                    position            INT NOT NULL DEFAULT 0,
                    title               TEXT NOT NULL DEFAULT '',
                    description         TEXT,
                    setting             TEXT,
                    mood                TEXT,
                    lighting            TEXT,
                    camera_angle        TEXT,
                    jewellery_placement TEXT,
                    duration_seconds    INT,
                    image_filename      TEXT,
                    image_prompt        TEXT,
                    approved            BOOLEAN NOT NULL DEFAULT FALSE,
                    generation_count    INT NOT NULL DEFAULT 0,
                    clip_duration       INT NOT NULL DEFAULT 6,
                    clip_filename       TEXT,
                    PRIMARY KEY (session_id, id)
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS image_jobs (
                    job_id          TEXT PRIMARY KEY,
                    session_id      TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    scene_id        TEXT NOT NULL,
                    status          TEXT NOT NULL DEFAULT 'pending',
                    message         TEXT,
                    image_filename  TEXT,
                    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS video_jobs (
                    job_id                  TEXT PRIMARY KEY,
                    session_id              TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    video_backend           TEXT NOT NULL,
                    status                  TEXT NOT NULL DEFAULT 'pending',
                    message                 TEXT,
                    done                    INT NOT NULL DEFAULT 0,
                    total                   INT NOT NULL DEFAULT 0,
                    final_video_filename    TEXT,
                    skipped_scene_ids       TEXT[] NOT NULL DEFAULT '{}',
                    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)


# ── Advisory lock ─────────────────────────────────────────────────────────────

def _lock_id(session_id: str) -> int:
    return int(hashlib.sha256(session_id.encode()).hexdigest()[:15], 16) % (2**62)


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


# ── Sessions ──────────────────────────────────────────────────────────────────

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
        "mood_board": None,
        "jewellery_only": False,
        "parse_scenes": False,
        "product_image_filename": None,
        "product_image_mime": None,
        "product_fal_url": None,
        "jewellery_type": None,
        "jewellery_type_display": None,
        "product_description": None,
        "product_match_spec": None,
        "global_style": None,
        "video_title": None,
        "overall_mood": None,
        "status": "draft",
        "video_backend": "veo",
        "final_video_filename": None,
        "scenes": [],
    }
    save_session(session)
    return session


def get_session(session_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT session_id, created_at, brief, num_scenes, brand_style, mood_board,
                       jewellery_only, parse_scenes, product_image_filename, product_image_mime,
                       product_fal_url, jewellery_type, jewellery_type_display, product_description,
                       product_match_spec, global_style, video_title, overall_mood,
                       status, video_backend, final_video_filename
                FROM sessions WHERE session_id = %s
            """, (session_id,))
            row = cur.fetchone()
            if not row:
                return None
            session = dict(zip([d[0] for d in cur.description], row))

            cur.execute("""
                SELECT id, position, title, description, setting, mood, lighting,
                       camera_angle, jewellery_placement, duration_seconds,
                       image_filename, image_prompt, approved, generation_count,
                       clip_duration, clip_filename
                FROM scenes WHERE session_id = %s ORDER BY position
            """, (session_id,))
            scene_cols = [d[0] for d in cur.description]
            session["scenes"] = [dict(zip(scene_cols, r)) for r in cur.fetchall()]

    if isinstance(session.get("created_at"), datetime):
        session["created_at"] = session["created_at"].isoformat()
    return session


def save_session(session: dict) -> None:
    sid = session["session_id"]
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO sessions (
                    session_id, brief, num_scenes, brand_style, mood_board,
                    jewellery_only, parse_scenes, product_image_filename, product_image_mime,
                    product_fal_url, jewellery_type, jewellery_type_display, product_description,
                    product_match_spec, global_style, video_title, overall_mood,
                    status, video_backend, final_video_filename
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (session_id) DO UPDATE SET
                    updated_at              = NOW(),
                    brief                   = EXCLUDED.brief,
                    num_scenes              = EXCLUDED.num_scenes,
                    brand_style             = EXCLUDED.brand_style,
                    mood_board              = EXCLUDED.mood_board,
                    jewellery_only          = EXCLUDED.jewellery_only,
                    parse_scenes            = EXCLUDED.parse_scenes,
                    product_image_filename  = EXCLUDED.product_image_filename,
                    product_image_mime      = EXCLUDED.product_image_mime,
                    product_fal_url         = EXCLUDED.product_fal_url,
                    jewellery_type          = EXCLUDED.jewellery_type,
                    jewellery_type_display  = EXCLUDED.jewellery_type_display,
                    product_description     = EXCLUDED.product_description,
                    product_match_spec      = EXCLUDED.product_match_spec,
                    global_style            = EXCLUDED.global_style,
                    video_title             = EXCLUDED.video_title,
                    overall_mood            = EXCLUDED.overall_mood,
                    status                  = EXCLUDED.status,
                    video_backend           = EXCLUDED.video_backend,
                    final_video_filename    = EXCLUDED.final_video_filename
            """, (
                sid,
                session.get("brief", ""),
                session.get("num_scenes", 4),
                session.get("brand_style"),
                session.get("mood_board"),
                session.get("jewellery_only", False),
                session.get("parse_scenes", False),
                session.get("product_image_filename"),
                session.get("product_image_mime"),
                session.get("product_fal_url"),
                session.get("jewellery_type"),
                session.get("jewellery_type_display"),
                session.get("product_description"),
                session.get("product_match_spec"),
                session.get("global_style"),
                session.get("video_title"),
                session.get("overall_mood"),
                session.get("status", "draft"),
                session.get("video_backend", "veo"),
                session.get("final_video_filename"),
            ))

            scenes = session.get("scenes", [])
            for i, scene in enumerate(scenes):
                cur.execute("""
                    INSERT INTO scenes (
                        session_id, id, position, title, description, setting, mood,
                        lighting, camera_angle, jewellery_placement, duration_seconds,
                        image_filename, image_prompt, approved, generation_count,
                        clip_duration, clip_filename
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (session_id, id) DO UPDATE SET
                        position            = EXCLUDED.position,
                        title               = EXCLUDED.title,
                        description         = EXCLUDED.description,
                        setting             = EXCLUDED.setting,
                        mood                = EXCLUDED.mood,
                        lighting            = EXCLUDED.lighting,
                        camera_angle        = EXCLUDED.camera_angle,
                        jewellery_placement = EXCLUDED.jewellery_placement,
                        duration_seconds    = EXCLUDED.duration_seconds,
                        image_filename      = EXCLUDED.image_filename,
                        image_prompt        = EXCLUDED.image_prompt,
                        approved            = EXCLUDED.approved,
                        generation_count    = EXCLUDED.generation_count,
                        clip_duration       = EXCLUDED.clip_duration,
                        clip_filename       = EXCLUDED.clip_filename
                """, (
                    sid,
                    scene["id"],
                    i,
                    scene.get("title", ""),
                    scene.get("description"),
                    scene.get("setting"),
                    scene.get("mood"),
                    scene.get("lighting"),
                    scene.get("camera_angle"),
                    scene.get("jewellery_placement"),
                    scene.get("duration_seconds"),
                    scene.get("image_filename"),
                    scene.get("image_prompt"),
                    scene.get("approved", False),
                    scene.get("generation_count", 0),
                    scene.get("clip_duration", 6),
                    scene.get("clip_filename"),
                ))

            # Remove scenes that no longer exist in this session
            if scenes:
                cur.execute(
                    "DELETE FROM scenes WHERE session_id = %s AND id != ALL(%s)",
                    (sid, [s["id"] for s in scenes]),
                )
            else:
                cur.execute("DELETE FROM scenes WHERE session_id = %s", (sid,))


# ── Image jobs ────────────────────────────────────────────────────────────────

def image_job_create(job_id: str, session_id: str, scene_id: str, message: str) -> None:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO image_jobs (job_id, session_id, scene_id, status, message)
                VALUES (%s, %s, %s, 'pending', %s)
            """, (job_id, session_id, scene_id, message))


def image_job_get(job_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_id, session_id, scene_id, status, message, image_filename
                FROM image_jobs WHERE job_id = %s
            """, (job_id,))
            row = cur.fetchone()
            if not row:
                return None
            return dict(zip([d[0] for d in cur.description], row))


def image_job_update(job_id: str, **kwargs) -> None:
    allowed = {"status", "message", "image_filename"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return
    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE image_jobs SET updated_at = NOW(), {set_clause} WHERE job_id = %s",
                [*updates.values(), job_id],
            )


def claim_pending_image_job() -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_id, session_id, scene_id, status, message, image_filename
                FROM image_jobs
                WHERE status = 'pending'
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            """)
            row = cur.fetchone()
            if not row:
                return None
            job = dict(zip([d[0] for d in cur.description], row))
            cur.execute(
                "UPDATE image_jobs SET status = 'running', updated_at = NOW() WHERE job_id = %s",
                (job["job_id"],),
            )
    return job


# ── Video jobs ────────────────────────────────────────────────────────────────

def video_job_create(
    job_id: str,
    session_id: str,
    video_backend: str,
    total: int,
    message: str,
    skipped_scene_ids: list[str],
) -> None:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO video_jobs (job_id, session_id, video_backend, total, message, skipped_scene_ids)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (job_id, session_id, video_backend, total, message, skipped_scene_ids))


def video_job_get(job_id: str) -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_id, session_id, video_backend, status, message, done, total,
                       final_video_filename, skipped_scene_ids
                FROM video_jobs WHERE job_id = %s
            """, (job_id,))
            row = cur.fetchone()
            if not row:
                return None
            return dict(zip([d[0] for d in cur.description], row))


def video_job_update(job_id: str, **kwargs) -> None:
    allowed = {"status", "message", "done", "total", "final_video_filename"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return
    set_clause = ", ".join(f"{k} = %s" for k in updates)
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE video_jobs SET updated_at = NOW(), {set_clause} WHERE job_id = %s",
                [*updates.values(), job_id],
            )


def claim_pending_video_job() -> Optional[dict]:
    with _get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_id, session_id, video_backend, status, message, done, total,
                       final_video_filename, skipped_scene_ids
                FROM video_jobs
                WHERE status = 'pending'
                ORDER BY created_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            """)
            row = cur.fetchone()
            if not row:
                return None
            job = dict(zip([d[0] for d in cur.description], row))
            cur.execute(
                "UPDATE video_jobs SET status = 'running', updated_at = NOW() WHERE job_id = %s",
                (job["job_id"],),
            )
    return job
