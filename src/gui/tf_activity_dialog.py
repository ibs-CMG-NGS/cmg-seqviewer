"""TF activity × expression: the setup dialog and the scatter plot of its sheet.

The numbers come from services.tf_integration (as in the CLI and MCP); the renderer is
src/plots/tf_activity.py (shared with the figure bundle).
"""
import logging
from typing import Dict, Iterable, Optional

import pandas as pd
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                             QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from gui.base_plot_dialog import BasePlotDialog
from gui.ui_theme import CAPTION_PT
from models.data_models import DatasetType as T
from utils.export_paths import remembered_save_path

NONE = "(none)"
#: key, label, dataset type, tooltip
SOURCES = (
    ("chromvar", "chromVAR:", T.CHROMVAR_DIFF_TF,
     "Does the accessibility of all peaks with the TF's motif change?"),
    ("motif_up", "Motifs in opened peaks:", T.MOTIF_ENRICHMENT,
     "HOMER or AME result for the peaks that open."),
    ("motif_down", "Motifs in closed peaks:", T.MOTIF_ENRICHMENT,
     "HOMER or AME result for the peaks that close."),
    ("footprint", "Footprints:", T.TF_FOOTPRINT, "TOBIAS BINDetect result."),
    ("atac", "ATAC-seq (for target genes):", T.ATAC_SEQ,
     "With a motif site table below: do genes near changed peaks with the motif change more?"),
)


class TFSetupDialog(QDialog):
    """Choose the RNA result, the TF results and the cutoffs."""

    def __init__(self, datasets: Dict[str, object], parent=None, preselect: Iterable[str] = (),
                 defaults: Optional[dict] = None):
        super().__init__(parent)
        self.setWindowTitle("TF Activity × Expression")
        self.setMinimumWidth(560)
        defaults = defaults or {}
        layout = QVBoxLayout(self)
        intro = QLabel("Which transcription factors may drive the change? Puts the activity of "
                       "each TF (from ATAC-seq) next to the expression of its gene. "
                       "One TF result is enough; more give more evidence.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        group = QGroupBox("Results of the same comparison")
        form = QFormLayout(group)
        self.combos: Dict[str, QComboBox] = {}
        for key, label, kind, tip in (("rna", "RNA-seq (DE):", T.DIFFERENTIAL_EXPRESSION,
                                       "Changes in expression, all tested genes."), *SOURCES):
            combo = QComboBox()
            names = [n for n, d in datasets.items() if getattr(d, "dataset_type", None) == kind]
            combo.addItems(names if key == "rna" else [NONE, *names])
            wanted = defaults.get(key) or next((n for n in preselect if n in names), None)
            if wanted in names:
                combo.setCurrentText(wanted)
            elif key == "chromvar" and len(names) == 1:
                combo.setCurrentText(names[0])
            combo.setToolTip(tip)
            combo.currentIndexChanged.connect(self._update_state)
            self.combos[key] = combo
            form.addRow(label, combo)
        row = QHBoxLayout()
        self.sites_edit = QLineEdit(defaults.get("sites") or "")
        self.sites_edit.setPlaceholderText("optional: one row per peak and motif (peak_id, motif_id)")
        self.sites_edit.textChanged.connect(self._update_state)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.sites_edit)
        row.addWidget(browse)
        form.addRow("Motif site table:", row)
        layout.addWidget(group)

        cut = QGroupBox("Cutoffs")
        cut_form = QFormLayout(cut)
        self.spins: Dict[str, QDoubleSpinBox] = {}
        for key, label, value, top, decimals, tip in (
                ("rna_padj", "Expression padj ≤", .05, 1, 3, ""),
                ("rna_lfc", "Expression |log2FC| ≥", .5, 20, 2,
                 "Lower than usual for DEGs: TFs act at small expression changes."),
                ("min_base_mean", "Expressed if mean expression ≥", 10, 1e6, 1,
                 "A TF below this is called \"Not expressed\"."),
                ("activity_padj", "Activity padj ≤", .05, 1, 3, "For chromVAR and motif enrichment."),
                ("atac_padj", "Changed peak padj ≤", .05, 1, 3, "For the target genes."),
                ("atac_lfc", "Changed peak |log2FC| ≥", 1, 20, 2, "For the target genes."),
                ("site_top_percent", "Best sites of each motif, %", 10, 100, 0,
                 "Weak motif matches are everywhere. Only the best-scoring share is used.")):
            spin = QDoubleSpinBox()
            spin.setRange(0, top)
            spin.setDecimals(decimals)
            spin.setSingleStep(10 ** -decimals * (1 if decimals else 5))
            spin.setValue(defaults.get(key, value))
            spin.setToolTip(tip)
            self.spins[key] = spin
            cut_form.addRow(label, spin)
        layout.addWidget(cut)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color:#b26a00; font-size:{CAPTION_PT}pt;")
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Run")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._update_state()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Motif Site Table", "",
            "Motif sites (*.parquet *.csv *.tsv *.txt);;All Files (*)")
        if path:
            self.sites_edit.setText(path)

    def _update_state(self, *_):
        chosen = {k: c.currentText() for k, c in self.combos.items() if c.currentText() not in ("", NONE)}
        sites = self.sites_edit.text().strip()
        problem = ""
        if "rna" not in chosen:
            problem = "Load a DE (RNA-seq) result first."
        elif sites and "atac" not in chosen:
            problem = "The motif site table needs the ATAC-seq result it belongs to."
        elif not ({"chromvar", "motif_up", "motif_down", "footprint"} & set(chosen)) and not sites:
            problem = "Choose at least one TF result."
        elif chosen.get("motif_up") and chosen.get("motif_up") == chosen.get("motif_down"):
            problem = "Opened and closed peaks need two different motif results."
        hint = problem or ("Target genes are tested only with a motif site table."
                           if "atac" in chosen and not sites else "")
        self.status.setText(hint)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not problem)

    def params(self) -> dict:
        out = {k: (None if c.currentText() in ("", NONE) else c.currentText())
               for k, c in self.combos.items()}
        out["sites"] = self.sites_edit.text().strip() or None
        out.update({k: s.value() for k, s in self.spins.items()})
        return out


