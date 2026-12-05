"""ExpressionSummaryService: headless gene x cell-type lookup."""

import pandas as pd
import pytest

from models.data_models import Dataset, DatasetType
from services.expression_summary_service import ExpressionSummaryService


def _wide_dataset(metadata=None):
    return Dataset(
        "atlas",
        DatasetType.EXPRESSION_SUMMARY,
        dataframe=pd.DataFrame(
            {
                "gene_id": ["Nkx2-4", "Sim1"],
                "gene_name": ["Nkx2-4", "Sim1"],
                "CT1": [5.0, 0.5],
                "CT2": [1.0, 3.0],
                "CT3": [0.0, 2.0],
            }
        ),
        metadata=metadata or {},
    )


def test_search_genes_matches_substring():
    svc = ExpressionSummaryService()
    hits = svc.search_genes(_wide_dataset(), "nkx")
    assert hits == [{"gene_id": "Nkx2-4", "gene_name": "Nkx2-4"}]


def test_search_genes_empty_query_returns_nothing():
    svc = ExpressionSummaryService()
    assert svc.search_genes(_wide_dataset(), "") == []


def test_search_genes_rejects_non_expression_summary():
    ds = Dataset("de", DatasetType.DIFFERENTIAL_EXPRESSION, dataframe=pd.DataFrame({"gene_id": ["G1"]}))
    svc = ExpressionSummaryService()
    with pytest.raises(ValueError, match="expression_summary"):
        svc.search_genes(ds, "g1")


def test_lookup_ranks_cell_types_by_mean_without_companions():
    svc = ExpressionSummaryService()
    long = svc.lookup(_wide_dataset(), ["Nkx2-4"], top_n_cell_types=2)
    assert set(long["cell_type"]) == {"CT1", "CT2"}
    assert list(long.sort_values("mean_expression", ascending=False)["cell_type"]) == [
        "CT1",
        "CT2",
    ]
    # No pct companion -> pct_display falls back to a constant placeholder.
    assert (long["pct_display"] == 50.0).all()


def test_lookup_uses_pct_and_n_cells_companions():
    metadata = {
        "pct_matrix": pd.DataFrame(
            {"gene_id": ["Nkx2-4", "Sim1"], "CT1": [0.9, 0.1], "CT2": [0.2, 0.8], "CT3": [0.0, 0.5]}
        ),
        "cell_type_summary": pd.DataFrame(
            {"cell_type": ["CT1", "CT2", "CT3"], "n_cells": [100, 200, 300]}
        ),
        "pct_scale": "0-1",
    }
    svc = ExpressionSummaryService()
    long = svc.lookup(_wide_dataset(metadata), ["Nkx2-4"], top_n_cell_types=0)
    row = long[long["cell_type"] == "CT1"].iloc[0]
    assert row["pct_display"] == pytest.approx(90.0)
    assert row["n_cells"] == 100.0


def test_lookup_requires_non_empty_genes():
    svc = ExpressionSummaryService()
    with pytest.raises(ValueError, match="genes"):
        svc.lookup(_wide_dataset(), [])


def test_lookup_rejects_non_expression_summary():
    ds = Dataset("de", DatasetType.DIFFERENTIAL_EXPRESSION, dataframe=pd.DataFrame({"gene_id": ["G1"]}))
    svc = ExpressionSummaryService()
    with pytest.raises(ValueError, match="expression_summary"):
        svc.lookup(ds, ["G1"])
