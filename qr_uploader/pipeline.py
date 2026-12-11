"""Watch-folder -> Frame.io -> QR pipeline.

One worker processes uploads sequentially. Each upload reserves a QR id from
the current day's folder only after the file is stable and moved out of the
watch folder; ids are released when no QR is produced.
"""
from __future__ import annotations

import asyncio
import itertools
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

from watchdog.events import PatternMatchingEventHandler
from watchdog.observers import Observer

from .config import AppConfig
from .frameio import FrameIOClient
from .oauth import ensure_self_signed_cert
from .qr import QRSequence, generate_qr_png, qr_filename
from .thumbnails import extract_thumbnail, thumbnail_path_for

Emit = Callable[[str, object], None]


def build_upload_name(original_name: str, when: Optional[datetime] = None) -> str:
    when = when or datetime.now()
    return f'{when:%Y%m%d_%H%M%S}_{original_name}'


def human_size(size: int) -> str:
    value = float(size)
    if value < 1024:
        return f'{int(value)} B'
    for unit in ('KiB', 'MiB', 'GiB'):
        value /= 1024.0
        if value < 1024:
            return f'{value:.1f} {unit}'
    return f'{value:.1f} GiB'


@dataclass
class QueueItem:
    key: str
    original_name: str
    size: int = 0
    status: str = 'queued'
    qr_id: Optional[int] = None
    qr_path: str = ''
    thumb_path: str = ''
    message: str = ''
    progress: int = 0
    added_at: str = field(default_factory=lambda: datetime.now().strftime('%H:%M:%S'))
    upload_name: str = ''
    qr_day: Optional[date] = None

    def snapshot(self) -> dict:
        return {
            'key': self.key,
            'file': self.original_name,
            'upload_name': self.upload_name,
            'size': human_size(self.size),
            'status': self.status,
            'qr_id': self.qr_id,
            'qr_path': self.qr_path,
            'thumb_path': self.thumb_path,
            'message': self.message,
            'progress': self.progress,
            'added_at': self.added_at,
        }


class _WatchHandler(PatternMatchingEventHandler):
    def __init__(self, pipeline: 'Pipeline'):
        super().__init__(patterns=['*.mp4'], ignore_directories=True)
        self.pipeline = pipeline

    def on_created(self, event):
        if not event.is_directory:
            self.pipeline.enqueue(Path(event.src_path))

    def on_modified(self, event):
        if not event.is_directory:
            self.pipeline.enqueue(Path(event.src_path))

    def on_moved(self, event):
        if not event.is_directory and event.dest_path.lower().endswith('.mp4'):
            self.pipeline.enqueue(Path(event.dest_path))

    def on_deleted(self, event):
        if not event.is_directory:
            self.pipeline.cancel(Path(event.src_path).name)


