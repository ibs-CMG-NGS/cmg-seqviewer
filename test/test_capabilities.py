"""services/capabilities.py: which analyses the data allows, and the places that show it."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from models.data_models import Dataset, DatasetType as T
from services.capabilities import (ANALYSES, LIMITED, READY, UNAVAILABLE, Context,
                                   capabilities)

ROOT = Path(__file__).resolve().parents[1]


def _de(name="DE", se=True):
    df = pd.DataFrame({"symbol": ["A", "B"], "gene_id": ["A", "B"], "log2fc": [1.0, -1.0],
                       "pvalue": [0.01, 0.2], "adj_pvalue": [0.02, 0.3]})
    if se:
        df["lfcse"] = 0.1
    return Dataset(name=name, dataset_type=T.DIFFERENTIAL_EXPRESSION, dataframe=df)


def _atac(name="DA", drop=()):
    df = pd.DataFrame({"peak_id": ["p1"], "log2fc": [1.0], "adj_pvalue": [0.01],
                       "nearest_gene": ["A"], "distance_to_tss": [100], "base_mean": [5.0],
                       "annotation": ["Promoter"]}).drop(columns=list(drop))
    return Dataset(name=name, dataset_type=T.ATAC_SEQ, dataframe=df)


def _go(name="GO"):
    return Dataset(name=name, dataset_type=T.GO_ANALYSIS, dataframe=pd.DataFrame(
        {"term_id": ["GO:1"], "description": ["t"], "fdr": [0.01], "gene_count": [3]}))


def _states(**ctx):
    return {c.key: c for c in capabilities(Context(**ctx))}


def test_nothing_loaded_allows_nothing_and_every_reason_is_given():
    for cap in capabilities(Context()):
        assert cap.state == UNAVAILABLE and cap.reasons, cap.key


@pytest.mark.parametrize("loaded, state", [
    ([_de()], UNAVAILABLE), ([_atac()], UNAVAILABLE), ([_de(), _atac()], READY),
    ([_de(), _atac(drop=["nearest_gene"])], UNAVAILABLE),
    ([_de(), _atac(drop=["distance_to_tss"])], LIMITED),
])
def test_integrate(loaded, state):
    assert _states(loaded=tuple(loaded))["integrate"].state == state


@pytest.mark.parametrize("loaded, state", [
    ([_de("a")], UNAVAILABLE), ([_de("a"), _go()], UNAVAILABLE),
    ([_de("a"), _de("b")], READY), ([_go("a"), _go("b")], READY),
    ([_de("a"), _de("b", se=False)], LIMITED),
])
def test_meta_analysis(loaded, state):
    assert _states(loaded=tuple(loaded))["meta_analysis"].state == state


def test_tab_analyses_follow_the_open_tab():
    on_de = _states(current=_de(), loaded=(_de(), _go()))
    on_go = _states(current=_go(), loaded=(_de(), _go()))
    assert on_de["volcano"].available and not on_de["go_dotplot"].available
    assert on_go["go_dotplot"].available and not on_go["volcano"].available
    assert not on_go["cluster_go"].available                 # needs a Filtered: sheet
    assert _states(current=_go(), tab_title="Filtered: GO")["cluster_go"].available


def test_missing_column_is_named():
    cap = _states(current=_atac(drop=["distance_to_tss"]))["tss_distance"]
    assert cap.state == UNAVAILABLE and "distance_to_tss" in cap.reasons[0]


def test_help_table_lists_the_same_analyses():
    text = (ROOT / "docs/user/help/02a-available-analyses.md").read_text(encoding="utf-8")
    rows = [tuple(c.strip() for c in line.strip("|").split("|"))[:3]
            for line in text.splitlines() if re.match(r"^\| .* → ", line)]
    assert rows == [(s.title, s.menu, s.needs) for s in ANALYSES]


def test_menus_are_disabled_with_the_reason(qtbot, monkeypatch):
    from gui.main_window import MainWindow
    # the real closeEvent asks for confirmation (a modal box nobody answers here)
    monkeypatch.setattr(MainWindow, "closeEvent", lambda self, event: event.accept())
    win = MainWindow()
    qtbot.addWidget(win)
    assert set(win._CAPABILITY_ACTIONS.values()) == {s.key for s in ANALYSES}
    for attr in win._CAPABILITY_ACTIONS:
        assert hasattr(win, attr), attr
    win.presenter.datasets.clear()
    win._refresh_capabilities()
    assert not win.integrate_action.isEnabled()
    assert "ATAC-seq" in win.integrate_action.toolTip()
    win.presenter.datasets.update({"DE": _de(), "DA": _atac()})
    win._refresh_capabilities()
    assert win.integrate_action.isEnabled()
    assert "Not available" not in win.integrate_action.toolTip()


def test_dialog_can_hide_what_is_not_available(qtbot):
    from gui.available_analyses_dialog import AvailableAnalysesDialog
    caps = capabilities(Context(current=_de(), loaded=(_de(),)))
    dlg = AvailableAnalysesDialog(caps)
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() == len(ANALYSES)
    dlg.unavailable_check.setChecked(False)
    assert dlg.table.rowCount() == sum(c.available for c in caps)


def test_cli_gives_the_same_judgement_without_qt(tmp_path):
    de, da = tmp_path / "de.csv", tmp_path / "da.parquet"
    _de().dataframe.to_csv(de, index=False)
    _atac().dataframe.to_parquet(da)
    code = ("import sys; sys.path.insert(0, 'src'); import cli; "
            "rc = cli.main(sys.argv[1:]); "
            "assert not any(m.startswith('PyQt6') for m in sys.modules), 'Qt was imported'; "
            "sys.exit(rc)")
    run = subprocess.run([sys.executable, "-c", code, "capabilities", str(de), str(da), "--json"],
                         capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert run.returncode == 0, run.stderr[-800:]
    report = json.loads(run.stdout)
    assert [d["dataset_type"] for d in report["datasets"]] == [
        "differential_expression", "atac_seq"]
    states = {c["key"]: c["state"] for c in report["across_datasets"]}
    expected = {s.key: _states(loaded=(_de(), _atac()))[s.key].state
                for s in ANALYSES if s.scope == "loaded"}
    assert states == expected


# ── the judgement against what the menu handlers really do ───────────────────
def _tabs():
    """One dataset of every type the app opens (name → dataset)."""
    n = 12
    g = [f"G{i}" for i in range(n)]
    stat = {"log2fc": [(-1.0) ** i * i for i in range(n)], "pvalue": [0.01] * n,
            "adj_pvalue": [0.02] * n, "base_mean": [9.0 + i for i in range(n)], "lfcse": 0.2}
    samples = {f"{c}_{i}": [float(i + j) for j in range(n)] for c in "AB" for i in (1, 2, 3)}
    rows = {
        "DE": (T.DIFFERENTIAL_EXPRESSION, {"gene_id": g, "symbol": g, **stat}),
        "DE samples": (T.DIFFERENTIAL_EXPRESSION, {"gene_id": g, "symbol": g, **stat, **samples}),
        "Multi-Group": (T.MULTI_GROUP, {"gene_id": g, "symbol": g, "adj_pvalue": 0.02, **samples}),
        "ATAC": (T.ATAC_SEQ, {"peak_id": g, "nearest_gene": g, "distance_to_tss": range(n),
                              "annotation": "Promoter", **stat}),
        "ATAC bare": (T.ATAC_SEQ, {"peak_id": g, "log2fc": stat["log2fc"], "adj_pvalue": 0.02}),
        "GO": (T.GO_ANALYSIS, {"term_id": g, "description": g, "fdr": 0.01, "gene_count": 5,
                               "ontology": "BP", "gene_set": "UP", "fold_enrichment": 2.0,
                               "gene_symbols": "G1/G2"}),
        "Multi-Omics": (T.MULTI_OMICS, {
            "symbol": g, "rna_log2fc": 1.0, "rna_padj": 0.01, "peak_count": 1,
            "atac_log2fc_mean": 1.0, "atac_log2fc_max": 1.0, "atac_padj_min": 0.01,
            "concordance": "Concordant_UP", "regulatory_status": "x"}),
        "Motif": (T.MOTIF_ENRICHMENT, {"motif_name": g, "motif_id": g, "motif_pvalue": 0.01,
                                       "motif_qvalue": 0.01, "log_pvalue": -5.0}),
        "Footprint": (T.TF_FOOTPRINT, {"fp_motif_name": g, "fp_motif_id": g, "cond1_score": 1.0,
                                       "cond2_score": 2.0, "fp_change": 0.5, "fp_pvalue": 0.01}),
        "chromVAR": (T.CHROMVAR_DIFF_TF, {
            "chromvar_motif_id": g, "chromvar_tf_name": g, "chromvar_delta": 1.0,
            "chromvar_pvalue": 0.01, "chromvar_padj": 0.01}),
        "Composition": (T.COMPOSITION, {"cell_type": g, "PropMean.x": 0.4, "PropMean.y": 0.6,
                                        "prop_ratio": 0.2, "fdr": 0.01}),
        "Summary": (T.EXPRESSION_SUMMARY, {"gene_id": g, "gene_name": g, "CT1": 1.0, "CT2": 2.0}),
        "Distribution": (T.EXPRESSION_DISTRIBUTION, {
            "gene_id": g, "gene_name": g, "cell_type": "c", "sample": "s", "condition": "x",
            "mean_expression": 1.0, "n_cells": 9, "pct_expressing": 50.0}),
    }
    return {name: Dataset(name=name, dataset_type=kind, dataframe=pd.DataFrame(cols))
            for name, (kind, cols) in rows.items()}


# these open on any table of the right kind and then only say that columns are missing
_OPENS_EMPTY = {"heatmap", "pca", "tss_distance", "ma_plot"}


@pytest.mark.parametrize("name", list(_tabs()))
def test_judgement_matches_the_handlers(qtbot, monkeypatch, name):
    """Trigger every tab action on a tab of each type: what is judged available opens,
    and nothing that opens is judged unavailable (that would take a feature away)."""
    from PyQt6.QtWidgets import QDialog, QMessageBox
    from gui.main_window import MainWindow
    opened = []
    monkeypatch.setattr(MainWindow, "closeEvent", lambda self, event: event.accept())
    monkeypatch.setattr(QDialog, "exec", lambda self: opened.append(type(self).__name__) or 0)
    for box in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, box, staticmethod(lambda *a, **k: None))
    ds = _tabs()[name]
    win = MainWindow()
    qtbot.addWidget(win)
    win.presenter.datasets[name] = ds
    table = win._create_data_tab(name)
    win.data_tabs.setCurrentWidget(table)        # the tab is shown before it has data
    win.populate_table(table, ds.dataframe, ds)
    win.presenter.current_dataset = ds           # as loading does
    keys = {s.key for s in ANALYSES if s.scope == "tab"}
    judged = {k: getattr(win, a).isEnabled() for a, k in win._CAPABILITY_ACTIONS.items()
              if k in keys}
    actual = {}
    for attr, key in win._CAPABILITY_ACTIONS.items():
        if key in keys:
            opened.clear()
            getattr(win, attr).setEnabled(True)
            getattr(win, attr).trigger()
            actual[key] = bool(opened)
    wrong = {k: (judged[k], actual[k]) for k in keys
             if judged[k] != actual[k] and not (k in _OPENS_EMPTY and actual[k])}
    assert not wrong, f"{name}: key: (judged, opened) = {wrong}"


def test_plots_that_would_be_empty_are_not_offered():
    tabs = _tabs()
    for key, without, with_ in [("heatmap", "DE", "DE samples"), ("pca", "DE", "Multi-Group"),
                                ("heatmap", "ATAC", "Multi-Group"),
                                ("tss_distance", "ATAC bare", "ATAC"),
                                ("ma_plot", "ATAC bare", "ATAC")]:
        assert not _states(current=tabs[without])[key].available, (key, without)
        assert _states(current=tabs[with_])[key].available, (key, with_)
