"""Compare Datasets dialog (replaces the Filter/Compare panel's compare section).

Everything one comparison needs is chosen in the dialog; the main window runs it
with those parameters (not the Filter panel's hidden state), stores them in the
sheet recipe, and replays them when a project is reopened.
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pandas as pd
import pytest
from PyQt6.QtCore import Qt

import gui.main_window as mw
from gui.compare_dialog import DEFAULTS, GENE_LIST, GO_TERM, STATISTICS, CompareDialog, parse_items
from meta_fixtures import GO_TERMS, check_golden, de_datasets, go_datasets
from models.data_models import FilterCriteria


def _all():
    return {**de_datasets(), **go_datasets()}


def _names(dlg):
    return [dlg.dataset_list.item(i).text() for i in range(dlg.dataset_list.count())]


def _ok(dlg):
    from PyQt6.QtWidgets import QDialogButtonBox
    return dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def test_parse_items_splits_and_dedupes():
    assert parse_items("TP53, cdkn1a\nTP53\tMDM2;  ") == ["TP53", "cdkn1a", "MDM2"]
    assert parse_items("") == []


def test_lists_only_datasets_of_the_chosen_type_and_preselects(qtbot):
    dlg = CompareDialog(_all(), preselect=["DE_A", "DE_B"])
    qtbot.addWidget(dlg)
    assert dlg.comparison_type() == STATISTICS
    assert _names(dlg) == ["DE_A", "DE_B", "DE_C", "DE_M"]
    assert dlg.selected_names() == ["DE_A", "DE_B"]
    assert _ok(dlg)
    dlg.go_radio.setChecked(True)
    assert _names(dlg) == ["GO_1", "GO_2", "GO_3"] and dlg.selected_names() == []
    assert not _ok(dlg) and "Tick 2 or more" in dlg.status_label.text()
    dlg.all_btn.click()
    assert dlg.selected_names() == ["GO_1", "GO_2", "GO_3"] and _ok(dlg)
    dlg.none_btn.click()
    assert dlg.selected_names() == []


def test_type_follows_preselected_go_results(qtbot):
    dlg = CompareDialog(_all(), preselect=["GO_1", "GO_2"])
    qtbot.addWidget(dlg)
    assert dlg.comparison_type() == GO_TERM and dlg.selected_names() == ["GO_1", "GO_2"]
    only_go = CompareDialog(go_datasets())
    qtbot.addWidget(only_go)
    assert only_go.comparison_type() == GO_TERM


def test_statistics_params_union_intersection_and_defaults(qtbot):
    dlg = CompareDialog(_all(), preselect=["DE_A", "DE_B"],
                        defaults={"log2fc_min": 0.5, "adj_pvalue_max": 0.1, "common_only": True})
    qtbot.addWidget(dlg)
    assert dlg.params() == {
        "comparison_type": STATISTICS, "dataset_names": ["DE_A", "DE_B"],
        "log2fc_min": 0.5, "adj_pvalue_max": 0.1, "common_only": True,
        "include_unique": False, "cross_species": False}
    dlg.union_radio.setChecked(True)
    p = dlg.params()
    assert (p["common_only"], p["include_unique"]) == (False, True)


def test_species_warning_until_cross_species_is_ticked(qtbot):
    dlg = CompareDialog(_all(), preselect=["DE_A", "DE_M"])
    qtbot.addWidget(dlg)
    assert "Species differ (human, mouse)" in dlg.status_label.text() and _ok(dlg)
    dlg.cross_species_check.setChecked(True)
    assert "Species differ" not in dlg.status_label.text()


def test_gene_list_needs_genes_and_go_terms_are_optional(qtbot):
    dlg = CompareDialog(_all(), preselect=["DE_A", "DE_B"])
    qtbot.addWidget(dlg)
    dlg.genes_radio.setChecked(True)
    assert dlg.selected_names() == ["DE_A", "DE_B"]          # same DE list kept
    assert not _ok(dlg) and "Enter the genes" in dlg.status_label.text()
    dlg.gene_edit.setPlainText("TP53, MDM2")
    assert _ok(dlg)
    assert dlg.params() == {"comparison_type": GENE_LIST, "dataset_names": ["DE_A", "DE_B"],
                            "gene_list": ["TP53", "MDM2"]}
    go = CompareDialog(_all(), preselect=["GO_1", "GO_2"])
    qtbot.addWidget(go)
    assert _ok(go) and go.params()["term_ids"] == []
    go.term_edit.setPlainText("GO:0000001\nGO:0000002")
    assert go.params()["term_ids"] == ["GO:0000001", "GO:0000002"]


def test_no_eligible_datasets_message(qtbot):
    dlg = CompareDialog(de_datasets())
    qtbot.addWidget(dlg)
    dlg.go_radio.setChecked(True)
    assert "No GO/KEGG result datasets" in dlg.status_label.text() and not _ok(dlg)


# ─────────────────────────────────────────────────────────── main window

class _Win:
    _perform_basic_comparison = mw.MainWindow._perform_basic_comparison
    _compare_statistics = mw.MainWindow._compare_statistics
    _compare_go_terms = mw.MainWindow._compare_go_terms
    _compare_gene_list = mw.MainWindow._compare_gene_list
    _replay_comparison = mw.MainWindow._replay_comparison
    _show_meta_notice = mw.MainWindow._show_meta_notice
    _show_tab_of = mw.MainWindow._show_tab_of
    _compare_preselect = mw.MainWindow._compare_preselect
    _compare_dialog_defaults = mw.MainWindow._compare_dialog_defaults

    def __init__(self, criteria=None, selected=(), current=None):
        criteria = criteria or FilterCriteria()
        self.filter_panel = SimpleNamespace(get_filter_criteria=lambda: criteria)
        self.logger = logging.getLogger("compare-test")
        self.presenter = SimpleNamespace(datasets=_all(),
                                         current_dataset=SimpleNamespace(name=current) if current else None)
        self.dataset_manager = SimpleNamespace(selected_root_datasets=lambda: list(selected))
        self.tabs, self.tables, self.recipes, self.shown = [], [], [], []
        self.data_tabs = SimpleNamespace(indexOf=lambda t: self._made.index(t),
                                         setCurrentIndex=self.shown.append)
        self._made = []
        self._pending = None

    @property
    def _pending_sheet_recipe(self):
        return self._pending

    @_pending_sheet_recipe.setter
    def _pending_sheet_recipe(self, value):
        self._pending = value
        if value is not None:
            self.recipes.append(value)

    def _create_data_tab(self, name, sheet_type=None):
        self.tabs.append(name)
        self._made.append(object())
        return self._made[-1]

    def populate_table(self, table, df, dataset=None):
        self.tables.append(df)


@pytest.fixture
def no_boxes(monkeypatch):
    seen = []
    box = SimpleNamespace(**{k: (lambda *a, _k=k, **kw: seen.append((_k, a[1]))) for k in
                             ("information", "warning", "critical")})
    monkeypatch.setattr(mw, "QMessageBox", box)
    return seen


def test_dialog_params_drive_the_comparison_not_the_filter_panel(no_boxes):
    # Filter panel says intersection-irrelevant strict cutoffs; the dialog's params win
    win = _Win(FilterCriteria(log2fc_min=5.0, adj_pvalue_max=1e-9))
    params = {"comparison_type": STATISTICS, "dataset_names": ["DE_A", "DE_B"],
              "log2fc_min": 0.5, "adj_pvalue_max": 0.1, "common_only": True,
              "include_unique": False, "cross_species": False}
    win._perform_basic_comparison(["DE_A", "DE_B"], STATISTICS, params)
    check_golden("stats_common_AB", win.tables[0], drop_meta=True)
    assert win.recipes[0]["compare_params"] == params and win.recipes[0]["meta_stats"] is False
    # project replay uses the stored params again
    win._replay_comparison(["DE_A", "DE_B"], STATISTICS, win.recipes[0])
    pd.testing.assert_frame_equal(win.tables[1], win.tables[0])


def test_old_project_without_params_uses_filter_thresholds_and_default_options(no_boxes):
    win = _Win(FilterCriteria())
    win._replay_comparison(["DE_A", "DE_B", "DE_C"], STATISTICS,
                           {"comparison_type": STATISTICS, "meta_stats": False})
    check_golden("stats_union_ABC", win.tables[0], drop_meta=True)
    assert "compare_params" not in win.recipes[0]


def test_go_terms_and_gene_list_use_dialog_values(no_boxes):
    win = _Win(FilterCriteria(term_id_list=["GO:7777777"], gene_list=["NOPE"]))
    win._perform_basic_comparison(["GO_1", "GO_2", "GO_3"], GO_TERM,
                                  {"term_ids": GO_TERMS[:30] + ["GO:9999999"]})
    check_golden("go_terms_123", win.tables[0], drop_meta=True)
    sym = list(de_datasets()["DE_A"].dataframe["symbol"][:3])
    win._perform_basic_comparison(["DE_A", "DE_B"], GENE_LIST, {"gene_list": sym})
    assert win.tabs[-1] == "Comparison: Gene List (2 datasets)"
    assert list(win.tables[-1]["symbol"]) == sym          # dialog genes, not the panel's "NOPE"


def test_preselect_and_defaults(no_boxes):
    assert _Win(selected=["DE_A", "DE_C"], current="DE_B")._compare_preselect() == ["DE_A", "DE_C"]
    assert _Win(selected=["DE_A"], current="DE_B")._compare_preselect() == ["DE_B"]
    assert _Win()._compare_preselect() == []
    win = _Win(FilterCriteria(log2fc_min=0.7, adj_pvalue_max=0.01, gene_list=["TP53"]))
    win._last_compare_params = {"common_only": True, "include_unique": False,
                                "cross_species": True, "term_ids": ["GO:1"]}
    d = win._compare_dialog_defaults()
    assert d == {"common_only": True, "include_unique": False, "cross_species": True,
                 "log2fc_min": 0.7, "adj_pvalue_max": 0.01, "gene_list": ["TP53"],
                 "term_ids": ["GO:1"]}
    assert set(DEFAULTS) >= set(d)


# ─────────────────────────────────────────────────────────── dataset tree

def test_tree_multi_select_context_compare_and_sync(qtbot, monkeypatch):
    from PyQt6.QtWidgets import QApplication, QMenu
    from gui.dataset_tree_panel import DatasetTreePanel
    panel = DatasetTreePanel()
    qtbot.addWidget(panel)
    for i, name in enumerate(["DE_A", "DE_B", "DE_C"]):
        panel.add_root_dataset(name, {})
        panel.add_sheet(name, i, name, "whole")
    tree = panel.dataset_tree
    items = [tree.topLevelItem(i) for i in range(3)]
    items[0].setSelected(True)
    items[2].setSelected(True)
    assert panel.selected_root_datasets() == ["DE_A", "DE_C"]
    # switching tabs to a selected dataset keeps the multi-selection
    panel.sync_selection(2)
    assert panel.selected_root_datasets() == ["DE_A", "DE_C"]
    # switching to an unselected one selects only it
    panel.sync_selection(1)
    assert panel.selected_root_datasets() == ["DE_B"]
    # Ctrl+click selects without navigating
    sheets = []
    panel.sheet_selected.connect(sheets.append)
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier.ControlModifier))
    panel._on_item_clicked(items[0], 0)
    assert sheets == []
    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier.NoModifier))
    panel._on_item_clicked(items[0], 0)
    assert sheets == [0]
    # context menu: Compare selected (n)…
    items[0].setSelected(True)
    items[1].setSelected(True)
    emitted, texts = [], []
    panel.compare_requested.connect(emitted.append)

    def fake_exec(menu, *_a):
        act = menu.actions()[0]
        texts.append((act.text(), act.isEnabled()))
        act.trigger()
    monkeypatch.setattr(QMenu, "exec", fake_exec)
    panel._on_context_menu(tree.rect().center())
    assert texts[0][1] and texts[0][0].startswith("Compare selected (")
    assert emitted and len(emitted[0]) >= 2


def test_menu_action_and_button_open_the_dialog_without_crashing(qtbot, monkeypatch):
    """Regression: QAction.triggered passes `checked` (bool); it must not reach preselect."""
    from PyQt6.QtWidgets import QDialog
    import gui.compare_dialog as cd
    # closing the real window asks "quit?" (modal) — accept directly in the test
    monkeypatch.setattr(mw.MainWindow, "closeEvent", lambda self, event: event.accept())
    win = mw.MainWindow()
    qtbot.addWidget(win)
    win.presenter.datasets.update(de_datasets())
    opened = []

    def fake_exec(self):
        opened.append(self.selected_names())
        return QDialog.DialogCode.Rejected
    monkeypatch.setattr(cd.CompareDialog, "exec", fake_exec)
    win.compare_action.trigger()
    win.dataset_manager.compare_btn.click()      # ⇄ Compare… in the Datasets tree toolbar
    assert len(opened) == 2


def test_tree_compare_button_shows_selection_and_emits_it(qtbot):
    from gui.dataset_tree_panel import DatasetTreePanel
    panel = DatasetTreePanel()
    qtbot.addWidget(panel)
    for i, name in enumerate(["DE_A", "DE_B", "DE_C"]):
        panel.add_root_dataset(name, {})
        panel.add_sheet(name, i, name, "whole")
    emitted = []
    panel.compare_requested.connect(emitted.append)
    assert panel.compare_btn.text() == "▶ Compare…"
    panel.compare_btn.click()
    assert emitted == [[]]                       # main window then pre-ticks the current dataset
    tree = panel.dataset_tree
    tree.topLevelItem(0).setSelected(True)
    tree.topLevelItem(2).setSelected(True)
    assert panel.compare_btn.text() == "▶ Compare (2)…"
    panel.compare_btn.click()
    assert emitted[-1] == ["DE_A", "DE_C"]
    tree.clearSelection()
    assert panel.compare_btn.text() == "▶ Compare…"


def test_every_comparison_switches_to_its_new_tab(no_boxes):
    win = _Win()
    win._perform_basic_comparison(["DE_A", "DE_B"], STATISTICS, {
        "log2fc_min": 1.0, "adj_pvalue_max": 0.05, "common_only": False,
        "include_unique": True, "cross_species": False})
    sym = list(de_datasets()["DE_A"].dataframe["symbol"][:3])
    win._perform_basic_comparison(["DE_A", "DE_B"], GENE_LIST, {"gene_list": sym})
    win._perform_basic_comparison(["GO_1", "GO_2"], GO_TERM, {"term_ids": GO_TERMS[:5]})
    assert win.shown == [0, 1, 2]


def test_empty_term_ids_compare_every_term(no_boxes):
    """The dialog says "empty compares every term": it used to stop with
    "GO Term ID List Required"."""
    win = _Win()
    win._perform_basic_comparison(["GO_1", "GO_2"], GO_TERM, {"term_ids": []})
    assert not no_boxes and len(win.tables) == 1
    ds = go_datasets()
    every = set(ds["GO_1"].dataframe["term_id"].str.upper()) | set(
        ds["GO_2"].dataframe["term_id"].str.upper())
    assert set(win.tables[0]["term_id"].str.upper()) == every
