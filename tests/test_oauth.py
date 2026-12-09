from urllib.parse import parse_qs, urlparse

from qr_uploader.config import AppConfig
from qr_uploader.oauth import build_auth_url


def test_auth_url_contains_required_parameters():
    cfg = AppConfig.defaults()
    cfg.set_credentials('client-123', 'secret')
    url = build_auth_url(cfg, 'state-xyz')
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == 'ims-na1.adobelogin.com'
    assert params['client_id'] == ['client-123']
    assert params['state'] == ['state-xyz']
    assert params['response_type'] == ['code']
    assert params['redirect_uri'] == ['https://localhost:8000/callback']


def test_certificate_is_reused_only_when_usable(tmp_path):
    from qr_uploader.oauth import _cert_is_usable, ensure_self_signed_cert

    cert = tmp_path / 'cert.pem'
    key = tmp_path / 'key.pem'
    ensure_self_signed_cert(cert, key)
    assert _cert_is_usable(cert, key)
    cert.write_text('not a certificate', encoding='utf-8')
    assert not _cert_is_usable(cert, key)
    ensure_self_signed_cert(cert, key)
    assert _cert_is_usable(cert, key)
