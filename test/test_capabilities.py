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
