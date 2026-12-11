# Installation & Deployment Guide

## 1. What this is

A single Python desktop process. It watches a local folder, uploads new `.mp4`
files to a Frame.io folder, creates a share link, and shows the QR code in a
second window. No web server, no database, no inbound service.

## 2. Adobe Developer Console

Create (or reuse) an OAuth integration that can call Frame.io V4:

- Redirect URI: `https://localhost:8000/callback` (exact match).
  Adobe requires HTTPS for the redirect URI even on localhost, so the app
  generates a self-signed certificate for the callback listener. Expect a
  one-time browser warning unless the certificate is trusted.
- Scope: `offline_access,openid,email,profile,additional_info.roles`
- Copy the client ID and client secret.

The redirect listener is started only for the duration of the login and is bound
to `127.0.0.1`; it is not a persistent web service.

## 3. Install from source

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Requirements: Windows 10/11 and Python 3.12. `tkinter` is part of the standard
library; no extra GUI package is needed.

## 4. First run

1. The **Configuration** tab opens when no credentials are saved.
2. Enter client ID and secret, click **Log in with Frame.io**. The browser opens;
   accept the self-signed certificate warning for `https://localhost:8000`.
3. Leave the destination on **Automatic** (default) or expand
   account → workspace → project → folder, select the upload destination, and
   click **Use selected folder**.
4. Set the watch folder, share expiry, display monitor, message, and optional
   JPG/PNG customer background. Click
   **Save settings**.
5. The service starts automatically after login; verify it is running on the Admin console.

Configuration is written to `data/config.json` next to the app/EXE. Paths inside
it are relative to that location unless absolute.

## 5. Folders created at runtime

| Path | Purpose |
|---|---|
| `data/watch_folder` | drop finished `.mp4` files here |
| `data/processing_folder` | files currently uploading (crash recovery) |
| `data/processed_folder` | successfully uploaded files |
| `data/failed_folder` | files whose upload/share failed |
| `data/qr_codes/YYYYMMDD` | one PNG (and optional JPEG thumbnail) per upload; QR numbers are global and never reset daily |
| `data/cert.pem`, `data/key.pem` | self-signed certificate for the login callback |

## 6. Build a standalone EXE

```
python build_exe.py
```

Output: `dist\FrameIO_Uploader.exe` (windowed, one file). The build does **not**
embed credentials or `config.json`. On the target PC:

1. Copy `FrameIO_Uploader.exe`.
2. Run it; `data/` and `data/config.json` are created next to the EXE.
3. Complete Configuration → login; the service starts automatically.

Deployment prep (unblocking the EXE, certificate trust, autostart) is described in
`deploy/README_DEPLOY.md`.

## 7. Environment variables (optional, development)

| Variable | Meaning |
|---|---|
| `FRAMEIO_CLIENT_ID` | Adobe client ID; overrides config.json |
| `FRAMEIO_CLIENT_SECRET` | Adobe client secret; overrides config.json |
| `FRAMEIO_FOLDER_ID` | Destination folder; overrides config.json |
| `FRAMEIO_CONFIG_PATH` | Read configuration from another path |

A `.env` file next to `app.py` is loaded in development builds only.

## 8. Security notes

- `data/config.json` contains the client secret in plaintext. It is gitignored;
  never commit it, zip it, or ship it with the EXE.
- TLS tokens are kept in process memory. Every app restart requires a new browser
  login.
- The customer display is a local window, not a hosted page. Nothing listens on
  the LAN except the temporary loopback OAuth callback.
- Share links created in Frame.io are public, optionally time-limited by
  `share_expiration_days` (0 disables expiry).
- Thumbnails require `ffmpeg` on PATH or `ffmpeg.exe` next to the app/EXE. Without
  it the QR code is still shown; only the thumbnail is skipped.

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| Login callback fails | Port 8000 must be free; the redirect URI in Adobe must exactly match `https://localhost:8000/callback` |
| Certificate warning | Expected with the auto-generated self-signed cert; accept it or trust `data/cert.pem` |
| Folder tree empty | Log in first; confirm the integration has Frame.io V4 access |
| No uploads | Check the watch folder path, service state, and the Activity log |
| QR not shown | Click **Customer display**; verify the selected monitor number |
| Upload stuck | Check `data/processing_folder`; on restart it is moved back to the watch folder |
