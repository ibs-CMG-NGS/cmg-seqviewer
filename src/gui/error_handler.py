"""Global handler for unexpected errors.

Without it, an exception that escapes a Qt slot (a menu action, a button, a
paint event …) makes PyQt6 call qFatal(), and the whole app ends with
"Aborted (core dumped)" — the user loses unsaved work because of one failed
action. ``install_error_handler`` replaces ``sys.excepthook`` and
``threading.excepthook`` so that such an error is

1. written to the log (terminal, Log panel and the log file) with its traceback,
2. shown once in an "Unexpected error" dialog (traceback under *Show Details*),
3. and the app keeps running.

Errors from worker threads are logged in that thread and the dialog is shown on
the GUI thread. The same error repeating (e.g. on every repaint) or errors that
arrive while the dialog is open are logged but not shown again.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
import traceback
from typing import Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox

_log = logging.getLogger("unhandled")

#: the same error (type + place) is shown again only after this many seconds
REPEAT_SECONDS = 10.0


def _log_file() -> Optional[str]:
    """Path of the session's log file (core.logger.setup_logger), if any."""
    for handler in logging.getLogger().handlers:
        name = getattr(handler, "baseFilename", None)
        if name:
            return name
    return None


def _where(tb) -> str:
    """'function (file.py:line)' of the innermost frame."""
    frames = traceback.extract_tb(tb) if tb is not None else []
    if not frames:
        return ""
    last = frames[-1]
    return f"{last.name} ({os.path.basename(last.filename)}:{last.lineno})"


class ErrorReporter(QObject):
    """Logs unhandled exceptions and shows them in a dialog on the GUI thread."""

    _show = pyqtSignal(str, str, str)   # summary, where, details

    def __init__(self, parent: Optional[QObject] = None, *, repeat_seconds: float = REPEAT_SECONDS):
        super().__init__(parent)
        # queued: the dialog opens after the failing call has unwound, on the GUI thread
        self._show.connect(self._on_show, Qt.ConnectionType.QueuedConnection)
        self._lock = threading.Lock()
        self._last_shown: dict = {}
        self._repeat = repeat_seconds
        self._showing = False
        self.suppressed = 0
        self._previous = None

    # ------------------------------------------------------------------ hooks
    def handle(self, exc_type, exc, tb, thread_name: Optional[str] = None) -> None:
        """sys.excepthook-compatible entry point (also used for threads)."""
        try:
            if issubclass(exc_type, KeyboardInterrupt):
                _log.info("Interrupted (Ctrl+C) — exiting.")
                app = QApplication.instance()
                if app is not None:
                    app.exit(130)
                else:
                    sys.__excepthook__(exc_type, exc, tb)
                return
            details = "".join(traceback.format_exception(exc_type, exc, tb))
            where = _where(tb)
            origin = f" in thread '{thread_name}'" if thread_name else ""
            _log.error("Unhandled exception%s at %s\n%s", origin, where or "?", details.rstrip())
            summary = f"{exc_type.__name__}: {exc}" if str(exc) else exc_type.__name__
            if self._should_show((exc_type.__name__, where)):
                self._show.emit(summary, where, details)
        except Exception:   # never let the hook itself fail (e.g. during shutdown)
            if sys.__stderr__ is not None:
                sys.__excepthook__(exc_type, exc, tb)

    def handle_thread(self, args) -> None:
        """threading.excepthook-compatible entry point."""
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread is not None else None
        self.handle(args.exc_type, args.exc_value, args.exc_traceback, thread_name=name)

    def _should_show(self, key) -> bool:
        now = time.monotonic()
        with self._lock:
            last = self._last_shown.get(key)
            if self._showing or (last is not None and now - last < self._repeat):
                self.suppressed += 1
                return False
            self._last_shown[key] = now
            return True

    # ----------------------------------------------------------------- dialog
    def _on_show(self, summary: str, where: str, details: str) -> None:
        self._showing = True
        try:
            # a failed action may have left the busy (wait) cursor on
            while QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
            self._present(summary, where, details)
        finally:
            self._showing = False

    def _present(self, summary: str, where: str, details: str) -> None:
        box = QMessageBox(QApplication.activeWindow())
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Unexpected error")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"An unexpected error occurred:\n{summary}")
        info = ("The app is still running, but the last action may not have finished. "
                "If results look wrong, save your project and restart the app.")
        log_file = _log_file()
        if log_file:
            info += f"\n\nDetails were written to the log file:\n{log_file}"
        box.setInformativeText(info)
        box.setDetailedText(f"Where: {where}\n\n{details}" if where else details)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    # ---------------------------------------------------------- install/remove
    def install(self) -> "ErrorReporter":
        self._previous = (sys.excepthook, threading.excepthook)
        sys.excepthook = self.handle
        threading.excepthook = self.handle_thread
        return self

    def uninstall(self) -> None:
        if self._previous is not None:
            sys.excepthook, threading.excepthook = self._previous
            self._previous = None


def install_error_handler(app: Optional[QApplication] = None) -> ErrorReporter:
    """Install the global handler (call once, after QApplication is created)."""
    return ErrorReporter(app or QApplication.instance()).install()
