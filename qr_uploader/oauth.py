"""One-shot OAuth loopback callback.

The desktop app does not host a web UI. It only opens a short-lived HTTPS
listener on the redirect URI while the browser completes Adobe IMS login,
then shuts it down.
"""
from __future__ import annotations

import ipaddress
import queue
import secrets
import ssl
import threading
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse

from .config import AppConfig

SUCCESS_HTML = b"""<!doctype html><meta charset="utf-8">
<title>Frame.io login complete</title>
<body style="font-family:Segoe UI,sans-serif;background:#111;color:#eee;padding:40px">
<h2>Login complete</h2><p>You can close this tab and return to the uploader.</p>
</body>"""


def _cert_is_usable(cert_path: Path, key_path: Path) -> bool:
    if not cert_path.exists() or not key_path.exists():
        return False
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        now = datetime.now(timezone.utc)
        if not (cert.not_valid_before_utc <= now <= cert.not_valid_after_utc):
            return False
        try:
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            names = set(san.get_values_for_type(x509.DNSName))
            ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if 'localhost' not in {n.lower() for n in names} and '127.0.0.1' not in ips:
                return False
        except x509.ExtensionNotFound:
            if 'localhost' not in cert.subject.rfc4514_string().lower():
                return False
        return cert.public_key().public_numbers() == key.public_key().public_numbers()
    except Exception:
        return False


def ensure_self_signed_cert(cert_path: Path, key_path: Path) -> None:
    if _cert_is_usable(cert_path, key_path):
        return
    cert_path.unlink(missing_ok=True)
    key_path.unlink(missing_ok=True)
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName('localhost'),
                x509.IPAddress(ipaddress.ip_address('127.0.0.1')),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ))


def build_auth_url(cfg: AppConfig, state: str) -> str:
    oauth = cfg.oauth
    params = {
        'response_type': 'code',
        'client_id': cfg.client_id,
        'redirect_uri': oauth['redirect_uri'],
        'scope': oauth['scope'],
        'state': state,
    }
    return f"{oauth['auth_url']}?{urlencode(params)}"


def _redirect_port(redirect_uri: str) -> int:
    parsed = urlparse(redirect_uri)
    return parsed.port or (443 if parsed.scheme == 'https' else 80)


class _CallbackServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, address, handler, state: str):
        super().__init__(address, handler)
        self.expected_state = state
        self.result: 'queue.Queue[tuple[bool, str]]' = queue.Queue(maxsize=1)


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        parsed = urlparse(self.path)
        if parsed.path != '/callback':
            self.send_response(404)
            self.end_headers()
            return
        params = parse_qs(parsed.query)
        state = (params.get('state') or [''])[0]
        code = (params.get('code') or [''])[0]
        error = (params.get('error') or [''])[0]

        server: _CallbackServer = self.server  # type: ignore[assignment]
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]').lower()
        if host not in ('localhost', '127.0.0.1'):
            server.result.put((False, 'Login callback arrived on an unexpected host.'))
            self.send_response(400)
            self.end_headers()
            threading.Thread(target=server.shutdown, daemon=True).start()
            return

        if state != server.expected_state:
            server.result.put((False, 'Login state mismatch; try again.'))
            self.send_response(400)
            self.end_headers()
            threading.Thread(target=server.shutdown, daemon=True).start()
            return

        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(SUCCESS_HTML)

        if error:
            server.result.put((False, f'Adobe returned: {error}'))
        elif not code:
            server.result.put((False, 'The login callback did not contain a code.'))
        else:
            server.result.put((True, code))
        threading.Thread(target=server.shutdown, daemon=True).start()

    def log_message(self, *_args) -> None:
        pass


class OAuthFlow:
    """Runs the browser redirect flow in a worker thread."""

    def __init__(self, cfg: AppConfig, timeout: float = 180.0):
        self.cfg = cfg
        self.timeout = timeout
        self._stop = threading.Event()

    def start(self, on_code: Callable[[str], None],
              on_error: Callable[[str], None]) -> None:
        threading.Thread(target=self._run, args=(on_code, on_error), daemon=True).start()

    def _run(self, on_code, on_error) -> None:
        redirect_uri = self.cfg.oauth['redirect_uri']
        port = _redirect_port(redirect_uri)
        cert = self.cfg.resolve(self.cfg.oauth['certfile'])
        key = self.cfg.resolve(self.cfg.oauth['keyfile'])
        state = secrets.token_urlsafe(24)
        try:
            ensure_self_signed_cert(cert, key)
            server = _CallbackServer(('127.0.0.1', port), _CallbackHandler, state)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(str(cert), str(key))
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            webbrowser.open(build_auth_url(self.cfg, state))
            try:
                ok, payload = server.result.get(timeout=self.timeout)
            except queue.Empty:
                ok, payload = False, 'Login timed out. Complete the browser sign-in and retry.'
            finally:
                server.shutdown()
                server.server_close()
            (on_code if ok else on_error)(payload)
        except OSError as exc:
            on_error(f'Could not open the login listener on port {port}: {exc}')
        except Exception as exc:  # pragma: no cover - surfaced in the GUI
            on_error(f'Login failed: {exc}')
