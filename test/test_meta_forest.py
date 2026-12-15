"""Forest plot of one gene on a Meta-analysis: Genes sheet."""
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from meta_fixtures import de_datasets
from plots.meta_forest import render_meta_forest
from services.meta_analysis_service import MetaAnalysisService


@pytest.fixture(scope="module")
def sheet():
    ds = de_datasets()
    return MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"], ds["DE_C"]],
                                           log2fc_min=0.0, adj_pvalue_max=1.0).table


def test_one_row_per_dataset_with_its_ci_and_the_pooled_estimate(sheet):
    gene = sheet.dropna(subset=["DE_A_lfcSE", "meta_effect_log2fc"]).iloc[0]
    ax = Figure().add_subplot(111)
    rows, label = render_meta_forest(ax, sheet, {"gene": gene["symbol"].lower()})
    assert label == gene["symbol"]                                   # case-insensitive
    assert [r["dataset"] for r in rows] == ["DE_A", "DE_B", "DE_C", "Pooled (random effects)"]
    a = rows[0]
    assert a["log2FC"] == pytest.approx(gene["DE_A_log2FC"])
    assert a["ci_high"] - a["ci_low"] == pytest.approx(2 * 1.959964 * gene["DE_A_lfcSE"], rel=1e-5)
    assert np.isnan(rows[2]["ci_low"])                    # DE_C has no lfcSE: a point only
    pooled = rows[-1]
    assert (pooled["log2FC"], pooled["ci_low"], pooled["ci_high"]) == pytest.approx(
        (gene["meta_effect_log2fc"], gene["meta_ci_low"], gene["meta_ci_high"]))
    assert "Stouffer FDR" in ax.get_title() and "I²" in ax.get_title()


def test_default_gene_is_the_most_significant_and_unknown_genes_say_so(sheet):
    top = sheet.sort_values("meta_fdr_stouffer").iloc[0]["symbol"]
    _, label = render_meta_forest(Figure().add_subplot(111), sheet, {})
    assert label == top
    ax = Figure().add_subplot(111)
    assert render_meta_forest(ax, sheet, {"gene": "NO_SUCH"}) == (None, None)
    assert "not in this sheet" in ax.texts[0].get_text()


def test_comparisons_not_combined_are_marked():
    from gui.meta_forest_dialog import not_combined_datasets
    recipe = {"experiments": [{"datasets": ["A 24h", "A 48h"], "used": "A 24h"}]}
    assert not_combined_datasets(recipe) == ["A 48h"]
    assert not_combined_datasets({}) == []
    ds = de_datasets()
    t = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"]], log2fc_min=0.0).table
    ax = Figure().add_subplot(111)
    rows, _ = render_meta_forest(ax, t, {"not_combined": ["DE_B"]})
    assert [r["combined"] for r in rows] == [True, False, True]
    assert "DE_B  (not combined)" in [t.get_text() for t in ax.get_yticklabels()]


def test_dialog_and_bundle_script(qtbot, tmp_path, sheet):
    from gui.meta_forest_dialog import MetaForestDialog
    from utils.figure_bundle_export import export_figure_bundle
    gene = sheet.iloc[5]["symbol"]
    dlg = MetaForestDialog(sheet, gene=gene)
    qtbot.addWidget(dlg)
    assert dlg.gene_combo.currentText() == gene
    assert dlg.gene_combo.itemText(0) == sheet.sort_values("meta_fdr_stouffer").iloc[0]["symbol"]
    assert len(dlg._rows) == 4
    dlg.gene_combo.setEditText("NO_SUCH")
    assert len(dlg._rows) == 4                      # typing an unknown name keeps the plot
    dlg.gene_combo.setCurrentIndex(0)
    out = export_figure_bundle(dlg.get_bundle_context(), tmp_path / "forest", "forest",
                               "Forest Plot", "meta_forest")
    script = out / "scripts" / "figure.py"
    assert "def render_meta_forest" in script.read_text(encoding="utf-8")
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                       cwd=str(out))
    assert r.returncode == 0, r.stderr
    assert (out / "outputs" / "meta_forest.png").exists()
