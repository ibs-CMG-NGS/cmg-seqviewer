"""DA–DEG association of an RNA + ATAC integration sheet: is the overlap more than chance?

The numbers come from services.da_deg_association (as in the CLI and MCP); the renderer
is src/plots/da_deg_association.py (shared with the figure bundle).
"""
import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QFormLayout, QGroupBox, QLabel, QLineEdit, QMessageBox,
                             QSpinBox, QVBoxLayout)

from gui.base_plot_dialog import BasePlotDialog
from gui.ui_theme import CAPTION_PT
from utils.export_paths import remembered_save_path


def _p(value) -> str:
    return f"{value:.2g}" if value == value else "not computed"


def summary_text(result) -> str:
    """The result in sentences (left panel)."""
    s, any_, d = result.settings, result.section("association").iloc[0], result.direction
    lines = [f"Background: {s['background_genes']:,} tested genes with a tested peak "
             f"({s['degs']:,} DEGs, {s['genes_with_da_peak']:,} with a DA peak)."]
    if any_["pct_deg_with_da_peak"] == any_["pct_deg_with_da_peak"]:
        lines.append(f"{any_['pct_deg_with_da_peak']:.0f}% of DEGs have a DA peak, against "
                     f"{any_['pct_other_with_da_peak']:.0f}% of the other genes.")
    if any_["adjusted_odds_ratio"] == any_["adjusted_odds_ratio"]:
        lines.append(f"Adjusted odds ratio {any_['adjusted_odds_ratio']:.2f} "
                     f"(p = {_p(any_['adjusted_pvalue'])}).")
    if d["genes"]:
        lines.append(f"Direction: {d['agreement_pct']:.0f}% of the {d['genes']:,} genes "
                     f"significant in both agree; {d['expected_agreement_pct']:.0f}% expected "
                     f"by chance (p = {_p(d['pvalue'])}).")
    return "\n\n".join(lines)


class DaDegAssociationDialog(BasePlotDialog):
    def __init__(self, result, title: str = "", parent=None):
        self.logger = logging.getLogger(__name__)
        self.result = result
        self._title = title or "DA–DEG association"
        super().__init__("DA–DEG Association", parent, figsize=(9, 6.5))
        self._update_plot()

    def _setup_controls(self, layout: QVBoxLayout):
        def text_group(name, text, style=""):
            group = QGroupBox(name)
            label = QLabel(text)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setStyleSheet(style)
            QVBoxLayout(group).addWidget(label)
            layout.addWidget(group)
            return label
        self.summary_label = text_group("Result", summary_text(self.result))
        self.notice_label = None
        if self.result.notices:
            self.notice_label = text_group("Please note", "\n\n".join(self.result.notices),
                                           "color:#b26a00;")
        s = self.result.settings
        linking = ("all peaks, nearest gene" if s["method_used"] == "nearest_gene"
                   else f"peaks within {s['tss_window']:,} bp of the TSS")
        text_group("Cutoffs (from the integration)",
                   f"RNA: padj ≤ {s['rna_padj_max']:g}, |log2FC| ≥ {s['rna_log2fc_min']:g}\n"
                   f"ATAC: padj ≤ {s['atac_padj_max']:g}, |log2FC| ≥ {s['atac_log2fc_min']:g}\n"
                   f"Peaks: {linking}", f"font-size:{CAPTION_PT}pt;")
        group = QGroupBox("Plot")
        form = QFormLayout(group)
        self.title_edit = QLineEdit(self._title)
        self.title_edit.editingFinished.connect(self._update_plot)
        form.addRow("Title", self.title_edit)
        self.raw_check = QCheckBox("Show unadjusted odds ratios")
        self.raw_check.setChecked(True)
        self.raw_check.toggled.connect(self._update_plot)
        form.addRow(self.raw_check)
        self.label_size_spin = QSpinBox()
        self.label_size_spin.setRange(6, 20)
        self.label_size_spin.setValue(9)
        self.label_size_spin.valueChanged.connect(self._update_plot)
        form.addRow("Label font size", self.label_size_spin)
        layout.addWidget(group)

    def _extra_buttons(self) -> list:
        return [("Export Data", self._export_data)]

    def _plot_params(self) -> dict:
        return {"title": self.title_edit.text(), "show_raw": self.raw_check.isChecked(),
                "label_size": self.label_size_spin.value()}

    def _do_plot(self):
        from plots.da_deg_association import render_da_deg_association
        self.figure.clear()
        render_da_deg_association(self.figure.add_subplot(111), self.result.table,
                                  self._plot_params())
        self.figure.set_layout_engine("tight")      # labels on both sides: refit on resize
        self.canvas.draw()

    def get_bundle_context(self) -> dict:
        return {
            "figure": self.figure, "dataframe": self.result.table,
            "plot_params": self._plot_params(), "dataset_name": "da_deg_association",
            "plot_type": "da_deg_association", "figure_title": self.title_edit.text(),
            "figure_slug": "da_deg_association", "source_stem": "da_deg_association",
            "notes": "Generated from cmg-seqviewer DA–DEG association",
        }

    def _export_data(self):
        path, _ = remembered_save_path(
            self, "Export DA–DEG Association", "da_deg_association.xlsx",
            "Excel (*.xlsx);;CSV (*.csv);;TSV (*.tsv)")
        if not path:
            return
        try:
            self.result.write(path)
            self.logger.info(f"DA–DEG association saved: {path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export failed", str(exc))
