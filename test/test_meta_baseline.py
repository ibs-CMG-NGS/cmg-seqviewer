"""P0 baseline: pin the GUI cross-dataset output against golden CSVs.

Runs the MainWindow methods exactly as the GUI does (with a stand-in ``self``):

- Analysis → Meta-analysis (``_run_meta_analysis``) must equal the goldens.
- Compare → Statistics / GO Term (``_compare_statistics`` / ``_compare_go_terms``)
  merges only, so it must equal the goldens without their ``meta_*`` columns.

The goldens were pinned from the pre-refactor GUI code (P0) and must keep
passing unchanged.

Regenerate (only when an output change is intended and reviewed):
    CMG_REGEN_META_GOLDEN=1 pytest test/test_meta_baseline.py
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from models.data_models import FilterCriteria
from meta_fixtures import GO_TERMS, check_golden as _check_golden, de_datasets, go_datasets

pytest.importorskip("PyQt6")
import gui.main_window as mw  # noqa: E402



class _FakeWindow:
    """Minimal stand-in for MainWindow: the attributes the compare methods touch."""

    _show_meta_notice = mw.MainWindow._show_meta_notice
    _show_tab_of = mw.MainWindow._show_tab_of
    _compare_statistics = mw.MainWindow._compare_statistics
    _compare_go_terms = mw.MainWindow._compare_go_terms
    _run_meta_analysis = mw.MainWindow._run_meta_analysis

    def __init__(self, criteria):
        self.filter_panel = SimpleNamespace(get_filter_criteria=lambda: criteria)
        self.logger = logging.getLogger("meta-baseline")
        self.tabs, self.tables = [], []
        self.data_tabs = SimpleNamespace(indexOf=lambda _t: -1, setCurrentIndex=lambda _i: None)
        self.presenter = SimpleNamespace(datasets={**de_datasets(), **go_datasets()})
        self.recipes = []

    @property
    def _pending_sheet_recipe(self):
        return self.recipes[-1] if self.recipes else None

    @_pending_sheet_recipe.setter
    def _pending_sheet_recipe(self, value):
        if value is not None:
            self.recipes.append(value)

    def _create_data_tab(self, name, sheet_type=None):
        self.tabs.append(name)
        return object()

    def populate_table(self, table, df, dataset=None):
        self.tables.append((df, dataset))


@pytest.fixture
def messages(monkeypatch):
    """Capture QMessageBox calls (no QApplication needed)."""
    seen = []

    class _Box:
        @staticmethod
        def information(_parent, title, text, *a, **k):
            seen.append(("information", title, text))

        @staticmethod
        def warning(_parent, title, text, *a, **k):
            seen.append(("warning", title, text))

        @staticmethod
        def critical(_parent, title, text, *a, **k):
            seen.append(("critical", title, text))

    monkeypatch.setattr(mw, "QMessageBox", _Box)
    return seen


def _run_stats(names, criteria, *, common_only=False, include_unique=True, cross_species=False):
    """Compare → Statistics with the Compare dialog's parameters."""
    ds = de_datasets()
    win = _FakeWindow(criteria)
    params = {"log2fc_min": criteria.log2fc_min, "adj_pvalue_max": criteria.adj_pvalue_max,
              "common_only": common_only, "include_unique": include_unique,
              "cross_species": cross_species}
    win._compare_statistics([ds[n] for n in names], params)
    assert len(win.tables) == 1
    return win


def _run_meta(names, **params):
    win = _FakeWindow(FilterCriteria())
    win._run_meta_analysis(names, params)
    assert len(win.tables) == 1
    return win


META = {"meta_pvalue_fisher", "meta_fdr_fisher", "meta_effect_log2fc", "meta_i2"}


# ── Analysis → Meta-analysis ─────────────────────────────────────────────────

def test_meta_union_three_human(messages):
    win = _run_meta(["DE_A", "DE_B", "DE_C"], level="genes")
    df, _ = win.tables[0]
    assert win.tabs == ["Meta-analysis: Genes (3 datasets)"]
    assert META <= set(df.columns)
    assert win.recipes[-1]["comparison_type"] == "meta_genes"
    _check_golden("stats_union_ABC", df)


def test_meta_common_only_relaxed_cutoffs(messages):
    win = _run_meta(["DE_A", "DE_B"], level="genes", log2fc_min=0.5, adj_pvalue_max=0.1,
                    common_only=True)
    df, _ = win.tables[0]
    assert (df["Status"] == "Common").all()
    _check_golden("stats_common_AB", df)