class Pipeline:
    def __init__(self, cfg: AppConfig, client: FrameIOClient, emit: Emit):
        self.cfg = cfg
        self.client = client
        self.emit = emit
        self.sequence = QRSequence(cfg.qr_root)
        self._items: list[QueueItem] = []
        self._lock = threading.Lock()
        self._pending: set[str] = set()
        self._stop = threading.Event()
        self._observer = None
        self._worker: Optional[threading.Thread] = None
        self._key_counter = itertools.count(1)
        self.processed_count = 0
        self.failed_count = 0

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.cfg.ensure_runtime_dirs()
        ensure_self_signed_cert(
            self.cfg.resolve(self.cfg.oauth['certfile']),
            self.cfg.resolve(self.cfg.oauth['keyfile']),
        )
        self._stop.clear()
        self._recover_processing()
        self._scan_existing()
        self._observer = Observer()
        self._observer.schedule(_WatchHandler(self), str(self.cfg.watch_folder), recursive=False)
        self._observer.start()
        self._worker = threading.Thread(target=self._work_loop, name='upload-worker', daemon=True)
        self._worker.start()
        self._log(f'Service started. Watching {self.cfg.watch_folder}', 'SERVICE')
        self.emit('state', 'running')

    def stop(self) -> None:
        self._stop.set()
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=5)
            except Exception:
                pass
            self._observer = None
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=5)
        self._worker = None
        self._log('Service stopped.', 'SERVICE')
        self.emit('state', 'stopped')

    # -- queue -------------------------------------------------------------
    def enqueue(self, path: Path) -> None:
        if self._stop.is_set() or not self.client.authenticated:
            return
        try:
            size = path.stat().st_size
        except OSError:
            return
        if size <= 0:
            return
        with self._lock:
            if any(item.original_name == path.name and
                   item.status in ('queued', 'stabilizing', 'processing', 'uploading')
                   for item in self._items):
                return
            resolved = str(path.resolve())
            if resolved in self._pending:
                return
            self._pending.add(resolved)
            item = QueueItem(
                key=f'{next(self._key_counter)}',
                original_name=path.name,
                size=size,
                status='stabilizing',
            )
            self._items.append(item)
            self._trim_history()
        self._emit_item(item)
        self._emit_stats()
        threading.Thread(target=self._monitor_file, args=(path, item.key),
                         name='stability-check', daemon=True).start()

    def cancel(self, original_name: str) -> None:
        with self._lock:
            for item in self._items:
                if item.original_name == original_name and item.status in ('queued', 'stabilizing'):
                    item.status = 'cancelled'
                    item.message = 'File removed from watch folder'
                    break
            else:
                return
        self._log(f'Removed from queue (deleted): {original_name}', 'WATCHER')
        self._emit_item(item)
        self._emit_stats()

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [item.snapshot() for item in reversed(self._items)]

    def _trim_history(self) -> None:
        finished = [i for i, item in enumerate(self._items)
                    if item.status in ('ready', 'failed', 'cancelled')]
        for index in reversed(finished[:-200]):
            self._items.pop(index)

    def _monitor_file(self, path: Path, key: str) -> None:
        resolved = str(path.resolve())
        try:
            time.sleep(max(1.0, self.cfg.stabilization_delay))
            previous = -1
            stable = 0
            while not self._stop.is_set():
                try:
                    size = path.stat().st_size
                except OSError:
                    self._fail_item(key, 'File disappeared before upload')
                    return
                if size == previous and size > 0:
                    stable += 1
                    if stable >= 3:
                        break
                else:
                    stable = 0
                previous = size
                time.sleep(1.0)
            if self._stop.is_set():
                return
            item = self._get(key)
            if item is None or item.status != 'stabilizing':
                return
            item.size = previous
            item.status = 'queued'
            self._emit_item(item)
            self._emit_stats()
            self._log(f'File stabilized: {path.name} ({human_size(previous)})', 'WATCHER')
        finally:
            with self._lock:
                self._pending.discard(resolved)

    def _scan_existing(self) -> None:
        files = sorted(self.cfg.watch_folder.glob('*.mp4'))
        if files:
            self._log(f'Catch-up scan: {len(files)} file(s) in watch folder', 'WATCHER')
        for path in files:
            self.enqueue(path)

    def _recover_processing(self) -> None:
        leftovers = sorted(self.cfg.processing_folder.glob('*.mp4'))
        for path in leftovers:
            try:
                dest = self.cfg.watch_folder / path.name
                if dest.exists():
                    dest = self.cfg.watch_folder / (
                        f'{path.stem}_recovered_{int(time.time())}{path.suffix}')
                shutil.move(str(path), str(dest))
                self._log(f'Recovered unfinished file: {path.name}', 'WATCHER')
            except OSError as exc:
                self._log(f'Could not recover {path.name}: {exc}', 'FAILED')

    # -- worker ------------------------------------------------------------
    def _work_loop(self) -> None:
        while not self._stop.is_set():
            item = self._next_queued()
            if item is None:
                time.sleep(0.5)
                continue
            item.status = 'processing'
            self._emit_item(item)
            try:
                asyncio.run(self._process(item))
            except Exception as exc:  # keep the worker alive
                self._fail_item(item.key, f'Unexpected error: {exc}')
            self._emit_stats()

    def _next_queued(self) -> Optional[QueueItem]:
        with self._lock:
            for item in self._items:
                if item.status == 'queued':
                    return item
        return None

    async def _process(self, item: QueueItem) -> None:
        cfg = self.cfg
        watch_file = cfg.watch_folder / item.original_name
        processing_file = cfg.processing_folder / item.original_name
        if not watch_file.exists():
            self._fail_item(item.key, 'File not found in watch folder')
            return
        try:
            shutil.move(str(watch_file), str(processing_file))
        except OSError as exc:
            self._fail_item(item.key, f'Could not move file: {exc}')
            return
        self._log(f'Processing {item.original_name}', 'WATCHER')

        today = date.today()
        qr_id, qr_dir = self.sequence.reserve(today)
        item.qr_id = qr_id
        item.qr_day = today
        item.upload_name = build_upload_name(item.original_name)
        item.status = 'uploading'
        self._emit_item(item)

        init = None
        last_error = ''
        for attempt in range(1, cfg.max_retries + 1):
            try:
                init = await self.client.initiate_upload(
                    processing_file, item.upload_name, cfg.folder_id)
                break
            except Exception as exc:
                last_error = str(exc)
                self._log(f'Initiate attempt {attempt}/{cfg.max_retries} failed: {exc}', 'UPLOAD')
                if attempt < cfg.max_retries:
                    await asyncio.sleep(min(2 ** attempt, 30))

        if init is None:
            self._release_and_fail(item, qr_id, processing_file,
                                   f'Upload could not start: {last_error}')
            return

        share_url = await self._try_share(init['id'], cfg.folder_id)

        qr_path: Optional[Path] = None
        upload_ok = False
        last_error = ''
        for attempt in range(1, cfg.max_retries + 1):
            try:
                await self.client.upload_bytes(
                    processing_file, init['upload_urls'], init['media_type'],
                    progress=lambda done, total: self._on_progress(item.key, done, total),
                )
                upload_ok = True
                break
            except Exception as exc:
                last_error = str(exc)
                self._log(f'Upload attempt {attempt}/{cfg.max_retries} failed: {exc}', 'UPLOAD')
                if attempt < cfg.max_retries:
                    await asyncio.sleep(min(2 ** attempt, 30))

        if not upload_ok:
            self._release_and_fail(item, qr_id, processing_file,
                                   f'Upload failed: {last_error}')
            return

        if not share_url:
            share_url = await self._try_share(init['id'], cfg.folder_id)
        if share_url:
            qr_path = self._write_qr(share_url, qr_id, qr_dir, item, processing_file)

        if qr_path is None:
            self._release_and_fail(
                item, qr_id, processing_file,
                'Uploaded, but Frame.io did not return a share link; no QR generated',
            )
            return

        processed = cfg.processed_folder / item.upload_name
        try:
            shutil.move(str(processing_file), str(processed))
        except OSError as exc:
            self._log(f'Upload okay but could not archive file: {exc}', 'FAILED')

        item.status = 'ready'
        item.qr_path = str(qr_path)
        item.message = f'QR #{qr_id} ready'
        self.processed_count += 1
        self._emit_item(item)
        self._log(f'Upload complete: {item.original_name} (QR #{qr_id})', 'SUCCESS')

    async def _try_share(self, asset_id: str, folder_id: str) -> Optional[str]:
        try:
            return await self.client.create_share(
                asset_id, folder_id, self.cfg.share_expiration_days)
        except Exception as exc:
            self._log(f'Share link failed: {exc}', 'FAILED')
            return None

    def _write_qr(self, share_url: str, qr_id: int, qr_dir: Path,
                  item: QueueItem, video_path: Path) -> Optional[Path]:
        path = qr_dir / qr_filename(qr_id, Path(item.original_name).stem)
        try:
            generate_qr_png(share_url, path)
        except Exception as exc:
            self._log(f'QR generation failed: {exc}', 'FAILED')
            return None

        thumb = extract_thumbnail(video_path, thumbnail_path_for(path))
        item.thumb_path = str(thumb) if thumb else ''
        if thumb is None:
            self._log('Thumbnail skipped (ffmpeg unavailable or frame unreadable)', 'WATCHER')

        item.qr_path = str(path)
        self.emit('qr', {
            'path': str(path),
            'thumb': item.thumb_path,
            'id': qr_id,
            'video': Path(item.original_name).stem,
            'time': datetime.now().strftime('%H:%M:%S'),
        })
        self._log(f'QR #{qr_id} saved: {path.name}', 'SUCCESS')
        return path

    def _release_and_fail(self, item: QueueItem, qr_id: int, processing_file: Path,
                          message: str) -> None:
        self.sequence.release(qr_id, item.qr_day)
        item.qr_id = None
        item.status = 'failed'
        item.message = message
        destination = self.cfg.failed_folder
        try:
            if processing_file.exists():
                target = destination / build_upload_name(item.original_name)
                shutil.move(str(processing_file), str(target))
        except OSError as exc:
            self._log(f'Could not move failed file: {exc}', 'FAILED')
        self.failed_count += 1
        self._emit_item(item)
        self._log(f'Failed: {item.original_name} — {message}', 'FAILED')

    def _fail_item(self, key: str, message: str) -> None:
        item = self._get(key)
        if item is None:
            return
        if item.qr_id is not None:
            self.sequence.release(item.qr_id, item.qr_day)
            item.qr_id = None
        processing = self.cfg.processing_folder / item.original_name
        if processing.exists():
            try:
                target = self.cfg.failed_folder / build_upload_name(item.original_name)
                shutil.move(str(processing), str(target))
                message = f'{message} (moved to failed_folder)'
            except OSError as exc:
                message = f'{message} (could not move from processing: {exc})'
        item.status = 'failed'
        item.message = message
        self._emit_item(item)
        self._log(f'Failed: {item.original_name} — {message}', 'FAILED')

    # -- helpers -----------------------------------------------------------
    def _get(self, key: str) -> Optional[QueueItem]:
        with self._lock:
            return next((item for item in self._items if item.key == key), None)

    def _on_progress(self, key: str, done: int, total: int) -> None:
        item = self._get(key)
        if item is None:
            return
        item.progress = int(done * 100 / total) if total else 0
        self._emit_item(item)

    def _emit_item(self, item: QueueItem) -> None:
        self.emit('item', item.snapshot())

    def _emit_stats(self) -> None:
        with self._lock:
            queued = sum(1 for i in self._items if i.status in ('queued', 'stabilizing', 'processing', 'uploading'))
        self.emit('stats', {
            'processed': self.processed_count,
            'failed': self.failed_count,
            'active': queued,
        })

    def _log(self, message: str, tag: str = 'INFO') -> None:
        stamp = datetime.now().strftime('%H:%M:%S')
        self.emit('log', {'time': stamp, 'tag': tag, 'message': message})
