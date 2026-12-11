import json
from pathlib import Path

import pytest

from qr_uploader.config import AppConfig, DEFAULTS


@pytest.fixture
def clean_env(monkeypatch):
    for key in ('FRAMEIO_CLIENT_ID', 'FRAMEIO_CLIENT_SECRET', 'FRAMEIO_FOLDER_ID',
                'FRAMEIO_CONFIG_PATH'):
        monkeypatch.setenv(key, '')


def _load(tmp_path: Path, monkeypatch, payload: dict | None) -> AppConfig:
    config_path = tmp_path / 'data' / 'config.json'
    config_path.parent.mkdir(parents=True)
    config_path.write_text(json.dumps(payload or {}), encoding='utf-8')
    monkeypatch.setenv('FRAMEIO_CONFIG_PATH', str(config_path))
    return AppConfig.load()


def test_migrates_old_web_config(tmp_path, monkeypatch, clean_env):
    old = {
        'frameio': {
            'client_id': 'cid',
            'client_secret': 'secret',
            'folder_id': 'fid',
            'folder_name': 'Deliveries',
        },
        'server': {'host': '0.0.0.0', 'port': 8000},
        'folders': {
            'watch': 'D:/watch',
            'processed': 'D:/processed',
            'failed': 'D:/failed',
            'qr_codes': 'D:/qrcodes',
        },
        'share': {'expiration_days': 14},
    }
    cfg = _load(tmp_path, monkeypatch, old)

    assert cfg.client_id == 'cid'
    assert cfg.client_secret == 'secret'
    assert cfg.folder_id == 'fid'
    assert cfg.folder_name == 'Deliveries'
    assert cfg.data['paths']['watch'] == 'D:/watch'
    assert cfg.data['paths']['qr_root'] == 'D:/qrcodes'
    assert cfg.share_expiration_days == 14
    assert cfg.destination_mode == 'manual'
    assert 'server' not in cfg.data
    assert 'folders' not in cfg.data


def test_missing_file_uses_defaults(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    assert cfg.client_id == ''
    assert cfg.folder_id == ''
    assert cfg.data['paths']['qr_root'] == DEFAULTS['paths']['qr_root']
    assert cfg.share_expiration_days == 7
    assert cfg.destination_mode == 'auto'


def test_save_roundtrip(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    cfg.set_credentials('cid2', 'secret2')
    cfg.folder_id = 'folder-1'
    cfg.folder_name = 'Inbox'
    cfg.destination_mode = 'manual'
    cfg.data['upload']['share_expiration_days'] = 3
    cfg.save()

    reloaded = AppConfig.load()
    assert reloaded.client_id == 'cid2'
    assert reloaded.client_secret == 'secret2'
    assert reloaded.folder_id == 'folder-1'
    assert reloaded.folder_name == 'Inbox'
    assert reloaded.destination_mode == 'manual'
    assert reloaded.share_expiration_days == 3


def test_validate_for_service(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    cfg.destination_mode = 'manual'
    cfg.data['paths']['watch'] = str(tmp_path / 'missing-watch')
    problems = cfg.validate_for_service()
    joined = ' '.join(problems)
    assert 'client ID' in joined
    assert 'destination folder' in joined
    assert 'Watch folder does not exist' in joined

    cfg.set_credentials('cid', 'secret')
    cfg.folder_id = 'fid'
    cfg.watch_folder.mkdir(parents=True)
    assert cfg.validate_for_service() == []


def test_auto_mode_needs_no_folder_and_derives_name(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    cfg.set_credentials('cid', 'secret')
    cfg.destination_mode = 'auto'
    cfg.data['paths']['watch'] = str(tmp_path / 'OBS Jobs')
    cfg.watch_folder.mkdir(parents=True)
    assert cfg.folder_id == ''
    assert cfg.validate_for_service() == []
    assert cfg.auto_folder_name == 'OBS Jobs'


def test_auto_folder_name_sanitized():
    from qr_uploader.frameio import sanitize_folder_name
    assert sanitize_folder_name('OBS/Jobs:2026') == 'OBS_Jobs_2026'
    assert sanitize_folder_name('   ') == 'QR Uploads'
    assert sanitize_folder_name('..') == 'QR Uploads'


def test_daily_qr_dir_uses_year_month_day(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    cfg.data['paths']['qr_root'] = str(tmp_path / 'qr')
    from datetime import date
    assert cfg.qr_dir_for(date(2026, 12, 9)) == tmp_path / 'qr' / '20261209'


def test_legacy_display_message_is_removed(tmp_path, monkeypatch, clean_env):
    payload = {'display': {'message': 'Point your camera at the QR code to access your video'}}
    cfg = _load(tmp_path, monkeypatch, payload)
    assert cfg.display_message == ''
    cfg.save()
    assert AppConfig.load().display_message == ''


def test_background_image_roundtrip(tmp_path, monkeypatch, clean_env):
    cfg = _load(tmp_path, monkeypatch, None)
    cfg.data['display']['background_image'] = str(tmp_path / 'bg.png')
    cfg.save()
    assert AppConfig.load().background_image == str(tmp_path / 'bg.png')
