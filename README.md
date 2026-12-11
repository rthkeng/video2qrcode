# Frame.io QR Uploader

Desktop Python application that watches a folder for finished `.mp4` recordings,
uploads them to a selected Frame.io folder, creates a public share link, and shows
the QR code on a customer-facing screen.

There is **no web service to host**. One Tkinter process provides:

- **Admin console** — login state, destination folder, live upload queue, activity log.
- **QR history** — every PNG under `data/qr_codes`, loaded at startup and refreshed on new uploads.
- **Configuration page** — Adobe credentials, Frame.io folder tree, watch folder,
  share expiry, second-monitor selection, display message.
- **Customer display** — a second window placed on another monitor, with a corner
  button that toggles fullscreen (`Esc` or `F11` also work), an optional video
  thumbnail shown beside the QR code (checkbox on the Admin console), and an
  optional JPG/PNG background image.

The only network listener is a short-lived `https://localhost:8000/callback` HTTPS
endpoint that exists while the Adobe login redirect completes; it shuts down as soon
as the code is received.

## Requirements

- Windows 10/11, Python 3.12
- `pip install -r requirements.txt` (`tkinter` ships with Python)
- Adobe Developer Console integration with redirect URI
  `https://localhost:8000/callback`

## Run from source

```
python app.py
```

1. Open **Configuration**, enter the Adobe client ID and secret, click
   **Log in with Frame.io** and finish the browser sign-in.
2. Destination is **Automatic** by default: the app creates or reuses a Frame.io
   folder named after the watch folder in the first project. To override, expand
   the tree, select a folder, and click **Use selected folder**.
3. Choose the watch folder and click **Save settings**.
4. The service starts automatically after a successful login; if it does not, click **Start service**.

## QR numbering and storage

```
data/qr_codes/20261209/140506_0007_interview.png
```

- One folder per calendar day (`YYYYMMDD`).
- QR IDs increase globally from the largest existing ID in `data/qr_codes`; they do not reset on a new day. Deleting the highest QR makes that number available again.
- The counter lives in the day folder (`.next_id`) and survives restarts.
- A number is reserved only when an upload actually starts, and released if the
  upload or share link fails, so IDs never skip.

## Project layout

```
app.py                     entry point
qr_uploader/config.py      config.json load/migrate/save
qr_uploader/frameio.py     Adobe IMS + Frame.io V4 client
qr_uploader/oauth.py       one-shot loopback OAuth callback
qr_uploader/qr.py          QR scanning, global ID allocation, PNG generation
qr_uploader/pipeline.py    watchdog -> upload -> share -> QR worker
qr_uploader/gui/           Tkinter admin, settings, display windows
tests/                     core tests (no network, no GUI)
```

## Tests

```
python -m pytest tests/ -q
```

## Build an EXE

```
python build_exe.py
```

Output: `dist\FrameIO_Uploader.exe`. The executable bundles no credentials;
`data/config.json` is created next to it on first save.

See `INSTALLATION_DEPLOYMENT_GUIDE.md`, `USER_OPERATION_MANUAL.md`, and
`deploy/README_DEPLOY.md`.