def test_meta_discordant_genes_flagged(messages):
    """Behaviour worth knowing before P4: Fisher ignores direction."""
    win = _run_meta(["DE_A", "DE_B"], level="genes")
    df, _ = win.tables[0]
    disc = df[df["meta_direction"] == "discordant"]
    assert len(disc) > 0
    # some discordant genes are still "significant" by the Fisher meta FDR today
    assert (disc["meta_fdr_fisher"] < 0.05).any()


def test_meta_cross_species(messages):
    win = _run_meta(["DE_A", "DE_M"], level="genes", cross_species=True)
    df, _ = win.tables[0]
    assert any(m[0] == "information" and "human ortholog" in m[2] for m in messages)
    assert not df["symbol"].astype(str).str.match(r"^[A-Z][a-z]").any()  # mouse symbols remapped
    _check_golden("stats_cross_species_AM", df)


def test_meta_go_terms_three(messages):
    win = _run_meta(["GO_1", "GO_2", "GO_3"], level="terms",
                    term_ids=GO_TERMS[:30] + ["GO:9999999"], include_truncated=True)
    df, dataset = win.tables[0]
    assert win.tabs == ["Meta-analysis: GO Terms (3 datasets)"]
    assert dataset.metadata["is_go_comparison"] is True
    _check_golden("go_terms_123", df)


# ── Compare (merge only, never meta) ─────────────────────────────────────────

def test_compare_stats_union_is_golden_without_meta(messages):
    win = _run_stats(["DE_A", "DE_B", "DE_C"], FilterCriteria())
    df, _ = win.tables[0]
    assert win.tabs == ["Comparison: Statistics (3 datasets)"]
    assert not any(c.startswith("meta_") for c in df.columns)
    _check_golden("stats_union_ABC", df, drop_meta=True)


def test_compare_stats_common_only(messages):
    crit = FilterCriteria(log2fc_min=0.5, adj_pvalue_max=0.1)
    win = _run_stats(["DE_A", "DE_B"], crit, common_only=True)
    df, _ = win.tables[0]
    _check_golden("stats_common_AB", df, drop_meta=True)


def test_compare_cross_species(messages):
    win = _run_stats(["DE_A", "DE_M"], FilterCriteria(), cross_species=True)
    df, _ = win.tables[0]
    _check_golden("stats_cross_species_AM", df, drop_meta=True)


def test_compare_same_experiment_has_no_warning(messages):
    """Compare never warns about shared controls — it does not combine p-values."""
    from test_meta_p2 import _de
    win = _FakeWindow(FilterCriteria())
    win._compare_statistics([_de("A vs CONTROL"), _de("B vs CONTROL")])
    assert messages == []
    assert not any(c.startswith("meta_") for c in win.tables[0][0].columns)


def test_compare_go_terms_three(messages):
    ds = go_datasets()
    crit = FilterCriteria(term_id_list=GO_TERMS[:30] + ["GO:9999999"])
    win = _FakeWindow(crit)
    win._compare_go_terms([ds["GO_1"], ds["GO_2"], ds["GO_3"]])
    df, dataset = win.tables[0]
    assert win.tabs == ["Comparison: GO Terms (3 datasets)"]
    assert dataset.metadata["is_go_comparison"] is True
    assert "GO:9999999" not in set(df["term_id"])
    _check_golden("go_terms_123", df, drop_meta=True)


# ── project replay ───────────────────────────────────────────────────────────

class _ReplayWindow(_FakeWindow):
    _replay_comparison = mw.MainWindow._replay_comparison
    _legacy_meta_params = mw.MainWindow._legacy_meta_params

    def _perform_basic_comparison(self, names, ctype, params=None):
        self.tabs.append(f"compare:{ctype}")
        self.compare_params = params


def test_replay_routes_new_legacy_and_meta_recipes(messages):
    win = _ReplayWindow(FilterCriteria())
    names = ["DE_A", "DE_B", "DE_C"]
    # new project: Compare sheet → merge only
    win._replay_comparison(names, "statistics", {"comparison_type": "statistics",
                                                  "meta_stats": False})
    # meta sheet → meta with its stored settings
    win._replay_comparison(names, "meta_genes", {"meta_params": {"level": "genes"}})
    # older project: Statistics sheet had meta columns → restored as meta-analysis
    win._replay_comparison(names, "statistics", {"comparison_type": "statistics"})
    assert win.tabs == ["compare:statistics", "Meta-analysis: Genes (3 datasets)",
                        "Meta-analysis: Genes (3 datasets)"]
    _check_golden("stats_union_ABC", win.tables[-1][0])
