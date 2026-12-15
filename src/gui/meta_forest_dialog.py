"""Forest plot of one gene on a Meta-analysis: Genes sheet.

Each dataset's log2FC with its 95% CI (from lfcSE) next to the pooled
random-effects estimate, so it shows whether the experiments agree or one of
them drives the result. The renderer is src/plots/meta_forest.py (shared with
the figure bundle).
"""
import logging

import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QCompleter, QFormLayout, QGroupBox, QLabel, QMessageBox, QSpinBox,
    QVBoxLayout,
)

from gui.base_plot_dialog import BasePlotDialog
from utils.export_paths import remembered_save_path


def not_combined_datasets(recipe) -> list:
    """Datasets that shared an experiment and were not the comparison combined
    for it, from a meta recipe's ``experiments`` ([{datasets, used}])."""
    out = []
    for exp in (recipe or {}).get("experiments") or []:
        used = exp.get("used")
        out += [str(n) for n in exp.get("datasets") or [] if n != used]
    return out


class MetaForestDialog(BasePlotDialog):
    """Per-dataset log2FC ± 95% CI and the pooled estimate for one gene."""

    def __init__(self, df: pd.DataFrame, parent=None, gene: str = "", not_combined=None):
        self.logger = logging.getLogger(__name__)
        self.df = df.copy()
        self._not_combined = list(not_combined or [])
        self._rows = None
        self._start_gene = str(gene or "")
        super().__init__("Forest Plot (Meta-analysis)", parent, figsize=(8, 5.5))
        self._update_plot()

    # ── Controls ──────────────────────────────────────────────────────────

    def _gene_names(self) -> list:
        """Genes ordered by meta_fdr_stouffer (most significant first)."""
        d = self.df
        if "meta_fdr_stouffer" in d.columns:
            d = d.sort_values("meta_fdr_stouffer", kind="stable")
        col = "symbol" if "symbol" in d.columns else "gene_id"
        if col not in d.columns:
            return []
        names = d[col].dropna().astype(str)
        return list(dict.fromkeys(n for n in names if n.strip()))

    def _setup_controls(self, layout: QVBoxLayout):
        group = QGroupBox("Gene")
        form = QFormLayout()
        self.gene_combo = QComboBox()
        self.gene_combo.setEditable(True)
        self.gene_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.gene_combo.setMaxVisibleItems(20)
        self.gene_combo.addItems(self._gene_names())
        completer = QCompleter(self.gene_combo.model(), self.gene_combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.gene_combo.setCompleter(completer)
        if self._start_gene:
            i = self.gene_combo.findText(self._start_gene, Qt.MatchFlag.MatchFixedString)
            if i >= 0:
                self.gene_combo.setCurrentIndex(i)
            else:
                self.gene_combo.setEditText(self._start_gene)
        # redraw when the text names a listed gene, or when typing is finished
        self.gene_combo.currentTextChanged.connect(self._on_gene_text)
        self.gene_combo.lineEdit().editingFinished.connect(self._update_plot)
        form.addRow("Gene", self.gene_combo)
        hint = QLabel("Listed by meta Stouffer FDR, most significant first; type to search.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #666;")
        form.addRow(hint)
        self.label_size_spin = QSpinBox()
        self.label_size_spin.setRange(6, 20)
        self.label_size_spin.setValue(9)
        self.label_size_spin.valueChanged.connect(self._update_plot)
        form.addRow("Label font size", self.label_size_spin)
        group.setLayout(form)
        layout.addWidget(group)

    def _on_gene_text(self, text: str):
        if self.gene_combo.findText(text.strip(), Qt.MatchFlag.MatchFixedString) >= 0:
            self._update_plot()

    def _extra_buttons(self) -> list:
        return [("Export Data", self._export_data)]

    # ── Plot ──────────────────────────────────────────────────────────────

    def _plot_params(self) -> dict:
        return {
            "gene": self.gene_combo.currentText().strip(),
            "not_combined": list(self._not_combined),
            "label_size": self.label_size_spin.value(),
        }

    def _do_plot(self):
        from plots.meta_forest import render_meta_forest
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        self._rows, _ = render_meta_forest(ax, self.df, self._plot_params())
        try:
            self.figure.tight_layout(rect=(0, 0, 0.80, 1))
        except Exception:
            pass
        self.canvas.draw()

    def get_bundle_context(self) -> dict:
        gene = self._plot_params()["gene"] or "gene"
        return {
            "figure": self.figure,
            "dataframe": self.df,
            "plot_params": self._plot_params(),
            "dataset_name": "meta_forest",
            "plot_type": "meta_forest",
            "figure_title": f"Forest Plot: {gene}",
            "figure_slug": "meta_forest",
            "source_stem": "meta_forest",
            "notes": "Generated from cmg-seqviewer Meta-analysis forest plot",
        }

    # ── Export ────────────────────────────────────────────────────────────

    def _export_data(self):
        if not self._rows:
            QMessageBox.warning(self, "No Data", "There is no plotted data to export.")
            return
        gene = self._plot_params()["gene"] or "gene"
        path, _ = remembered_save_path(
            self, "Export Forest Plot Data", f"meta_forest_{gene}.csv",
            "CSV (*.csv);;TSV (*.tsv);;Excel (*.xlsx)")
        if not path:
            return
        out = pd.DataFrame(self._rows)
        try:
            if path.endswith(".xlsx"):
                out.to_excel(path, index=False)
            elif path.endswith(".tsv"):
                out.to_csv(path, sep="\t", index=False)
            else:
                out.to_csv(path, index=False)
            QMessageBox.information(self, "Exported", f"Saved to:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export:\n{e}")