_X_LABELS = {"chromvar_delta": "chromVAR", "_motif": "Motif enrichment",
             "footprint_change": "Footprint", "opened_target_effect": "Target genes, opened peaks",
             "closed_target_effect": "Target genes, closed peaks"}


class TFActivityDialog(BasePlotDialog):
    """Scatter plot of a TF sheet: activity against expression."""

    def __init__(self, df: pd.DataFrame, title: str = "", parent=None):
        self.logger = logging.getLogger(__name__)
        self.df = df.copy()
        self._title = title or "TF activity and expression"
        self._plotted, self._annot = None, None
        super().__init__("TF Activity × Expression", parent, figsize=(9, 7))
        self.canvas.mpl_connect("motion_notify_event", self._on_hover)
        self._update_plot()

    def _setup_controls(self, layout: QVBoxLayout):
        counts = self.df["tf_call"].value_counts()
        text = QLabel("\n".join(f"{n:,}  {call}" for call, n in counts.items()))
        box = QGroupBox(f"{len(self.df):,} TFs")
        QVBoxLayout(box).addWidget(text)
        layout.addWidget(box)
        group = QGroupBox("Plot")
        form = QFormLayout(group)
        self.x_combo = QComboBox()
        for column, label in _X_LABELS.items():
            has = (column in self.df and self.df[column].notna().any()) if column != "_motif" else any(
                c in self.df and self.df[c].notna().any() for c in ("motif_up_q", "motif_down_q"))
            if has:
                self.x_combo.addItem(label, column)
        self.x_combo.currentIndexChanged.connect(self._update_plot)
        form.addRow("Activity from", self.x_combo)
        self.title_edit = QLineEdit(self._title)
        self.title_edit.editingFinished.connect(self._update_plot)
        form.addRow("Title", self.title_edit)
        self.top_spin = QSpinBox()
        self.top_spin.setRange(0, 200)
        self.top_spin.setValue(15)
        self.top_spin.valueChanged.connect(self._update_plot)
        form.addRow("Label top N", self.top_spin)
        self.size_spin = QSpinBox()
        self.size_spin.setRange(6, 20)
        self.size_spin.setValue(9)
        self.size_spin.valueChanged.connect(self._update_plot)
        form.addRow("Label font size", self.size_spin)
        self.not_expressed_check = QCheckBox("Show TFs that are not expressed")
        self.not_expressed_check.setChecked(True)
        self.not_expressed_check.toggled.connect(self._update_plot)
        form.addRow(self.not_expressed_check)
        layout.addWidget(group)

    def _extra_buttons(self) -> list:
        return [("Export Data", self._export_data)]

    def _plot_params(self) -> dict:
        return {"x_col": self.x_combo.currentData(), "title": self.title_edit.text(),
                "top_n": self.top_spin.value(), "label_size": self.size_spin.value(),
                "show_not_expressed": self.not_expressed_check.isChecked()}

    def _do_plot(self):
        from plots.tf_activity import render_tf_activity
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        self._plotted, _ = render_tf_activity(ax, self.df, self._plot_params())
        self._annot = ax.annotate("", (0, 0), xytext=(12, 12), textcoords="offset points",
                                  bbox=dict(boxstyle="round", fc="#FFFDE7", ec="#888888"),
                                  fontsize=8, visible=False, zorder=10)
        self._annot.set_in_layout(False)
        self.figure.set_layout_engine("tight")
        self.canvas.draw()

    def _on_hover(self, event):
        d = self._plotted
        if self._annot is None or d is None or not len(d) or event.inaxes is not self._annot.axes:
            return
        xy = event.inaxes.transData.transform(d[["_x", "_y"]].to_numpy())
        dist = ((xy - [event.x, event.y]) ** 2).sum(axis=1)
        i = int(dist.argmin())
        near = dist[i] < 100
        if near:
            r = d.iloc[i]
            lines = [f"{r['tf']}  ({r['family']})" if r["family"] else str(r["tf"]), str(r["tf_call"]),
                     f"motif {r['motif']}, evidence {r['n_evidence']}",
                     f"expression log2FC {r['rna_log2fc']:.2f}, mean {r['rna_base_mean']:.0f}"]
            self._annot.set_text("\n".join(lines))
            self._annot.xy = (r["_x"], r["_y"])
        if near or self._annot.get_visible():
            self._annot.set_visible(near)
            self.canvas.draw_idle()

    def get_bundle_context(self) -> dict:
        return {"figure": self.figure, "dataframe": self.df, "plot_params": self._plot_params(),
                "dataset_name": "tf_activity", "plot_type": "tf_activity",
                "figure_title": self.title_edit.text(), "figure_slug": "tf_activity",
                "source_stem": "tf_activity",
                "notes": "Generated from cmg-seqviewer TF Activity × Expression"}

    def _export_data(self):
        path, _ = remembered_save_path(self, "Export TF Table", "tf_activity.xlsx",
                                       "Excel (*.xlsx);;CSV (*.csv);;TSV (*.tsv)")
        if not path:
            return
        try:
            if path.endswith(".xlsx"):
                self.df.to_excel(path, index=False)
            else:
                self.df.to_csv(path, sep="\t" if path.endswith(".tsv") else ",", index=False)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export failed", str(exc))
