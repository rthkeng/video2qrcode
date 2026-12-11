"""Admin console tab: service state, upload queue, log."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .theme import ui_scale

STATUS_COLORS = {
    'ready': '#4ade80',
    'failed': '#f87171',
    'uploading': '#60a5fa',
    'processing': '#60a5fa',
    'queued': '#fbbf24',
    'stabilizing': '#fbbf24',
    'cancelled': '#94a3b8',
}


class ServiceTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.items: dict[str, dict] = {}

        context = ttk.LabelFrame(self, text='Service', padding=10)
        context.pack(fill='x')
        self.auth_var = tk.StringVar(value='Not logged in')
        self.folder_var = tk.StringVar(value='No destination folder selected')
        self.watch_var = tk.StringVar(value='')
        for row, (label, var) in enumerate((
            ('Login', self.auth_var),
            ('Frame.io folder', self.folder_var),
            ('Watch folder', self.watch_var),
        )):
            ttk.Label(context, text=label, width=14).grid(row=row, column=0, sticky='w', pady=2)
            ttk.Label(context, textvariable=var).grid(row=row, column=1, sticky='w', pady=2)

        buttons = ttk.Frame(context)
        buttons.grid(row=0, column=2, rowspan=3, sticky='e', padx=(20, 0))
        self.start_button = ttk.Button(buttons, text='Start service', command=app.start_service)
        self.start_button.pack(side='left', padx=4)
        self.login_button = ttk.Button(buttons, text='Log in with Frame.io',
                                       command=app.login_from_admin)
        self.login_button.pack(side='left', padx=4)
        self.stop_button = ttk.Button(buttons, text='Stop', command=app.stop_service,
                                      state='disabled')
        self.stop_button.pack(side='left', padx=4)
        ttk.Button(buttons, text='Customer display', command=app.open_display).pack(
            side='left', padx=4)

        self.stats_var = tk.StringVar(value='Ready')
        ttk.Label(self, textvariable=self.stats_var).pack(anchor='w', pady=(10, 4))

        self.thumb_var = tk.BooleanVar(value=app.cfg.show_thumbnail)

        table_frame = ttk.Frame(self)
        table_frame.pack(fill='both', expand=True)
        columns = ('time', 'file', 'size', 'status', 'qr', 'detail')
        self.table = ttk.Treeview(table_frame, columns=columns, show='headings', height=10)
        scale = ui_scale(self)
        headings = {
            'time': ('Time', 80), 'file': ('File', 300), 'size': ('Size', 110),
            'status': ('Status', 130), 'qr': ('QR', 85), 'detail': ('Detail', 480),
        }
        for column, (text, width) in headings.items():
            self.table.heading(column, text=text)
            self.table.column(column, width=int(width * scale), anchor='w')
        scroll = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.table.bind('<Double-1>', lambda _e: self._show_selected())

        controls = ttk.Frame(self)
        controls.pack(fill='x', pady=6)
        ttk.Button(controls, text='Show selected QR', command=self._show_selected).pack(side='left')
        ttk.Button(controls, text='Back to latest', command=app.show_latest).pack(side='left', padx=6)
        ttk.Checkbutton(controls, text='Show video thumbnail', variable=self.thumb_var,
                        command=app.toggle_thumbnail).pack(side='left', padx=(18, 0))

        log_frame = ttk.LabelFrame(self, text='Activity', padding=6)
        log_frame.pack(fill='both', expand=True)
        self.log = tk.Text(log_frame, height=7, wrap='word', state='disabled',
                           background='#0f172a', foreground='#d6d6d6',
                           insertbackground='#e5e7eb', selectbackground='#1d4ed8',
                           relief='flat', font=('Segoe UI', 12), padx=9, pady=7)
        log_scroll = ttk.Scrollbar(log_frame, orient='vertical', command=self.log.yview)
        self.log.configure(yscrollcommand=log_scroll.set)
        self.log.pack(side='left', fill='both', expand=True)
        log_scroll.pack(side='right', fill='y')
        self.log.tag_configure('FAILED', foreground='#f87171')
        self.log.tag_configure('SUCCESS', foreground='#4ade80')
        self.log.tag_configure('WATCHER', foreground='#93c5fd')
        self.log.tag_configure('SERVICE', foreground='#fbbf24')
        self.log.tag_configure('SETTINGS', foreground='#fbbf24')

    # -- context -----------------------------------------------------------
    def set_context(self, auth: str, folder: str, watch: str) -> None:
        self.auth_var.set(auth)
        self.folder_var.set(folder)
        self.watch_var.set(watch)

    def set_thumbnail(self, enabled: bool) -> None:
        self.thumb_var.set(bool(enabled))

    def set_authenticated(self, authenticated: bool, pending: bool = False) -> None:
        if authenticated:
            self.login_button.configure(state='disabled', text='Logged in')
        elif pending:
            self.login_button.configure(state='disabled', text='Logging in…')
        else:
            self.login_button.configure(state='normal', text='Log in with Frame.io')

    def set_starting(self, starting: bool) -> None:
        self.start_button.configure(state='disabled' if starting else 'normal')

    def set_running(self, running: bool) -> None:
        self.start_button.configure(state='disabled' if running else 'normal')
        self.stop_button.configure(state='normal' if running else 'disabled')

    def set_stats(self, stats: dict) -> None:
        self.stats_var.set(
            f"Processed {stats.get('processed', 0)}   Failed {stats.get('failed', 0)}   "
            f"Active {stats.get('active', 0)}"
        )

    # -- table -------------------------------------------------------------
    def clear_items(self) -> None:
        for iid in self.table.get_children(''):
            self.table.delete(iid)
        self.items.clear()

    def upsert_item(self, item: dict) -> None:
        key = item['key']
        self.items[key] = item
        values = (
            item.get('added_at', ''),
            item.get('file', ''),
            item.get('size', ''),
            item.get('status', ''),
            f"#{item['qr_id']}" if item.get('qr_id') else '',
            item.get('message', '') if item.get('status') != 'uploading'
            else f"Uploading {item.get('progress', 0)}%",
        )
        if self.table.exists(key):
            self.table.item(key, values=values, tags=(item.get('status', ''),))
        else:
            self.table.insert('', 0, iid=key, values=values, tags=(item.get('status', ''),))
        for status, color in STATUS_COLORS.items():
            self.table.tag_configure(status, foreground=color)

    def _show_selected(self) -> None:
        selection = self.table.selection()
        if not selection:
            return
        item = self.items.get(selection[0])
        if item and item.get('qr_path'):
            self.app.show_selected(item)

    # -- log ---------------------------------------------------------------
    def append_log(self, entry: dict) -> None:
        self.log.configure(state='normal')
        tag = entry.get('tag', 'INFO')
        line = f"[{entry.get('time', '')}] {entry.get('message', '')}\n"
        self.log.insert('end', line, (tag,))
        self.log.see('end')
        self.log.configure(state='disabled')
