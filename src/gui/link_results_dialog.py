"""Analysis → Link Results — line up results on one gene axis (roadmap P5).

Across-experiment results (Meta-analysis: Genes sheets) and within-experiment
results (Multi-Group: LRT / time-series padj, co-expression module) — plus DE
results — become one gene × result table. A condition such as
``meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"`` picks genes;
the selection opens as a "Linked: …" sheet that filters, exports and feeds
GO/KEGG enrichment like any other sheet.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from models.data_models import Dataset
from services.link_service import (
    LinkError, available_fields, default_label, is_time_series, layer_kind, link_datasets,
    module_column,
)

_INTRO = (
    "Puts results on <b>one gene axis</b>: across-experiment results "
    "(<i>Meta-analysis: Genes</i> sheets) next to within-experiment results "
    "(Multi-Group: LRT / time-series <i>padj</i>, co-expression <i>module</i>) and DE "
    "results. Columns are named <b>label.field</b>; write a condition to pick genes."
)
_EXAMPLE = 'e.g.  meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"'
_KIND_TEXT = {"meta": "Meta-analysis", "de": "DE"}
COL_USE, COL_LABEL, COL_KIND, COL_SOURCE, COL_EXPERIMENT = range(5)


def describe_kind(dataset: Dataset) -> str:
    kind = layer_kind(dataset)
    if kind == "within":
        if is_time_series(dataset):
            return "Within-experiment (time-series)"
        return "Within-experiment (module)" if module_column(dataset.dataframe) \
            else "Within-experiment (padj)"
    return _KIND_TEXT.get(kind or "", "?")


class LinkResultsDialog(QDialog):
    """``candidates``: (dataset, is_sheet) pairs that :func:`layer_kind` accepts."""

    def __init__(self, candidates: Sequence[Tuple[Dataset, bool]], parent=None,
                 preselect: Sequence[str] = ()):
        super().__init__(parent)
        self.setWindowTitle("Link Results (across × within experiments)")
        self.resize(760, 560)
        self._candidates = [(ds, sheet) for ds, sheet in candidates if layer_kind(ds)]
        self._build(set(preselect))
        self._refresh()

    # ── UI ───────────────────────────────────────────────────────────────
    def _build(self, preselect) -> None:
        root = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        box = QGroupBox("Results to link")
        bv = QVBoxLayout(box)
        self.table = QTableWidget(len(self._candidates), 5)
        self.table.setHorizontalHeaderLabels(["Use", "Label", "Kind", "Source", "Experiment"])
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        taken: List[str] = []
        for row, (ds, is_sheet) in enumerate(self._candidates):
            use = QTableWidgetItem()
            use.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            checked = ds.name in preselect or (not preselect and is_sheet)
            use.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.table.setItem(row, COL_USE, use)
            label = default_label(ds, taken)
            taken.append(label)
            self.table.setItem(row, COL_LABEL, QTableWidgetItem(label))
            for col, text in ((COL_KIND, describe_kind(ds)),
                              (COL_SOURCE, ds.name + ("  (sheet)" if is_sheet else "")),
                              (COL_EXPERIMENT, str((ds.metadata or {}).get("experiment_id") or "-"))):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        for col in range(5):
            self.table.setColumnWidth(col, min(self.table.columnWidth(col), 320))
        self.table.itemChanged.connect(lambda *_: self._refresh())
        bv.addWidget(self.table)
        root.addWidget(box, 1)

        cond = QGroupBox("Condition (optional — empty keeps every gene)")
        cv = QVBoxLayout(cond)
        row = QHBoxLayout()
        self.where_edit = QLineEdit()
        self.where_edit.setPlaceholderText(_EXAMPLE)
        self.where_edit.textChanged.connect(lambda *_: self._set_status("", ok=True))
        row.addWidget(self.where_edit, 1)
        self.insert_combo = QComboBox()
        self.insert_combo.setToolTip("Insert a column name at the cursor")
        self.insert_combo.activated.connect(self._insert_column)
        row.addWidget(self.insert_combo)
        cv.addLayout(row)
        help_text = QLabel(
            "Operators: == != < <= > >=, and / or / not, in [\"1\", \"3\"], "
            "is None (missing). Text values in quotes; modules compare as text.")
        help_text.setWordWrap(True)
        help_text.setStyleSheet("color: #666;")
        cv.addWidget(help_text)
        self.common_check = QCheckBox("Only genes present in every selected result")
        cv.addWidget(self.common_check)
        prow = QHBoxLayout()
        self.preview_btn = QPushButton("Check")
        self.preview_btn.clicked.connect(self.preview)
        prow.addWidget(self.preview_btn)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        prow.addWidget(self.status_label, 1)
        cv.addLayout(prow)
        root.addWidget(cond)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Link")
        self.buttons.accepted.connect(self._on_accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    # ── state ────────────────────────────────────────────────────────────
    def _rows(self) -> List[int]:
        return [r for r in range(self.table.rowCount())
                if self.table.item(r, COL_USE).checkState() == Qt.CheckState.Checked]

    def selected(self) -> List[Tuple[Dataset, str, bool]]:
        out = []
        for r in self._rows():
            ds, is_sheet = self._candidates[r]
            out.append((ds, self.table.item(r, COL_LABEL).text().strip(), is_sheet))
        return out

    def columns(self) -> List[str]:
        cols = []
        for ds, label, _ in self.selected():
            cols.extend(f"{label}.{f}" for f in available_fields(ds))
        return cols

    def params(self) -> Dict:
        return {
            "inputs": [{"source": ds.name, "label": label, "sheet": is_sheet}
                       for ds, label, is_sheet in self.selected()],
            "where": self.where_edit.text().strip(),
            "common_only": self.common_check.isChecked(),
        }

    def _refresh(self) -> None:
        self.insert_combo.blockSignals(True)
        self.insert_combo.clear()
        self.insert_combo.addItem("Insert column…")
        for col in self.columns():
            self.insert_combo.addItem(col)
        self.insert_combo.blockSignals(False)
        n = len(self._rows())
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(n >= 1)
        self.preview_btn.setEnabled(n >= 1)
        if not self._candidates:
            self._set_status("No linkable results are open: run a Meta-analysis, or load a "
                             "Multi-Group / DE dataset.", ok=False)
        else:
            self._set_status("", ok=True)

    def _insert_column(self, index: int) -> None:
        if index <= 0:
            return
        self.where_edit.insert(self.insert_combo.itemText(index))
        self.insert_combo.setCurrentIndex(0)
        self.where_edit.setFocus()

    def _set_status(self, text: str, ok: bool) -> None:
        self.status_label.setStyleSheet("" if ok else "color: #b00020;")
        self.status_label.setText(text)

    def run(self):
        """Link the selected results (raises LinkError)."""
        sel = self.selected()
        return link_datasets([ds for ds, _, _ in sel], [label for _, label, _ in sel],
                             where=self.where_edit.text().strip() or None,
                             common_only=self.common_check.isChecked())

    def preview(self) -> Optional[object]:
        try:
            result = self.run()
        except LinkError as exc:
            self._set_status(str(exc), ok=False)
            return None
        self._set_status(f"{result.n_selected:,} of {result.n_universe:,} genes. "
                         + " ".join(result.notices[:2]), ok=True)
        return result

    def _on_accept(self) -> None:
        if self.preview() is not None:
            self.accept()
