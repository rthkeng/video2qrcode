import asyncio

from qr_uploader.frameio import FrameIOClient


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class FakeClient(FrameIOClient):
    def __init__(self, existing=None):
        super().__init__('cid', 'secret', {'token_url': 'https://example/token'})
        self.existing = existing or []
        self.created = []

    async def workspaces(self):
        return [{'id': 'ws-1', 'name': 'Workspace'}]

    async def projects(self, workspace_id):
        return [{'id': 'proj-1', 'root_folder_id': 'root-1'}]

    async def child_folders(self, folder_id):
        return self.existing

    async def account_id(self):
        return 'acc-1'

    async def _request(self, method, url, allow_error=False, **kwargs):
        self.created.append(kwargs.get('json', {}).get('data', {}).get('name'))
        return FakeResponse({'data': {'id': 'new-folder', 'name': kwargs['json']['data']['name']}})


def test_auto_destination_reuses_existing_folder_case_insensitively():
    client = FakeClient(existing=[{'id': 'f-9', 'name': 'obs jobs'}])
    result = asyncio.run(client.auto_destination('OBS Jobs'))
    assert result == {'id': 'f-9', 'name': 'obs jobs', 'project_id': 'proj-1', 'created': False}
    assert client.created == []


def test_auto_destination_creates_sanitized_folder():
    client = FakeClient()
    result = asyncio.run(client.auto_destination('OBS/Jobs:2026'))
    assert result['created'] is True
    assert result['id'] == 'new-folder'
    assert client.created == ['OBS_Jobs_2026']


def test_pagination_links_must_stay_on_api_host():
    assert FrameIOClient._next_url({'links': {'next': '/v4/accounts?page=2'}}) == \
        'https://api.frame.io/v4/accounts?page=2'
    assert FrameIOClient._next_url({'links': {'next': 'https://evil.example/steal'}}) is None
    assert FrameIOClient._next_url({'links': {'next': 'http://api.frame.io/x'}}) is None


def test_auto_destination_prefers_configured_project():
    class TwoProjectClient(FakeClient):
        async def projects(self, workspace_id):
            return [
                {'id': 'proj-1', 'root_folder_id': 'root-1'},
                {'id': 'proj-2', 'root_folder_id': 'root-2'},
            ]

    client = TwoProjectClient()
    result = asyncio.run(client.auto_destination('OBS', preferred_project_id='proj-2'))
    assert result['project_id'] == 'proj-2'
