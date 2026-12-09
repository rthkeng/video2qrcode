"""Dark ttk theme for the admin UI (mirrors the old web palette)."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = '#0b1220'
SURFACE = '#111827'
SURFACE_ALT = '#1f2937'
BORDER = '#334155'
TEXT = '#e5e7eb'
MUTED = '#94a3b8'
ACCENT = '#3b82f6'
ACCENT_HOVER = '#2563eb'
SELECT = '#1d4ed8'
DISABLED = '#475569'


def ui_scale(root: tk.Misc) -> float:
    """Pixels per logical pixel (1.0 at 96 DPI)."""
    try:
        return max(1.0, float(root.tk.call('tk', 'scaling')) / (96 / 72.0))
    except (tk.TclError, ValueError):
        return 1.0


def apply_dark_theme(root: tk.Misc) -> None:
    root.configure(bg=BG)
    try:
        root.option_add('*Background', BG)
        root.option_add('*Foreground', TEXT)
    except tk.TclError:
        pass

    for name, size, weight in (
        ('TkDefaultFont', 12, 'normal'),
        ('TkTextFont', 12, 'normal'),
        ('TkMenuFont', 12, 'normal'),
        ('TkHeadingFont', 12, 'bold'),
    ):
        try:
            tkfont.nametofont(name).configure(family='Segoe UI', size=size, weight=weight)
        except tk.TclError:
            pass

    scale = ui_scale(root)
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except tk.TclError:
        pass

    style.configure(
        '.',
        background=BG,
        foreground=TEXT,
        fieldbackground=SURFACE,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        focuscolor=ACCENT,
        font=('Segoe UI', 12),
    )
    style.configure('TFrame', background=BG)
    style.configure('TLabel', background=BG, foreground=TEXT)
    style.configure('TLabelframe', background=BG, bordercolor=BORDER, borderwidth=1)
    style.configure('TLabelframe.Label', background=BG, foreground=MUTED,
                    font=('Segoe UI', 10, 'bold'))
    style.configure('TButton', background=SURFACE_ALT, foreground=TEXT,
                    bordercolor=BORDER, padding=(14, 7), relief='flat')
    style.map(
        'TButton',
        background=[('pressed', ACCENT), ('active', ACCENT_HOVER),
                    ('disabled', SURFACE)],
        foreground=[('disabled', DISABLED)],
    )
    style.configure('TNotebook', background=BG, borderwidth=0, tabmargins=(0, 6, 0, 0))
    style.configure('TNotebook.Tab', background=SURFACE, foreground=MUTED,
                    padding=(20, 10), font=('Segoe UI', 12))
    style.map(
        'TNotebook.Tab',
        background=[('selected', SURFACE_ALT)],
        foreground=[('selected', TEXT)],
    )
    style.configure('TEntry', fieldbackground=SURFACE, foreground=TEXT,
                    insertcolor=TEXT, bordercolor=BORDER, padding=6)
    style.map('TEntry', fieldbackground=[('disabled', SURFACE_ALT)],
              foreground=[('disabled', MUTED)])
    style.configure('TSpinbox', fieldbackground=SURFACE, foreground=TEXT,
                    arrowcolor=MUTED, bordercolor=BORDER, padding=5)
    style.configure('TCheckbutton', background=BG, foreground=TEXT,
                    indicatorbackground=SURFACE, indicatorforeground=ACCENT,
                    indicatorcolor=ACCENT)
    style.map(
        'TCheckbutton',
        background=[('active', BG)],
        foreground=[('disabled', DISABLED)],
        indicatorbackground=[('selected', ACCENT), ('active', SURFACE_ALT)],
    )
    style.configure('TRadiobutton', background=BG, foreground=TEXT,
                    indicatorbackground=SURFACE, indicatorforeground=ACCENT,
                    indicatorcolor=ACCENT)
    style.map(
        'TRadiobutton',
        background=[('active', BG)],
        indicatorbackground=[('selected', ACCENT), ('active', SURFACE_ALT)],
    )
    style.configure('Treeview', background=SURFACE, fieldbackground=SURFACE,
                    foreground=TEXT, bordercolor=BORDER, rowheight=int(32 * scale),
                    font=('Segoe UI', 12))
    style.configure('Treeview.Heading', background=SURFACE_ALT, foreground=TEXT,
                    relief='flat', padding=(9, 8), font=('Segoe UI', 12, 'bold'))
    style.map(
        'Treeview',
        background=[('selected', SELECT)],
        foreground=[('selected', '#ffffff')],
    )
    style.map('Treeview.Heading', background=[('active', BORDER)])
    style.configure('TScrollbar', background=SURFACE_ALT, troughcolor=BG,
                    bordercolor=BG, arrowcolor=MUTED, gripcount=0)
    style.map('TScrollbar', background=[('active', BORDER)])
    style.configure('TSeparator', background=BORDER)
    style.configure('TProgressbar', background=ACCENT, troughcolor=SURFACE)
