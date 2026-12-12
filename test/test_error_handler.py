"""Global error handler (gui/error_handler.py).

PyQt6 ends the whole process when an exception escapes a slot; the handler logs
it, shows one "Unexpected error" dialog on the GUI thread and keeps the app alive.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from gui import error_handler
from gui.error_handler import ErrorReporter

SRC = Path(__file__).resolve().parents[1] / "src"

_SCRIPT = textwrap.dedent("""
    import sys, threading
    sys.path.insert(0, {src!r})
    from PyQt6.QtWidgets import QApplication, QPushButton
    from gui.error_handler import ErrorReporter, install_error_handler

    def present(self, summary, where, details):
        main = threading.current_thread() is threading.main_thread()
        print("DIALOG", summary, "|", where, "| gui-thread" if main else "| WRONG THREAD", flush=True)
    ErrorReporter._present = present

    app = QApplication([])
    if {install}:
        install_error_handler(app)

    def broken_action():
        raise ValueError("boom from a slot")
    button = QPushButton("x")
    button.clicked.connect(broken_action)
    button.click()
    app.processEvents()

    def broken_worker():
        raise RuntimeError("boom from a thread")
    worker = threading.Thread(target=broken_worker, name="worker-1")
    worker.start(); worker.join()
    app.processEvents()
    print("ALIVE", flush=True)
""")


def _run(install: bool):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    code = _SCRIPT.format(src=str(SRC), install=install)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=env, timeout=120)


def test_without_handler_a_failing_slot_aborts_the_process():
    proc = _run(install=False)       # PyQt6 default: qFatal → SIGABRT ("Aborted")
    assert proc.returncode != 0 and "ALIVE" not in proc.stdout
    if sys.platform != "win32":
        # on Windows the aborted process leaves nothing in the captured stderr
        # (seen on the v1.6.0 release build); the process still ends
        assert "ValueError: boom from a slot" in proc.stderr


def test_with_handler_the_app_survives_slot_and_thread_errors():
    proc = _run(install=True)
    assert proc.returncode == 0, proc.stderr[-2000:]
    out = proc.stdout
    assert "DIALOG ValueError: boom from a slot | broken_action (<string>:" in out
    assert "DIALOG RuntimeError: boom from a thread | broken_worker (<string>:" in out
    assert "WRONG THREAD" not in out
    assert out.rstrip().endswith("ALIVE")
    # logged with the traceback (no logging config here → Python's last-resort stderr)
    assert "Unhandled exception at broken_action" in proc.stderr
    assert "Unhandled exception in thread 'worker-1' at broken_worker" in proc.stderr


# ───────────────────────────────────────────────────────────── in-process

def _exc_info(message="bad", exc_type=ValueError):
    try:
        raise exc_type(message)
    except BaseException:
        return sys.exc_info()


@pytest.fixture
def reporter(qtbot, monkeypatch):
    shown = []
    rep = ErrorReporter()
    monkeypatch.setattr(rep, "_present", lambda s, w, d: shown.append((s, w, d)))
    rep.shown = shown
    return rep


def test_logs_traceback_and_shows_once_per_repeat_window(qtbot, reporter, caplog):
    caplog.set_level(logging.ERROR, logger="unhandled")
    reporter.handle(*_exc_info("first"))
    reporter.handle(*_exc_info("again, same place"))
    qtbot.waitUntil(lambda: len(reporter.shown) == 1)
    QApplication.processEvents()
    assert len(reporter.shown) == 1 and reporter.suppressed == 1
    summary, where, details = reporter.shown[0]
    assert summary == "ValueError: first" and where.startswith("_exc_info (test_error_handler.py:")
    assert "Traceback" in details and "raise exc_type(message)" in details
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 2 and "Traceback" in errors[0].getMessage()
    # a different error is shown
    reporter.handle(*_exc_info("other", KeyError))
    qtbot.waitUntil(lambda: len(reporter.shown) == 2)


def test_errors_while_the_dialog_is_open_are_not_stacked(qtbot, reporter):
    def present(s, w, d):
        reporter.shown.append(s)
        reporter.handle(*_exc_info("during dialog", KeyError))   # e.g. a repaint error
    reporter._present = present
    reporter.handle(*_exc_info("first"))
    qtbot.waitUntil(lambda: len(reporter.shown) == 1)
    QApplication.processEvents()
    assert reporter.shown == ["ValueError: first"] and reporter.suppressed == 1


def test_dialog_restores_a_stuck_busy_cursor(qtbot, reporter):
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    reporter.handle(*_exc_info())
    qtbot.waitUntil(lambda: len(reporter.shown) == 1)
    assert QApplication.overrideCursor() is None


def test_ctrl_c_exits_the_event_loop(reporter, monkeypatch):
    codes = []
    monkeypatch.setattr(QApplication.instance(), "exit", codes.append)
    reporter.handle(*_exc_info(exc_type=KeyboardInterrupt))
    assert codes == [130] and reporter.shown == []


def test_install_and_uninstall_replace_and_restore_hooks(qtbot):
    before = (sys.excepthook, threading.excepthook)
    rep = ErrorReporter().install()
    try:
        assert sys.excepthook == rep.handle and threading.excepthook == rep.handle_thread
    finally:
        rep.uninstall()
    assert (sys.excepthook, threading.excepthook) == before


def test_real_dialog_text_and_log_path(qtbot, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    seen = {}

    def fake_exec(box):
        seen.update(text=box.text(), info=box.informativeText(), details=box.detailedText(),
                    title=box.windowTitle())
        return 0
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(error_handler, "_log_file", lambda: "/tmp/logs/rna_seq_x.log")
    rep = ErrorReporter()
    rep.handle(*_exc_info("cannot open"))
    qtbot.waitUntil(lambda: bool(seen))
    assert seen["title"] == "Unexpected error"
    assert seen["text"] == "An unexpected error occurred:\nValueError: cannot open"
    assert "still running" in seen["info"] and "/tmp/logs/rna_seq_x.log" in seen["info"]
    assert seen["details"].startswith("Where: _exc_info (test_error_handler.py:")
