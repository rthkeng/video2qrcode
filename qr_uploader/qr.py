"""QR numbering, daily folders, scanning, and PNG generation.

Numbers are global across the whole ``qr_codes`` tree. The next id is
``max(existing ids) + 1`` — deleting the highest QR makes that number
available again. Daily folders are still used for organisation.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

import qrcode

_STATE_NAME = '.next_id'
_TIME_RE = re.compile(r'^\d{6}$')


def day_folder(qr_root: Path, day: date) -> Path:
    return Path(qr_root) / f'{day:%Y%m%d}'


def parse_qr_id(filename: str) -> Optional[int]:
    """Read the QR id from current and legacy QR filenames.

    Current: ``HHMMSS_0007_video.png`` (time, id, video)
    Legacy:  ``YYYYMMDDhhmmss_7_video.png`` and ``7_YYYYMMDD_hhmmss_video.png``
    """
    parts = Path(filename).stem.split('_')
    if len(parts) < 2 or not parts[0].isdigit():
        return None
    first = parts[0]
    if len(first) in (6, 14):
        return int(parts[1]) if parts[1].isdigit() else None
    if len(first) <= 4:
        return int(first)
    return None


def _video_name(filename: str) -> str:
    parts = Path(filename).stem.split('_')
    if len(parts) >= 3 and parts[0].isdigit() and len(parts[0]) in (6, 14):
        return '_'.join(parts[2:]) or parts[-1]
    if len(parts) >= 3 and parts[1].isdigit() and len(parts[1]) == 14:
        return '_'.join(parts[2:]) or parts[-1]
    if len(parts) >= 2 and parts[0].isdigit() and len(parts[0]) <= 4:
        return '_'.join(parts[1:]) or parts[-1]
    return Path(filename).stem


def _record_when(path: Path) -> datetime:
    parent = path.parent.name
    if re.fullmatch(r'\d{8}', parent):
        try:
            day = datetime.strptime(parent, '%Y%m%d').date()
            first = path.stem.split('_')[0]
            if _TIME_RE.match(first):
                clock = datetime.strptime(first, '%H%M%S').time()
                return datetime.combine(day, clock)
            return datetime.combine(day, datetime.min.time())
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return datetime.min


@dataclass(frozen=True)
class QrRecord:
    qr_id: Optional[int]
    path: Path
    video: str
    when: datetime

    @property
    def label(self) -> str:
        return f'#{self.qr_id}' if self.qr_id is not None else ''

    @property
    def when_text(self) -> str:
        return self.when.strftime('%Y-%m-%d %H:%M:%S')


def scan_qr_files(qr_root: Path) -> list[QrRecord]:
    """Return every PNG under the QR tree, newest/highest id first."""
    root = Path(qr_root)
    if not root.exists():
        return []
    records: list[QrRecord] = []
    for path in root.rglob('*.png'):
        if not path.is_file():
            continue
        records.append(QrRecord(
            qr_id=parse_qr_id(path.name),
            path=path,
            video=_video_name(path.name),
            when=_record_when(path),
        ))
    records.sort(key=lambda r: (r.qr_id is not None, r.qr_id or 0, r.when), reverse=True)
    return records


class QRSequence:
    """Allocate the next global QR id from the files already on disk."""

    def __init__(self, qr_root: Path, now: Callable[[], datetime] = datetime.now):
        self.qr_root = Path(qr_root)
        self._now = now
        self._lock = threading.Lock()

    def day_dir(self, day: Optional[date] = None) -> Path:
        return day_folder(self.qr_root, day or self._now().date())

    def reserve(self, day: Optional[date] = None) -> tuple[int, Path]:
        with self._lock:
            directory = self.day_dir(day)
            directory.mkdir(parents=True, exist_ok=True)
            existing = [r.qr_id for r in scan_qr_files(self.qr_root) if r.qr_id is not None]
            qr_id = (max(existing) if existing else 0) + 1
            return qr_id, directory

    def release(self, qr_id: int, day: Optional[date] = None) -> None:
        """No persisted counter: an unused id is naturally reused on the next scan."""
        return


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
