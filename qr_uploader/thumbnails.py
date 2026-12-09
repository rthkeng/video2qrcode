"""Extract a poster frame from an uploaded video using ffmpeg.

ffmpeg is not a Python dependency: the app looks for it on PATH, next to the
EXE, and under a bundled ``bin/`` folder. When it is missing, thumbnails are
simply skipped and the customer display falls back to the QR alone.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import base_dir

_THUMB_WIDTH = 640


def find_ffmpeg() -> Optional[str]:
    names = ('ffmpeg.exe', 'ffmpeg')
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


def thumbnail_path_for(qr_path: Path) -> Path:
    return qr_path.with_suffix('.jpg')


def extract_thumbnail(video_path: Path, destination: Path,
                      width: int = _THUMB_WIDTH, timeout: float = 30.0) -> Optional[Path]:
    """Write a JPEG poster frame, or return None when extraction is impossible."""
    exe = find_ffmpeg()
    if not exe or not video_path.exists():
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)

    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    for seek in ('1', '0'):
        if destination.exists():
            destination.unlink()
        cmd = [
            exe, '-hide_banner', '-loglevel', 'error', '-y',
            '-ss', seek, '-i', str(video_path),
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
