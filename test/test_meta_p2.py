"""Roadmap P2: meta-analysis on CLI and MCP.

- CLI, MCP and the GUI path (P0 goldens) give the same tables.
- Policy: counts only at schema_only, names at aggregate, rows at preview.
- Shared-control warning: comparisons against one control label are flagged.
"""
from __future__ import annotations

import json

import pandas as pd
import pytest

import cli
from meta_fixtures import GO_TERMS, check_golden, de_datasets, go_datasets
from mcp_server import MCPPolicy, MCPToolService
from models.data_models import Dataset, DatasetType
from services.meta_analysis_service import (
    SHARED_CONTROL_TITLE,
    MetaAnalysisService,
    result_payload,
    select_term_ids,
    shared_control_groups,
)


def _mcp(tmp_path, **policy):
    kwargs = {"workspace_root": tmp_path, "audit_log": None}
    kwargs.update(policy)
    return MCPToolService(MCPPolicy(**kwargs))


def _register(svc, datasets):
    return [svc.registry.add(d, "test") for d in datasets]


def _de(name, organism="mouse", condition=""):
    base = de_datasets()["DE_A"]
    return Dataset(name=name, dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION,
                   dataframe=base.dataframe.copy(),
                   metadata={"organism": organism, "experiment_condition": condition})


# ── shared control ────────────────────────────────────────────────────────────

def test_shared_control_groups_by_organism_and_control_label():
    groups = shared_control_groups([
        _de("Chronic_24h vs CONTROL"),
        _de("Chronic_48h_vs_CONTROL DE"),
        _de("Acute_D1", condition="Acute D1 vs Control"),
        _de("Treated vs CONTROL", organism="human"),
        _de("Other vs CTRL"),
        _de("no contrast here"),
    ])
    assert groups == [{"basis": "name", "experiment_id": "", "organism": "mouse",
                       "control": "CONTROL", "datasets": ["Chronic_24h vs CONTROL", "Chronic_48h_vs_CONTROL DE",
                                    "Acute_D1"]}]


META_COLS = {"meta_pvalue_fisher", "meta_fdr_fisher", "meta_pvalue_re", "meta_direction"}


def test_compare_mode_has_no_meta_columns_or_warning():
    """Compare → Statistics: merged per-dataset table, never meta, whatever the datasets."""
    svc = MetaAnalysisService()
    r = svc.gene_meta([_de("A vs CONTROL"), _de("B vs CONTROL")], meta_stats=False)
    assert r.notices == [] and r.title == "Comparison: Statistics (2 datasets)"
    assert not META_COLS & set(r.table.columns)
    assert {"Status", "Found_in", "A vs CONTROL_log2FC", "B vs CONTROL_padj"} <= set(r.table.columns)
    meta = svc.gene_meta([_de("A vs CONTROL"), _de("B vs CONTROL")])
    assert meta.title == "Meta-analysis: Genes (2 datasets)"
    pd.testing.assert_frame_equal(r.table, meta.table[r.table.columns])


def test_meta_warns_only_when_datasets_share_a_control():
    svc = MetaAnalysisService()
    r = svc.gene_meta([_de("A vs CONTROL"), _de("B vs CONTROL")], log2fc_min=0.0,
                      adj_pvalue_max=1.0)
    assert [n.title for n in r.notices] == [SHARED_CONTROL_TITLE, "Few Experiments"]
    assert "A vs CONTROL, B vs CONTROL" in r.notices[0].text
    assert META_COLS <= set(r.table.columns)
    r = svc.gene_meta([_de("A vs CONTROL"), _de("B vs CONTROL", organism="human")],
                      log2fc_min=0.0, adj_pvalue_max=1.0)
    assert [n.title for n in r.notices] == ["Few Experiments"]
    assert META_COLS <= set(r.table.columns)
    r = svc.gene_meta([_de("A vs CONTROL"), _de("B vs CONTROL"), _de("C vs CTRL")],
                      log2fc_min=0.0, adj_pvalue_max=1.0)
    assert [n.title for n in r.notices] == [SHARED_CONTROL_TITLE]


def test_term_meta_warns_on_shared_control():
    go = go_datasets()
    a = Dataset(name="3H vs CONTROL GO+KEGG", dataset_type=DatasetType.GO_ANALYSIS,
                dataframe=go["GO_1"].dataframe, metadata={"organism": "mouse"})
    b = Dataset(name="1D vs CONTROL GO", dataset_type=DatasetType.GO_ANALYSIS,
                dataframe=go["GO_2"].dataframe, metadata={"organism": "mouse"})
    r = MetaAnalysisService().term_meta([a, b], GO_TERMS)
    assert [n.title for n in r.notices] == [SHARED_CONTROL_TITLE, "Few Experiments"]
    assert "meta_fdr_fisher" in r.table.columns and r.title.startswith("Meta-analysis: GO Terms")
    r = MetaAnalysisService().term_meta([a, b], GO_TERMS, meta_stats=False)
    assert r.notices == [] and "meta_fdr_fisher" not in r.table.columns
    assert r.title.startswith("Comparison: GO Terms")
    assert {"3H_vs_CONTROL_GO+KEGG_fe", "1D_vs_CONTROL_GO_fdr"} <= set(r.table.columns)


# ── payload / term selection ─────────────────────────────────────────────────

def test_result_payload_counts_match_table():
    ds = de_datasets()
    r = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    p = result_payload(r, include_names=True, top_n=100)
    t = r.table
    sig = t["meta_fdr_stouffer"] <= 0.05          # P4: directional default
    conc = t["meta_direction"] == "concordant"
    assert p["rows"] == len(t)
    assert p["meta_counts"]["fdr_column"] == "meta_fdr_stouffer"
    assert p["meta_counts"]["significant"] == int(sig.sum())
    assert p["meta_counts"]["significant_fisher"] == int((t["meta_fdr_fisher"] <= 0.05).sum())
    assert p["meta_counts"]["significant_fisher"] > p["meta_counts"]["significant"]
    assert p["meta_counts"]["concordant_up"] == int((sig & conc & (t["meta_log2fc_mean"] > 0)).sum())
    assert p["meta_counts"]["discordant"] == int((sig & ~conc).sum())
    # genes 25-29 go up in A and down in B: over all 150 genes the directional
    # Stouffer FDR does not call them, the any-direction Fisher FDR does
    assert len(p["top"]["discordant"]) == p["meta_counts"]["discordant"]
    fisher_only = (t["meta_fdr_fisher"] <= 0.05) & ~sig
    assert fisher_only.sum() > 0 and (t.loc[fisher_only, "meta_direction"] == "discordant").any()
    assert p["caveats"] and p["shared_control_warning"] is False
    json.dumps(p)  # JSON-safe
    assert "top" not in result_payload(r)
    assert len(result_payload(r, include_table=True, table_limit=3)["table"]) == 3


def test_select_term_ids_orders_by_best_fdr():
    go = go_datasets()
    ids = select_term_ids(list(go.values()), fdr_max=0.05)
    best = pd.concat([d.dataframe for d in go.values()]).groupby("term_id")["fdr"].min()
    expected = best[best <= 0.05].sort_values(kind="mergesort")
    assert set(ids) == set(expected.index)
    assert ids[0] == expected.index[0]
    assert select_term_ids(list(go.values()), max_terms=3) == ids[:3]


# ── MCP == GUI golden ────────────────────────────────────────────────────────

def test_mcp_meta_genes_matches_gui_golden(tmp_path):
    svc = _mcp(tmp_path)
    ds = de_datasets()
    # the goldens list genes passing 1 / 0.05; the MCP default (0 / 1) lists every gene
    out = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_B"], ds["DE_C"]]),
                         log2fc_min=1.0, adj_pvalue_max=0.05)
    assert "error_code" not in out, out
    check_golden("stats_union_ABC", svc.registry.get(out["result_handle"]).dataframe)
    every = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_B"], ds["DE_C"]]))
    assert every["rows"] > out["rows"]

    out = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_M"]]), cross_species=True,
                         log2fc_min=1.0, adj_pvalue_max=0.05)
    check_golden("stats_cross_species_AM", svc.registry.get(out["result_handle"]).dataframe)


