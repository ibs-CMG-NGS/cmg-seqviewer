"""P0 baseline: pin the current GUI cross-dataset meta-analysis output.

Runs ``MainWindow._compare_statistics`` / ``_compare_go_terms`` exactly as the
GUI does (with a stand-in ``self``) and compares the produced comparison
table against golden CSVs. P1 of docs/planning/META_ANALYSIS_ROADMAP.md moves
this logic into a Qt-free service; these goldens must keep passing unchanged.

Regenerate (only when an output change is intended and reviewed):
    CMG_REGEN_META_GOLDEN=1 pytest test/test_meta_baseline.py
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from models.data_models import FilterCriteria
from meta_fixtures import GO_TERMS, de_datasets, go_datasets

pytest.importorskip("PyQt6")
import gui.main_window as mw  # noqa: E402

GOLDEN_DIR = Path(__file__).parent / "fixtures" / "meta_golden"
REGEN = os.environ.get("CMG_REGEN_META_GOLDEN") == "1"


class _Check:
    def __init__(self, checked: bool):
        self._checked = checked

    def isChecked(self):
        return self._checked


class _FakeWindow:
    """Minimal stand-in for MainWindow: the attributes the compare methods touch."""

    _full_gene_stats = mw.MainWindow._full_gene_stats
    _harmonize_cross_species = mw.MainWindow._harmonize_cross_species
    _compare_statistics = mw.MainWindow._compare_statistics
    _compare_go_terms = mw.MainWindow._compare_go_terms

    def __init__(self, criteria, *, common_only=False, include_unique=True, cross_species=False):
        self.filter_panel = SimpleNamespace(get_filter_criteria=lambda: criteria)
        self.comparison_panel = SimpleNamespace(
            common_genes_only=_Check(common_only),
            include_unique=_Check(include_unique),
            cross_species_check=_Check(cross_species),
        )
        self.logger = logging.getLogger("meta-baseline")
        self.tabs, self.tables = [], []
        self.data_tabs = SimpleNamespace(indexOf=lambda _t: -1, setCurrentIndex=lambda _i: None)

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


def _check_golden(name: str, df: pd.DataFrame):
    path = GOLDEN_DIR / f"{name}.csv"
    if REGEN:
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False, float_format="%.17g")
        return
    assert path.exists(), f"golden missing: {path} (run with CMG_REGEN_META_GOLDEN=1)"
    expected = pd.read_csv(path, keep_default_na=True)
    actual = pd.read_csv(pd.io.common.StringIO(df.to_csv(index=False, float_format="%.17g")))
    assert list(actual.columns) == list(expected.columns)
    assert len(actual) == len(expected)
    for col in expected.columns:
        a, e = actual[col], expected[col]
        if pd.api.types.is_numeric_dtype(e) and pd.api.types.is_numeric_dtype(a):
            np.testing.assert_allclose(a.to_numpy(float), e.to_numpy(float),
                                       rtol=1e-12, atol=0, equal_nan=True, err_msg=col)
        else:
            assert a.fillna("").astype(str).tolist() == e.fillna("").astype(str).tolist(), col


def _run_stats(names, criteria, **opts):
    ds = de_datasets()
    win = _FakeWindow(criteria, **opts)
    win._compare_statistics([ds[n] for n in names])
    assert len(win.tables) == 1
    return win


def test_stats_union_three_human(messages):
    win = _run_stats(["DE_A", "DE_B", "DE_C"], FilterCriteria())
    df, _ = win.tables[0]
    assert win.tabs == ["Comparison: Statistics (3 datasets)"]
    assert {"meta_pvalue_fisher", "meta_fdr_fisher", "meta_effect_log2fc", "meta_i2"} <= set(df.columns)
    _check_golden("stats_union_ABC", df)


def test_stats_common_only_relaxed_cutoffs(messages):
    crit = FilterCriteria(log2fc_min=0.5, adj_pvalue_max=0.1)
    win = _run_stats(["DE_A", "DE_B"], crit, common_only=True)
    df, _ = win.tables[0]
    assert (df["Status"] == "Common").all()
    _check_golden("stats_common_AB", df)


def test_stats_discordant_genes_flagged(messages):
    """Baseline behaviour worth knowing before P4: Fisher ignores direction."""
    win = _run_stats(["DE_A", "DE_B"], FilterCriteria())
    df, _ = win.tables[0]
    disc = df[df["meta_direction"] == "discordant"]
    assert len(disc) > 0
    # some discordant genes are still "significant" by the Fisher meta FDR today
    assert (disc["meta_fdr_fisher"] < 0.05).any()


def test_stats_cross_species(messages):
    win = _run_stats(["DE_A", "DE_M"], FilterCriteria(), cross_species=True)
    df, _ = win.tables[0]
    assert any(m[0] == "information" and "human ortholog" in m[2] for m in messages)
    assert not df["symbol"].astype(str).str.match(r"^[A-Z][a-z]").any()  # mouse symbols remapped
    _check_golden("stats_cross_species_AM", df)


def test_go_terms_three(messages):
    ds = go_datasets()
    crit = FilterCriteria(term_id_list=GO_TERMS[:30] + ["GO:9999999"])
    win = _FakeWindow(crit)
    win._compare_go_terms([ds["GO_1"], ds["GO_2"], ds["GO_3"]])
    df, dataset = win.tables[0]
    assert dataset.metadata["is_go_comparison"] is True
    assert "GO:9999999" not in set(df["term_id"])
    _check_golden("go_terms_123", df)
