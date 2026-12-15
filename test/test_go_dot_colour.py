"""GO dot plot colour: -log10(FDR) with a range that follows the plotted terms."""
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from models.data_models import Dataset, DatasetType
from plots.go_dot import render_go_dot

FDR = [1e-30, 1e-12, 1e-6, 1e-3, 0.04]


def _df():
    return pd.DataFrame({
        "term_id": [f"GO:{i:07d}" for i in range(len(FDR))],
        "description": [f"term {i}" for i in range(len(FDR))],
        "fdr": FDR, "gene_count": [40, 30, 20, 10, 5], "gene_ratio": ["40/100", "30/100",
                                                                     "20/100", "10/100", "5/100"],
        "fold_enrichment": [5.0, 4.0, 3.0, 2.0, 1.5],
    })


def _scatter(fig):
    return fig.axes[0].collections[0]


def test_colour_is_minus_log10_fdr_over_the_plotted_range():
    fig = Figure(figsize=(8, 6))
    render_go_dot(fig, _df(), {"color_scale": "-log10(FDR)", "top_n": 4})
    sc = _scatter(fig)
    shown = sorted(-np.log10(FDR[:4]))
    np.testing.assert_allclose(sorted(sc.get_array()), shown)
    assert sc.get_clim() == (shown[0], shown[-1])               # auto: plotted terms only
    assert fig.axes[1].get_ylabel() == "-log10(FDR)"
    fig = Figure(figsize=(8, 6))
    render_go_dot(fig, _df(), {"color_scale": "-log10(FDR)", "color_auto": False,
                               "color_min": 2.0, "color_max": 8.0})
    assert _scatter(fig).get_clim() == (2.0, 8.0)


def test_params_saved_by_an_earlier_version_keep_the_linear_fdr_scale():
    fig = Figure(figsize=(8, 6))
    render_go_dot(fig, _df(), {"palette": "YlOrRd", "color_min": 0.0, "color_max": 0.05})
    sc = _scatter(fig)
    assert sc.get_clim() == (0.0, 0.05)
    np.testing.assert_allclose(sorted(sc.get_array()), sorted(FDR))
    assert fig.axes[1].get_ylabel() == "FDR"


def test_dialog_unticking_auto_starts_from_the_plotted_range(qapp):
    from gui.go_dot_plot_dialog import GODotPlotDialog
    ds = Dataset(name="GO", dataset_type=DatasetType.GO_ANALYSIS, dataframe=_df())
    dlg = GODotPlotDialog(ds)
    p = dlg._plot_params()
    assert p["color_scale"] == "-log10(FDR)" and p["color_auto"] is True
    assert not dlg.color_min_spin.isEnabled()
    dlg.color_auto_check.setChecked(False)
    assert dlg.color_min_spin.isEnabled()
    assert (dlg.color_min_spin.value(), dlg.color_max_spin.value()) == (1.4, 30.0)
    assert _scatter(dlg.figure).get_clim() == (1.4, 30.0)
    dlg.close()
