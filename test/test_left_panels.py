"""Left-panel layout after the Compare / RNA+ATAC moves.

- The Filter panel only filters the current sheet: two tabs (Gene List,
  Statistical), each with its own Apply Filter button, and an
  "Applies to: dataset › sheet" line.
- RNA + ATAC integration is a dialog (Analysis → Integrate RNA + ATAC...):
  a setup step (datasets, method) and then the Integration Workbench.
"""
from __future__ import annotations

import sys

import pandas as pd
import pytest
from PyQt6.QtWidgets import QDialog, QDialogButtonBox

import gui.main_window as mw
from gui.filter_panel import FilterPanel
from gui.multi_omics_setup_dialog import MultiOmicsSetupDialog, PROMOTER_ONLY
from models.data_models import Dataset, DatasetType


def _ds(name, kind):
    return Dataset(name=name, dataset_type=kind,
                   dataframe=pd.DataFrame({"gene_id": ["G1"], "log2fc": [1.0], "padj": [0.01]}))


DE, ATAC, GO = (DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.ATAC_SEQ,
                DatasetType.GO_ANALYSIS)


# ───────────────────────────────────────────────────────────── filter panel

def test_filter_panel_has_two_tabs_each_with_its_own_apply(qtbot):
    panel = FilterPanel()
    qtbot.addWidget(panel)
    tabs = panel.filter_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["🧬 Gene List", "📊 Statistical"]
    assert tabs.widget(0).isAncestorOf(panel.apply_gene_btn)
    assert tabs.widget(1).isAncestorOf(panel.apply_stats_btn)
    fired = []
    panel.filter_requested.connect(lambda: fired.append(tabs.currentIndex()))
    panel.apply_gene_btn.click()
    tabs.setCurrentIndex(1)
    panel.apply_stats_btn.click()
    assert fired == [0, 1]
    assert not hasattr(panel, "add_multi_omics_tab")


def test_filter_panel_applies_to_line(qtbot):
    panel = FilterPanel()
    qtbot.addWidget(panel)
    assert panel.target_label.text() == "Applies to: (open a dataset first)"
    panel.set_target("DE_A › Whole Dataset")
    assert panel.target_label.text() == "Applies to: DE_A › Whole Dataset"


# ───────────────────────────────────────────────────────── RNA + ATAC setup

def _ok(dlg):
    return dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def test_setup_lists_de_and_atac_and_preselects(qtbot):
    data = {"DE_A": _ds("DE_A", DE), "DE_B": _ds("DE_B", DE),
            "ATAC_1": _ds("ATAC_1", ATAC), "ATAC_2": _ds("ATAC_2", ATAC), "GO_1": _ds("GO_1", GO)}
    dlg = MultiOmicsSetupDialog(data, preselect=["ATAC_2", "DE_B"])
    qtbot.addWidget(dlg)
    rna = [dlg.rna_combo.itemText(i) for i in range(dlg.rna_combo.count())]
    atac = [dlg.atac_combo.itemText(i) for i in range(dlg.atac_combo.count())]
    assert rna == ["DE_A", "DE_B"] and atac == ["ATAC_1", "ATAC_2"]
    assert dlg.params() == {"rna_name": "DE_B", "atac_name": "ATAC_2",
                            "method": "nearest_gene", "tss_window": 2000}
    assert _ok(dlg) and dlg.status_label.text() == ""
    assert not dlg.tss_spin.isEnabled()
    dlg.method_combo.setCurrentIndex(dlg.method_combo.findData(PROMOTER_ONLY))
    assert dlg.tss_spin.isEnabled() and dlg.params()["method"] == PROMOTER_ONLY


def test_setup_without_atac_type_falls_back_but_never_same_dataset(qtbot):
    data = {"DE_A": _ds("DE_A", DE), "DE_B": _ds("DE_B", DE)}
    dlg = MultiOmicsSetupDialog(data, preselect=["DE_A"])
    qtbot.addWidget(dlg)
    assert dlg.rna_combo.currentText() == "DE_A"
    assert dlg.atac_combo.currentText() == "DE_B"
    assert "No dataset is typed ATAC-seq" in dlg.status_label.text() and _ok(dlg)
    dlg.atac_combo.setCurrentText("DE_A")
    assert not _ok(dlg) and "two different" in dlg.status_label.text()


