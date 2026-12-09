"""Customer-facing QR window, intended for the second monitor."""
from __future__ import annotations

import ctypes
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps, ImageTk

from ..config import AppConfig

BG = '#000000'
FG = '#f5f5f5'
ACCENT = '#ffb020'


class _RECT(ctypes.Structure):
    _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG),
                ('right', wintypes.LONG), ('bottom', wintypes.LONG)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', _RECT),
                ('rcWork', _RECT), ('dwFlags', wintypes.DWORD),
                ('szDevice', wintypes.WCHAR * 32)]


def monitor_rects() -> list[tuple[int, int, int, int]]:
    """Return ``(left, top, width, height)`` for each monitor, if available."""
    rects: list[tuple[int, int, int, int]] = []
    if not hasattr(ctypes, 'windll'):
        return rects
    try:
        user32 = ctypes.windll.user32
        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(_RECT), wintypes.LPARAM,
        )

        def collect(hmonitor, _hdc, _rect, _data):
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                r = info.rcMonitor
                rects.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
            return 1

        user32.EnumDisplayMonitors(None, None, callback_type(collect), 0)
    except Exception:
        return []
    return rects


class DisplayWindow:
    def __init__(self, root: tk.Misc, cfg: AppConfig):
        self.root = root
        self.cfg = cfg
        self.window = tk.Toplevel(root)
        self.window.title('Customer QR display')
        self.window.configure(bg=BG)
        self.window.protocol('WM_DELETE_WINDOW', self.hide)
        self.window.withdraw()

        self._image: Optional[Image.Image] = None
        self._thumb_image: Optional[Image.Image] = None
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._thumb_photo: Optional[ImageTk.PhotoImage] = None
        self._fullscreen = bool(cfg.data['display'].get('fullscreen', False))
        self.show_thumbnails = bool(cfg.data['display'].get('show_thumbnail', False))
        self._visible = False

        self.header = tk.Frame(self.window, bg=BG)
        self.header.pack(fill='x', padx=24, pady=(18, 0))
        self.id_label = tk.Label(self.header, text='', bg=BG, fg=ACCENT,
                                 font=('Segoe UI', 46, 'bold'))
        self.id_label.pack(side='left')
        self.video_label = tk.Label(self.header, text='Waiting for upload…', bg=BG,
                                    fg=FG, font=('Segoe UI', 18))
        self.video_label.pack(side='left', padx=20)

        self.fullscreen_button = tk.Button(
            self.header, text='⛶', command=self.toggle_fullscreen,
            bg='#1b1b1b', fg=FG, activebackground='#333333', activeforeground=FG,
            relief='flat', bd=0, font=('Segoe UI Symbol', 20), cursor='hand2',
            padx=10, pady=2,
        )
        self.fullscreen_button.place(relx=1.0, rely=0.0, anchor='ne')

        self.canvas = tk.Canvas(self.window, bg=BG, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True, padx=24, pady=12)
        self.canvas.bind('<Configure>', lambda _e: self._render())

        self.message = tk.Label(self.window, text='', bg=BG, fg='#bdbdbd',
                                font=('Segoe UI', 20), wraplength=900)
        self.set_message(cfg.display_message)

        self.window.bind('<Escape>', lambda _e: self.set_fullscreen(False))
        self.window.bind('<F11>', lambda _e: self.toggle_fullscreen())
        self._place_on_monitor()

    # -- visibility --------------------------------------------------------
    def show(self) -> None:
        self._visible = True
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self._place_on_monitor()
        self.set_fullscreen(self._fullscreen)

    def hide(self) -> None:
        self._visible = False
        self.window.withdraw()

    @property
    def visible(self) -> bool:
        return self._visible

    # -- fullscreen / placement -------------------------------------------
    def toggle_fullscreen(self) -> None:
        self.set_fullscreen(not self._fullscreen)

    def set_fullscreen(self, enabled: bool) -> None:
        self._fullscreen = enabled
        try:
            self.window.attributes('-fullscreen', enabled)
        except tk.TclError:
            pass
        self.fullscreen_button.lift()

    def _place_on_monitor(self) -> None:
        rects = monitor_rects()
        index = self.cfg.display_monitor
        if not rects or index < 0 or index >= len(rects):
            if rects:
                index = 0
            else:
                self.window.geometry('960x720')
                return
        left, top, width, height = rects[index]
        self.window.geometry(f'{width}x{height}+{left}+{top}')

    # -- content -----------------------------------------------------------
    def show_qr(self, path: str, qr_id: Optional[int], video: str = '',
                thumb: str = '') -> None:
        try:
            self._image = Image.open(path)
        except (OSError, ValueError):
            return
        self._thumb_image = None
        thumb_path = Path(thumb) if thumb else Path(path).with_suffix('.jpg')
        if thumb_path.exists():
            try:
                self._thumb_image = Image.open(thumb_path)
            except (OSError, ValueError):
                self._thumb_image = None
        self.id_label.config(text=f'#{qr_id}' if qr_id is not None else '')
        self.video_label.config(text=video or Path(path).stem)
        self._render()
        if not self._visible:
            self.show()

    def set_message(self, text: str) -> None:
        text = (text or '').strip()
        self.message.config(text=text)
        if text:
            if not self.message.winfo_manager():
                self.message.pack(fill='x', padx=24, pady=(0, 24))
        else:
            self.message.pack_forget()

    def set_show_thumbnail(self, enabled: bool) -> None:
        self.show_thumbnails = bool(enabled)
        self._render()

    def _render(self) -> None:
        self.canvas.delete('all')
        width = max(self.canvas.winfo_width(), 400)
        height = max(self.canvas.winfo_height(), 300)
        if self._image is None:
            self.canvas.create_text(
                width // 2, height // 2,
                text='Waiting for the first QR code…', fill='#6b6b6b',
                font=('Segoe UI', 24),
            )
            return

        if self.show_thumbnails and self._thumb_image is not None:
            gap = 28
            usable = max(width - 20, 300)
            left_w = int((usable - gap) * 0.55)
            right_w = usable - gap - left_w
            qr_fit = ImageOps.contain(self._image, (left_w, height - 20), Image.LANCZOS)
            self._photo = ImageTk.PhotoImage(qr_fit)
            self.canvas.create_image(10 + left_w // 2, height // 2, image=self._photo)
            thumb_fit = ImageOps.contain(
                self._thumb_image, (right_w, int(height * 0.8)), Image.LANCZOS)
            self._thumb_photo = ImageTk.PhotoImage(thumb_fit)
            self.canvas.create_image(
                10 + left_w + gap + right_w // 2, height // 2,
                image=self._thumb_photo,
            )
            return

        fitted = ImageOps.contain(self._image, (width - 20, height - 20), Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(fitted)
        self.canvas.create_image(width // 2, height // 2, image=self._photo)
