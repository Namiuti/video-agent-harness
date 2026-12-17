"""Technical stream and audio loudness verification using ffprobe and ffmpeg."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..models import MediaReport, MediaSpec


class MediaToolMissingError(RuntimeError):
    """Raised when ffmpeg or ffprobe cannot be located on the host."""


MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-+]?\d+(?:\.\d+)?)\s*dB")
MAX_VOL_RE = re.compile(r"max_volume:\s*([-+]?\d+(?:\.\d+)?)\s*dB")


def _parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str == "0/0":
        return None
    try:
        return float(Fraction(rate_str))
    except (ValueError, ZeroDivisionError):
        return None


def parse_ffprobe_json(raw_json: str) -> dict[str, Any]:
    """Extract normalized video and audio stream metadata from ffprobe JSON."""
    payload = json.loads(raw_json)
    streams = payload.get("streams", [])
    fmt = payload.get("format", {})

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_raw = fmt.get("duration") or (video_stream or {}).get("duration")
    try:
        duration_s = float(duration_raw) if duration_raw is not None else None
    except (TypeError, ValueError):
        duration_s = None

    width = int(video_stream["width"]) if video_stream and "width" in video_stream else None
    height = int(video_stream["height"]) if video_stream and "height" in video_stream else None
    fps = None
    if video_stream:
        fps = _parse_fps(video_stream.get("avg_frame_rate")) or _parse_fps(video_stream.get("r_frame_rate"))

    return {
        "width": width,
        "height": height,
        "fps": round(fps, 3) if fps is not None else None,
        "video_codec": (video_stream or {}).get("codec_name"),
        "audio_codec": (audio_stream or {}).get("codec_name"),
        "duration_s": round(duration_s, 3) if duration_s is not None else None,
        "pix_fmt": (video_stream or {}).get("pix_fmt"),
    }


def parse_volumedetect(stderr: str) -> tuple[float | None, float | None]:
    """Parse mean_volume and max_volume (dB) from ffmpeg volumedetect stderr."""
    mean_match = MEAN_VOL_RE.search(stderr)
    max_match = MAX_VOL_RE.search(stderr)
    mean_db = float(mean_match.group(1)) if mean_match else None
    max_db = float(max_match.group(1)) if max_match else None
    return mean_db, max_db


def evaluate_media_metrics(
    metrics: dict[str, Any],
    mean_db: float | None,
    max_db: float | None,
    spec: MediaSpec | None = None,
) -> MediaReport:
    """Validate parsed stream and loudness metrics against vertical 9:16 thresholds."""
    cfg = spec or MediaSpec()
    issues: list[str] = []

    width = metrics.get("width")
    height = metrics.get("height")
    fps = metrics.get("fps")
    duration_s = metrics.get("duration_s")
    video_codec = metrics.get("video_codec")
    audio_codec = metrics.get("audio_codec")

    if width is None or height is None:
        issues.append("Missing video dimensions.")
    else:
        if height <= width:
            issues.append(f"Video is not vertical ({width}x{height}).")
        ratio_diff = abs((width / height) - (9.0 / 16.0))
        if ratio_diff > 0.03:
            issues.append(f"Aspect ratio {width}x{height} deviates from 9:16.")
        if width < cfg.min_width or height < cfg.min_height:
            issues.append(f"Resolution {width}x{height} is below minimum {cfg.min_width}x{cfg.min_height}.")

    if video_codec not in cfg.allowed_video_codecs:
        issues.append(f"Video codec '{video_codec}' not in {cfg.allowed_video_codecs}.")

    if audio_codec is None:
        issues.append("Missing audio stream.")
    elif audio_codec not in cfg.allowed_audio_codecs:
        issues.append(f"Audio codec '{audio_codec}' not in {cfg.allowed_audio_codecs}.")

    if fps is None:
        issues.append("Missing frame rate.")
    elif abs(fps - cfg.target_fps) > cfg.fps_tolerance:
        issues.append(f"Frame rate {fps} fps outside {cfg.target_fps} +/- {cfg.fps_tolerance}.")

    if duration_s is None:
        issues.append("Missing duration.")
    elif duration_s < cfg.min_duration_s or duration_s > cfg.max_duration_s:
        issues.append(f"Duration {duration_s}s outside [{cfg.min_duration_s}, {cfg.max_duration_s}]s.")

    if mean_db is None or max_db is None:
        issues.append("Missing loudness metrics from volumedetect.")
    else:
        if max_db > cfg.max_peak_db:
            issues.append(f"Peak volume {max_db} dB exceeds ceiling {cfg.max_peak_db} dB (clipping risk).")
        if mean_db < cfg.min_mean_db:
            issues.append(f"Mean volume {mean_db} dB is below floor {cfg.min_mean_db} dB (too quiet).")

    return MediaReport(
        passed=len(issues) == 0,
        width=width,
        height=height,
        fps=fps,
        duration_s=duration_s,
        video_codec=video_codec,
        audio_codec=audio_codec,
        mean_volume_db=mean_db,
        max_volume_db=max_db,
        issues=tuple(issues),
    )


def _resolve_binary(explicit: str | None, env_var: str, default_name: str) -> str:
    candidate = explicit or os.environ.get(env_var) or default_name
    found = shutil.which(candidate)
    if found:
        return found
    candidate_path = Path(candidate)
    if candidate_path.is_file() and os.access(candidate_path, os.X_OK):
        return str(candidate_path)
    raise MediaToolMissingError(
        f"Could not find '{candidate}'. Install {default_name} or set {env_var}."
    )


def inspect_media_file(
    path: Path | str,
    spec: MediaSpec | None = None,
    *,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> MediaReport:
    """Run ffprobe, volumedetect, and full stream decode check on a video file."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Media file not found: {target}")

    ffprobe_exe = _resolve_binary(ffprobe_bin, "FFPROBE_BIN", "ffprobe")
    ffmpeg_exe = _resolve_binary(ffmpeg_bin, "FFMPEG_BIN", "ffmpeg")

    probe_proc = subprocess.run(
        [ffprobe_exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe_proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {probe_proc.stderr.strip()}")

    metrics = parse_ffprobe_json(probe_proc.stdout)

    vol_proc = subprocess.run(
        [ffmpeg_exe, "-v", "info", "-i", str(target), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if vol_proc.returncode != 0:
        raise RuntimeError(f"ffmpeg volumedetect failed: {vol_proc.stderr.strip()}")

    mean_db, max_db = parse_volumedetect(vol_proc.stderr)
    report = evaluate_media_metrics(metrics, mean_db, max_db, spec=spec)

    decode_proc = subprocess.run(
        [ffmpeg_exe, "-v", "error", "-i", str(target), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if decode_proc.returncode != 0 or decode_proc.stderr.strip():
        decode_issue = decode_proc.stderr.strip() or f"decode exited with {decode_proc.returncode}"
        combined = (*report.issues, f"Stream decode error: {decode_issue}")
        return MediaReport(
            passed=False,
            width=report.width,
            height=report.height,
            fps=report.fps,
            duration_s=report.duration_s,
            video_codec=report.video_codec,
            audio_codec=report.audio_codec,
            mean_volume_db=report.mean_volume_db,
            max_volume_db=report.max_volume_db,
            issues=combined,
        )

    return report
