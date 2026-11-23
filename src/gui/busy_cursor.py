"""동기적으로 시간이 걸리는 호출 동안 모래시계 커서를 보여주는 공용 헬퍼.

해당 구간을 QThread로 옮기지 않는 이유는 대부분 그 안에서 QWidget/QDialog를
만들거나(예: 컬럼 매퍼) self.figure 같은 다이얼로그 상태를 직접 건드려서,
백그라운드 스레드로 옮기면 Qt 스레드 안전성 규칙을 깨거나 재진입 버그를
일으키기 쉽기 때문이다. 대신 커서로 "처리 중"임을 보여준다.
"""
from contextlib import contextmanager

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication


@contextmanager
def busy_cursor():
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    QApplication.processEvents()
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()
