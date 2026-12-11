"""Configuration for the Frame.io QR uploader desktop app.

The on-disk format is ``data/config.json``. Older web-app configs are migrated
in memory (``folders``/``share``/``server`` keys) so an existing installation
keeps its credentials and paths.
"""
from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_MESSAGE = ''
LEGACY_DEFAULT_MESSAGE = 'Point your camera at the QR code to access your video'

DEFAULTS: dict[str, Any] = {
    'frameio': {
        'client_id': '',
        'client_secret': '',
        'folder_id': '',
        'folder_name': '',
        'project_id': '',
        'destination_mode': 'auto',
    },
    'paths': {
        'watch': 'data/watch_folder',
        'processed': 'data/processed_folder',
        'failed': 'data/failed_folder',
        'processing': 'data/processing_folder',
        'qr_root': 'data/qr_codes',
    },
    'upload': {
        'stabilization_delay': 2.0,
        'max_retries': 5,
        'share_expiration_days': 7,
    },
    'display': {
        'monitor': 1,
        'message': DEFAULT_MESSAGE,
        'fullscreen': False,
        'show_thumbnail': False,
        'background_image': '',
    },
    'oauth': {
        'redirect_uri': 'https://localhost:8000/callback',
        'auth_url': 'https://ims-na1.adobelogin.com/ims/authorize/v2',
        'token_url': 'https://ims-na1.adobelogin.com/ims/token/v3',
        'scope': 'offline_access,openid,email,profile,additional_info.roles',
        'certfile': 'data/cert.pem',
        'keyfile': 'data/key.pem',
    },
}


