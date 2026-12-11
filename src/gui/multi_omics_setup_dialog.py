"""
Integrate RNA + ATAC — setup step.

Analysis → Integrate RNA + ATAC... opens this dialog (it used to be the
"RNA+ATAC" tab of the Filter panel). It picks what the join needs — the RNA-seq
(DE) and ATAC-seq datasets and the integration method — and then the
RNA + ATAC Integration Workbench opens, where the significance cutoffs are set
with a live quadrant-plot preview and the result is applied as a new sheet.
"""

from typing import Dict, Iterable, Optional

from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QLabel,
    QSizePolicy, QSpinBox, QVBoxLayout,
)

from gui.ui_theme import CAPTION_PT
from models.data_models import DatasetType

NEAREST_GENE, PROMOTER_ONLY = "nearest_gene", "promoter_only"


class MultiOmicsSetupDialog(QDialog):
    """Choose the RNA-seq / ATAC-seq datasets and the integration method."""

    def __init__(self, datasets: Dict[str, object], parent=None,
                 preselect: Iterable[str] = (), method: str = NEAREST_GENE,
                 tss_window: int = 2000):
        super().__init__(parent)
        self.setWindowTitle("Integrate RNA + ATAC")
        self.setMinimumWidth(460)
        self._datasets = dict(datasets)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Join a DE (RNA-seq) result with an ATAC-seq result by gene. "
            "Significance cutoffs are set in the next step, with a live preview.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        dataset_group = QGroupBox("Datasets")
        form = QFormLayout(dataset_group)
        self.rna_combo = QComboBox()
        self.atac_combo = QComboBox()
        for combo in (self.rna_combo, self.atac_combo):
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            combo.currentIndexChanged.connect(self._update_state)
        form.addRow("RNA-seq (DE):", self.rna_combo)
        form.addRow("ATAC-seq:", self.atac_combo)
        layout.addWidget(dataset_group)

        method_group = QGroupBox("Integration Method")
        method_form = QFormLayout(method_group)
        self.method_combo = QComboBox()
        self.method_combo.addItem("Nearest Gene", NEAREST_GENE)
        self.method_combo.addItem("Promoter Only (TSS window)", PROMOTER_ONLY)
        method_form.addRow("Method:", self.method_combo)
        self.tss_spin = QSpinBox()
        self.tss_spin.setRange(100, 100_000)
        self.tss_spin.setValue(int(tss_window))
        self.tss_spin.setSuffix(" bp")
        method_form.addRow("TSS window (±):", self.tss_spin)
        self.method_combo.currentIndexChanged.connect(self._on_method_changed)
        layout.addWidget(method_group)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(f"color:#b26a00; font-size:{CAPTION_PT}pt;")
        layout.addWidget(self.status_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Open Workbench…")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._fill(preselect)
        idx = self.method_combo.findData(method)
        self.method_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._on_method_changed()
        self._update_state()

    # ------------------------------------------------------------------ setup
    def _fill(self, preselect: Iterable[str]) -> None:
        rna = [n for n, d in self._datasets.items()
               if getattr(d, "dataset_type", None) == DatasetType.DIFFERENTIAL_EXPRESSION]
        atac = [n for n, d in self._datasets.items()
                if getattr(d, "dataset_type", None) == DatasetType.ATAC_SEQ]
        self._has_atac = bool(atac)
        if not atac:   # no dataset typed ATAC-seq: let the user pick any (as before)
            atac = [n for n in self._datasets if n not in rna] or list(self._datasets)
        self.rna_combo.addItems(rna)
        self.atac_combo.addItems(atac)
        wanted = list(preselect or ())
        for combo, names in ((self.rna_combo, rna), (self.atac_combo, atac)):
            for name in wanted:
                if name in names and not (combo is self.atac_combo
                                          and name == self.rna_combo.currentText()):
                    combo.setCurrentText(name)
                    break
        # never start with the same dataset on both sides (possible in the fallback list)
        if self.atac_combo.currentText() == self.rna_combo.currentText():
            for name in atac:
                if name != self.rna_combo.currentText():
                    self.atac_combo.setCurrentText(name)
                    break

    def _on_method_changed(self, *_):
        self.tss_spin.setEnabled(self.method_combo.currentData() == PROMOTER_ONLY)

    def _problem(self) -> Optional[str]:
        if self.rna_combo.count() == 0:
            return "Load a DE (RNA-seq) dataset first."
        if self.atac_combo.count() == 0:
            return "Load an ATAC-seq dataset first."
        if self.rna_combo.currentText() == self.atac_combo.currentText():
            return "Choose two different datasets."
        return None

    def _update_state(self, *_):
        problem = self._problem()
        hint = problem or ("" if self._has_atac else
                           "No dataset is typed ATAC-seq; the list shows the other datasets.")
        self.status_label.setText(hint)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(problem is None)

    # ----------------------------------------------------------------- result
    def params(self) -> dict:
        return {"rna_name": self.rna_combo.currentText(),
                "atac_name": self.atac_combo.currentText(),
                "method": self.method_combo.currentData(),
                "tss_window": int(self.tss_spin.value())}
