from datetime import datetime
from pathlib import Path

from qr_uploader.config import AppConfig
from qr_uploader.pipeline import Pipeline, QueueItem, build_upload_name, human_size


class DummyClient:
    authenticated = True


def _cfg(tmp_path: Path) -> AppConfig:
    cfg = AppConfig.defaults()
    cfg.data['paths']['qr_root'] = str(tmp_path / 'qr')
    cfg.data['frameio']['folder_id'] = 'folder-1'
    return cfg


def test_upload_name_is_timestamped():
    when = datetime(2026, 12, 9, 14, 5, 6)
    assert build_upload_name('clip.mp4', when) == '20261209_140506_clip.mp4'


def test_human_size():
    assert human_size(512) == '512 B'
    assert human_size(1536) == '1.5 KiB'
    assert human_size(5 * 1024 * 1024) == '5.0 MiB'


def test_qr_written_into_day_folder_and_emits(tmp_path):
    cfg = _cfg(tmp_path)
    events = []
    pipeline = Pipeline(cfg, DummyClient(), lambda kind, payload: events.append((kind, payload)))
    item = QueueItem(key='1', original_name='clip.mp4')
    day_dir = cfg.qr_dir_for(datetime.now().date())
    video = tmp_path / 'clip.mp4'
    video.write_bytes(b'not-a-real-video')

    path = pipeline._write_qr('https://app.frame.io/shares/demo', 3, day_dir, item, video)

    assert path is not None and path.exists()
    assert path.parent == day_dir
    assert path.name.endswith('_0003_clip.png')
    assert item.qr_path == str(path)
    kinds = [kind for kind, _ in events]
    assert 'qr' in kinds
    payload = next(payload for kind, payload in events if kind == 'qr')
    assert payload['id'] == 3
    assert payload['video'] == 'clip'


def test_snapshot_reports_ids(tmp_path):
    cfg = _cfg(tmp_path)
    pipeline = Pipeline(cfg, DummyClient(), lambda *_args: None)
    item = QueueItem(key='1', original_name='clip.mp4', status='ready', qr_id=4)
    pipeline._items.append(item)
    snapshot = pipeline.snapshot()[0]
    assert snapshot['status'] == 'ready'
    assert snapshot['qr_id'] == 4
    assert snapshot['file'] == 'clip.mp4'
