"""
FFmpeg helpers for video normalization/transcoding.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .cmd_runner import run_cmd
from .workspace import SipContext


def _container_path(ctx: SipContext, path: Path) -> str:
    return str(path).replace(str(ctx.sip_dir), "/sip")


def _probe_video(ctx: SipContext, ffmpeg_image: str, src: Path, log_path: Path) -> Dict[str, object]:
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--entrypoint",
        "ffprobe",
        "-v",
        f"{ctx.sip_dir}:/sip:ro,z",
        ffmpeg_image,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        _container_path(ctx, src),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    meta: Dict[str, object] = {"exit_code": rc}
    if rc == 0:
        try:
            data = json.loads(output)
            fmt = data.get("format") or {}
            duration = fmt.get("duration")
            if duration is not None:
                try:
                    meta["duration_seconds"] = float(duration)
                except Exception:
                    pass
            streams = data.get("streams") or []
            vstreams = [s for s in streams if s.get("codec_type") == "video"]
            if vstreams:
                vs = vstreams[0]
                if vs.get("width") and vs.get("height"):
                    try:
                        meta["width"] = int(vs["width"])
                        meta["height"] = int(vs["height"])
                    except Exception:
                        pass
                if vs.get("codec_name"):
                    meta["video_codec"] = vs.get("codec_name")
        except Exception:
            pass
    return meta


def transcode_video(ctx: SipContext, ffmpeg_image: str, input_path: Optional[Path] = None, output_path: Optional[Path] = None, log_suffix: str = "ffmpeg") -> Dict[str, object]:
    """
    Transcode a video to MP4 (H.264/AAC) using FFmpeg container.
    Returns a dict with exit_code, output_path, and parsed metadata (duration/dimensions).
    """
    src = input_path if input_path else ctx.input_file
    out_path = output_path if output_path else ctx.output_file_base.with_suffix(".mp4")
    log_path = ctx.logs_dir / f"{log_suffix}.txt"

    meta = _probe_video(ctx, ffmpeg_image, src, log_path)

    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "--entrypoint",
        "ffmpeg",
        "-v",
        f"{ctx.sip_dir}:/sip:Z",
        ffmpeg_image,
        "-y",
        "-i",
        _container_path(ctx, src),
        "-map",
        "0:v",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        _container_path(ctx, out_path),
    ]
    rc, output = run_cmd(cmd, log_path=log_path)
    print(f"[ffmpeg] exit={rc}")
    meta["exit_code"] = rc
    return {"exit_code": rc, "output_path": str(out_path), "output": output, "metadata": meta}
