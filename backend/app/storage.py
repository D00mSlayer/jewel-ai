import os
import subprocess
import tempfile
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from app.config import settings

_s3 = boto3.client(
    "s3",
    endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
    aws_access_key_id=settings.r2_access_key_id,
    aws_secret_access_key=settings.r2_secret_access_key,
    region_name="auto",
)
_BUCKET = settings.r2_bucket_name


def _image_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/images/{filename}"


def _video_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/videos/{filename}"


def _upload_key(session_id: str, filename: str) -> str:
    return f"sessions/{session_id}/{filename}"


def save_upload(session_id: str, filename: str, data: bytes) -> str:
    _s3.put_object(Bucket=_BUCKET, Key=_upload_key(session_id, filename), Body=data)
    return filename


def get_upload_bytes(session_id: str, filename: str) -> Optional[bytes]:
    try:
        resp = _s3.get_object(Bucket=_BUCKET, Key=_upload_key(session_id, filename))
        return resp["Body"].read()
    except ClientError:
        return None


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
        Bucket=_BUCKET,
        Key=_image_key(session_id, filename),
        Body=image_bytes,
        ContentType=mime_type,
    )
    return filename


def get_image_bytes(session_id: str, filename: str) -> Optional[bytes]:
    try:
        resp = _s3.get_object(Bucket=_BUCKET, Key=_image_key(session_id, filename))
        return resp["Body"].read()
    except ClientError:
        return None


def get_image_presigned_url(
    session_id: str,
    filename: str,
    download: bool = False,
) -> str:
    params: dict = {"Bucket": _BUCKET, "Key": _image_key(session_id, filename)}
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return _s3.generate_presigned_url("get_object", Params=params, ExpiresIn=3600)


def save_video_clip(session_id: str, scene_id: str, video_bytes: bytes) -> str:
    filename = f"{scene_id}_clip.mp4"
    _s3.put_object(
        Bucket=_BUCKET,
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
    params: dict = {"Bucket": _BUCKET, "Key": _video_key(session_id, filename)}
    if download:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return _s3.generate_presigned_url("get_object", Params=params, ExpiresIn=3600)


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
            _s3.download_file(_BUCKET, _video_key(session_id, fname), local_path)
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
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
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
                Bucket=_BUCKET,
                Key=_video_key(session_id, out_filename),
                Body=f.read(),
                ContentType="video/mp4",
            )

    return out_filename
