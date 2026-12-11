"""Tk application shell: service tab, settings tab, customer display."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from ..config import AppConfig
from ..frameio import FrameIOClient
from ..oauth import OAuthFlow
from ..pipeline import Pipeline
from .asyncbridge import AsyncBridge
from .display_window import DisplayWindow
from .history_tab import HistoryTab
from .service_tab import ServiceTab
from .settings_tab import SettingsTab
from .theme import apply_dark_theme, ui_scale


class UploaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Frame.io QR Uploader')
        apply_dark_theme(self)
        scale = ui_scale(self)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(int(1600 * scale), int(screen_w * 0.94))
        height = min(int(940 * scale), int(screen_h * 0.90))
        self.geometry(f'{width}x{height}+{(screen_w - width) // 2}+{(screen_h - height) // 2}')
        self.minsize(min(int(1280 * scale), width), min(int(800 * scale), height))

        self.cfg = AppConfig.load()
        self.cfg.ensure_runtime_dirs()
        self.client = FrameIOClient(self.cfg.client_id, self.cfg.client_secret, self.cfg.oauth)
        self.bridge = AsyncBridge(self)
        self.pipeline: Pipeline | None = None
        self.display_window: DisplayWindow | None = None
        self.latest_qr: dict | None = None
        self.override_path: str | None = None
        self.user_name = ''
        self.account_name = ''
        self._starting_auto = False
        self._login_in_progress = False

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True)
        self.service_tab = ServiceTab(self.notebook, self)
        self.history_tab = HistoryTab(self.notebook, self)
        self.settings_tab = SettingsTab(self.notebook, self)
        self.notebook.add(self.service_tab, text='Admin console')
        self.notebook.add(self.history_tab, text='QR history')
        self.notebook.add(self.settings_tab, text='Configuration')

        self.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh_context()
        self.after(150, self.history_tab.refresh)
        self.after(100, self._startup_hint)

    # -- startup -----------------------------------------------------------
    def _startup_hint(self) -> None:
        if self.cfg.client_id and self.cfg.client_secret:
            self.settings_tab.set_login_status('Credentials saved — click Log in with Frame.io')
        else:
            self.notebook.select(self.settings_tab)
            self.settings_tab.set_login_status('Enter your Adobe client credentials')

    def account_label(self) -> str:
        label = self.user_name or self.account_name or 'Frame.io account'
        return f'Frame.io — {label}'

    # -- login -------------------------------------------------------------
    def login_from_admin(self) -> None:
        if self.client.authenticated:
            return
        if not (self.cfg.client_id and self.cfg.client_secret):
            self.notebook.select(self.settings_tab)
            messagebox.showinfo(
                'Login', 'Enter the Adobe client ID and secret in Configuration first.')
            return
        self.begin_login(self.cfg.client_id, self.cfg.client_secret)

    def begin_login(self, client_id: str, client_secret: str) -> None:
        if self._login_in_progress:
            return
        if not client_id or not client_secret:
            messagebox.showwarning('Login', 'Enter the Adobe client ID and client secret.')
            return
        self._login_in_progress = True
        self.service_tab.set_authenticated(False, pending=True)
        self.cfg.set_credentials(client_id, client_secret)
        self.cfg.save()
        self.client.update_credentials(client_id, client_secret)
        self.settings_tab.set_login_status('Opening browser… complete the Adobe sign-in')
        flow = OAuthFlow(self.cfg)
        flow.start(
            on_code=lambda code: self.bridge.post(lambda: self._exchange_code(code)),
            on_error=lambda message: self.bridge.post(lambda: self._login_failed(message)),
        )

    def _exchange_code(self, code: str) -> None:
        self.settings_tab.set_login_status('Exchanging authorization code…')
        self.bridge.submit(
            lambda: self.client.login_with_code(code),
            on_ok=lambda _data: self._fetch_identity(),
            on_err=self._login_failed,
        )

    def _fetch_identity(self) -> None:
        async def fetch():
            user = await self.client.me()
            account = await self.client.account()
            return user, account

        self.bridge.submit(fetch, on_ok=self._login_ok, on_err=self._login_failed)

    def _login_ok(self, payload) -> None:
        self._login_in_progress = False
        user, account = payload
        self.user_name = user.get('name') or user.get('email') or 'Frame.io user'
        self.account_name = account.get('name') or ''
        self.settings_tab.set_logged_in(self.user_name)
        self.notebook.select(self.service_tab)
        self.refresh_context()
        self.service_tab.append_log({
            'time': '', 'tag': 'SUCCESS',
            'message': f'Logged in as {self.user_name}',
        })
        self.after(300, self._auto_start_after_login)

    def _auto_start_after_login(self) -> None:
        if self.pipeline is not None or self._starting_auto:
            return
        problems = self.cfg.validate_for_service()
        if problems:
            self.service_tab.append_log({
                'time': '', 'tag': 'SERVICE',
                'message': 'Service not started: ' + ' '.join(problems),
            })
            return
        self.start_service()

    def _login_failed(self, message: str) -> None:
        self._login_in_progress = False
        self.refresh_context()
        self.settings_tab.set_login_status(f'Login failed: {message}')
        messagebox.showerror('Login failed', message)

    # -- service -----------------------------------------------------------
    def start_service(self) -> None:
        if self.pipeline is not None or self._starting_auto:
            return
        if not self.client.authenticated:
            messagebox.showwarning('Service', 'Log in to Frame.io first (Configuration tab).')
            return
        problems = self.cfg.validate_for_service()
        if problems:
            messagebox.showwarning('Service', '\n'.join(problems))
            return
        if self.cfg.auto_destination:
            self._starting_auto = True
            self.service_tab.set_starting(True)
            self.service_tab.append_log({
                'time': '', 'tag': 'SERVICE',
                'message': f'Choosing a Frame.io folder automatically ("{self.cfg.auto_folder_name}")…',
            })
            self.bridge.submit(
                lambda: self.client.auto_destination(
                    self.cfg.auto_folder_name, self.cfg.project_id),
                on_ok=self._auto_destination_ready,
                on_err=self._auto_destination_failed,
            )
            return
        self._start_pipeline()

    def _auto_destination_ready(self, folder: dict) -> None:
        self._starting_auto = False
        self.service_tab.set_starting(False)
        self.cfg.folder_id = str(folder['id'])
        self.cfg.folder_name = str(folder['name'])
        self.cfg.project_id = str(folder.get('project_id') or '')
        self.cfg.save()
        action = 'Created' if folder.get('created') else 'Reusing'
        self.service_tab.append_log({
            'time': '', 'tag': 'SERVICE',
            'message': f'{action} Frame.io folder "{folder["name"]}" ({folder["id"]})',
        })
        self.refresh_context()
        self._start_pipeline()

    def _auto_destination_failed(self, message: str) -> None:
        self._starting_auto = False
        self.service_tab.set_starting(False)
        self.service_tab.append_log({
            'time': '', 'tag': 'FAILED',
            'message': f'Automatic folder selection failed: {message}',
        })
        messagebox.showerror(
            'Destination',
            f'Could not choose a folder automatically:\n{message}\n\n'
            'Select a folder manually in Configuration.',
        )

    def _start_pipeline(self) -> None:
        try:
            self.cfg.ensure_runtime_dirs()
            self.service_tab.clear_items()
            self.pipeline = Pipeline(self.cfg, self.client, self._pipeline_event)
            self.pipeline.start()
        except Exception as exc:
            self.pipeline = None
            messagebox.showerror('Service', f'Could not start: {exc}')
            return
        self.service_tab.set_running(True)
        self.notebook.select(self.service_tab)
        self.open_display()
        self.refresh_context()

    def stop_service(self) -> None:
        if self.pipeline is not None:
            self.pipeline.stop()
            self.pipeline = None
        self.service_tab.set_running(False)
        self.refresh_context()

    def _pipeline_event(self, kind: str, payload) -> None:
        self.bridge.post(lambda: self._handle_event(kind, payload))

    def _handle_event(self, kind: str, payload) -> None:
        if kind == 'item':
            self.service_tab.upsert_item(payload)
        elif kind == 'log':
            self.service_tab.append_log(payload)
        elif kind == 'stats':
            self.service_tab.set_stats(payload)
        elif kind == 'qr':
            self.latest_qr = payload
            self.history_tab.refresh()
            if self.override_path is None:
                self._show_qr_payload(payload)
        elif kind == 'state':
            self.service_tab.set_running(payload == 'running')
            self.refresh_context()

    def refresh_context(self) -> None:
        authenticated = self.client.authenticated
        if authenticated and self.user_name:
            auth = f'Logged in as {self.user_name}'
        else:
            auth = 'Logged in' if authenticated else 'Not logged in'
        self.service_tab.set_authenticated(
            authenticated, pending=self._login_in_progress)
        if self.cfg.auto_destination:
            name = self.cfg.auto_folder_name
            if (self.cfg.folder_id and
                    self.cfg.folder_name.casefold() == name.casefold()):
                folder = f'Automatic — {self.cfg.folder_name} ({self.cfg.folder_id})'
            else:
                folder = f'Automatic — {name}'
        elif self.cfg.folder_id:
            folder = f'{self.cfg.folder_name or "(folder)"} — {self.cfg.folder_id}'
        else:
            folder = 'No destination folder selected'
        self.service_tab.set_context(auth, folder, str(self.cfg.watch_folder))
        self.service_tab.set_thumbnail(self.cfg.show_thumbnail)

    # -- display -----------------------------------------------------------
    def open_display(self) -> None:
        if self.display_window is None:
            self.display_window = DisplayWindow(self, self.cfg)
        self.display_window.set_message(self.cfg.display_message)
        self.display_window.set_show_thumbnail(self.cfg.show_thumbnail)
        self.display_window.set_background(self.cfg.background_image)
        if self.latest_qr and self.override_path is None:
            self._show_qr_payload(self.latest_qr)
        self.display_window.show()

    def _show_qr_payload(self, payload: dict) -> None:
        if self.display_window is None:
            self.open_display()
        assert self.display_window is not None
        self.display_window.show_qr(
            payload['path'], payload.get('id'), payload.get('video', ''),
            payload.get('thumb', ''))

    def show_selected(self, item: dict) -> None:
        self.override_path = item.get('qr_path') or None
        if self.override_path:
            if self.display_window is None:
                self.open_display()
            assert self.display_window is not None
            self.display_window.show_qr(
                item['qr_path'], item.get('qr_id'), item.get('file', ''),
                item.get('thumb_path', ''))

    def show_history_record(self, record) -> None:
        self.override_path = str(record.path)
        if self.display_window is None:
            self.open_display()
        assert self.display_window is not None
        thumb = record.path.with_suffix('.jpg')
        self.display_window.show_qr(
            str(record.path), record.qr_id, record.video,
            str(thumb) if thumb.exists() else '',
        )

    def show_latest(self) -> None:
        self.override_path = None
        if self.latest_qr:
            self._show_qr_payload(self.latest_qr)

    # -- settings ----------------------------------------------------------
    def destination_changed(self) -> None:
        self.refresh_context()
        self.service_tab.append_log({
            'time': '', 'tag': 'SETTINGS',
            'message': f'Destination folder set to {self.cfg.folder_name} ({self.cfg.folder_id})',
        })

    def toggle_thumbnail(self) -> None:
        enabled = bool(self.service_tab.thumb_var.get())
        self.cfg.data['display']['show_thumbnail'] = enabled
        self.cfg.save()
        if self.display_window is not None:
            self.display_window.set_show_thumbnail(enabled)

    def apply_settings(self) -> None:
        self.service_tab.set_thumbnail(self.cfg.show_thumbnail)
        if self.display_window is not None:
            self.display_window.set_message(self.cfg.display_message)
            self.display_window.set_show_thumbnail(self.cfg.show_thumbnail)
            self.display_window.set_background(self.cfg.background_image)
            self.display_window._place_on_monitor()
        self.refresh_context()
        if self.pipeline is not None:
            self.stop_service()
            self.service_tab.append_log({
                'time': '', 'tag': 'SETTINGS',
                'message': 'Settings saved. Service stopped; click Start service to apply.',
            })

    # -- shutdown ----------------------------------------------------------
    def close(self) -> None:
        try:
            self.stop_service()
        finally:
            self.destroy()


def main() -> None:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    app = UploaderApp()
    app.mainloop()
