"""Extract a mid-video poster frame using ffmpeg.

ffmpeg/ffprobe are not Python dependencies: the app looks for them on PATH,
next to the EXE, and under a bundled ``bin/`` folder. When they are missing,
thumbnails are skipped and the customer display falls back to the QR alone.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import base_dir

_THUMB_WIDTH = 640
_DURATION_RE = re.compile(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)')


def _find_tool(names: tuple[str, ...]) -> Optional[str]:
    roots = [base_dir(), base_dir() / 'bin']
    if getattr(sys, '_MEIPASS', None):
        roots.append(Path(sys._MEIPASS) / 'bin')
    for root in roots:
        for name in names:
            candidate = root / name
            if candidate.exists():
                return str(candidate)
    for entry in os.environ.get('PATH', '').split(os.pathsep):
        if not entry:
            continue
        folder = Path(entry)
        if not folder.is_absolute():
            continue
        for name in names:
            candidate = folder / name
            if candidate.is_file():
                return str(candidate)
    return None


def find_ffmpeg() -> Optional[str]:
    return _find_tool(('ffmpeg.exe', 'ffmpeg'))


def find_ffprobe() -> Optional[str]:
    return _find_tool(('ffprobe.exe', 'ffprobe'))


def thumbnail_path_for(qr_path: Path) -> Path:
    return qr_path.with_suffix('.jpg')


def probe_duration(video_path: Path, timeout: float = 15.0) -> Optional[float]:
    """Return the video duration in seconds, or None if it cannot be read."""
    if not video_path.exists():
        return None
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

    probe = find_ffprobe()
    if probe:
        try:
            result = subprocess.run(
                [probe, '-v', 'error', '-show_entries', 'format=duration',
                 '-of', 'default=noprint_wrappers=1:nokey=1', str(video_path)],
                capture_output=True, text=True, timeout=timeout, creationflags=flags,
            )
            duration = float((result.stdout or '').strip())
            if duration > 0:
                return duration
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    exe = find_ffmpeg()
    if not exe:
        return None
    try:
        result = subprocess.run(
            [exe, '-hide_banner', '-i', str(video_path)],
            capture_output=True, text=True, timeout=timeout, creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _DURATION_RE.search(result.stderr or '')
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def middle_seek(duration: Optional[float]) -> Optional[float]:
    if duration is None or duration <= 0:
        return None
    return duration / 2.0


def extract_thumbnail(video_path: Path, destination: Path,
                      width: int = _THUMB_WIDTH, timeout: float = 30.0) -> Optional[Path]:
    """Write a JPEG from the middle of the video, or None if that is impossible."""
    exe = find_ffmpeg()
    if not exe or not video_path.exists():
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)

    duration = probe_duration(video_path)
    seeks: list[float] = []
    for candidate in (middle_seek(duration), 1.0, 0.0):
        if candidate is not None and all(abs(candidate - s) > 0.05 for s in seeks):
            seeks.append(max(0.0, candidate))

    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    for seek in seeks:
        if destination.exists():
            destination.unlink()
        cmd = [
            exe, '-hide_banner', '-loglevel', 'error', '-y',
            '-ss', f'{seek:.3f}', '-i', str(video_path),
            '-frames:v', '1', '-vf', f'scale={width}:-2',
            str(destination),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
        except (OSError, subprocess.SubprocessError):
            continue
        if destination.exists() and destination.stat().st_size > 0:
            return destination
    return None
