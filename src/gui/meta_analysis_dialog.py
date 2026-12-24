"""Analysis → Meta-analysis (across experiments) — settings dialog.

Meta-analysis is kept apart from Compare on purpose (roadmap §2.5): Compare
merges any selected datasets into one table (per-dataset log2FC/padj or
FE/FDR, Status, Found_in) and never computes combined statistics; this dialog
combines evidence across *experiments*.

Experiments are counted from recorded ``experiment_id`` (P3): comparisons of one
experiment contribute one representative, chosen here (P4). Datasets without an
ID count as separate experiments; the name-based shared-control guess only warns.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QFrame, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
    QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from models.data_models import Dataset, DatasetType
from services.meta_analysis_service import experiment_units, shared_control_groups
from utils.meta_audit import go_list_completeness

GENES, TERMS = "genes", "terms"
_LEVEL_TYPES = {GENES: DatasetType.DIFFERENTIAL_EXPRESSION, TERMS: DatasetType.GO_ANALYSIS}

_INTRO = (
    "Combines evidence for each gene or GO/KEGG term across <b>different experiments</b> "
    "(studies, models, cohorts, species). Significance is judged by the directional "
    "Stouffer FDR; random-effects gives the pooled effect and heterogeneity.<br>"
    "Comparisons that share one control group are <b>one experiment</b> and count once. "
    "To put those side by side, use <b>Compare</b> (merged table); for statistics within "
    "one experiment, use its time-series or co-expression module result."
)


class MetaAnalysisDialog(QDialog):
    def __init__(self, datasets: Dict[str, Dataset], parent=None,
                 log2fc_min: float = 0.0, adj_pvalue_max: float = 1.0):
        super().__init__(parent)
        self.setWindowTitle("Meta-analysis (across experiments)")
        self.resize(680, 800)
        self._datasets = dict(datasets)
        self._build(log2fc_min, adj_pvalue_max)
        self._on_level_changed()

    # ── UI ───────────────────────────────────────────────────────────────
    def _build(self, log2fc_min: float, adj_pvalue_max: float) -> None:
        outer = QVBoxLayout(self)
        scroll = QScrollArea()                       # small screens: scroll, do not squeeze
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(page)
        outer.addWidget(scroll)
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
        self.dataset_list.setMaximumHeight(170)      # keep the options below in view
        self.dataset_list.itemChanged.connect(self._update_state)
        dv.addWidget(self.dataset_list)
        self.experiment_label = QLabel("")
        self.experiment_label.setWordWrap(True)
        self.experiment_label.setTextFormat(Qt.TextFormat.RichText)
        dv.addWidget(self.experiment_label)
        self.rep_box = QGroupBox("Representative comparison per experiment")
        self.rep_form = QFormLayout(self.rep_box)
        self.rep_box.setVisible(False)
        dv.addWidget(self.rep_box)
        self._rep_combos: Dict[str, QComboBox] = {}
        root.addWidget(ds_box)

        self.options = QStackedWidget()
        self.options.addWidget(self._gene_options(log2fc_min, adj_pvalue_max))
        self.options.addWidget(self._term_options())
        root.addWidget(self.options)
        root.addWidget(self._statistics_options())

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Run Meta-analysis")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)

    def _gene_options(self, log2fc_min: float, adj_pvalue_max: float) -> QWidget:
        box = QGroupBox("Gene options")
        form = QFormLayout(box)
        self.log2fc_spin = QDoubleSpinBox()
        self.log2fc_spin.setRange(0.0, 20.0)
        self.log2fc_spin.setDecimals(2)
        self.log2fc_spin.setSingleStep(0.1)
        self.log2fc_spin.setValue(log2fc_min)
        form.addRow("List genes with |log2FC| ≥", self.log2fc_spin)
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
        note = QLabel("The meta statistics and their FDR use every gene the datasets "
                      "measured; these cutoffs only choose which genes are listed "
                      "(0 and 1 list every gene).")
        note.setWordWrap(True)
        note.setStyleSheet("color: #666;")
        form.addRow(note)
        return box

    def _statistics_options(self) -> QWidget:
        """Random-effects method and Stouffer weights; the defaults are the usual methods."""
        box = QGroupBox("Statistics")
        self.statistics_form = form = QFormLayout(box)
        self.tau2_combo = QComboBox()
        self.tau2_combo.addItem("DerSimonian–Laird (default)", "DL")
        self.tau2_combo.addItem("REML", "REML")
        self.tau2_combo.setToolTip("How the variance between studies (τ²) is estimated.")
        form.addRow("Random effects:", self.tau2_combo)
        self.ci_combo = QComboBox()
        self.ci_combo.addItem("Normal (default)", "wald")
        self.ci_combo.addItem("Hartung–Knapp", "hksj")
        self.ci_combo.addItem("Hartung–Knapp, modified (never narrower)", "hksj_mod")
        self.ci_combo.setToolTip(
            "With 2–5 studies the normal interval is too narrow and its p-value too small. "
            "Hartung–Knapp corrects for the small number of studies.")
        form.addRow("CI and p-value:", self.ci_combo)
        self.pi_check = QCheckBox("Add the 95% prediction interval (3 or more studies)")
        self.pi_check.setToolTip("Where the log2FC of a new, similar study is expected to lie.")
        form.addRow(self.pi_check)
        self.weights_combo = QComboBox()
        self.weights_combo.addItem("Every study counts the same (default)", "equal")
        self.weights_combo.addItem("Weight by sample size", "sample_size")
        self.weights_combo.currentIndexChanged.connect(self._update_state)
        form.addRow("Stouffer:", self.weights_combo)
        self.sizes_box = QWidget()
        self.sizes_form = QFormLayout(self.sizes_box)
        self.sizes_form.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.sizes_box)
        self._size_spins: Dict[str, tuple] = {}
        self._entered_sizes: Dict[str, tuple] = {}       # kept while the ticks change
        return box

    def _rebuild_sizes(self, units) -> None:
        """One row of case / control counts per combined study, when weighting is on."""
        self._remember_sizes()
        while self.sizes_form.rowCount():
            self.sizes_form.removeRow(0)
        self._size_spins = {}
        weighting = self.weights_combo.currentData() == "sample_size"
        self.sizes_box.setVisible(weighting)
        if not weighting:
            return
        for name in [u.used for u in units]:
            md = self._datasets[name].metadata or {}
            start = self._entered_sizes.get(
                name, (int(md.get("n_case") or 0), int(md.get("n_control") or 0)))
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            spins = []
            for label, value in zip(("case", "control"), start):
                spin = QSpinBox()
                spin.setRange(0, 100_000)
                spin.setSpecialValueText("not set")
                spin.setValue(value)
                line.addWidget(QLabel(label))
                line.addWidget(spin)
                spins.append(spin)
            line.addStretch()
            self._size_spins[name] = tuple(spins)
            self.sizes_form.addRow(f"{name}:", row)

    def _remember_sizes(self) -> None:
        for name, spins in self._size_spins.items():
            self._entered_sizes[name] = tuple(s.value() for s in spins)

    def statistics_params(self) -> dict:
        self._remember_sizes()
        genes = self.level() == GENES
        out = {"stouffer_weights": self.weights_combo.currentData(),
               "sample_sizes": {n: list(self._entered_sizes[n]) for n in self._size_spins}}
        if genes:
            out.update(tau2_method=self.tau2_combo.currentData(),
                       ci_method=self.ci_combo.currentData(),
                       prediction_interval=self.pi_check.isChecked())
        return out

    def _term_options(self) -> QWidget:
        box = QGroupBox("GO/KEGG term options")
        form = QFormLayout(box)
        self.term_ids_edit = QPlainTextEdit()
        self.term_ids_edit.setPlaceholderText(
            "Optional — term IDs, one per line or comma-separated\n"
            "(e.g. GO:0006955, hsa04110). Leave empty to list every term\n"
            "significant in at least one dataset.")
        self.term_ids_edit.setMaximumHeight(90)
        form.addRow("Term IDs", self.term_ids_edit)
        self.term_fdr_spin = QDoubleSpinBox()
        self.term_fdr_spin.setRange(0.0, 1.0)
        self.term_fdr_spin.setDecimals(4)
        self.term_fdr_spin.setSingleStep(0.01)
        self.term_fdr_spin.setValue(0.05)
        form.addRow("If empty: list terms with FDR ≤", self.term_fdr_spin)
        term_note = QLabel("The meta FDR uses every term of the combined lists; this "
                           "only chooses which terms are listed.")
        term_note.setWordWrap(True)
        term_note.setStyleSheet("color: #666;")
        form.addRow(term_note)
        self.include_truncated_check = QCheckBox(
            "Include GO lists that keep only significant terms (biased)")
        self.include_truncated_check.setToolTip(
            "A term missing from a significant-only list may still have been tested, so "
            "such lists favour terms that happen to be significant. Left out by default.")
        self.include_truncated_check.toggled.connect(self._update_state)
        form.addRow(self.include_truncated_check)
        return box

    # ── behaviour ────────────────────────────────────────────────────────
    def level(self) -> str:
        return TERMS if self.terms_radio.isChecked() else GENES

    def _on_level_changed(self) -> None:
        level = self.level()
        self.options.setCurrentIndex(0 if level == GENES else 1)
        for widget in (self.tau2_combo, self.ci_combo, self.pi_check):     # genes only
            self.statistics_form.setRowVisible(widget, level == GENES)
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

    def truncated_names(self) -> List[str]:
        """Selected GO results that keep only significant terms."""
        if self.level() != TERMS:
            return []
        return [n for n in self.selected_names()
                if go_list_completeness(self._datasets[n].dataframe)
                in ("significant_only", "partial")]

    def _units(self):
        names = self.selected_names()
        if self.level() == TERMS and not self.include_truncated_check.isChecked():
            skip = set(self.truncated_names())
            names = [n for n in names if n not in skip]
        return experiment_units([self._datasets[n] for n in names], self.representatives())

    def representatives(self) -> List[str]:
        return [c.currentText() for c in self._rep_combos.values()]

    def _rebuild_rep_combos(self, units) -> None:
        keep = {key: c.currentText() for key, c in self._rep_combos.items()}
        while self.rep_form.rowCount():
            self.rep_form.removeRow(0)
        self._rep_combos = {}
        for unit in units:
            if len(unit.members) < 2:
                continue
            key = "|".join(unit.members)
            combo = QComboBox()
            combo.addItems(unit.members)
            if keep.get(key) in unit.members:
                combo.setCurrentText(keep[key])
            self._rep_combos[key] = combo
            self.rep_form.addRow(f"{len(unit.members)} comparisons, one experiment:", combo)
        self.rep_box.setVisible(bool(self._rep_combos))

    def _update_state(self) -> None:
        names = self.selected_names()
        units = self._units() if len(names) >= 2 else []
        self._rebuild_rep_combos(units)
        self._rebuild_sizes(units)
        guessed = [g for g in self.experiment_groups() if g["basis"] == "name"]
        parts: List[str] = []
        if self.dataset_list.count() == 0:
            kind = "DE" if self.level() == GENES else "GO/KEGG"
            parts.append(f"<i>No {kind} datasets are loaded.</i>")
        elif len(names) < 2:
            parts.append("<i>Select 2 or more datasets from different experiments.</i>")
        else:
            truncated = self.truncated_names()
            if truncated:
                verb = ("are included (biased)" if self.include_truncated_check.isChecked()
                        else "are left out of the combined statistics")
                parts.append("<span style='color:#b35900'><b>⚠ Significant-only GO lists</b> "
                             f"{verb}: {', '.join(truncated)}</span>")
            multi = [u for u in units if len(u.members) > 1]
            if len(units) == 1 and multi:
                parts.append("<span style='color:#b35900'><b>⚠ Same experiment.</b> All "
                             "selected datasets share one experiment ID, so no combined "
                             "p-values will be computed. Use Compare for a merged table, or "
                             "the experiment's time-series / module result.</span>")
            elif len(units) < 2:
                parts.append("<span style='color:#b35900'>Fewer than 2 usable datasets.</span>")
            else:
                if multi:
                    parts.append("ℹ Some selected comparisons share an experiment ID; each "
                                 "experiment contributes the comparison chosen below.")
                if guessed:
                    rows = "".join(
                        f"<li>{g['organism']} / {g['control']}: {', '.join(g['datasets'])}</li>"
                        for g in guessed)
                    parts.append("<span style='color:#b35900'><b>⚠ Possible shared control</b> "
                                 "<i>(guessed from names; no experiment ID recorded)</i>:</span>"
                                 f"<ul>{rows}</ul>If these share control samples, their combined "
                                 "p-values will be underestimated. Keep one per experiment, or "
                                 "record experiment IDs in the Database Browser.")
                else:
                    selected = [self._datasets[n] for n in names]
                    known = sum(1 for d in selected if (d.metadata or {}).get("experiment_id"))
                    how = ("from their experiment IDs" if known == len(selected) else
                           "guessed from organism and control label" if known == 0 else
                           "from experiment IDs where set, otherwise guessed from names")
                    parts.append(f"<span style='color:#2e7d32'>✓ {len(units)} experiments: the "
                                 f"selected datasets come from different experiments ({how})."
                                 "</span>")
                if len(units) == 2:
                    parts.append("<span style='color:#666'>Only 2 experiments — treat the result "
                                 "as preliminary; 3 or more are recommended.</span>")
        self.experiment_label.setText("<br>".join(parts))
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
                    "cross_species": self.cross_species_check.isChecked(),
                    "representatives": self.representatives(), **self.statistics_params()}
        return {"level": TERMS, "term_ids": self.term_ids(),
                "term_fdr_max": self.term_fdr_spin.value(),
                "include_truncated": self.include_truncated_check.isChecked(),
                "representatives": self.representatives(), **self.statistics_params()}
