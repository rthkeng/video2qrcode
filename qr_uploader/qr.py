"""Daily QR numbering and PNG generation.

Layout: ``<qr_root>/YYYY/MM/DD/``. The sequence starts at 1 for every new
day; the next id is persisted in ``.next_id`` inside that day's folder so a
restart cannot reuse a number.
"""
from __future__ import annotations

import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

import qrcode

_QR_ID_RE = re.compile(r'_(\d{4,})_')
_STATE_NAME = '.next_id'


class DailySequence:
    """Thread-safe per-day QR id allocator."""

    def __init__(self, qr_root: Path, now: Callable[[], datetime] = datetime.now):
        self.qr_root = Path(qr_root)
        self._now = now
        self._lock = threading.Lock()

    def day_dir(self, day: Optional[date] = None) -> Path:
        day = day or self._now().date()
        return self.qr_root / f'{day:%Y%m%d}'

    def _read_next(self, directory: Path) -> int:
        state_next = 1
        state = directory / _STATE_NAME
        if state.exists():
            try:
                state_next = max(1, int(state.read_text(encoding='utf-8').strip()))
            except (OSError, ValueError):
                pass
        highest = 0
        for png in directory.glob('*.png'):
            qr_id = parse_qr_id(png.name)
            if qr_id is not None:
                highest = max(highest, qr_id)
        return max(state_next, highest + 1)

    def reserve(self, day: Optional[date] = None) -> tuple[int, Path]:
        """Return ``(id, day_dir)`` and persist the next id."""
        with self._lock:
            directory = self.day_dir(day)
            directory.mkdir(parents=True, exist_ok=True)
            qr_id = self._read_next(directory)
            (directory / _STATE_NAME).write_text(str(qr_id + 1), encoding='utf-8')
            return qr_id, directory

    def release(self, qr_id: int, day: Optional[date] = None) -> None:
        """Give back the most recently reserved id (no-op after a later reserve)."""
        with self._lock:
            directory = self.day_dir(day)
            state = directory / _STATE_NAME
            try:
                current = int(state.read_text(encoding='utf-8').strip())
            except (OSError, ValueError):
                return
            if current == qr_id + 1:
                state.write_text(str(qr_id), encoding='utf-8')


def parse_qr_id(filename: str) -> Optional[int]:
    match = _QR_ID_RE.search(filename)
    return int(match.group(1)) if match else None


def qr_filename(qr_id: int, stem: str, when: Optional[datetime] = None,
                suffix: str = '.png') -> str:
    when = when or datetime.now()
    return f'{when:%H%M%S}_{qr_id:04d}_{stem}{suffix}'


def generate_qr_png(share_url: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(share_url)
    qr.make(fit=True)
    qr.make_image(fill_color='black', back_color='white').save(destination, 'PNG')
    return destination


def display_id(qr_id: Optional[int]) -> str:
    return f'#{qr_id}' if qr_id is not None else ''
