"""Suggest Experiments dialog (Database browser).

Shows, per dataset, the proposed project / experiment ID / contrast / timepoint
from ``utils.experiment_suggest`` in an editable table. Nothing is saved until
the user ticks rows and clicks Apply; empty cells never overwrite existing values.
"""

import logging
from typing import Dict, List, Optional, Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox,
                             QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from utils.experiment_suggest import BASIS_EXISTING, apply_annotations, suggest_experiments

# (row key, header, editable)
COLUMNS = [
    ("alias", "Dataset", False),
    ("dataset_type", "Type", False),
    ("organism", "Organism", False),
    ("suggested_project", "Project", True),
    ("suggested_experiment_id", "Experiment ID", True),
    ("contrast_case", "Case", True),
    ("contrast_control", "Control", True),
    ("timepoint", "Timepoint", True),
    ("basis", "Based on", False),
]
_EDIT_KEYS = [key for key, _, editable in COLUMNS if editable]


class ExperimentSuggestDialog(QDialog):
    """Review and save suggested experiment annotations."""

    annotations_applied = pyqtSignal(list)   # changed dataset IDs

    def __init__(self, db_manager, dataset_ids: Optional[Sequence[str]] = None, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger(__name__)
        self.db_manager = db_manager
        self.setWindowTitle("Suggest Experiments")
        self.resize(1100, 600)

        rows = suggest_experiments(db_manager.get_all_metadata())
        if dataset_ids:
            wanted = set(dataset_ids)
            rows = [r for r in rows if r["dataset_id"] in wanted]
        self._rows: List[Dict[str, str]] = rows
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Results that share samples — the \"X vs Control\" comparisons of one study, their "
            "GO results, and its time-series / module result — form one <b>experiment</b>. "
            "Meta-analysis treats datasets with the same <b>Experiment ID</b> as one experiment. "
            "<br>Suggestions come from the project name, otherwise from the import batch "
            "(same import day and organism). Check them, edit any cell, and Apply the ticked rows. "
            "Empty cells never overwrite existing values.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = QTableWidget(len(self._rows), len(COLUMNS) + 1)
        self.table.setHorizontalHeaderLabels(["Apply"] + [h for _, h, _ in COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        for r, row in enumerate(self._rows):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            needs_change = any(
                (row.get(k) or "") != (self._current(row, k) or "") for k in _EDIT_KEYS)
            check.setCheckState(Qt.CheckState.Checked if needs_change
                                else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, check)
            for c, (key, _, editable) in enumerate(COLUMNS, start=1):
                item = QTableWidgetItem(str(row.get(key) or ""))
                if not editable:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                elif row.get(key) and row.get(key) != self._current(row, key):
                    item.setToolTip(f"Suggested (current: '{self._current(row, key) or ''}')")
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                self.table.setItem(r, c, item)
        # Every column can be dragged (like the Database Browser table): start
        # from content widths, cap very long ones, let the last column fill.
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        self.table.resizeColumnsToContents()
        for c in range(self.table.columnCount()):
            if self.table.columnWidth(c) > 320:
                self.table.setColumnWidth(c, 320)
        layout.addWidget(self.table)

        tools = QHBoxLayout()
        all_btn = QPushButton("Tick all")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton("Untick all")
        none_btn.clicked.connect(lambda: self._set_all(False))
        tools.addWidget(all_btn)
        tools.addWidget(none_btn)
        tools.addStretch()
        self.summary_label = QLabel(self._summary())
        tools.addWidget(self.summary_label)
        layout.addLayout(tools)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Apply).setText("Apply Ticked Rows")
        self.buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self._on_apply)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    @staticmethod
    def _current(row: Dict[str, str], key: str) -> str:
        """Current stored value behind an editable column."""
        if key == "suggested_project":
            return row.get("project_name", "")
        if key == "suggested_experiment_id":
            return row.get("experiment_id", "")
        if row.get("basis") == BASIS_EXISTING:
            return row.get(key, "")
        return ""   # contrast/timepoint: shown value may be a suggestion

    def _summary(self) -> str:
        experiments = {r["suggested_experiment_id"] for r in self._rows if r["suggested_experiment_id"]}
        return f"{len(self._rows)} datasets → {len(experiments)} experiments suggested"

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(state)

    def edited_rows(self, ticked_only: bool = True) -> List[Dict[str, str]]:
        out = []
        for r, base in enumerate(self._rows):
            if ticked_only and self.table.item(r, 0).checkState() != Qt.CheckState.Checked:
                continue
            row = {"dataset_id": base["dataset_id"]}
            for c, (key, _, editable) in enumerate(COLUMNS, start=1):
                if editable:
                    row[key] = self.table.item(r, c).text().strip()
            out.append(row)
        return out

    def _on_apply(self) -> None:
        rows = self.edited_rows()
        if not rows:
            QMessageBox.information(self, "Nothing to Apply", "Tick at least one row.")
            return
        changed = apply_annotations(self.db_manager.metadata_list, rows)
        if changed:
            self.db_manager._save_metadata()
        self.logger.info(f"Experiment annotations saved for {len(changed)} dataset(s)")
        QMessageBox.information(self, "Experiments Saved",
                                f"Updated {len(changed)} dataset(s).")
        self.annotations_applied.emit(changed)
        self.accept()
