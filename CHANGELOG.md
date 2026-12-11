# Changelog

All local modifications relative to the upstream fork
[`rthkeng/video2qrcode`](https://github.com/rthkeng/video2qrcode) (cloned at the time of
this review; the local tree had no Git history to quote).

## Unreleased — history and display sizing

### Added

- **QR history** tab listing every PNG under `data/qr_codes`, loaded at startup
  and refreshed after each upload; select a row to preview its video thumbnail,
  show that QR, or return to the latest with **Back to latest** (which also selects the newest row).
- Admin console has a **Log in with Frame.io** button next to **Start service**;
  it is disabled and labelled “Logged in” once authenticated.
- Configuration has a **Customer background (JPG/PNG)** picker. The image covers
  the whole customer display behind the QR, thumbnail, ID, and message.

### Changed

- QR numbering is now global: the next id is `max(existing QR files) + 1`
  across all day folders. It no longer resets daily, and deleting the highest
  QR makes that number available again.
- Customer-display message is 60 pt (3× the previous 20 pt), with automatic
  font shrink for long text.
- QR rendering is smaller: with thumbnails enabled, the QR is square and exactly
  as tall as the 16:9 thumbnail, centred in the left column with a screen margin.

## Unreleased — desktop GUI rewrite

Replaces the FastAPI/uvicorn/Jinja web application with a single Tkinter desktop
process. The web server, templates, and browser UI are gone; only a short-lived
loopback HTTPS listener remains for the Adobe OAuth redirect.

### Added

- Automatic destination mode (default when no folder is selected): the app
  creates or reuses a Frame.io folder named after the watch folder under the
  first project of the first workspace. Manual folder selection remains
  available and switches the mode explicitly.
- `qr_uploader/` package: `config`, `frameio`, `oauth`, `qr`, `pipeline`, and
  `gui/` (admin console, configuration page, customer display).
- Configuration tab with a lazy Frame.io tree (account → workspaces → projects →
  folders) and a manual folder-ID fallback. Selecting a folder sets the upload
  destination; flow is login → select folder → start service.
- Daily QR storage at `data/qr_codes/YYYY/MM/DD/`; QR IDs restart at `#1` each
  day and are persisted in the day folder, released on failed uploads.
- Second-monitor customer window with a top-right **⛶** fullscreen toggle
  (`F11`/`Esc` also work), QR ID, video name, and editable message.
- One-shot OAuth loopback server on `https://localhost:8000/callback`, bound to
  `127.0.0.1`, shut down immediately after the code is received.

### Changed

- The customer display starts with no text; the legacy “Point your camera…”
  message is removed from defaults and cleared from existing configs.
- The upload service starts automatically after a successful Adobe login.
- Admin UI uses the dark palette from the former web console, 12 pt body text,
  DPI-scaled geometry/row heights/column widths, and a 1600×940 logical window
  that fits a 1920×1080 display.
- Daily QR folders are flat `data/qr_codes/YYYYMMDD/` (previously `YYYY/MM/DD/`).
- Thumbnails are taken from the middle of the video (duration probed with
  ffprobe, falling back to ffmpeg) instead of the first seconds.
- The customer display can show the video mid-frame next to the QR code,
  controlled by **Show video thumbnail** on the Admin console. Thumbnails use
  `ffmpeg` from PATH or next to the EXE.
- Uploads reserve a QR id only at the commit point (file stable and moved to
  processing), not when queued.
- Share link is requested before the byte upload; the QR is written only after
  the upload succeeds, so a failed upload cannot leave a dead QR on screen.
- Config schema is `frameio` / `paths` / `upload` / `display` / `oauth`; old
  web configs are migrated in memory (`folders` → `paths`, `share` → `upload`).
- Build output is `dist/FrameIO_Uploader.exe`, windowed, with no bundled
  credentials or config file.

### Removed

- `main.py`, `templates/`, FastAPI/uvicorn/Jinja2/itsdangerous/python-multipart/
  pyopenssl dependencies, and all HTTP-endpoint tests.
- Frame.io watch-folder mirroring from the previous local fork; the destination
  folder is now chosen explicitly in the tree.

### Fixed

- Single-URL S3 uploads no longer fail with “Attempted to send an sync request
  with an AsyncClient instance”; file content is streamed through an async
  generator instead of a sync file handle.
- Single-URL uploads pin `Content-Length`, preventing httpx from sending
  `Transfer-Encoding: chunked` (which S3 rejects with HTTP 501).
- Unexpected pipeline errors now move the file from `processing_folder` to
  `failed_folder` (and release the QR id) instead of leaving it stuck.

