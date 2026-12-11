import asyncio
import io

import httpx

from qr_uploader.frameio import _async_file_chunks


def test_file_content_is_an_async_stream_for_async_client():
    """Regression: AsyncClient rejects a sync file stream with RuntimeError."""
    payload = b'0123456789' * 1000
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen['request'] = request
        return httpx.Response(200)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await client.put(
                'https://example.test/put',
                content=_async_file_chunks(io.BytesIO(payload)),
            )

    response = asyncio.run(run())
    assert response.status_code == 200
    assert 'request' in seen
    assert isinstance(seen['request'].stream, httpx.AsyncByteStream)


def test_async_file_chunks_preserves_bytes():
    async def collect():
        return b''.join([chunk async for chunk in _async_file_chunks(io.BytesIO(b'abcdef'), 2)])

    assert asyncio.run(collect()) == b'abcdef'


def test_single_url_upload_streams_bytes(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from qr_uploader.frameio import FrameIOClient

    payload = b'video-bytes-' * 200_000
    received: list[bytes] = []
    headers_seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):  # noqa: N802
            headers_seen.append({k.lower(): v for k, v in self.headers.items()})
            length = self.headers.get('Content-Length')
            if length:
                body = self.rfile.read(int(length))
            else:
                body = b''
                while True:
                    size_line = self.rfile.readline().strip()
                    size = int(size_line.split(b';')[0], 16)
                    if size == 0:
                        self.rfile.readline()
                        break
                    body += self.rfile.read(size)
                    self.rfile.read(2)
            received.append(body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        video = tmp_path / 'clip.mp4'
        video.write_bytes(payload)
        client = FrameIOClient('cid', 'secret', {'token_url': 'https://example/token'})
        progress = []
        asyncio.run(client.upload_bytes(
            video,
            [{'url': f'http://127.0.0.1:{server.server_port}/put'}],
            'video/mp4',
            progress=lambda done, total: progress.append((done, total)),
        ))
    finally:
        server.shutdown()
        server.server_close()

    assert received == [payload]
    assert progress[-1] == (len(payload), len(payload))
    assert headers_seen[0].get('content-length') == str(len(payload))
    assert 'transfer-encoding' not in headers_seen[0]
