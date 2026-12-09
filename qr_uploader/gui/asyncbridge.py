"""Small bridge between background asyncio work and the Tk main loop."""
from __future__ import annotations

import asyncio
import queue
import threading
import tkinter as tk
from typing import Any, Callable, Optional


class AsyncBridge:
    def __init__(self, root: tk.Misc, poll_ms: int = 40):
        self.root = root
        self.poll_ms = poll_ms
        self._queue: 'queue.Queue[Callable[[], None]]' = queue.Queue()
        self.root.after(self.poll_ms, self._drain)

    def post(self, callback: Callable[[], None]) -> None:
        """Run ``callback`` on the Tk thread."""
        self._queue.put(callback)

    def submit(self, factory: Callable[[], Any],
               on_ok: Optional[Callable[[Any], None]] = None,
               on_err: Optional[Callable[[str], None]] = None) -> None:
        """Run ``asyncio.run(factory())`` in a daemon thread."""

        def runner() -> None:
            try:
                result = asyncio.run(factory())
            except Exception as exc:  # surfaced to the UI
                if on_err is not None:
                    self._queue.put(lambda: on_err(str(exc)))
            else:
                if on_ok is not None:
                    self._queue.put(lambda: on_ok(result))

        threading.Thread(target=runner, daemon=True).start()

    def _drain(self) -> None:
        while True:
            try:
                callback = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception:
                pass
        self.root.after(self.poll_ms, self._drain)
