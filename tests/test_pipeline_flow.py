import asyncio
from datetime import datetime
from pathlib import Path

from qr_uploader.config import AppConfig
from qr_uploader.pipeline import Pipeline, QueueItem


class FakeClient:
    authenticated = True

    def __init__(self, share_url: str | None = 'https://app.frame.io/shares/demo'):
        self.share_url = share_url
        self.uploaded: list[str] = []

    async def initiate_upload(self, file_path, upload_filename, folder_id):
        return {'id': 'asset-1', 'upload_urls': [{'url': 'https://s3.example/put'}],
                'media_type': 'video/mp4'}

    async def upload_bytes(self, file_path, upload_urls, media_type, progress=None):
        self.uploaded.append(file_path.name)
        if progress:
            progress(10, 10)

    async def create_share(self, asset_id, folder_id, expiration_days):
        return self.share_url


def _make(tmp_path: Path, share_url='https://app.frame.io/shares/demo'):
    cfg = AppConfig.defaults()
    cfg.data['paths'] = {
        'watch': str(tmp_path / 'watch'),
        'processed': str(tmp_path / 'processed'),
        'failed': str(tmp_path / 'failed'),
        'processing': str(tmp_path / 'processing'),
        'qr_root': str(tmp_path / 'qr'),
    }
    cfg.folder_id = 'folder-1'
    cfg.data['frameio']['folder_name'] = 'Inbox'
    cfg.ensure_runtime_dirs()
    events = []
    pipeline = Pipeline(cfg, FakeClient(share_url), lambda kind, payload: events.append((kind, payload)))
    return cfg, pipeline, events


def _item(name: str) -> QueueItem:
    return QueueItem(key='1', original_name=name, size=10)


def test_process_success_writes_qr_and_moves_file(tmp_path):
    cfg, pipeline, events = _make(tmp_path)
    (cfg.watch_folder / 'clip.mp4').write_bytes(b'1234567890')

    item = _item('clip.mp4')
    asyncio.run(pipeline._process(item))

    assert item.status == 'ready'
    assert item.qr_id == 1
    qr_path = Path(item.qr_path)
    assert qr_path.exists()
    assert qr_path.parent == cfg.qr_dir_for(datetime.now().date())
    assert qr_path.name.endswith('_0001_clip.png')
    assert list(cfg.processed_folder.glob('*clip.mp4'))
    assert not (cfg.processing_folder / 'clip.mp4').exists()
    assert any(kind == 'qr' for kind, _ in events)


def test_failed_share_releases_id_and_moves_to_failed(tmp_path):
    cfg, pipeline, _events = _make(tmp_path, share_url=None)
    (cfg.watch_folder / 'clip.mp4').write_bytes(b'1234567890')

    item = _item('clip.mp4')
    asyncio.run(pipeline._process(item))

    assert item.status == 'failed'
    assert item.qr_id is None
    assert list(cfg.failed_folder.glob('*clip.mp4'))
    # The reserved number was released, so the next upload is still #1.
    assert pipeline.sequence.reserve()[0] == 1


def test_second_file_same_day_gets_next_id(tmp_path):
    cfg, pipeline, _events = _make(tmp_path)
    for name in ('a.mp4', 'b.mp4'):
        (cfg.watch_folder / name).write_bytes(b'1234567890')
        item = QueueItem(key=name, original_name=name, size=10)
        asyncio.run(pipeline._process(item))
        assert item.status == 'ready'

    ids = sorted(int(p.name.split('_')[1]) for p in cfg.qr_root.rglob('*.png'))
    assert ids == [1, 2]


def test_unexpected_failure_moves_file_out_of_processing(tmp_path):
    cfg, pipeline, _events = _make(tmp_path)
    item = QueueItem(key='1', original_name='clip.mp4', size=10)
    pipeline._items.append(item)
    processing = cfg.processing_folder / 'clip.mp4'
    processing.write_bytes(b'1234567890')

    pipeline._fail_item(item.key, 'Unexpected error: boom')

    assert item.status == 'failed'
    assert 'moved to failed_folder' in item.message
    assert not processing.exists()
    assert list(cfg.failed_folder.glob('*clip.mp4'))
