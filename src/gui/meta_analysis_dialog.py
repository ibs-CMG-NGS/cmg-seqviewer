"""Analysis → Meta-analysis (across experiments) — settings dialog.

Meta-analysis is kept apart from Compare on purpose (roadmap §2.5): Compare
merges any selected datasets into one table (per-dataset log2FC/padj or
FE/FDR, Status, Found_in) and never computes combined statistics; this dialog
combines evidence across *experiments*. The shared-control guess
(``shared_control_groups``: experiment_id, else a name guess) only informs the user here — it never changes what
is computed.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
    QRadioButton, QStackedWidget, QVBoxLayout, QWidget,
)

from models.data_models import Dataset, DatasetType
from services.meta_analysis_service import shared_control_groups

GENES, TERMS = "genes", "terms"
_LEVEL_TYPES = {GENES: DatasetType.DIFFERENTIAL_EXPRESSION, TERMS: DatasetType.GO_ANALYSIS}

_INTRO = (
    "Combines evidence for each gene or GO/KEGG term across <b>different experiments</b> "
    "(studies, models, cohorts, species): Fisher, Stouffer and random-effects.<br>"
    "Comparisons that share one control group are <b>one experiment</b>: combining them "
    "understates p. To put those side by side, use <b>Compare</b> (merged table); for "
    "statistics within one experiment, use its time-series or co-expression module result."
)


class MetaAnalysisDialog(QDialog):
    def __init__(self, datasets: Dict[str, Dataset], parent=None,
                 log2fc_min: float = 1.0, adj_pvalue_max: float = 0.05):
        super().__init__(parent)
        self.setWindowTitle("Meta-analysis (across experiments)")
        self.resize(640, 640)
        self._datasets = dict(datasets)
        self._build(log2fc_min, adj_pvalue_max)
        self._on_level_changed()

    # ── UI ───────────────────────────────────────────────────────────────
    def _build(self, log2fc_min: float, adj_pvalue_max: float) -> None:
        root = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        level_box = QGroupBox("Level")
        lv = QHBoxLayout(level_box)
        self.genes_radio = QRadioButton("Genes (DE datasets)")
        self.terms_radio = QRadioButton("GO/KEGG terms (GO datasets)")
        self.genes_radio.setChecked(True)
        self._level_group = QButtonGroup(self)
        for b in (self.genes_radio, self.terms_radio):
            self._level_group.addButton(b)
            lv.addWidget(b)
            b.toggled.connect(self._on_level_changed)
        root.addWidget(level_box)

        ds_box = QGroupBox("Datasets (one per experiment)")
        dv = QVBoxLayout(ds_box)
        self.dataset_list = QListWidget()
        self.dataset_list.itemChanged.connect(self._update_state)
        dv.addWidget(self.dataset_list)
        self.experiment_label = QLabel("")
        self.experiment_label.setWordWrap(True)
        self.experiment_label.setTextFormat(Qt.TextFormat.RichText)
        dv.addWidget(self.experiment_label)
        root.addWidget(ds_box)

        self.options = QStackedWidget()
        self.options.addWidget(self._gene_options(log2fc_min, adj_pvalue_max))
        self.options.addWidget(self._term_options())
        root.addWidget(self.options)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Run Meta-analysis")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    def _gene_options(self, log2fc_min: float, adj_pvalue_max: float) -> QWidget:
        box = QGroupBox("Gene options")
        form = QFormLayout(box)
        self.log2fc_spin = QDoubleSpinBox()
        self.log2fc_spin.setRange(0.0, 20.0)
        self.log2fc_spin.setDecimals(2)
        self.log2fc_spin.setSingleStep(0.1)
        self.log2fc_spin.setValue(log2fc_min)
        form.addRow("Genes enter the table if |log2FC| ≥", self.log2fc_spin)
        self.padj_spin = QDoubleSpinBox()
        self.padj_spin.setRange(0.0, 1.0)
        self.padj_spin.setDecimals(4)
        self.padj_spin.setSingleStep(0.01)
        self.padj_spin.setValue(adj_pvalue_max)
        form.addRow("… and padj ≤ (in any dataset)", self.padj_spin)
        self.common_only_check = QCheckBox("Only genes passing in every dataset (intersection)")
        form.addRow(self.common_only_check)
        self.cross_species_check = QCheckBox("Cross-species harmonization (→ human orthologs)")
        form.addRow(self.cross_species_check)
        note = QLabel("Meta statistics use each dataset's full table, not only the genes "
                      "that passed the cutoffs.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #666;")
        form.addRow(note)
        return box

    def _term_options(self) -> QWidget:
        box = QGroupBox("GO/KEGG term options")
        form = QFormLayout(box)
        self.term_ids_edit = QPlainTextEdit()
        self.term_ids_edit.setPlaceholderText(
            "Optional — term IDs, one per line or comma-separated\n"
            "(e.g. GO:0006955, hsa04110). Leave empty to use every term\n"
            "significant in at least one dataset.")
        self.term_ids_edit.setMaximumHeight(90)
        form.addRow("Term IDs", self.term_ids_edit)
        self.term_fdr_spin = QDoubleSpinBox()
        self.term_fdr_spin.setRange(0.0, 1.0)
        self.term_fdr_spin.setDecimals(4)
        self.term_fdr_spin.setSingleStep(0.01)
        self.term_fdr_spin.setValue(0.05)
        form.addRow("If empty: terms with FDR ≤", self.term_fdr_spin)
        return box

    # ── behaviour ────────────────────────────────────────────────────────
    def level(self) -> str:
        return TERMS if self.terms_radio.isChecked() else GENES

    def _on_level_changed(self) -> None:
        level = self.level()
        self.options.setCurrentIndex(0 if level == GENES else 1)
        wanted = _LEVEL_TYPES[level]
        self.dataset_list.blockSignals(True)
        self.dataset_list.clear()
        for name, ds in self._datasets.items():
            if ds.dataset_type != wanted or ds.dataframe is None:
                continue
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.dataset_list.addItem(item)
        self.dataset_list.blockSignals(False)
        self._update_state()

    def selected_names(self) -> List[str]:
        return [self.dataset_list.item(i).text() for i in range(self.dataset_list.count())
                if self.dataset_list.item(i).checkState() == Qt.CheckState.Checked]

    def set_checked(self, names: List[str]) -> None:
        """Check the given datasets (used by tests and callers that preselect)."""
        for i in range(self.dataset_list.count()):
            item = self.dataset_list.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.text() in names
                               else Qt.CheckState.Unchecked)

    def experiment_groups(self) -> List[dict]:
        return shared_control_groups([self._datasets[n] for n in self.selected_names()])

    @staticmethod
    def _group_label(group: dict) -> str:
        if group["basis"] == "experiment_id":
            return f"experiment <b>{group['experiment_id']}</b>"
        return f"{group['organism']} / {group['control']} <i>(guessed from names)</i>"

    def _update_state(self) -> None:
        names = self.selected_names()
        groups = self.experiment_groups()
        if self.dataset_list.count() == 0:
            kind = "DE" if self.level() == GENES else "GO/KEGG"
            text = f"<i>No {kind} datasets are loaded.</i>"
        elif len(names) < 2:
            text = "<i>Select 2 or more datasets from different experiments.</i>"
        elif groups:
            rows = "".join(
                f"<li>{self._group_label(g)}: {', '.join(g['datasets'])}</li>" for g in groups)
            confirmed = all(g["basis"] == "experiment_id" for g in groups)
            head = ("⚠ Same experiment." if confirmed else "⚠ Possible shared control.")
            text = (f"<span style='color:#b35900'><b>{head}</b> These datasets share control "
                    f"samples:</span><ul>{rows}</ul>Their combined p-values will be "
                    "underestimated. Keep one per experiment, or use Compare for a merged "
                    "table.")
        else:
            selected = [self._datasets[n] for n in names]
            known = sum(1 for d in selected if (d.metadata or {}).get("experiment_id"))
            how = ("from their experiment IDs" if known == len(selected) else
                   "guessed from organism and control label" if known == 0 else
                   "from experiment IDs where set, otherwise guessed from names")
            text = ("<span style='color:#2e7d32'>✓ The selected datasets come from different "
                    f"experiments ({how}).</span>")
        self.experiment_label.setText(text)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(len(names) >= 2)

    def term_ids(self) -> Optional[List[str]]:
        raw = self.term_ids_edit.toPlainText().replace(",", "\n").split("\n")
        ids = [t.strip() for t in raw if t.strip()]
        return ids or None

    def params(self) -> dict:
        """Settings for MainWindow._run_meta_analysis (also stored as the replay recipe)."""
        if self.level() == GENES:
            return {"level": GENES,
                    "log2fc_min": self.log2fc_spin.value(),
                    "adj_pvalue_max": self.padj_spin.value(),
                    "common_only": self.common_only_check.isChecked(),
                    "cross_species": self.cross_species_check.isChecked()}
        return {"level": TERMS, "term_ids": self.term_ids(),
                "term_fdr_max": self.term_fdr_spin.value()}