def test_setup_needs_a_de_dataset(qtbot):
    dlg = MultiOmicsSetupDialog({"ATAC_1": _ds("ATAC_1", ATAC)})
    qtbot.addWidget(dlg)
    assert not _ok(dlg) and "DE (RNA-seq)" in dlg.status_label.text()


# ───────────────────────────────────────────────────────────── main window

@pytest.fixture
def window(qtbot, monkeypatch):
    monkeypatch.setattr(mw.MainWindow, "closeEvent", lambda self, event: event.accept())
    win = mw.MainWindow()
    qtbot.addWidget(win)
    return win


def test_left_panel_no_longer_hosts_compare_or_rna_atac(window):
    assert window.findChildren(type(window.filter_panel))[0].filter_tabs.count() == 2
    assert not hasattr(window, "multi_omics_panel") and not hasattr(window, "compare_btn")
    assert window.dataset_manager.compare_btn.text() == "▶ Compare…"
    assert window._menu_filter_action.text() == "Filter"


def test_integrate_menu_opens_setup_then_workbench_and_remembers(window, monkeypatch):
    import gui.multi_omics_workbench_dialog as wb
    window.presenter.datasets.update({"DE_A": _ds("DE_A", DE), "ATAC_1": _ds("ATAC_1", ATAC)})
    seen = []

    def setup_exec(self):
        seen.append(("setup", self.params()))
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(MultiOmicsSetupDialog, "exec", setup_exec)

    class FakeWorkbench:
        def __init__(self, **kw):
            seen.append(("workbench", kw))
            from types import SimpleNamespace
            self.integration_apply_requested = SimpleNamespace(connect=lambda f: setattr(self, "apply", f))

        def exec(self):
            # user applies with tighter cutoffs
            self.apply("DE_A", "ATAC_1", "nearest_gene", 2000, 0.01, 2.0, 0.05, 1.0)
    monkeypatch.setattr(wb, "MultiOmicsWorkbenchDialog", FakeWorkbench)
    applied = []
    monkeypatch.setattr(window.presenter, "integrate_datasets", lambda **kw: applied.append(kw))

    window.integrate_action.trigger()
    assert seen[0] == ("setup", {"rna_name": "DE_A", "atac_name": "ATAC_1",
                                 "method": "nearest_gene", "tss_window": 2000})
    kw = seen[1][1]
    assert kw["rna_dataset"].name == "DE_A" and kw["atac_dataset"].name == "ATAC_1"
    assert (kw["rna_padj"], kw["rna_lfc"]) == (0.05, 1.0)
    assert applied and applied[0]["rna_padj"] == 0.01
    # next time the workbench starts from the cutoffs that were applied
    window.integrate_action.trigger()
    assert (seen[3][1]["rna_padj"], seen[3][1]["rna_lfc"]) == (0.01, 2.0)


def test_applies_to_follows_the_current_dataset(window):
    table = window._create_data_tab("Whole Dataset")
    idx = window.data_tabs.indexOf(table)
    window.tab_data[idx]["dataset"] = _ds("DE_A", DE)
    window._update_atac_ui(idx)          # what the presenter calls after loading / switching
    assert window.filter_panel.target_label.text() == "Applies to: DE_A › Whole Dataset"


@pytest.mark.skipif(sys.platform != "linux",
                    reason="pixel widths depend on the platform's fonts and widget style; "
                           "the 320 px limit is calibrated on Linux (276 px for every type)")
@pytest.mark.parametrize("kind", [DE, ATAC, GO, DatasetType.COMPOSITION,
                                  DatasetType.MULTI_OMICS])
