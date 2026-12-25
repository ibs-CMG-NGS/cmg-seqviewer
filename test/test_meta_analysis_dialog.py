"""Analysis → Meta-analysis dialog: dataset list per level, experiment check, params."""
import pytest

pytest.importorskip("PyQt6")

from gui.meta_analysis_dialog import MetaAnalysisDialog  # noqa: E402
from meta_fixtures import go_datasets  # noqa: E402
from test_meta_p2 import _de  # noqa: E402


def _datasets():
    return {"A vs CONTROL": _de("A vs CONTROL"), "B vs CONTROL": _de("B vs CONTROL"),
            "C vs Cont": _de("C vs Cont", organism="human"), **go_datasets()}


def test_lists_datasets_of_the_chosen_level(qtbot):
    dlg = MetaAnalysisDialog(_datasets())
    qtbot.addWidget(dlg)
    names = [dlg.dataset_list.item(i).text() for i in range(dlg.dataset_list.count())]
    assert names == ["A vs CONTROL", "B vs CONTROL", "C vs Cont"]
    dlg.terms_radio.setChecked(True)
    names = [dlg.dataset_list.item(i).text() for i in range(dlg.dataset_list.count())]
    assert names == ["GO_1", "GO_2", "GO_3"]


def test_run_needs_two_and_shared_control_is_flagged(qtbot):
    dlg = MetaAnalysisDialog(_datasets(), log2fc_min=0.5, adj_pvalue_max=0.1)
    qtbot.addWidget(dlg)
    ok = dlg.buttons.button(dlg.buttons.StandardButton.Ok)
    assert not ok.isEnabled()
    dlg.set_checked(["A vs CONTROL", "B vs CONTROL"])
    assert ok.isEnabled()
    assert "Possible shared control" in dlg.experiment_label.text()
    dlg.set_checked(["A vs CONTROL", "C vs Cont"])
    assert "come from different experiments" in dlg.experiment_label.text()
    assert dlg.params() == {"level": "genes", "log2fc_min": 0.5, "adj_pvalue_max": 0.1,
                            "common_only": False, "cross_species": False,
                            "representatives": [], "stouffer_weights": "equal",
                            "sample_sizes": {}, "tau2_method": "DL", "ci_method": "wald",
                            "prediction_interval": False}


def test_term_params(qtbot):
    dlg = MetaAnalysisDialog(_datasets())
    qtbot.addWidget(dlg)
    dlg.terms_radio.setChecked(True)
    dlg.term_ids_edit.setPlainText("GO:0000001, GO:0000002\nhsa04110")
    assert dlg.params() == {"level": "terms", "term_ids": ["GO:0000001", "GO:0000002", "hsa04110"],
                            "term_fdr_max": 0.05, "include_truncated": False,
                            "representatives": [], "stouffer_weights": "equal",
                            "sample_sizes": {}}
