"""Deterministic FFmpeg command builders for vertical 9:16 video assembly and visual QA."""

from __future__ import annotations

import subprocess
from pathlib import Path


def build_concat_command(
    clips: list[Path | str],
    output: Path | str,
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build an FFmpeg filter_complex command to normalize frame rate, scale/pad 9:16, and concat clips."""
    if not clips:
        raise ValueError("clips must contain at least one video path.")

    cmd = [ffmpeg_bin, "-y"]
    for clip in clips:
        cmd.extend(["-i", str(clip)])

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx in range(len(clips)):
        filter_parts.append(
            f"[{idx}:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{idx}];"
            f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{idx}]"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")

    filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(clips)}:v=1:a=1[vout][aout]")

    cmd.extend([
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ])
    return cmd


def build_last_frame_command(
    video: Path | str,
    output_image: Path | str,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Extract the final clean frame from a clip for visual continuity into the next scene."""
    return [
        ffmpeg_bin,
        "-y",
        "-sseof",
        "-0.1",
        "-i",
        str(video),
        "-vframes",
        "1",
        "-q:v",
        "2",
        str(output_image),
    ]


def build_audio_mix_command(
    video: Path | str,
    narration: Path | str,
    music: Path | str,
    output: Path | str,
    *,
    music_volume: float = 0.12,
    target_lufs: float = -14.0,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Duck background music beneath narration, normalize loudness, and mux onto the video stream."""
    filter_complex = (
        f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[narr];"
        f"[2:a]aresample=48000,volume={music_volume:.3f},aformat=sample_fmts=fltp:channel_layouts=stereo[bgm];"
        f"[bgm][narr]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[ducked];"
        f"[narr][ducked]amix=inputs=2:duration=first:dropout_transition=2,"
        f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
    )
    return [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video),
        "-i",
        str(narration),
        "-i",
        str(music),
        "-filter_complex",
        filter_complex,
        "-map",
        "0:v:0",
        "-map",
        "[aout]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(output),
    ]


def build_contact_sheet_command(
    video: Path | str,
    output_image: Path | str,
    *,
    fps: int = 2,
    cols: int = 4,
    rows: int = 4,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build a tiled JPEG contact sheet for rapid frame-by-frame visual QA."""
    return [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video),
        "-vf",
        f"fps={fps},scale=270:480,tile={cols}x{rows}",
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(output_image),
    ]


def run_ffmpeg_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """Execute an FFmpeg command and raise RuntimeError with stderr on non-zero exit."""
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg command failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc
