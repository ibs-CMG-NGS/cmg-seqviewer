"""Roadmap P0: meta-analysis readiness audit helpers (Qt-free)."""
import pandas as pd
import pytest

from utils.meta_audit import audit, go_list_completeness, parse_contrast, render_markdown


@pytest.mark.parametrize("text,expected", [
    ("Chronic_24h vs Control DE", ("Chronic_24h", "Control")),
    ("Chronic_200uM_24h vs Control", ("Chronic_200uM_24h", "Control")),
    ("6H_vs_CONTROL_GO_KEGG", ("6H", "CONTROL")),
    ("24h_vs_Control_DE.parquet", ("24h", "Control")),
    ("3D vs Ctrl GO+KEGG", ("3D", "Ctrl")),
    ("Acute_1d_3d_ts_cluster_go_results", None),
    ("", None),
])
def test_parse_contrast(text, expected):
    assert parse_contrast(text) == expected


def test_go_list_completeness():
    full = pd.DataFrame({"pvalue": [1e-5, 0.3, 0.99], "fdr": [1e-3, 0.6, 1.0]})
    sig = pd.DataFrame({"pvalue": [1e-5, 0.004], "fdr": [1e-3, 0.04]})
    partial = pd.DataFrame({"pvalue": [1e-5, 0.2], "fdr": [1e-3, 0.3]})
    assert go_list_completeness(full) == "full"
    assert go_list_completeness(sig) == "significant_only"
    assert go_list_completeness(partial) == "partial"
    assert go_list_completeness(pd.DataFrame({"term_id": ["GO:1"]})) == "unknown"
    assert go_list_completeness(None) == "unknown"


def test_audit_counts_and_shared_controls():
    recs = [
        {"dataset_id": "a", "dataset_type": "differential_expression", "alias": "1D vs Ctrl DE",
         "organism": "mouse", "tags": ["x"]},
        {"dataset_id": "b", "dataset_type": "differential_expression", "alias": "3D vs Ctrl DE",
         "organism": "mouse", "sample_count": 0},
        {"dataset_id": "c", "dataset_type": "differential_expression", "alias": "KO vs WT",
         "organism": "human"},
        {"dataset_id": "g", "dataset_type": "go_analysis", "alias": "1D GO"},
    ]
    de = pd.DataFrame({"log2fc": [1.0], "pvalue": [0.1], "lfcse": [0.2]})
    go = pd.DataFrame({"pvalue": [0.001], "fdr": [0.01]})
    s = audit(recs, lambda i: go if i == "g" else de)
    assert s["field_fill"]["organism"] == 3
    assert s["field_fill"]["sample_count"] == 0          # 0 counts as missing
    assert s["de"]["columns"]["lfcse"] == 3 and s["de"]["columns"]["stat"] == 0
    assert s["de"]["shared_control_groups"] == 1 and s["de"]["datasets_in_shared_groups"] == 2
    assert s["go"]["completeness"] == {"significant_only": 1}
    public = render_markdown(s)
    assert "1D vs Ctrl DE" not in public                 # aggregate report has no names
    assert "1D vs Ctrl DE" in render_markdown(s, details=True)