def test_mcp_meta_terms_matches_gui_golden_and_auto_selects(tmp_path):
    svc = _mcp(tmp_path)
    go = go_datasets()
    handles = _register(svc, [go["GO_1"], go["GO_2"], go["GO_3"]])
    out = svc.meta_terms(handles, term_ids=GO_TERMS[:30] + ["GO:9999999"],
                         include_truncated=True)
    check_golden("go_terms_123", svc.registry.get(out["result_handle"]).dataframe)

    auto = svc.meta_terms(handles)
    assert auto["rows"] == len(select_term_ids(list(go.values())))
    assert auto["recipe"]["term_selection"] == {"term_fdr_max": 0.05, "max_terms": 500}


# ── policy ───────────────────────────────────────────────────────────────────

def test_schema_only_returns_counts_without_gene_names(tmp_path):
    svc = _mcp(tmp_path)
    ds = de_datasets()
    out = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_B"]]))
    assert out["meta_counts"]["significant_fisher"] > 0
    assert "top" not in out and "table" not in out
    text = json.dumps(out)
    genes = set(ds["DE_A"].dataframe["symbol"]) | set(ds["DE_A"].dataframe["gene_id"])
    assert not [g for g in genes if f'"{g}"' in text or f" {g}," in text]

    denied = svc.meta_genes(out["handles"], include_genes=True)
    assert denied["error_code"] == "GENE_LIST_DENIED"
    denied = svc.meta_terms(out["handles"], include_terms=True)
    assert denied["error_code"] == "GENE_LIST_DENIED"


def test_aggregate_gives_names_preview_gives_rows(tmp_path):
    ds = de_datasets()
    agg = _mcp(tmp_path, data_policy="aggregate")
    handles = _register(agg, [ds["DE_A"], ds["DE_B"]])
    out = agg.meta_genes(handles, include_genes=True, top_n=5)
    assert 0 < len(out["top"]["concordant_up"]) <= 5
    assert agg.meta_genes(handles, include_table=True)["error_code"] == "TABLE_DENIED"

    prev = _mcp(tmp_path, data_policy="preview")
    out = prev.meta_genes(_register(prev, [ds["DE_A"], ds["DE_B"]]),
                          include_table=True, table_limit=4)
    assert len(out["table"]) == 4


def test_mcp_errors_are_structured(tmp_path):
    svc = _mcp(tmp_path)
    ds = de_datasets()
    assert svc.meta_genes(_register(svc, [ds["DE_A"]]))["error_code"] == "TOO_FEW_DATASETS"
    out = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_B"]]), log2fc_min=99)
    assert out["error_code"] == "META_ANALYSIS" and "No Results" in out["message"]
    out = svc.meta_terms(_register(svc, [ds["DE_A"], ds["DE_B"]]), term_ids=["GO:0000001"])
    assert out["error_code"] == "META_ANALYSIS" and "Invalid Dataset Type" in out["message"]


def test_mcp_shared_control_warning_in_response(tmp_path):
    svc = _mcp(tmp_path)
    out = svc.meta_genes(_register(svc, [_de("A vs CONTROL"), _de("B vs CONTROL")]))
    assert out["shared_control_warning"] is True and out["meta_stats"] is True
    assert out["notices"][0]["title"] == SHARED_CONTROL_TITLE


def test_result_handle_chains_to_plot_and_export(tmp_path):
    svc = _mcp(tmp_path, allow_images=True, allow_write=True)
    ds = de_datasets()
    out = svc.meta_genes(_register(svc, [ds["DE_A"], ds["DE_B"], ds["DE_C"]]))
    plot = svc.plot(out["result_handle"], "meta_volcano", out_path="mv.png",
                    return_image=False)
    assert "error_code" not in plot, plot
    assert (tmp_path / "mv.png").stat().st_size > 0
    exp = svc.export_table(out["result_handle"], "meta.csv")
    assert "error_code" not in exp, exp
    assert len(pd.read_csv(tmp_path / "meta.csv")) == out["rows"]