def base_dir() -> Path:
    """Directory that relative config/paths are anchored to (exe dir when frozen)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return APP_ROOT


def _load_dotenv() -> None:
    if getattr(sys, 'frozen', False):
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(APP_ROOT / '.env')
    except ImportError:
        pass


def _deep_merge(defaults: dict, override: dict) -> dict:
    out = deepcopy(defaults)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _migrate(raw: dict) -> dict:
    """Translate a pre-GUI config.json into the current schema."""
    data = deepcopy(raw or {})

    folders = data.pop('folders', None)
    if isinstance(folders, dict):
        paths = data.setdefault('paths', {})
        for old, new in (
            ('watch', 'watch'),
            ('processed', 'processed'),
            ('failed', 'failed'),
            ('processing', 'processing'),
            ('qr_codes', 'qr_root'),
        ):
            if old in folders and new not in paths:
                paths[new] = folders[old]

    share = data.pop('share', None)
    if isinstance(share, dict) and 'expiration_days' in share:
        upload = data.setdefault('upload', {})
        upload.setdefault('share_expiration_days', share['expiration_days'])

    server = data.pop('server', None)
    if isinstance(server, dict):
        display = data.setdefault('display', {})
        # The web app kept the message in a file path; carry only the value.
        if 'display_message' in server:
            display.setdefault('message', server['display_message'])

    # Server/TLS settings used only by the removed web server are dropped.
    data.pop('log_file', None)

    frameio = data.get('frameio')
    if isinstance(frameio, dict) and 'destination_mode' not in frameio:
        frameio['destination_mode'] = 'manual' if frameio.get('folder_id') else 'auto'
    return data


class AppConfig:
    """Mutable app settings; write through :meth:`save`."""

    def __init__(self, data: dict, path: Path):
        self.data = data
        self.path = path

    # -- loading -----------------------------------------------------------
    @classmethod
    def defaults(cls) -> 'AppConfig':
        return cls(deepcopy(DEFAULTS), base_dir() / 'data' / 'config.json')

    @classmethod
    def find_path(cls) -> Path | None:
        env_path = os.getenv('FRAMEIO_CONFIG_PATH')
        if env_path and Path(env_path).exists():
            return Path(env_path).resolve()
        root = base_dir()
        for candidate in (root / 'data' / 'config.json', root / 'config.json'):
            if candidate.exists():
                return candidate.resolve()
        return None

    @classmethod
    def load(cls) -> 'AppConfig':
        _load_dotenv()
        path = cls.find_path()
        raw: dict = {}
        if path is not None:
            try:
                raw = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                raw = {}
        data = _deep_merge(DEFAULTS, _migrate(raw))
        cfg = cls(data, path or (base_dir() / 'data' / 'config.json'))
        cfg._apply_env_overrides()
        cfg.normalize()
        return cfg

    def _apply_env_overrides(self) -> None:
        frameio = self.data['frameio']
        env_map = {
            'client_id': 'FRAMEIO_CLIENT_ID',
            'client_secret': 'FRAMEIO_CLIENT_SECRET',
            'folder_id': 'FRAMEIO_FOLDER_ID',
        }
        for key, env in env_map.items():
            value = os.getenv(env)
            if value:
                frameio[key] = value

    def normalize(self) -> None:
        upload = self.data['upload']
        upload['stabilization_delay'] = max(0.0, float(upload.get('stabilization_delay', 2.0)))
        upload['max_retries'] = max(1, int(upload.get('max_retries', 5)))
        upload['share_expiration_days'] = int(upload.get('share_expiration_days', 7))
        display = self.data['display']
        display['monitor'] = int(display.get('monitor', 1))
        display['fullscreen'] = bool(display.get('fullscreen', False))
        display['show_thumbnail'] = bool(display.get('show_thumbnail', False))
        display['background_image'] = str(display.get('background_image') or '').strip()
        if str(display.get('message') or '').strip() == LEGACY_DEFAULT_MESSAGE:
            display['message'] = ''
        paths = self.data['paths']
        for key in ('watch', 'processed', 'failed', 'processing', 'qr_root'):
            paths[key] = str(paths.get(key) or DEFAULTS['paths'][key])

    # -- persistence -------------------------------------------------------
    def save(self) -> None:
        self.normalize()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(self.data, indent=2), encoding='utf-8')
        tmp.replace(self.path)

    # -- accessors ---------------------------------------------------------
    @property
    def client_id(self) -> str:
        return str(self.data['frameio'].get('client_id') or '').strip()

    @property
    def client_secret(self) -> str:
        return str(self.data['frameio'].get('client_secret') or '').strip()

    @property
    def folder_id(self) -> str:
        return str(self.data['frameio'].get('folder_id') or '').strip()

    @folder_id.setter
    def folder_id(self, value: str) -> None:
        self.data['frameio']['folder_id'] = value

    @property
    def folder_name(self) -> str:
        return str(self.data['frameio'].get('folder_name') or '').strip()

    @folder_name.setter
    def folder_name(self, value: str) -> None:
        self.data['frameio']['folder_name'] = value

    @property
    def destination_mode(self) -> str:
        mode = str(self.data['frameio'].get('destination_mode') or 'auto').lower()
        return 'manual' if mode == 'manual' else 'auto'

    @destination_mode.setter
    def destination_mode(self, value: str) -> None:
        self.data['frameio']['destination_mode'] = 'manual' if value == 'manual' else 'auto'

    @property
    def auto_destination(self) -> bool:
        return self.destination_mode == 'auto'

    @property
    def auto_folder_name(self) -> str:
        name = self.watch_folder.name.strip()
        return name or 'QR Uploads'

    @property
    def project_id(self) -> str:
        return str(self.data['frameio'].get('project_id') or '').strip()

    @project_id.setter
    def project_id(self, value: str) -> None:
        self.data['frameio']['project_id'] = value

    def set_credentials(self, client_id: str, client_secret: str) -> None:
        self.data['frameio']['client_id'] = client_id.strip()
        self.data['frameio']['client_secret'] = client_secret.strip()

    @property
    def watch_folder(self) -> Path:
        return self.resolve(self.data['paths']['watch'])

    @property
    def processed_folder(self) -> Path:
        return self.resolve(self.data['paths']['processed'])

    @property
    def failed_folder(self) -> Path:
        return self.resolve(self.data['paths']['failed'])

    @property
    def processing_folder(self) -> Path:
        return self.resolve(self.data['paths']['processing'])

    @property
    def qr_root(self) -> Path:
        return self.resolve(self.data['paths']['qr_root'])

    @property
    def stabilization_delay(self) -> float:
        return float(self.data['upload']['stabilization_delay'])

    @property
    def max_retries(self) -> int:
        return int(self.data['upload']['max_retries'])

    @property
    def share_expiration_days(self) -> int:
        return int(self.data['upload']['share_expiration_days'])

    @property
    def display_monitor(self) -> int:
        return int(self.data['display']['monitor'])

    @property
    def show_thumbnail(self) -> bool:
        return bool(self.data['display'].get('show_thumbnail', False))

    @property
    def background_image(self) -> str:
        return str(self.data['display'].get('background_image') or '').strip()

    @property
    def display_message(self) -> str:
        return str(self.data['display'].get('message') or DEFAULT_MESSAGE)

    @property
    def oauth(self) -> dict:
        return self.data['oauth']

    def resolve(self, value: str | Path) -> Path:
        path = Path(value)
        return path if path.is_absolute() else base_dir() / path

    def qr_dir_for(self, day: date) -> Path:
        """Timestamped daily folder: data/qr_codes/YYYYMMDD."""
        return self.qr_root / f'{day:%Y%m%d}'

    def ensure_runtime_dirs(self) -> None:
        for path in (
            self.watch_folder,
            self.processed_folder,
            self.failed_folder,
            self.processing_folder,
            self.qr_root,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def validate_for_service(self) -> list[str]:
        problems: list[str] = []
        if (not self.client_id or not self.client_secret
                or self.client_id.startswith('YOUR_')
                or self.client_secret.startswith('YOUR_')):
            problems.append('Enter the Adobe client ID and client secret.')
        if self.destination_mode == 'manual' and (
                not self.folder_id or self.folder_id.startswith('YOUR_')):
            problems.append('Select a Frame.io destination folder.')
        if not self.watch_folder.exists():
            problems.append(f'Watch folder does not exist: {self.watch_folder}')
        return problems
