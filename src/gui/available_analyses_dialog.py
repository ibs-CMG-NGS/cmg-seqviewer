"""Help → Available Analyses: every analysis, whether the loaded data allows it, and why not.

The table is services.capabilities' judgement of the open tab and the loaded
datasets: the same one that enables the menus.
"""
from __future__ import annotations

from typing import Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox,
                             QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
                             QVBoxLayout)

from services.capabilities import LIMITED, READY, UNAVAILABLE, Capability

_STATE_TEXT = {READY: "✓ Available", LIMITED: "⚠ Limited", UNAVAILABLE: "✗ Not available"}
_STATE_COLOR = {READY: "#1b7f3b", LIMITED: "#a66300", UNAVAILABLE: "#9e9e9e"}


class AvailableAnalysesDialog(QDialog):
    COLUMNS = ("Analysis", "State", "What is missing", "Needs", "Menu")

    def __init__(self, caps: Sequence[Capability], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Available Analyses")
        self.resize(1100, 640)
        self._caps = list(caps)
        layout = QVBoxLayout(self)
        n_ready = sum(c.state == READY for c in self._caps)
        n_limited = sum(c.state == LIMITED for c in self._caps)
        self.summary_label = QLabel(
            f"With the loaded data and the open tab: {n_ready} available, "
            f"{n_limited} limited, {len(self._caps) - n_ready - n_limited} not available. "
            "Analyses marked 'open tab' depend on the tab you have open.")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)
        self.unavailable_check = QCheckBox("Show analyses that are not available")
        self.unavailable_check.setChecked(True)
        self.unavailable_check.toggled.connect(self._fill)
        layout.addWidget(self.unavailable_check)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        for col in range(len(self.COLUMNS)):       # the text columns share the width and wrap
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents if col < 2
                                        else QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._fill()

    def _fill(self):
        show_all = self.unavailable_check.isChecked()
        caps = [c for c in self._caps if show_all or c.state != UNAVAILABLE]
        self.table.setRowCount(len(caps))
        for row, cap in enumerate(caps):
            scope = " (open tab)" if cap.scope == "tab" else ""
            values = (cap.title + scope, _STATE_TEXT[cap.state], " ".join(cap.reasons),
                      cap.needs, cap.menu)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 1:
                    item.setForeground(QColor(_STATE_COLOR[cap.state]))
                item.setToolTip(value)
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents()
