"""RNA + ATAC are joined by gene_id first, then by name; PCA does not log VST values again."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from utils.expression_scale import looks_log_scaled  # noqa: E402
from utils.multi_omics_integrator import MultiOmicsIntegrator  # noqa: E402


def rna(rows, ids=True):
    df = pd.DataFrame(rows, columns=["gene_id", "symbol"])
    df["log2fc"], df["adj_pvalue"], df["base_mean"] = 2.0, 0.001, 100.0
    return df if ids else df.drop(columns="gene_id")


def atac(rows, ids=True):
    df = pd.DataFrame(rows, columns=["gene_id", "nearest_gene"])
    df["log2fc"], df["adj_pvalue"], df["distance_to_tss"] = 2.0, 0.001, 0
    return df if ids else df.drop(columns="gene_id")


def join(r, a):
    return MultiOmicsIntegrator().integrate_by_nearest_gene(r, a).set_index("symbol")


E = "ENSMUSG0000000000{}".format


def test_renamed_gene_is_matched_by_id_under_the_rna_name():
    out = join(rna([(E(1) + ".12", "Ccn2")]), atac([(E(1), "Ctgf"), (E(1), "Ctgf")]))
    assert list(out.index) == ["Ccn2"]
    assert out.loc["Ccn2", "peak_count"] == 2
    assert out.loc["Ccn2", "concordance"] == "Concordant_Both_UP"


def test_name_is_the_fallback_when_the_id_is_unknown_or_missing():
    out = join(rna([(E(1), "A"), (E(2), "B"), (E(3), "C")]),
               atac([(E(1), "A"), (E(9), "B"), (None, "C")]))
    assert sorted(out.index) == ["A", "B", "C"] and out.peak_count.tolist() == [1, 1, 1]


def test_a_name_reused_for_another_gene_does_not_mix_peaks():
    # gene 1 is now called New; an unrelated gene 9 carried the name New before
    out = join(rna([(E(1), "New")]), atac([(E(1), "Old"), (E(9), "New")]))
    assert out.loc["New", "peak_count"] == 1 and out.loc[E(9), "peak_count"] == 1


def test_swapped_names_follow_the_ids():
    a = atac([(E(1), "B"), (E(1), "B"), (E(2), "A")])
    out = join(rna([(E(1), "A"), (E(2), "B")]), a)
    assert out.loc["A", "peak_count"] == 2 and out.loc["B", "peak_count"] == 1
    assert a.nearest_gene.tolist() == ["B", "B", "A"]           # input untouched


@pytest.mark.parametrize("r_ids,a_ids", [(True, False), (False, True), (False, False)])
def test_without_ids_on_both_sides_names_are_used(r_ids, a_ids):
    out = join(rna([(E(1), "Ccn2"), (E(2), "X")], r_ids), atac([(E(1), "Ctgf"), (E(2), "X")], a_ids))
    assert sorted(out.index) == ["Ccn2", "Ctgf", "X"] and out.loc["X", "peak_count"] == 1


def test_numeric_ids_are_not_trusted():
    out = join(rna([(1, "A"), (2, "B")]), atac([(1, "B"), (2, "A"), (2, "A")]))
    assert out.loc["A", "peak_count"] == 2 and out.loc["B", "peak_count"] == 1


def test_rna_genes_without_a_symbol_are_kept_under_their_id():
    out = join(rna([(E(1), None), (E(2), ""), (E(3), "C")]), atac([(E(1), "Gm1"), (E(3), "C")]))
    assert sorted(out.index) == sorted([E(1), E(2), "C"])
    assert out.loc[E(1), "peak_count"] == 1


def test_workbench_and_promoter_joins_match_by_id_too():
    r, a = rna([(E(1), "Ccn2")]), atac([(E(1), "Ctgf")])
    m = MultiOmicsIntegrator()
    for method in ("nearest_gene", "promoter_only"):
        joined = m.build_joined(r, a, method)
        assert joined.symbol.tolist() == ["Ccn2"] and joined.peak_count.tolist() == [1]
    assert m.integrate_by_promoter(r, a).symbol.tolist() == ["Ccn2"]


# ----------------------------------------------------------------- log scale

def matrices():
    counts = np.random.default_rng(0).gamma(2, 300, (80, 6))
    cols = ["A_1", "A_2", "A_3", "B_1", "B_2", "B_3"]
    return pd.DataFrame(counts, columns=cols), pd.DataFrame(np.log2(counts + 1), columns=cols)


def scores(df, **params):
    from matplotlib.figure import Figure
    from plots.pca import render_pca
    return render_pca(Figure(), df, params)[0].abs().to_numpy()


def test_pca_leaves_log_scaled_values_alone_unless_told():
    counts, vst = matrices()
    assert not looks_log_scaled(counts) and looks_log_scaled(vst)
    np.testing.assert_allclose(scores(vst), scores(vst, transform="none"))
    np.testing.assert_allclose(scores(counts), scores(counts, transform="log2"))
    assert not np.allclose(scores(vst), scores(vst, transform="log2"))


def test_pca_dialog_starts_at_none_for_vst_without_changing_the_next_dialog():
    pytest.importorskip("PyQt6")
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])   # noqa: F841
    from gui.pca_dialog import PCADialog
    counts, vst = matrices()
    before = dict(PCADialog._saved_settings)
    try:
        dialog = PCADialog(vst)
        assert dialog.transform_combo.currentText() == "None"
        dialog.close()
        dialog = PCADialog(counts)
        assert dialog.transform_combo.currentText() == "log2(x+1)"
        dialog.close()
    finally:
        PCADialog._saved_settings.clear()
        PCADialog._saved_settings.update(before)