# ── CLI == MCP on the same files ─────────────────────────────────────────────

def _write_inputs(tmp_path, datasets):
    paths = []
    for d in datasets:
        path = tmp_path / f"{d.name}.csv"
        d.dataframe.to_csv(path, index=False, float_format="%.17g")
        paths.append(path)
    return paths


def test_cli_and_mcp_give_identical_gene_tables(tmp_path, capsys):
    ds = de_datasets()
    paths = _write_inputs(tmp_path, [ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    out_csv = tmp_path / "cli_meta.csv"
    rc = cli.main(["meta", "genes", *map(str, paths), "--type", "differential_expression",
                   "--out", str(out_csv), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["rows"] > 0 and payload["top"]

    svc = _mcp(tmp_path)
    handles = [svc.load_dataset(p.name, type_hint="differential_expression")["handle"]
               for p in paths]
    out = svc.meta_genes(handles)
    mcp_df = svc.registry.get(out["result_handle"]).dataframe
    cli_df = pd.read_csv(out_csv)
    pd.testing.assert_frame_equal(
        pd.read_csv(pd.io.common.StringIO(mcp_df.to_csv(index=False))), cli_df,
        check_exact=False, rtol=1e-12)
    assert payload["meta_counts"] == out["meta_counts"]


def test_cli_meta_terms_auto_selection_and_text_output(tmp_path, capsys):
    go = go_datasets()
    paths = _write_inputs(tmp_path, list(go.values()))
    rc = cli.main(["meta", "terms", *map(str, paths), "--type", "go_analysis"])
    assert rc == 0
    text = capsys.readouterr().out
    assert "datasets: 3" in text and "Fisher FDR" in text


def test_cli_meta_needs_two_inputs(tmp_path, capsys):
    ds = de_datasets()
    paths = _write_inputs(tmp_path, [ds["DE_A"]])
    assert cli.main(["meta", "genes", str(paths[0])]) == 1
    assert "at least 2" in capsys.readouterr().err


# ── saved meta tables reload intact (were mis-detected as DE and emptied) ────

@pytest.mark.parametrize("suffix", [".csv", ".parquet", ".xlsx"])
def test_saved_meta_table_reloads_unchanged(tmp_path, suffix):
    from services.dataset_service import DatasetService
    ds = de_datasets()
    r = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    path = tmp_path / f"meta{suffix}"
    DatasetService().export(r.table, path)
    loaded = DatasetService().load(path)
    assert loaded.dataset_type == DatasetType.UNKNOWN
    assert loaded.metadata.get("meta_table") is True
    assert list(loaded.dataframe.columns) == list(r.table.columns)
    assert len(loaded.dataframe) == len(r.table)


def test_meta_volcano_draws_points_without_params():
    from matplotlib.figure import Figure
    from plots.meta_volcano import render_meta_volcano
    ds = de_datasets()
    r = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    d, label_col = render_meta_volcano(Figure().add_subplot(111), r.table, {})
    assert len(d) > 0 and label_col
    assert d["_x"].equals(pd.to_numeric(r.table.loc[d.index, "meta_effect_log2fc"]))


def test_cli_meta_then_plot_from_saved_file(tmp_path, capsys):
    ds = de_datasets()
    paths = _write_inputs(tmp_path, [ds["DE_A"], ds["DE_B"], ds["DE_C"]])
    meta_csv = tmp_path / "meta.csv"
    assert cli.main(["meta", "genes", *map(str, paths), "--type", "differential_expression",
                     "--out", str(meta_csv)]) == 0
    assert cli.main(["plot", str(meta_csv), "--plot-type", "meta_volcano",
                     "--out", str(tmp_path / "mv.png")]) == 0
    from services.dataset_service import DatasetService
    loaded = DatasetService().load(meta_csv)
    assert "meta_fdr_fisher" in loaded.dataframe.columns and len(loaded.dataframe) > 0

