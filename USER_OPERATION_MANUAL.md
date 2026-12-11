# User Operation Manual

## Starting the app

Run `python app.py` (or `FrameIO_Uploader.exe`). Two tabs are available:
**Admin console** for daily operation and **Configuration** for setup.

## 1. Configuration tab

### Login

1. Enter the Adobe **Client ID** and **Client secret**.
2. Click **Log in with Frame.io**.
3. Complete the sign-in in the browser window that opens.
4. The status line changes to `Logged in as …`.

Tokens live in memory; after closing the app you must log in again.

### Destination folder

Two modes:

- **Automatic (default)** — on service start the app looks in the first project
  of the first workspace for a folder named after the watch folder, creates it
  if missing, and uploads there. No folder selection is needed.
- **Selected folder** — pick an exact destination yourself.

The tree loads Account → Workspaces → Projects → Folders. Expand a node to load
its children on demand.

- Select a project to upload to its root folder, or select a subfolder.
- Click **Use selected folder** (this switches the mode to Selected folder).
- If the tree cannot load, paste a folder ID into **or folder ID** and click
  **Use this ID**.

The chosen folder (or the resolved automatic folder) is shown on the Admin
console and stored in `data/config.json`.

### Service settings

| Setting | Meaning |
|---|---|
| Watch folder | Local folder scanned for `.mp4` files |
| Share link expiry | Days until the public link expires; `0` = no expiry |
| Customer display monitor | `0` = primary, `1` = second monitor |
| Display message | Optional text under the QR code (empty by default) |
| Customer background | Optional JPG/PNG image behind the QR display; **Browse…** or **Clear** |

Click **Save settings**. If the service is running it restarts against the new
watch folder.

## 2. Admin console

The header shows login state, destination folder, and watch folder.

- The service starts automatically after a successful login. **Start service**
  is available if it was stopped or configuration was changed. Files already in
  the watch folder are queued first.
- **Log in with Frame.io** sits next to **Start service**. It is disabled and
  shows “Logged in” once authenticated; if no credentials are saved it opens
  Configuration.
- **Stop** stops the watcher; an in-flight upload finishes.
- **Customer display** opens the QR window and sends it to the configured monitor.
- **Show video thumbnail** toggles the poster frame beside the QR code; the
  setting is saved immediately.

The table shows each file with time, size, status, QR number, and detail. Status
values:

| Status | Meaning |
|---|---|
| Stabilizing | File is still being written; waiting for three stable size checks |
| Queued | Waiting for the upload worker |
| Processing / Uploading | Upload in progress (percentage in Detail) |
| Ready | Uploaded, share link created, QR generated |
| Failed | See Detail; file moved to `data/failed_folder` |
| Cancelled | File disappeared from the watch folder before upload |

Select a row and click **Show selected QR** to pin that QR on the customer
screen; **Back to latest** returns to automatic display.

The Activity pane logs each step. Double-click a ready row as a shortcut to show
its QR.

### QR history

The **QR history** tab lists every PNG under `data/qr_codes`, newest/highest
first, with its ID, date/time, video name, and folder. It loads on startup and
refreshes after each upload. Select a row to preview its video thumbnail in the
right-hand pane; use **Refresh** after deleting files manually,
**Show selected QR** to display one, or **Back to latest** to return to
automatic display.

## 3. Customer display

- Opens automatically when the service starts and is placed on the selected
  monitor.
- Shows the QR code, its ID (for example `#7`), the source video name, and the
  configured message at 60 pt (automatically reduced for long text).
- With thumbnails enabled, the QR and the 16:9 thumbnail share the same height,
  and the QR stays centred in the left column with a screen margin.
- The **⛶** button in the top-right corner toggles fullscreen. `F11` also
  toggles, and `Esc` leaves fullscreen.
- Use **Show video thumbnail** on the Admin console to display the video poster
  frame beside the QR code. Requires ffmpeg on the kiosk.
- Set **Customer background** in Configuration to a JPG or PNG; it is scaled to
  cover the screen and dimmed for readability. The QR, thumbnail, ID, and
  message are drawn over it.
- Closing the window hides it; reopen with **Customer display**.

## 4. QR numbering

- Every upload gets the next number globally: `max(existing QR files) + 1`.
- Numbers do **not** reset at midnight.
- Deleting the highest-numbered QR makes that number available again.
- Images are written to `data/qr_codes/YYYYMMDD/`
  (for example `data/qr_codes/20261209/140506_0007_interview.png`); the folder
  is only for organisation and does not reset numbering.
- A number is released if the upload or share link fails, so gaps do not appear.

## 5. Daily operation checklist

1. Start the app and log in.
2. Confirm the destination folder and watch folder.
3. Start the service and open the customer display.
4. Drop finished recordings into the watch folder.
5. Watch the queue; the QR appears on the customer screen when ready.
6. At the end of the day, stop the service and close the app.

## 6. Troubleshooting

| Problem | Action |
|---|---|
| Login window never returns | Port 8000 busy or redirect URI mismatch; check the Activity log |
| File stays in Stabilizing | Recorder is still writing; the app waits until size is unchanged for 3 checks |
| Upload failed | Check network and Activity log; the file moves to `data/failed_folder` |
| No QR after upload | Share-link creation failed; check the log and the folder's Frame.io project |
| QR on wrong monitor | Configuration → display monitor → Save; reopen the display |
| Fullscreen button hidden | Move the mouse over the display window; it is always in the top-right corner |