### Security hardening

- OAuth callback now rejects mismatched `state` before responding, validates the
  Host header, disables address reuse, and regenerates the self-signed cert when
  it is expired, lacks a localhost SAN, or does not match the private key.
- Pagination links are restricted to `https://api.frame.io`; bearer tokens are
  never sent to another host.
- `ffmpeg` lookup ignores the Windows current directory.
- Settings changes stop the service instead of immediately starting a second
  pipeline; `Pipeline.stop()` joins the worker.
- Automatic destination persists the resolved project and reuses it on later
  starts.
- `*.json.tmp` ignored so an interrupted config save cannot be committed.

### Tests

- Core suite rewritten: config migration/round-trip, daily sequence reset and
  release, QR naming, pipeline upload success/failure, upload naming.

## Unreleased — local fork

### Added

- **Frame.io watch-folder mirroring.** The upload destination is now a Frame.io folder
  named after the local watch folder. `frameio.parent_folder_id` stores the fixed base
  folder; `frameio.folder_id` becomes the mirrored child. New: `ensure_watch_mirror_folder`,
  `ensure_watch_mirror_folder_sync`, `_resolve_folder_parent`, `_persist_frameio_folder_ids`,
  `watch_folder_mirror_name`, `parse_bool`. Mirrors on startup, after config save, after
  settings updates, and after watch-folder renames.
- **Mirror toggle in `/configure`** (`frameio.mirror_watch_folder`), and a `mirror` block in
  `GET /api/setup/status` (`enabled`, `watch_name`, `parent_folder_id`, `folder_id`,
  `folder_name`).
- **Tests:** `tests/test_sequence_numbering.py`, `tests/test_watch_mirror.py`.
- **Deployment kit:** `deploy/setup_target_pc.ps1`, `deploy/setup_target_pc.bat`,
  `deploy/README_DEPLOY.md`.

### Changed

- **Sequence numbers are reserved at the commit point**, not at queue time. Recording or
  failed files no longer burn numbers; `_release_sequence_number` rolls a number back when
  upload/QR generation produces nothing. QR filenames use
  `{timecode}_{seqnum}_{video}.png` (previously `{seqnum}_{timecode}_{video}.png`).
- **Share-link expiry is optional.** `expiration` is only sent when
  `share.expiration_days > 0`; if Frame.io rejects it (plan without
  `share_link_expiration`), the request is retried once without the field.
- **Partial `.env` credentials are accepted.** Client id + secret without
  `FRAMEIO_FOLDER_ID` no longer falls through to placeholder credentials; the folder is
  selected through the setup wizard after login.
- **Build configuration** (`build_exe.py`, generated `.spec`) now carries
  `parent_folder_id`, `mirror_watch_folder`, `display_message_path`, and the
  `FRAMEIO_SHARE_EXPIRATION_DAYS` override.
- **Share expiry is no longer force-cast to `int`** on config load/save, so an empty or
  string value is handled by the caller instead of raising.

### Fixed

- `tests/test_stability.py` no longer writes to and deletes the operator's real
  `data/config.json`; it uses a `tmp_path` scratch file.
- `tests/test_stability.py` imported `display_state_lock` incorrectly/nonexistently; the
  symbol is now imported (was `NameError`).
- `tests/test_config.py` shutdown tests no longer race their own mocks: the shutdown thread
  is executed synchronously, so a late real `os._exit(0)` can no longer kill the pytest run.
- Test expectations updated for commit-point numbering, the QR filename format, and the
  expanded `/api/setup/status` response.

### Repository hygiene

- Restored `README.md` (present upstream, missing locally).
- Removed generated artifacts: `build/`, `dist/` (including a bundled `data/config.json`
  with live credentials), `.coverage`, `__pycache__/`, `.pytest_cache/`,
  `FrameIO_Uploader.spec` (regenerated by `build_exe.py`).
- Removed logs and credential backups: `data/automation.log`, `data/build_output.log`,
  `data/config.json.bak-*`.
- Removed the unused 11 MB `tests/CIVICT2023S03400025_00X.mp4` fixture.
- Hardened `.gitignore`: `.venv/`, `.env.*` with `!.env.example`, `*.bak*`,
  `.coverage.*`, `tests/*.mp4`, `_upstream_tmp/`.
- Redacted baked-in client/folder identifiers from `deploy/README_DEPLOY.md`.

### Not changed

`.env`, `data/config.json`, `data/cert.pem`, and `data/key.pem` remain in the working tree
because the app needs them locally; all are ignored by `.gitignore` and must never be
committed or included in an archive.
