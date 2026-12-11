"""Frame.io V4 / Adobe IMS client used by the desktop app.

Only the endpoints the kiosk needs are implemented: OAuth token handling,
account/workspace/project/folder discovery, local upload, and public shares.
"""
from __future__ import annotations

import base64
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx

API_BASE = 'https://api.frame.io/v4'
PAGE_SIZE = 100
_UPLOAD_CHUNK = 1024 * 1024


_INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*]')


def sanitize_folder_name(name: str, fallback: str = 'QR Uploads') -> str:
    cleaned = _INVALID_FOLDER_CHARS.sub('_', (name or '').strip()).strip(' .')
    return cleaned[:120] or fallback


async def _async_file_chunks(handle, chunk_size: int = _UPLOAD_CHUNK):
    while True:
        chunk = handle.read(chunk_size)
        if not chunk:
            break
        yield chunk


class FrameIOError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None, body: str = ''):
        super().__init__(message)
        self.status = status
        self.body = body


class FrameIOClient:
    def __init__(self, client_id: str, client_secret: str, oauth: dict):
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.oauth = oauth
        self._token: Optional[str] = None
        self._refresh_token: Optional[str] = None
        self._expires_at: Optional[datetime] = None
        self._lock = threading.Lock()
        self._account: Optional[dict] = None
        self._project_ids: dict[str, str] = {}

    # -- credentials / token ----------------------------------------------
    def update_credentials(self, client_id: str, client_secret: str) -> None:
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        with self._lock:
            self._token = None
            self._refresh_token = None
            self._expires_at = None
            self._account = None
            self._project_ids.clear()

    @property
    def authenticated(self) -> bool:
        with self._lock:
            return self._token is not None

    def _basic_auth(self) -> str:
        raw = f'{self.client_id}:{self.client_secret}'.encode()
        return base64.b64encode(raw).decode()

    async def login_with_code(self, code: str) -> dict:
        data = await self._token_request({
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': self.oauth['redirect_uri'],
        })
        self._store_token(data)
        return data

    async def refresh(self) -> Optional[str]:
        with self._lock:
            refresh_token = self._refresh_token
        if not refresh_token:
            return None
        data = await self._token_request({
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token,
        })
        self._store_token(data)
        return self._token

    async def _token_request(self, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                self.oauth['token_url'],
                data=payload,
                headers={
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'Authorization': f'Basic {self._basic_auth()}',
                },
            )
        if resp.status_code != 200:
            raise FrameIOError(
                f'Adobe token request failed ({resp.status_code})',
                resp.status_code, resp.text[:300],
            )
        return resp.json()

    def _store_token(self, data: dict) -> None:
        with self._lock:
            self._token = data['access_token']
            if data.get('refresh_token'):
                self._refresh_token = data['refresh_token']
            expires_in = int(data.get('expires_in', 86400))
            self._expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

    async def ensure_token(self) -> None:
        with self._lock:
            token = self._token
            expires_at = self._expires_at
        if token is None:
            raise FrameIOError('Not logged in to Frame.io.')
        if expires_at and datetime.now(timezone.utc) >= expires_at - timedelta(minutes=5):
            if await self.refresh() is None:
                raise FrameIOError('Frame.io session expired; log in again.')

    def _headers(self) -> dict:
        with self._lock:
            token = self._token
        if token is None:
            raise FrameIOError('Not logged in to Frame.io.')
        return {'Authorization': f'Bearer {token}'}

    # -- HTTP helpers ------------------------------------------------------
    async def _request(self, method: str, url: str, allow_error: bool = False,
                       **kwargs) -> httpx.Response:
        await self.ensure_token()
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=600, write=600)) as client:
            resp = await client.request(method, url, headers=self._headers(), **kwargs)
        if resp.status_code >= 400 and not allow_error:
            raise FrameIOError(
                f'Frame.io API error ({resp.status_code}) for {method} {url}',
                resp.status_code, resp.text[:500],
            )
        return resp

    @staticmethod
    def _next_url(data: dict) -> Optional[str]:
        nxt = (data.get('links') or {}).get('next')
        if not nxt:
            return None
        value = str(nxt)
        if not value.startswith('http'):
            if value.startswith('/'):
                return f'https://api.frame.io{value}'
            if value.startswith('v4/'):
                return f'https://api.frame.io/{value}'
            return f'{API_BASE}/{value.lstrip("/")}'
        base = urlsplit(API_BASE)
        target = urlsplit(value)
        if target.scheme != 'https' or target.netloc != base.netloc:
            return None
        return value

    async def _paginate(self, url: str, params: Optional[dict] = None) -> list[dict]:
        items: list[dict] = []
        next_url: Optional[str] = url
        query = dict(params or {})
        for _ in range(200):
            if next_url is None:
                break
            resp = await self._request('GET', next_url, params=query or None)
            data = resp.json()
            items.extend(data.get('data', []) or [])
            next_url = self._next_url(data)
            query = {}
        return items

    # -- discovery ---------------------------------------------------------
    async def account(self) -> dict:
        if self._account:
            return self._account
        resp = await self._request('GET', f'{API_BASE}/accounts')
        accounts = resp.json().get('data', []) or []
        if not accounts:
            raise FrameIOError('No Frame.io account found for this login.')
        self._account = accounts[0]
        return self._account

    async def account_id(self) -> str:
        account = await self.account()
        aid = account.get('id')
        if not aid:
            raise FrameIOError('Frame.io account response has no id.')
        return str(aid)

    async def me(self) -> dict:
        resp = await self._request('GET', f'{API_BASE}/me')
        return resp.json().get('data', {}) or {}

    async def workspaces(self) -> list[dict]:
        aid = await self.account_id()
        return await self._paginate(f'{API_BASE}/accounts/{aid}/workspaces',
                                    {'page_size': PAGE_SIZE})

    async def projects(self, workspace_id: str) -> list[dict]:
        aid = await self.account_id()
        return await self._paginate(
            f'{API_BASE}/accounts/{aid}/workspaces/{workspace_id}/projects',
            {'page_size': PAGE_SIZE},
        )

    async def child_folders(self, folder_id: str) -> list[dict]:
        aid = await self.account_id()
        items = await self._paginate(
            f'{API_BASE}/accounts/{aid}/folders/{folder_id}/folders',
            {'page_size': PAGE_SIZE},
        )
        return [item for item in items if (item.get('type') or 'folder') == 'folder']

    async def folder(self, folder_id: str) -> dict:
        aid = await self.account_id()
        resp = await self._request('GET', f'{API_BASE}/accounts/{aid}/folders/{folder_id}')
        return resp.json().get('data', {}) or {}

    async def auto_destination(self, desired_name: str,
                              preferred_project_id: str = '') -> dict:
        """Create or reuse a folder under the first project of the first workspace."""
        name = sanitize_folder_name(desired_name)
        workspaces = await self.workspaces()
        if not workspaces:
            raise FrameIOError('No workspace found; select a folder manually.')

        projects: list[dict] = []
        for workspace in workspaces:
            workspace_id = workspace.get('id')
            if not workspace_id:
                continue
            projects.extend(await self.projects(workspace_id))
            if preferred_project_id and any(
                    str(p.get('id')) == preferred_project_id and p.get('root_folder_id')
                    for p in projects):
                break

        project = next((p for p in projects
                        if preferred_project_id and str(p.get('id')) == preferred_project_id
                        and p.get('root_folder_id')), None)
        if project is None:
            project = next((p for p in projects if p.get('root_folder_id')), None)
        if project is None:
            raise FrameIOError('No project with a root folder found; select a folder manually.')
        root_id = str(project['root_folder_id'])
        project_id = str(project.get('id') or '')

        for folder in await self.child_folders(root_id):
            if (folder.get('name') or '').casefold() == name.casefold():
                folder_id = str(folder.get('id'))
                if project_id:
                    self._project_ids[folder_id] = project_id
                return {
                    'id': folder_id,
                    'name': folder.get('name') or name,
                    'project_id': project_id,
                    'created': False,
                }

        aid = await self.account_id()
        resp = await self._request(
            'POST',
            f'{API_BASE}/accounts/{aid}/folders/{root_id}/folders',
            json={'data': {'name': name}},
        )
        created = resp.json().get('data', {}) or {}
        folder_id = created.get('id')
        if not folder_id:
            raise FrameIOError('Frame.io did not return the created folder id.')
        if project_id:
            self._project_ids[str(folder_id)] = project_id
        return {
            'id': str(folder_id),
            'name': created.get('name') or name,
            'project_id': project_id,
            'created': True,
        }

    async def resolve_project_id(self, folder_id: str) -> str:
        if folder_id in self._project_ids:
            return self._project_ids[folder_id]
        data = await self.folder(folder_id)
        project_id = data.get('project_id')
        if not project_id:
            raise FrameIOError(f'Folder {folder_id} has no project id.')
        self._project_ids[folder_id] = str(project_id)
        return str(project_id)

    # -- upload ------------------------------------------------------------
    async def initiate_upload(self, file_path: Path, upload_filename: str,
                              folder_id: str) -> dict:
        aid = await self.account_id()
        resp = await self._request(
            'POST',
            f'{API_BASE}/accounts/{aid}/folders/{folder_id}/files/local_upload',
            json={'data': {'name': upload_filename, 'file_size': file_path.stat().st_size}},
        )
        record = resp.json().get('data', {}) or {}
        file_id = record.get('id')
        upload_urls = record.get('upload_urls') or []
        if not file_id or not upload_urls:
            raise FrameIOError('local_upload response is missing id or upload_urls.')
        return {
            'id': file_id,
            'upload_urls': upload_urls,
            'media_type': record.get('media_type', 'video/mp4'),
        }

    async def upload_bytes(self, file_path: Path, upload_urls: list[dict],
                           media_type: str,
                           progress: Optional[Callable[[int, int], None]] = None) -> None:
        total = file_path.stat().st_size
        sent = 0
        with open(file_path, 'rb') as handle:
            if len(upload_urls) == 1:
                resp = await self._put(
                    upload_urls[0]['url'], handle, media_type, content_length=total)
                self._check_put(resp)
                sent = total
                if progress:
                    progress(sent, total)
                return
            chunk_size = int(upload_urls[0].get('size') or 0)
            if chunk_size <= 0:
                chunk_size = max(1, (total + len(upload_urls) - 1) // len(upload_urls))
            for info in upload_urls:
                chunk = handle.read(chunk_size)
                resp = await self._put(info['url'], chunk, media_type)
                self._check_put(resp)
                sent += len(chunk)
                if progress:
                    progress(sent, total)

    async def _put(self, url: str, content: Any, media_type: str,
                   content_length: Optional[int] = None) -> httpx.Response:
        # httpx wraps a file object in a *sync* stream; AsyncClient rejects that.
        # Feed file-like content through an async generator instead. An async
        # body is otherwise sent with Transfer-Encoding: chunked, which S3
        # rejects with 501, so pin the exact Content-Length.
        headers = {'Content-Type': media_type, 'x-amz-acl': 'private'}
        if content_length is not None:
            headers['Content-Length'] = str(content_length)
        stream = _async_file_chunks(content) if hasattr(content, 'read') else content
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=600, write=600)) as client:
            return await client.put(url, content=stream, headers=headers)

    @staticmethod
    def _check_put(resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            raise FrameIOError(
                f'S3 upload failed ({resp.status_code})', resp.status_code, resp.text[:300],
            )

    async def create_share(self, asset_id: str, folder_id: str,
                           expiration_days: int) -> Optional[str]:
        aid = await self.account_id()
        project_id = await self.resolve_project_id(folder_id)
        body: dict[str, Any] = {
            'type': 'asset',
            'access': 'public',
            'name': f'QR Share - {asset_id}',
            'asset_ids': [asset_id],
            'downloading_enabled': True,
        }
        if expiration_days > 0:
            expires = datetime.now(timezone.utc) + timedelta(days=expiration_days)
            body['expiration'] = expires.isoformat().replace('+00:00', 'Z')

        url = f'{API_BASE}/accounts/{aid}/projects/{project_id}/shares'
        resp = await self._request('POST', url, json={'data': body}, allow_error=True)
        if resp.status_code != 201 and 'expiration' in resp.text.lower():
            body.pop('expiration', None)
            resp = await self._request('POST', url, json={'data': body}, allow_error=True)
        if resp.status_code != 201:
            return None
        data = resp.json().get('data', {}) or {}
        return data.get('short_url')
