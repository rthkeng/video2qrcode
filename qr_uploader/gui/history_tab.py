"""History of every QR code found under the qr_codes folder."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Optional

from PIL import Image, ImageOps, ImageTk

from ..qr import QrRecord, scan_qr_files
from .theme import BG, MUTED, SURFACE, ui_scale


class HistoryTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.records: dict[str, QrRecord] = {}
        self._preview_photo: Optional[ImageTk.PhotoImage] = None

        bar = ttk.Frame(self)
        bar.pack(fill='x', pady=(0, 8))
        self.count_var = tk.StringVar(value='No QR codes yet')
        ttk.Label(bar, textvariable=self.count_var).pack(side='left')
        ttk.Button(bar, text='Refresh', command=self.refresh).pack(side='right')
        ttk.Button(bar, text='Back to latest', command=self.back_to_latest).pack(
            side='right', padx=6)
        ttk.Button(bar, text='Show selected QR', command=self.show_selected).pack(
            side='right', padx=6)

        body = ttk.Frame(self)
        body.pack(fill='both', expand=True)
        scale = ui_scale(self)

        # Pack the fixed-width preview pane first so the expanding table cannot
        # claim its space and clip the image on the right.
        preview = ttk.LabelFrame(body, text='Preview', padding=8)
        preview.pack(side='right', fill='y', padx=(10, 0))
        self._preview_size = (int(360 * scale), int(203 * scale))
        self.preview_caption = tk.StringVar(value='Select a row to preview')
        ttk.Label(preview, textvariable=self.preview_caption,
                  wraplength=int(340 * scale)).pack(anchor='w', pady=(0, 6))
        holder = tk.Frame(preview, width=self._preview_size[0],
                          height=self._preview_size[1], bg=SURFACE)
        holder.pack(anchor='center')
        holder.pack_propagate(False)
        self.preview_image = tk.Label(holder, text='No preview', bg=SURFACE, fg=MUTED)
        self.preview_image.place(relx=0.5, rely=0.5, anchor='center')

        table_frame = ttk.Frame(body)
        table_frame.pack(side='left', fill='both', expand=True)
        columns = ('qr', 'when', 'video', 'folder')
        self.table = ttk.Treeview(table_frame, columns=columns, show='headings', height=16)
        headings = {
            'qr': ('QR', 90), 'when': ('Date / time', 220),
            'video': ('Video', 380), 'folder': ('Folder', 140),
        }
        for column, (text, width) in headings.items():
            self.table.heading(column, text=text)
            self.table.column(column, width=int(width * scale), anchor='w')
        scroll = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.table.bind('<Double-1>', lambda _e: self.show_selected())
        self.table.bind('<<TreeviewSelect>>', lambda _e: self._update_preview())

    def refresh(self) -> None:
        for iid in self.table.get_children(''):
            self.table.delete(iid)
        self.records.clear()
        self._set_preview(None)
        records = scan_qr_files(self.app.cfg.qr_root)
        for index, record in enumerate(records):
            iid = str(index)
            self.records[iid] = record
            self.table.insert('', 'end', iid=iid, values=(
                record.label,
                record.when_text,
                record.video,
                record.path.parent.name,
            ))
        self.count_var.set(
            f'{len(records)} QR code(s) in {self.app.cfg.qr_root}' if records
            else f'No QR codes yet in {self.app.cfg.qr_root}'
        )

    def _selected_record(self) -> Optional[QrRecord]:
        selection = self.table.selection()
        if not selection:
            return None
        return self.records.get(selection[0])

    def _update_preview(self) -> None:
        self._set_preview(self._selected_record())

    def _set_preview(self, record: Optional[QrRecord]) -> None:
        if record is None:
            self._preview_photo = None
            self.preview_image.configure(image='', text='No preview')
            self.preview_caption.set('Select a row to preview')
            return
        self.preview_caption.set(f'{record.label}  {record.video}\n{record.when_text}')
        thumb_path = record.path.with_suffix('.jpg')
        if not thumb_path.exists():
            self._preview_photo = None
            self.preview_image.configure(image='', text='No thumbnail')
            return
        try:
            with Image.open(thumb_path) as opened:
                image = opened.convert('RGB')
        except (OSError, ValueError):
            self._preview_photo = None
            self.preview_image.configure(image='', text='Thumbnail unreadable')
            return
        fitted = ImageOps.contain(image, self._preview_size, Image.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(fitted)
        self.preview_image.configure(image=self._preview_photo, text='')

    def show_selected(self) -> None:
        record = self._selected_record()
        if record is not None:
            self.app.show_history_record(record)

    def back_to_latest(self) -> None:
        self.app.show_latest()
        children = self.table.get_children('')
        if not children:
            return
        latest = children[0]
        self.table.selection_set(latest)
        self.table.focus(latest)
        self.table.see(latest)
        self._update_preview()
