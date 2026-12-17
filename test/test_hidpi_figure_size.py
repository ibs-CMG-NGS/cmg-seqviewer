"""Figures sized from the canvas fill it on high-DPI screens too.

On a 150 % / 200 % display matplotlib multiplies ``figure.dpi`` by the screen's
device pixel ratio, while Qt widget sizes stay in logical pixels. Dividing a
widget width by ``figure.dpi`` then gives a figure half as wide as its canvas at
200 % (and a clustering-network canvas twice as tall). These tests put each
canvas on a simulated 2x screen and check that the figure matches the canvas.
"""

import pandas as pd
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication  # noqa: E402

from models.data_models import Dataset, DatasetType  # noqa: E402

RATIO = 2


@pytest.fixture(autouse=True)
def _no_saved_geometry(monkeypatch):
    """Dialog sizes are not read from or written to the user's settings."""
    import utils.dialog_geometry as geometry
    monkeypatch.setattr(geometry, "remember_geometry", lambda *a, **k: None)


def _on_2x_screen(dialog, qtbot, size=(1100, 700)):
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.resize(*size)
    QApplication.processEvents()
    dialog.canvas._set_device_pixel_ratio(RATIO)


def _logical_width(figure):
    return figure.get_figwidth() * figure.dpi / RATIO


def _go_dataset(clustered=False):
    themes = {"immune": ["A", "B", "C", "D", "E", "F"], "cycle": ["P", "Q", "R", "S", "T", "U"]}
    rows = []
    for k, (theme, genes) in enumerate(themes.items()):
        for i in range(4):
            members = genes[:4 + i % 3]
            rows.append({"term_id": f"GO:{k}{i:06d}", "description": f"{theme} term {i}",
                         "ontology": "BP", "gene_set": "UP_BP", "direction": "UP",
                         "gene_count": len(members), "gene_ratio": f"{len(members)}/40",
                         "bg_ratio": "50/18000", "pvalue": 10 ** -(8 - i),
                         "fdr": 10 ** -(7 - i), "qvalue": 10 ** -(7 - i),
                         "fold_enrichment": 5.0, "gene_symbols": "/".join(members)})
    df = pd.DataFrame(rows)
    if clustered:
        df["cluster_id"] = ["001"] * 4 + ["002"] * 4
    return Dataset(name="GO", dataset_type=DatasetType.GO_ANALYSIS, dataframe=df)


def test_cluster_dot_plot_fills_the_canvas(qtbot):
    from gui.go_network_dialog import GONetworkDialog
    dlg = GONetworkDialog(_go_dataset(clustered=True))
    _on_2x_screen(dlg, qtbot)
    dlg._update_plot()
    assert _logical_width(dlg.figure) == pytest.approx(dlg.canvas.width(), abs=2)
    # and as tall: a shorter figure left an unpainted strip (an earlier plot) below it
    logical_h = dlg.figure.get_figheight() * dlg.figure.dpi / RATIO
    assert logical_h == pytest.approx(dlg.canvas.height(), abs=2)


def test_clustering_network_canvas_matches_its_figure(qtbot):
    from gui.go_clustering_dialog import GOClusteringDialog
    dlg = GOClusteringDialog(_go_dataset())
    _on_2x_screen(dlg, qtbot, (1280, 720))
    dlg._run_clustering()
    qtbot.waitUntil(lambda: dlg.clustered_df is not None and not dlg.worker.isRunning(),
                    timeout=20000)
    dlg._update_network_graph()
    viewport = dlg.canvas_scroll.viewport().width()
    logical_dpi = dlg.figure.dpi / RATIO
    assert _logical_width(dlg.figure) == pytest.approx(max(8.0 * logical_dpi, viewport - 20), abs=2)
    # the canvas is as tall as the figure (in logical pixels), not twice as tall
    assert dlg.canvas.height() == int(dlg.figure.get_figheight() * dlg.figure.dpi / RATIO)


def test_expression_summary_figure_fills_the_canvas(qtbot):
    from gui.expression_summary_dialog import ExpressionSummaryDialog
    from test_expression_summary_dialog import _dataset
    dlg = ExpressionSummaryDialog(_dataset())
    _on_2x_screen(dlg, qtbot)
    dlg._fit_figure_to_canvas()
    assert _logical_width(dlg.figure) == pytest.approx(dlg.canvas.width(), abs=2)


def test_expression_distribution_figure_fills_the_canvas(qtbot):
    from gui.expression_distribution_dialog import ExpressionDistributionDialog
    from test_expression_distribution_dialog import _dataset
    dlg = ExpressionDistributionDialog(_dataset())
    _on_2x_screen(dlg, qtbot)
    dlg._fit_figure_to_canvas()
    assert _logical_width(dlg.figure) == pytest.approx(dlg.canvas.width(), abs=2)


def test_volcano_axis_labels_stay_inside_the_figure_after_a_resize(qtbot):
    """The volcano laid its margins out once (tight_layout()) for the figure's first
    size; in a smaller window the y-axis label was cut off at the left edge."""
    import numpy as np
    from gui.visualization_dialog import VolcanoPlotDialog
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"gene_id": [f"g{i}" for i in range(300)],
                       "symbol": [f"G{i}" for i in range(300)],
                       "log2FC": rng.normal(0, 2, 300), "padj": rng.uniform(1e-20, 1, 300)})
    dlg = VolcanoPlotDialog(df)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.resize(1040, 720)
    QApplication.processEvents()
    w = dlg._widget
    w.canvas._set_device_pixel_ratio(RATIO)
    w.canvas.draw()
    renderer = w.figure.canvas.get_renderer()
    ax = w.figure.axes[0]
    for label in (ax.yaxis.label, ax.xaxis.label):
        box = label.get_window_extent(renderer)
        assert box.x0 >= 0 and box.y0 >= 0, label.get_text()