def test_filter_panel_stays_narrow_for_every_dataset_type(qtbot, kind):
    """Every section is one control per line, so the panel fits ~280 px (was 360 px fixed).
    Guard against a new wide row silently widening the left panel again."""
    panel = FilterPanel()
    qtbot.addWidget(panel)
    df = pd.DataFrame({"gene_id": ["G1"], "log2fc": [1.0], "adj_pvalue": [0.01],
                       "annotation": ["Promoter"], "term_id": ["GO:1"], "fdr": [0.01],
                       "gene_set": ["UP"], "concordance": ["Discordant_RNA_DOWN_ATAC_UP"]})
    panel.update_for_dataset(Dataset(name="X", dataset_type=kind, dataframe=df))
    panel.show()
    assert panel.minimumSizeHint().width() <= 320


def test_rna_atac_sheet_filters_by_concordance(window, qtbot):
    """Statistical filter on an RNA-ATAC integrated sheet: a concordance category
    (the DE section, whose columns the sheet does not have, is hidden)."""
    from models.multi_omics_dataset import IntegratedColumns as IC
    df = pd.DataFrame({
        IC.GENE_SYMBOL: ["A", "B", "C", "D", "E"],
        IC.CONCORDANCE: ["Concordant_Both_UP", "Concordant_Both_DOWN", "RNA_only",
                         "Discordant_RNA_UP_ATAC_DOWN", "Not_significant"],
    })
    ds = Dataset(name="Multi-Omics", dataset_type=DatasetType.MULTI_OMICS, dataframe=df)
    panel = window.filter_panel
    panel.update_for_dataset(ds)
    assert not panel.mo_filter_widget.isHidden() and panel.de_filter_widget.isHidden()
    combo = panel.mo_concordance_combo
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert labels[:3] == ["All (5)", "Concordant (up + down) (2)", "Concordant, both up (1)"]
    combo.setCurrentIndex(combo.findData("concordant"))
    panel.filter_tabs.setCurrentIndex(1)
    criteria = panel.get_filter_criteria()
    assert criteria.mo_concordance == "concordant"
    assert criteria.to_dict()["mo_concordance"] == "concordant"
    window.presenter.current_dataset = ds
    out = []
    window.presenter.filter_completed.connect(lambda d, name: out.append((d, name)))
    window.presenter.apply_filter(criteria)
    assert out and list(out[0][0][IC.GENE_SYMBOL]) == ["A", "B"]
    assert out[0][1] == "Filtered: Concordant (up + down) (2)"
    # the same filter without the GUI (FilterService, used by the CLI / AI agent)
    from services.filter_service import FilterService
    from models.data_models import FilterCriteria
    got = FilterService().filter(ds, FilterCriteria(mo_concordance="discordant"))
    assert list(got[IC.GENE_SYMBOL]) == ["D"]



def test_a_filtered_rna_atac_sheet_can_be_filtered_again(window, monkeypatch):
    boxes = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(mw.QMessageBox, kind, lambda *a, _k=kind, **k: boxes.append((_k, a[1:])))
    from models.multi_omics_dataset import IntegratedColumns as IC
    from models.data_models import FilterCriteria
    df = pd.DataFrame({IC.GENE_SYMBOL: ["A", "B", "C"],
                       IC.CONCORDANCE: ["Concordant_Both_UP", "Concordant_Both_DOWN", "RNA_only"]})
    ds = Dataset(name="Multi-Omics", dataset_type=DatasetType.MULTI_OMICS, dataframe=df)
    name = "Filtered: Concordant (up + down) (2)"
    table = window._create_data_tab(name)
    window.populate_table(table, df.iloc[:2], ds)
    idx = window.data_tabs.indexOf(table)
    window.data_tabs.setCurrentIndex(idx)
    window._filter_current_tab(FilterCriteria(mo_concordance="Concordant_Both_DOWN"), name, table)
    tabs = window.data_tabs
    names = [tabs.tabText(i) for i in range(tabs.count())]
    i = names.index(f"Filtered: {name} - Concordant, both down")
    assert not boxes
    assert list(tabs.widget(i).model().dataframe()[IC.GENE_SYMBOL]) == ["B"]
