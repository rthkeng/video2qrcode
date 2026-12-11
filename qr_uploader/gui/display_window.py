"""Customer-facing QR window, intended for the second monitor.

Everything is drawn on one canvas so an optional background image fills the
screen behind the QR, thumbnail, and text.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps, ImageTk

from ..config import AppConfig

BG = '#000000'
FG = '#f5f5f5'
MUTED_TEXT = '#d4d4d4'
ACCENT = '#ffb020'
MESSAGE_MAX_PT = 60
MESSAGE_MIN_PT = 18
LAYOUT_MARGIN = 36
BACKGROUND_DIM = 0.35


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


def side_by_side_layout(width: int, height: int,
                        margin: int = LAYOUT_MARGIN) -> tuple[float, float, float, float]:
    """Return (qr_side, thumb_width, row_width, x0) for a 16:9 thumbnail."""
    usable_w = max(width - 2 * margin, 200)
    usable_h = max(height - 2 * margin, 200)
    gap = max(24.0, usable_w * 0.03)
    ratio = 16 / 9
    qr_side = min(float(usable_h), (usable_w - gap) / (1 + ratio))
    thumb_w = qr_side * ratio
    row_w = qr_side + gap + thumb_w
    x0 = (width - row_w) / 2
    return qr_side, thumb_w, row_w, x0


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
        self._background_source: Optional[Image.Image] = None
        self._bg_photo: Optional[ImageTk.PhotoImage] = None
        self._bg_key: Optional[tuple[int, int]] = None
        self._background_value = ''
        self._message_text = ''
        self._qr_id: Optional[int] = None
        self._video = ''
        self._fullscreen = bool(cfg.data['display'].get('fullscreen', False))
        self.show_thumbnails = bool(cfg.data['display'].get('show_thumbnail', False))
        self._visible = False

        self._id_font = tkfont.Font(family='Segoe UI', size=46, weight='bold')
        self._video_font = tkfont.Font(family='Segoe UI', size=18)
        self._message_font = tkfont.Font(family='Segoe UI', size=MESSAGE_MAX_PT)
        self._message_probe = tkfont.Font(family='Segoe UI', size=MESSAGE_MAX_PT)

        self.canvas = tk.Canvas(self.window, bg=BG, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _e: self._render())

        self.fullscreen_button = tk.Button(
            self.window, text='⛶', command=self.toggle_fullscreen,
            bg='#1b1b1b', fg=FG, activebackground='#333333', activeforeground=FG,
            relief='flat', bd=0, font=('Segoe UI Symbol', 20), cursor='hand2',
            padx=10, pady=2,
        )
        self.fullscreen_button.place(relx=1.0, y=10, x=-10, anchor='ne')
        self.fullscreen_button.lift()

        self.window.bind('<Escape>', lambda _e: self.set_fullscreen(False))
        self.window.bind('<F11>', lambda _e: self.toggle_fullscreen())
        self.set_background(cfg.background_image)
        self.set_message(cfg.display_message)
        self._place_on_monitor()

    # -- visibility --------------------------------------------------------
    def show(self) -> None:
        self._visible = True
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self._place_on_monitor()
        self.set_fullscreen(self._fullscreen)
        self._render()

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
        self._render()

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
        self._qr_id = qr_id
        self._video = video or Path(path).stem
        self._render()
        if not self._visible:
            self.show()

    def set_message(self, text: str) -> None:
        self._message_text = (text or '').strip()
        self._fit_message()
        self._render()

    def set_show_thumbnail(self, enabled: bool) -> None:
        self.show_thumbnails = bool(enabled)
        self._render()

    def set_background(self, value: str) -> None:
        self._background_value = (value or '').strip()
        self._background_source = None
        self._bg_photo = None
        self._bg_key = None
        if self._background_value:
            path = Path(self._background_value)
            if not path.is_absolute():
                path = self.cfg.resolve(self._background_value)
            try:
                with Image.open(path) as opened:
                    self._background_source = opened.convert('RGB')
            except (OSError, ValueError):
                self._background_source = None
        self._render()

    def _fit_message(self) -> None:
        if not self._message_text:
            return
        window_width = max(self.canvas.winfo_width(), self.window.winfo_width(), 800)
        available = max(window_width - 80, 400)
        measured = max(self._message_probe.measure(self._message_text), 1)
        size = MESSAGE_MAX_PT if measured <= available else max(
            MESSAGE_MIN_PT, int(MESSAGE_MAX_PT * available / measured))
        self._message_font.configure(size=size)

    def _render_background(self, width: int, height: int) -> Optional[ImageTk.PhotoImage]:
        if self._background_source is None or width <= 2 or height <= 2:
            return None
        if self._bg_photo is not None and self._bg_key == (width, height):
            return self._bg_photo
        fitted = ImageOps.fit(self._background_source, (width, height), Image.LANCZOS)
        shade = Image.new('RGB', (width, height), (0, 0, 0))
        blended = Image.blend(fitted, shade, BACKGROUND_DIM)
        self._bg_photo = ImageTk.PhotoImage(blended)
        self._bg_key = (width, height)
        return self._bg_photo

    def _render(self) -> None:
        self.canvas.delete('all')
        width = max(self.canvas.winfo_width(), 400)
        height = max(self.canvas.winfo_height(), 300)

        background = self._render_background(width, height)
        if background is not None:
            self.canvas.create_image(0, 0, anchor='nw', image=background)

        self._fit_message()
        message_top = height - 24
        if self._message_text:
            item = self.canvas.create_text(
                width / 2, height - 24, text=self._message_text,
                font=self._message_font, fill=MUTED_TEXT, anchor='s',
                justify='center', width=max(width - 80, 400),
            )
            bbox = self.canvas.bbox(item)
            if bbox:
                message_top = bbox[1]

        region_top = 96
        region_bottom = max(region_top + 160, message_top - 20)
        region_height = region_bottom - region_top
        center_y = region_top + region_height / 2

        if self._qr_id is not None:
            id_item = self.canvas.create_text(
                36, 22, text=f'#{self._qr_id}', anchor='nw',
                font=self._id_font, fill=ACCENT,
            )
            bbox = self.canvas.bbox(id_item)
            video_x = (bbox[2] + 20) if bbox else 240
            self.canvas.create_text(
                video_x, 34, text=self._video, anchor='nw',
                font=self._video_font, fill=FG,
            )

        if self._image is None:
            self.canvas.create_text(
                width / 2, center_y, text='Waiting for the first QR code…',
                fill='#8a8a8a', font=('Segoe UI', 24),
            )
            return

        if self.show_thumbnails and self._thumb_image is not None:
            qr_side, thumb_w, _row_w, x0 = side_by_side_layout(width, int(region_height))
            gap = max(24.0, (width - 2 * LAYOUT_MARGIN) * 0.03)
            qr_fit = ImageOps.contain(
                self._image, (int(qr_side), int(qr_side)), Image.LANCZOS)
            self._photo = ImageTk.PhotoImage(qr_fit)
            self.canvas.create_image(
                x0 + qr_side / 2, center_y, image=self._photo)
            thumb_fit = ImageOps.contain(
                self._thumb_image, (int(thumb_w), int(qr_side)), Image.LANCZOS)
            self._thumb_photo = ImageTk.PhotoImage(thumb_fit)
            self.canvas.create_image(
                x0 + qr_side + gap + thumb_w / 2, center_y, image=self._thumb_photo)
            return

        usable_w = max(width - 2 * LAYOUT_MARGIN, 200)
        usable_h = max(region_height - 20, 200)
        side = min(usable_w, usable_h)
        fitted = ImageOps.contain(self._image, (int(side), int(side)), Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(fitted)
        self.canvas.create_image(width / 2, center_y, image=self._photo)
