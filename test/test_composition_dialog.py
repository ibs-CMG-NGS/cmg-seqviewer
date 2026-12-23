"""CompositionDialog 스모크 테스트 (pytest-qt)."""

import numpy as np
import pandas as pd
import pytest

from gui.composition_dialog import CompositionDialog
from utils.composition_loader import CompositionLoader


def _dataset():
    df = pd.DataFrame({
        "cell_type": ["T", "B", "NK"],
        "PropMean.Control": [0.45, 0.30, 0.25],
        "PropMean.Treatment": [0.55, 0.20, 0.25],
        "PropRatio": [0.10, -0.10, 0.0],
        "P.Value": [0.001, 0.02, 0.9],
        "FDR": [0.003, 0.03, 0.95],
    })
    return CompositionLoader().load_from_dataframe(df, name="comp")


def test_dialog_constructs_and_switches_views(qtbot):
    dialog = CompositionDialog(_dataset())
    qtbot.addWidget(dialog)

    assert dialog.figure.axes
    assert dialog.ratio_radio.isChecked()

    dialog.means_radio.setChecked(True)
    assert dialog.means_radio.isChecked()
    assert dialog.figure.axes

    ctx = dialog.get_bundle_context()
    assert ctx["plot_type"] == "composition"
    assert ctx["plot_params"]["mode"] == "means"
    assert len(ctx["dataframe"]) == 3


def test_bundle_script_is_generated(qtbot, tmp_path):
    from utils.figure_bundle_export import export_figure_bundle

    dialog = CompositionDialog(_dataset())
    qtbot.addWidget(dialog)
    ctx = dialog.get_bundle_context()
    out = export_figure_bundle(
        ctx, tmp_path / "bundle", ctx["figure_slug"],
        ctx["figure_title"], ctx["plot_type"])

    script = (out / "scripts" / "figure.py").read_text(encoding="utf-8")
    assert "render_composition" in script
    assert "select_composition_rows" in script


def _propeller():
    """propeller (speckle) output: PropRatio is PropMean.A / PropMean.B."""
    df = pd.DataFrame({
        "BaselineProp.clusters": ["Microglia", "Neuron", "Astro"],
        "PropMean.LPS": [0.12, 0.50, 0.38],
        "PropMean.Control": [0.06, 0.60, 0.34],
        "P.Value": [0.0001, 0.01, 0.4],
        "FDR": [0.0003, 0.015, 0.4],
    })
    df["PropRatio"] = df["PropMean.LPS"] / df["PropMean.Control"]
    df = df.rename(columns={"BaselineProp.clusters": "cell_type"})
    return CompositionLoader().load_from_dataframe(df, name="propeller")


def test_prop_ratio_scale_is_read_from_the_mean_columns():
    from plots.composition import prop_ratio_scale

    ds = _propeller()
    assert prop_ratio_scale(ds.dataframe, ds.metadata["mean_columns"]) == ("ratio", False)
    diff = _dataset()                     # PropRatio = Treatment − Control
    assert prop_ratio_scale(diff.dataframe, diff.metadata["mean_columns"]) == (
        "difference", True)
    # without mean columns: no negative value means a ratio
    only = pd.DataFrame({"prop_ratio": [2.0, 0.8, 1.1]})
    assert prop_ratio_scale(only) == ("ratio", False)
    only = pd.DataFrame({"prop_ratio": [0.1, -0.1, 0.0]})
    assert prop_ratio_scale(only) == ("difference", False)


def test_a_ratio_is_drawn_as_log2_around_zero(qtbot):
    dialog = CompositionDialog(_propeller())
    qtbot.addWidget(dialog)
    ax = dialog.figure.axes[0]
    widths = {t.get_text(): p.get_width()
              for t, p in zip(ax.get_yticklabels(), ax.patches)}
    assert widths["Microglia"] == pytest.approx(1.0)               # log2(2)
    assert widths["Neuron"] == pytest.approx(np.log2(0.5 / 0.6))   # a decrease is < 0
    assert ax.get_xlabel() == "log2 PropRatio (LPS / Control)"
    # a decrease is blue, not red
    neuron = [p for t, p in zip(ax.get_yticklabels(), ax.patches) if t.get_text() == "Neuron"][0]
    assert neuron.get_facecolor()[2] > neuron.get_facecolor()[0]


def test_a_difference_is_drawn_as_it_is(qtbot):
    dialog = CompositionDialog(_dataset())
    qtbot.addWidget(dialog)
    ax = dialog.figure.axes[0]
    assert sorted(p.get_width() for p in ax.patches) == pytest.approx([-0.1, 0.0, 0.1])
    assert ax.get_xlabel().startswith("PropRatio (Treatment − Control")


def test_bundle_script_runs(qtbot, tmp_path):
    import subprocess
    import sys
    from utils.figure_bundle_export import export_figure_bundle

    dialog = CompositionDialog(_propeller())
    qtbot.addWidget(dialog)
    ctx = dialog.get_bundle_context()
    out = export_figure_bundle(ctx, tmp_path / "bundle", ctx["figure_slug"],
                               ctx["figure_title"], ctx["plot_type"])
    run = subprocess.run([sys.executable, str(out / "scripts" / "figure.py")],
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-800:]
    assert list((out / "outputs").glob("*.png"))


def test_cli_plot_without_mean_columns_reads_them_from_the_table():
    from matplotlib.figure import Figure
    from plots.composition import render_composition

    ax = Figure().add_subplot(111)
    render_composition(ax, _propeller().dataframe, {"mode": "ratio"})
    assert ax.get_xlabel() == "log2 PropRatio (LPS / Control)"
