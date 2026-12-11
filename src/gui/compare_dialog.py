"""Analysis → Compare Datasets — settings dialog.

Compare merges the selected results into one table (per-dataset log2FC / padj
or GO FDR side by side, Status, Found_in). It computes no combined statistics;
that is Analysis → Meta-analysis. Everything one comparison needs — the type,
the datasets, the thresholds and options — is chosen here, so the result does
not depend on hidden state in the Filter panel. Same pattern as the
Meta-analysis and Link Results dialogs.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QRadioButton, QStackedWidget, QVBoxLayout, QWidget,
)

from models.data_models import Dataset, DatasetType

STATISTICS, GENE_LIST, GO_TERM = "statistics", "gene_list", "go_term"
TYPE_LABELS = {
    STATISTICS: "Statistics — genes passing |log2FC| / padj (DE)",
    GENE_LIST: "Gene list — values of given genes (DE)",
    GO_TERM: "GO/KEGG terms — enriched terms side by side (GO/KEGG results)",
}
_TYPE_DATASETS = {STATISTICS: DatasetType.DIFFERENTIAL_EXPRESSION,
                  GENE_LIST: DatasetType.DIFFERENTIAL_EXPRESSION,
                  GO_TERM: DatasetType.GO_ANALYSIS}

_INTRO = (
    "Merges the selected results into <b>one table</b> — each dataset's values side by "
    "side, with Status and Found_in. No combined p-values are computed: to combine "
    "evidence across experiments, use <b>Analysis → Meta-analysis</b>."
)

DEFAULTS = {
    "log2fc_min": 1.0, "adj_pvalue_max": 0.05, "common_only": False,
    "include_unique": True, "cross_species": False, "gene_list": [], "term_ids": [],
}


def parse_items(text: str) -> List[str]:
    """Genes / term IDs separated by new lines, commas, tabs or spaces (order kept)."""
    import re
    out = [t for t in re.split(r"[\s,;]+", text or "") if t]
    return list(dict.fromkeys(out))


def _organism(ds: Dataset) -> str:
    return str((ds.metadata or {}).get("organism") or "").strip().lower()


class CompareDialog(QDialog):
    def __init__(self, datasets: Dict[str, Dataset], parent=None,
                 preselect: Sequence[str] = (), defaults: Optional[Dict] = None,
                 comparison_type: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle("Compare Datasets")
        self.resize(620, 640)
        self._datasets = dict(datasets)
        self._preselect = set(preselect)
        self._defaults = {**DEFAULTS, **(defaults or {})}
        self._build()
        self._type = None
        start = comparison_type or self._guess_type()
        {STATISTICS: self.stats_radio, GENE_LIST: self.genes_radio,
         GO_TERM: self.go_radio}[start].setChecked(True)
        self._on_type_changed()

    # ── UI ───────────────────────────────────────────────────────────────
    def _build(self) -> None:
        d = self._defaults
        root = QVBoxLayout(self)
        intro = QLabel(_INTRO)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        type_box = QGroupBox("Comparison type")
        tv = QVBoxLayout(type_box)
        self.type_group = QButtonGroup(self)
        self.stats_radio = QRadioButton(TYPE_LABELS[STATISTICS])
        self.genes_radio = QRadioButton(TYPE_LABELS[GENE_LIST])
        self.go_radio = QRadioButton(TYPE_LABELS[GO_TERM])
        for radio in (self.stats_radio, self.genes_radio, self.go_radio):
            self.type_group.addButton(radio)
            tv.addWidget(radio)
            radio.toggled.connect(lambda on: on and self._on_type_changed())
        root.addWidget(type_box)

        ds_box = QGroupBox("Datasets (2 or more)")
        dv = QVBoxLayout(ds_box)
        self.dataset_list = QListWidget()
        self.dataset_list.itemChanged.connect(lambda *_: self._update_state())
        dv.addWidget(self.dataset_list)
        row = QHBoxLayout()
        self.all_btn = QPushButton("Select All")
        self.all_btn.clicked.connect(lambda: self._check_all(True))
        self.none_btn = QPushButton("Clear")
        self.none_btn.clicked.connect(lambda: self._check_all(False))
        row.addWidget(self.all_btn)
        row.addWidget(self.none_btn)
        row.addStretch()
        dv.addLayout(row)
        root.addWidget(ds_box, 1)

        self.options = QStackedWidget()
        # statistics
        stats = QWidget()
        sf = QFormLayout(stats)
        self.log2fc_spin = QDoubleSpinBox()
        self.log2fc_spin.setRange(0.0, 20.0)
        self.log2fc_spin.setDecimals(2)
        self.log2fc_spin.setSingleStep(0.1)
        self.log2fc_spin.setValue(float(d["log2fc_min"]))
        sf.addRow("|log2FC| ≥", self.log2fc_spin)
        self.padj_spin = QDoubleSpinBox()
        self.padj_spin.setRange(0.0, 1.0)
        self.padj_spin.setDecimals(4)
        self.padj_spin.setSingleStep(0.01)
        self.padj_spin.setValue(float(d["adj_pvalue_max"]))
        sf.addRow("padj ≤", self.padj_spin)
        self.union_radio = QRadioButton("Genes passing in any dataset (union)")
        self.common_radio = QRadioButton("Genes passing in every dataset (intersection)")
        self.gene_set_group = QButtonGroup(self)
        self.gene_set_group.addButton(self.union_radio)
        self.gene_set_group.addButton(self.common_radio)
        intersection = bool(d["common_only"]) or not bool(d["include_unique"])
        (self.common_radio if intersection else self.union_radio).setChecked(True)
        sf.addRow("Genes", self.union_radio)
        sf.addRow("", self.common_radio)
        self.cross_species_check = QCheckBox("Cross-species harmonization (non-human → human orthologs)")
        self.cross_species_check.setChecked(bool(d["cross_species"]))
        self.cross_species_check.toggled.connect(lambda *_: self._update_state())
        sf.addRow("", self.cross_species_check)
        self.options.addWidget(stats)
        # gene list
        genes = QWidget()
        gv = QVBoxLayout(genes)
        gv.addWidget(QLabel("Genes to compare (one per line, or separated by commas/spaces):"))
        self.gene_edit = QPlainTextEdit("\n".join(d["gene_list"] or []))
        self.gene_edit.setPlaceholderText("e.g. TP53\nCDKN1A\nMDM2")
        self.gene_edit.textChanged.connect(self._update_state)
        gv.addWidget(self.gene_edit)
        self.options.addWidget(genes)
        # GO terms
        terms = QWidget()
        tv2 = QVBoxLayout(terms)
        tv2.addWidget(QLabel("Term IDs (optional — empty compares every term):"))
        self.term_edit = QPlainTextEdit("\n".join(d["term_ids"] or []))
        self.term_edit.setPlaceholderText("e.g. GO:0006955\nhsa04110")
        self.term_edit.textChanged.connect(self._update_state)
        tv2.addWidget(self.term_edit)
        self.options.addWidget(terms)
        opt_box = QGroupBox("Options")
        ov = QVBoxLayout(opt_box)
        ov.addWidget(self.options)
        root.addWidget(opt_box)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                        | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Compare")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

    # ── state ────────────────────────────────────────────────────────────
    def _guess_type(self) -> str:
        chosen = [self._datasets[n] for n in self._preselect if n in self._datasets]
        if chosen and all(d.dataset_type == DatasetType.GO_ANALYSIS for d in chosen):
            return GO_TERM
        if not chosen and not self._eligible(STATISTICS) and self._eligible(GO_TERM):
            return GO_TERM
        return STATISTICS

    def _eligible(self, ctype: str) -> List[Dataset]:
        want = _TYPE_DATASETS[ctype]
        return [d for d in self._datasets.values()
                if d.dataset_type == want and d.dataframe is not None]

    def comparison_type(self) -> str:
        if self.go_radio.isChecked():
            return GO_TERM
        return GENE_LIST if self.genes_radio.isChecked() else STATISTICS

    def _on_type_changed(self) -> None:
        ctype = self.comparison_type()
        keep = set(self.selected_names()) if self._type is not None else self._preselect
        self._type = ctype
        self.dataset_list.blockSignals(True)
        self.dataset_list.clear()
        for ds in self._eligible(ctype):
            item = QListWidgetItem(ds.name)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked if ds.name in keep
                               else Qt.CheckState.Unchecked)
            org = _organism(ds)
            if org:
                item.setToolTip(f"organism: {org}")
            self.dataset_list.addItem(item)
        self.dataset_list.blockSignals(False)
        self.options.setCurrentIndex({STATISTICS: 0, GENE_LIST: 1, GO_TERM: 2}[ctype])
        self._update_state()

    def _check_all(self, on: bool) -> None:
        self.dataset_list.blockSignals(True)
        for i in range(self.dataset_list.count()):
            self.dataset_list.item(i).setCheckState(
                Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.dataset_list.blockSignals(False)
        self._update_state()

    def selected_names(self) -> List[str]:
        return [self.dataset_list.item(i).text() for i in range(self.dataset_list.count())
                if self.dataset_list.item(i).checkState() == Qt.CheckState.Checked]

    def _problem(self) -> Optional[str]:
        ctype = self.comparison_type()
        if not self._eligible(ctype):
            kind = "GO/KEGG result" if ctype == GO_TERM else "DE"
            return f"No {kind} datasets are loaded."
        n = len(self.selected_names())
        if n < 2:
            return f"Tick 2 or more datasets (selected: {n})."
        if ctype == GENE_LIST and not parse_items(self.gene_edit.toPlainText()):
            return "Enter the genes to compare."
        return None

    def _update_state(self) -> None:
        problem = self._problem()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(problem is None)
        if problem:
            self.status_label.setStyleSheet("color: #b00020;")
            self.status_label.setText(problem)
            return
        note = ""
        if self.comparison_type() == STATISTICS and not self.cross_species_check.isChecked():
            orgs = {_organism(self._datasets[n]) for n in self.selected_names()} - {""}
            if len(orgs) > 1:
                note = (f" ⚠ Species differ ({', '.join(sorted(orgs))}): tick cross-species "
                        "harmonization to match genes by human ortholog.")
        self.status_label.setStyleSheet("color: #b06000;" if note else "")
        self.status_label.setText(f"✓ {len(self.selected_names())} datasets selected." + note)

    def params(self) -> Dict:
        ctype = self.comparison_type()
        out = {"comparison_type": ctype, "dataset_names": self.selected_names()}
        if ctype == STATISTICS:
            common = self.common_radio.isChecked()
            out.update(log2fc_min=self.log2fc_spin.value(), adj_pvalue_max=self.padj_spin.value(),
                       common_only=common, include_unique=not common,
                       cross_species=self.cross_species_check.isChecked())
        elif ctype == GENE_LIST:
            out["gene_list"] = parse_items(self.gene_edit.toPlainText())
        else:
            out["term_ids"] = parse_items(self.term_edit.toPlainText())
        return out
