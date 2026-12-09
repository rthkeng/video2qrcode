# Deploying to a fresh Windows 11 PC

The app is a single self-contained EXE. Nothing needs to be installed: the
PyInstaller bundle carries Python, the Tcl/Tk runtime, OpenSSL, and the native
extension modules.

## Copy

Copy `dist\FrameIO_Uploader.exe` plus the `deploy\` scripts. Never copy
`dist\data\` — at runtime it contains `config.json` with the client secret, the
TLS private key, and uploaded/processed media. On first run the app
creates `data\config.json` and `data\` folders next to the EXE.

## Prep script

```
setup_target_pc.bat            REM menu: check / apply / apply + cert + autostart
```

or directly:

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1 -CheckOnly
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_target_pc.ps1 -TrustCert -AutoStart
```

It unblocks the downloaded EXE, checks that TCP 8000 is free, verifies the data
folder is writable and outbound HTTPS works, optionally trusts the self-signed
certificate, and optionally registers a logon task.

## Port 8000

The app does not host a web UI. TCP 8000 is used only by the short-lived
`https://localhost:8000/callback` listener during Adobe login, bound to
`127.0.0.1`. No inbound firewall rule is required. If another process owns the
port, login cannot complete; free it or change the redirect URI in the Adobe
console and in `data\config.json`.

## Certificate

The login callback uses a self-signed certificate (`data\cert.pem`). Either accept
the browser warning once per login, or trust the certificate:

```
setup_target_pc.ps1 -TrustCert
```

## Autostart

`-AutoStart` registers a logon task. It cannot log in to Adobe by itself: tokens
are memory-only, so a human must complete the browser sign-in after each reboot.

## First-run checklist

1. Start `FrameIO_Uploader.exe`.
2. Configuration tab: enter client ID/secret, click **Log in with Frame.io**,
   accept the certificate prompt.
3. Expand the Frame.io tree, select the destination folder, click
   **Use selected folder**.
4. Set the watch folder and display monitor, click **Save settings**.
5. Admin console: **Start service**, then open the **Customer display**.
6. Drop an `.mp4` into the watch folder and confirm the QR appears.

## Network allowlist

| Host | Port | Used for |
|---|---|---|
| `api.frame.io` | 443 | Frame.io V4 API |
| `ims-na1.adobelogin.com` | 443 | Adobe login and token refresh |
| `frameio-uploads-production.s3-accelerate.amazonaws.com` | 443 | video bytes (PUT) |
| `s3.amazonaws.com` / `frameio-uploads-*.s3.amazonaws.com` | 443 | upload bucket variants |

## Thumbnails

The optional video thumbnail is produced with `ffmpeg`. Place `ffmpeg.exe` next
to the app/EXE or on `PATH`; without it the app still uploads and shows the QR
code, but skips the thumbnail.

## Credentials

`data\config.json` holds the client secret in plaintext and is created at runtime.
The build does not embed credentials. Keep the kiosk disk encrypted and do not
copy `data\config.json` between machines.
