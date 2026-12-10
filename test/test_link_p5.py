"""Roadmap P5a — result linking (meta × within-experiment × DE on one gene axis)."""
from __future__ import annotations

import json
import logging
import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import cli
from meta_fixtures import ORTHOLOG_MAP, de_datasets, gene_pool
from mcp_server import MCPPolicy, MCPToolService
from models.data_models import Dataset, DatasetType
from services.link_service import (
    LinkError, available_fields, choose_key, default_label, evaluate_condition, layer_kind,
    link_datasets, make_layer, summary_payload,
)
from services.meta_analysis_service import MetaAnalysisService

N = 60
IDS = [f"ENSG{i:011d}" for i in range(N)]
SYMS = [f"GENE{i}" for i in range(N)]
# ground truth, fixed in advance
META_DOWN_SIG = set(range(0, 30))          # meta: down, Stouffer FDR 0.01
META_UP_SIG = set(range(30, 40))           # meta: up, FDR 0.01
MODULE_3 = set(range(10, 50, 2))           # module "3" (else "1")
TS_SIG = set(range(0, 60, 3))              # time-series padj 0.001 (else 0.5)


def _meta_frame(rows=range(N)) -> pd.DataFrame:
    rows = list(rows)
    eff = [(-1.0 if i in META_DOWN_SIG else 1.0 if i in META_UP_SIG else 0.05) for i in rows]
    fdr = [0.01 if (i in META_DOWN_SIG or i in META_UP_SIG) else 0.6 for i in rows]
    return pd.DataFrame({
        "gene_id": [IDS[i] for i in rows], "symbol": [SYMS[i] for i in rows],
        "meta_found_in": "3/3", "meta_pvalue_fisher": fdr, "meta_fdr_fisher": fdr,
        "meta_pvalue_stouffer": fdr, "meta_fdr_stouffer": fdr,
        "meta_log2fc_mean": eff, "meta_effect_log2fc": eff,
        "meta_direction": ["concordant" if i < 35 else "discordant" for i in rows],
        "meta_n_experiments": 3,
    })


def _samples(n, seed=0):
    rng = np.random.default_rng(seed)
    return {f"S{j}": rng.normal(5, 1, n) for j in range(6)}


def meta_ds(rows=range(N)) -> Dataset:
    return Dataset(name="Meta-analysis: Genes (3 datasets)", dataset_type=DatasetType.UNKNOWN,
                   dataframe=_meta_frame(rows), metadata={"organism": "human"})


def module_ds(numeric=False) -> Dataset:
    labels = [3 if i in MODULE_3 else 1 for i in range(N)]
    df = pd.DataFrame({"gene_id": IDS, "gene_symbol": SYMS,
                       "cluster_id": [float(v) for v in labels] if numeric else [str(v) for v in labels],
                       **_samples(N)})
    return Dataset(name="exp1 modules", dataset_type=DatasetType.MULTI_GROUP, dataframe=df,
                   metadata={"organism": "human", "experiment_id": "exp1"})


def ts_ds(rows=range(N)) -> Dataset:
    rows = list(rows)
    df = pd.DataFrame({"gene_id": [IDS[i] for i in rows], "gene_symbol": [SYMS[i] for i in rows],
                       "baseMean": 100.0, "stat": 1.0, "pvalue": 0.1,
                       "padj": [0.001 if i in TS_SIG else 0.5 for i in rows],
                       **_samples(len(rows), 1)})
    return Dataset(name="exp1 time-series", dataset_type=DatasetType.MULTI_GROUP, dataframe=df,
                   metadata={"organism": "human", "experiment_id": "exp1"})


def _genes(result) -> set:
    return {int(s.replace("GENE", "")) for s in result.table["symbol"]}


# ─────────────────────────────────────────────────────────── layers & linking

def test_layer_kinds_fields_and_default_labels():
    m, mod, ts = meta_ds(), module_ds(), ts_ds()
    de = de_datasets()["DE_A"]
    assert [layer_kind(d) for d in (m, mod, ts, de)] == ["meta", "within", "within", "de"]
    assert available_fields(m) == ["fdr", "effect", "dir", "concordant", "k"]
    assert available_fields(mod) == ["module", "found"]
    assert available_fields(ts) == ["padj", "found"]
    assert default_label(mod) == "mod" and default_label(ts) == "within"
    assert default_label(m, taken=["meta"]) == "meta_2"
    go = Dataset(name="go", dataset_type=DatasetType.GO_ANALYSIS, dataframe=pd.DataFrame({"x": [1]}))
    assert layer_kind(go) is None
    with pytest.raises(LinkError, match="cannot be linked"):
        make_layer(go)
    with pytest.raises(LinkError, match="must start with a letter"):
        make_layer(m, "1bad")


def test_condition_selects_exactly_the_planned_genes():
    r = link_datasets([meta_ds(), module_ds(), ts_ds()], ["meta", "mod", "ts"],
                      where='meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3" '
                            'and ts.padj < 0.05')
    assert _genes(r) == META_DOWN_SIG & MODULE_3 & TS_SIG
    assert r.n_universe == N and r.recipe["key"] == "gene_id"
    assert list(r.table.columns) == [
        "symbol", "gene_id", "meta.fdr", "meta.effect", "meta.dir", "meta.concordant",
        "meta.k", "mod.module", "mod.found", "ts.padj", "ts.found", "n_layers"]


@pytest.mark.parametrize("where, expected", [
    ('meta.dir == "up" OR mod.module == 3', set(range(30, N)) | MODULE_3),  # 40+ : effect 0.05
    ('NOT meta.fdr < 0.05', set(range(N)) - META_DOWN_SIG - META_UP_SIG),
    ('mod.module in [3] and not meta.concordant', MODULE_3 - set(range(35))),
    ('0.0001 < ts.padj <= 0.01', TS_SIG),
    ('meta.k >= 3 and meta.dir != "down"', set(range(30, N))),
])
def test_condition_operators(where, expected):
    r = link_datasets([meta_ds(), module_ds(numeric=True), ts_ds()], ["meta", "mod", "ts"],
                      where=where)
    assert _genes(r) == expected


def test_missing_values_never_match_and_is_none_finds_them():
    # ts covers genes 0-39 only
    r = link_datasets([meta_ds(), ts_ds(range(40))], ["meta", "ts"], where="ts.padj > 0.1")
    assert _genes(r) == set(range(40)) - TS_SIG
    r = link_datasets([meta_ds(), ts_ds(range(40))], ["meta", "ts"], where="ts.padj is None")
    assert _genes(r) == set(range(40, N))
    r = link_datasets([meta_ds(), ts_ds(range(40))], ["meta", "ts"], common_only=True)
    assert r.n_universe == 40 and set(r.table["n_layers"]) == {2}


@pytest.mark.parametrize("where, message", [
    ("meta.nope < 1", "Unknown column 'meta.nope'. Available: meta.fdr"),
    ('__import__("os").system("x")', "Not allowed in a condition: Call"),
    ("meta.fdr * 2 < 1", "Not allowed in a condition: BinOp"),
    ("meta.fdr <", "Condition is not valid"),
    ('meta.dir < "up"', "need numbers"),
    ("meta.fdr", "must compare a column"),
    ("fdr < 0.05", "Unknown name 'fdr'"),
])
def test_bad_conditions_are_refused_with_a_clear_message(where, message):
    with pytest.raises(LinkError, match=re.escape(message)):
        link_datasets([meta_ds()], ["meta"], where=where)


def masigpro_ds(rows) -> Dataset:
    """Pipeline maSigPro time-series shape: selected genes only, p_value + r_squared."""
    rows = list(rows)
    df = pd.DataFrame({"gene_symbol": [SYMS[i] for i in rows], "gene_id": [IDS[i] for i in rows],
                       "p_value": 1e-6, "r_squared": [0.6 + i / 1000 for i in rows],
                       "cluster_id": np.array([i % 3 + 1 for i in rows], dtype="int32"),
                       **_samples(len(rows), 2)})
    return Dataset(name="ts selected", dataset_type=DatasetType.MULTI_GROUP, dataframe=df)


def test_masigpro_selected_genes_link_with_pvalue_r2_and_found(tmp_path):
    from utils.multi_group_loader import MultiGroupLoader
    path = tmp_path / "ts.parquet"
    masigpro_ds(range(10, 20)).dataframe.to_parquet(path)
    ds = MultiGroupLoader().load(path)
    assert "r_squared" not in ds.metadata["sample_columns"]
    assert len(ds.metadata["sample_columns"]) == 6
    assert available_fields(ds) == ["pvalue", "r2", "module", "found"]
    assert default_label(ds) == "ts"
    r = link_datasets([meta_ds(), ds], ["meta", "ts"],
                      where='meta.dir == "down" and meta.fdr < 0.05 and ts.found')
    assert _genes(r) == META_DOWN_SIG & set(range(10, 20))
    # few shared genes but both Ensembl → still matched by gene_id
    assert r.recipe["key"] == "gene_id"
    r = link_datasets([meta_ds(), ds], ["meta", "ts"], where="not ts.found")
    assert _genes(r) == set(range(N)) - set(range(10, 20))
    r = link_datasets([ds], ["ts"], where="ts.r2 >= 0.615 and ts.module == 1")
    assert _genes(r) == {i for i in range(15, 20) if i % 3 == 0}


def test_key_choice_gene_id_symbol_and_version_suffix():
    a, b = make_layer(meta_ds(), "a"), make_layer(ts_ds(), "b")
    assert choose_key([a.table, b.table]) == "gene_id"
    versioned = ts_ds()
    versioned.dataframe["gene_id"] = versioned.dataframe["gene_id"] + ".7"
    r = link_datasets([meta_ds(), versioned], ["meta", "ts"], common_only=True)
    assert r.recipe["key"] == "gene_id" and r.n_universe == N
    # IDs that are not shared (symbols in gene_id) → symbol matching
    sym_ids = ts_ds()
    sym_ids.dataframe["gene_id"] = sym_ids.dataframe["gene_symbol"].str.lower()
    r = link_datasets([meta_ds(), sym_ids], ["meta", "ts"], common_only=True)
    assert r.recipe["key"] == "symbol" and r.n_universe == N
    assert "Genes matched by symbol" in r.notices[0]


def test_duplicates_are_reported_and_first_row_kept():
    dup = ts_ds()
    dup.dataframe = pd.concat([dup.dataframe, dup.dataframe.head(3)], ignore_index=True)
    r = link_datasets([meta_ds(), dup], ["meta", "ts"])
    assert r.n_universe == N
    assert any("ts: 3 duplicate IDs" in n for n in r.notices)


def test_gene_filter_and_payload():
    r = link_datasets([meta_ds(), module_ds()], ["meta", "mod"], genes=["gene3", IDS[12]])
    assert _genes(r) == {3, 12}
    p = summary_payload(r, include_genes=True)
    assert p["genes"] == ["GENE12", "GENE3"]
    assert p["module_counts"] == {"mod.module": {"1": 1, "3": 1}}
    assert "table" not in summary_payload(r)
    assert summary_payload(r, include_table=True, table_limit=1)["table"][0]["symbol"] == "GENE12"


def test_values_match_the_source_tables():
    """Link-table values equal the ones read directly from each result (50 genes)."""
    de = de_datasets()
    meta = MetaAnalysisService().gene_meta([de["DE_A"], de["DE_B"], de["DE_C"]],
                                           log2fc_min=0).to_dataset()
    r = link_datasets([meta, de["DE_A"]], ["meta", "de"])
    m = meta.dataframe.drop_duplicates("gene_id").set_index("gene_id")
    a = de["DE_A"].dataframe.set_index("gene_id")
    sample = r.table.sample(50, random_state=3)
    for _, row in sample.iterrows():
        gid = row["gene_id"]
        if gid in m.index:
            assert row["meta.fdr"] == pytest.approx(m.loc[gid, "meta_fdr_stouffer"], nan_ok=True)
            k = m.loc[gid, "meta_n_experiments"]
            assert pd.isna(row["meta.k"]) if pd.isna(k) else row["meta.k"] == k
        if gid in a.index:
            assert row["de.log2fc"] == pytest.approx(a.loc[gid, "log2fc"])
            assert row["de.dir"] == ("up" if a.loc[gid, "log2fc"] > 0 else "down")
        else:
            assert pd.isna(row["de.log2fc"])


@pytest.mark.skipif(not ORTHOLOG_MAP.exists(), reason="ortholog table missing")
def test_mixed_species_meta_keeps_its_human_rows_when_mapped():
    pool = gene_pool(20)
    mixed = _meta_frame(range(20))
    mixed["gene_id"] = list(pool["human_ensembl"][:10]) + list(pool["source_ensembl"][10:])
    mixed["symbol"] = list(pool["human_symbol"][:10]) + list(pool["source_symbol"][10:])
    meta = Dataset(name="meta", dataset_type=DatasetType.UNKNOWN, dataframe=mixed,
                   metadata={"organism": "mouse"})
    macaque = pd.DataFrame({"gene_id": list(pool["human_symbol"]), "gene_symbol": list(pool["human_symbol"]),
                            "module_id": 1, "padj": 0.01, **_samples(20)})
    mod = Dataset(name="mq", dataset_type=DatasetType.MULTI_GROUP, dataframe=macaque,
                  metadata={"organism": "macaque"})
    r = link_datasets([meta, mod], ["meta", "mod"])
    note = next(n for n in r.notices if n.startswith("meta: mouse"))
    assert "10 human rows kept" in note
    assert r.table["meta.fdr"].notna().sum() == 20


@pytest.mark.skipif(not ORTHOLOG_MAP.exists(), reason="ortholog table missing")
def test_mouse_module_links_to_human_meta_through_orthologs():
    pool = gene_pool(40)
    human_meta = _meta_frame(range(40))
    human_meta["gene_id"] = pool["human_ensembl"].to_numpy()
    human_meta["symbol"] = pool["human_symbol"].to_numpy()
    meta = Dataset(name="meta", dataset_type=DatasetType.UNKNOWN, dataframe=human_meta)
    mouse = pd.DataFrame({
        "gene_id": list(pool["source_ensembl"]) + ["ENSMUSG99999999999"],
        "gene_symbol": list(pool["source_symbol"]) + ["Nomatch1"],
        "cluster_id": [("3" if i in MODULE_3 else "1") for i in range(40)] + ["1"],
        **_samples(41)})
    mod = Dataset(name="mouse modules", dataset_type=DatasetType.MULTI_GROUP, dataframe=mouse,
                  metadata={"organism": "mouse"})
    r = link_datasets([meta, mod], ["meta", "mod"], where='mod.module == "3"')
    assert set(r.table["symbol"]) == {pool["human_symbol"][i] for i in MODULE_3 if i < 40}
    assert r.recipe["key"] == "gene_id"
    note = next(n for n in r.notices if n.startswith("mod: mouse"))
    assert "40/41 genes mapped (1 unmapped)" in note


def test_multigroup_loader_keeps_module_columns_out_of_samples(tmp_path):
    from utils.multi_group_loader import MultiGroupLoader
    df = module_ds().dataframe.rename(columns={"cluster_id": "module"})
    df["module"] = df["module"].astype(int)
    df["padj"] = 0.5
    path = tmp_path / "mods.csv"
    df.to_csv(path, index=False)
    ds = MultiGroupLoader().load(path)
    assert "module" not in ds.metadata["sample_columns"]
    assert available_fields(ds) == ["padj", "module", "found"]


# ─────────────────────────────────────────────────────────── CLI / MCP

def _write(tmp_path, datasets):
    paths = []
    for d in datasets:
        path = tmp_path / f"{d.name.replace(' ', '_').replace(':', '')}.csv"
        d.dataframe.to_csv(path, index=False, float_format="%.17g")
        paths.append(path)
    return paths


def _mcp(tmp_path, **policy):
    kwargs = {"workspace_root": tmp_path, "audit_log": None}
    kwargs.update(policy)
    return MCPToolService(MCPPolicy(**kwargs))


WHERE = 'meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"'


def test_cli_mcp_and_service_give_the_same_link_table(tmp_path, capsys):
    paths = _write(tmp_path, [meta_ds(), module_ds()])
    out_csv = tmp_path / "linked.csv"
    rc = cli.main(["meta", "link", f"meta={paths[0]}", f"mod={paths[1]}",
                   "--where", WHERE, "--out", str(out_csv), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["n_selected"] == len(META_DOWN_SIG & MODULE_3)
    assert [lay["label"] for lay in payload["layers"]] == ["meta", "mod"]

    svc = _mcp(tmp_path, data_policy="preview")
    meta_h = svc.load_dataset(paths[0].name)["handle"]
    mod_h = svc.load_dataset(paths[1].name, type_hint="multi_group")["handle"]
    out = svc.link_results([meta_h, mod_h], labels=["meta", "mod"], where=WHERE,
                           include_genes=True)
    assert out["n_selected"] == payload["n_selected"]
    assert out["genes"] == payload["genes"]
    mcp_df = svc.registry.get(out["result_handle"]).dataframe
    service_df = link_datasets([meta_ds(), module_ds()], ["meta", "mod"], where=WHERE).table
    for df in (mcp_df, pd.read_csv(out_csv, dtype={"mod.module": str})):
        pd.testing.assert_frame_equal(
            df.reset_index(drop=True), service_df, check_dtype=False, check_exact=False)


def test_cli_text_output_and_errors(tmp_path, capsys):
    paths = _write(tmp_path, [meta_ds(), module_ds()])
    assert cli.main(["meta", "link", str(paths[0]), str(paths[1]), "--where",
                     'meta.fdr < 0.05 and mod.module == "3"']) == 0
    text = capsys.readouterr().out
    assert f"genes: {len((META_DOWN_SIG | META_UP_SIG) & MODULE_3)} of {N}" in text
    assert "mod.module: 3=" in text and "first " in text
    assert cli.main(["meta", "link", str(paths[0]), "--where", "meta.nope < 1"]) == 2
    assert "Unknown column 'meta.nope'" in capsys.readouterr().err


def test_mcp_policy_and_errors(tmp_path):
    svc = _mcp(tmp_path)                                  # schema_only
    handles = [svc.registry.add(meta_ds(), "t"), svc.registry.add(module_ds(), "t")]
    out = svc.link_results(handles, where=WHERE)
    assert out["n_selected"] == len(META_DOWN_SIG & MODULE_3)
    assert "genes" not in out and "table" not in out
    assert svc.link_results(handles, include_genes=True)["error_code"] == "GENE_LIST_DENIED"
    agg = _mcp(tmp_path, data_policy="aggregate")
    h = [agg.registry.add(meta_ds(), "t")]
    assert agg.link_results(h, include_table=True)["error_code"] == "TABLE_DENIED"
    assert agg.link_results(h, labels=["a", "b"])["error_code"] == "BAD_LABELS"
    assert agg.link_results(h, where="meta.x < 1")["error_code"] == "LINK"
    assert agg.link_results([])["error_code"] == "TOO_FEW_DATASETS"


def test_mcp_meta_result_handle_links_directly(tmp_path):
    svc = _mcp(tmp_path, data_policy="aggregate")
    de = de_datasets()
    handles = [svc.registry.add(de[n], "t") for n in ("DE_A", "DE_B", "DE_C")]
    meta = svc.meta_genes(handles, log2fc_min=0)
    out = svc.link_results([meta["result_handle"], handles[0]], where="meta.fdr < 0.05")
    assert [lay["kind"] for lay in out["layers"]] == ["meta", "de"]
    assert out["n_selected"] > 0


# ─────────────────────────────────────────────────────────── GUI

def test_dialog_labels_columns_params_and_preview(qtbot):
    from PyQt6.QtCore import Qt
    from gui.link_results_dialog import COL_LABEL, COL_USE, LinkResultsDialog
    go = Dataset(name="go", dataset_type=DatasetType.GO_ANALYSIS, dataframe=pd.DataFrame({"x": [1]}))
    dlg = LinkResultsDialog([(meta_ds(), True), (module_ds(), False), (ts_ds(), False), (go, False)],
                            preselect=["exp1 modules", meta_ds().name])
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() == 3                      # GO result is not linkable
    labels = [dlg.table.item(r, COL_LABEL).text() for r in range(3)]
    assert labels == ["meta", "mod", "within"]
    assert dlg.columns() == ["meta.fdr", "meta.effect", "meta.dir", "meta.concordant",
                             "meta.k", "mod.module", "mod.found"]
    dlg.where_edit.setText(WHERE)
    result = dlg.preview()
    assert result.n_selected == len(META_DOWN_SIG & MODULE_3)
    assert dlg.status_label.text().startswith(f"{result.n_selected:,} of {N:,} genes")
    assert dlg.params() == {"inputs": [
        {"source": meta_ds().name, "label": "meta", "sheet": True},
        {"source": "exp1 modules", "label": "mod", "sheet": False}],
        "where": WHERE, "common_only": False}
    dlg.where_edit.setText("meta.nope < 1")
    assert dlg.preview() is None and "Unknown column" in dlg.status_label.text()
    dlg.table.item(1, COL_USE).setCheckState(Qt.CheckState.Unchecked)
    dlg.table.item(0, COL_USE).setCheckState(Qt.CheckState.Unchecked)
    assert not dlg.preview_btn.isEnabled()


class _Tabs:
    def __init__(self, sheets):
        self.sheets = sheets                              # [(title, df)]

    def count(self):
        return len(self.sheets)

    def tabText(self, i):
        return self.sheets[i][0]

    def widget(self, i):
        from PyQt6.QtWidgets import QTableView
        from gui.pandas_table_model import DataFrameTableModel
        view = QTableView()
        view.setModel(DataFrameTableModel(self.sheets[i][1]))
        return view

    def indexOf(self, _t):
        return -1

    def setCurrentIndex(self, _i):
        pass


def _window(sheets, datasets):
    import gui.main_window as mw

    class W:
        _link_candidates = mw.MainWindow._link_candidates
        _run_link = mw.MainWindow._run_link
        _replay_comparison = mw.MainWindow._replay_comparison

        def __init__(self):
            self.logger = logging.getLogger("link-test")
            self.data_tabs = _Tabs(sheets)
            self.presenter = SimpleNamespace(datasets=datasets)
            self.tabs, self.tables, self.recipes = [], [], []
            self.messages = []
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
            self.tabs.append((name, sheet_type))
            return object()

        def populate_table(self, table, df, dataset=None):
            self.tables.append(df)

        def statusBar(self):
            return SimpleNamespace(showMessage=lambda m, *_: self.messages.append(m))

    return W()


def test_main_window_runs_link_from_sheet_and_dataset_and_replays(qtbot):
    meta_df = _meta_frame()
    title = "Meta-analysis: Genes (3 datasets)"
    win = _window([(title, meta_df), ("Comparison: Statistics (2 datasets)", meta_df)],
                  {"exp1 modules": module_ds(), "go": Dataset(name="go",
                                                              dataset_type=DatasetType.GO_ANALYSIS)})
    cands = win._link_candidates()
    assert [(d.name, s) for d, s in cands] == [(title, True), ("exp1 modules", False)]
    params = {"inputs": [{"source": title, "label": "meta", "sheet": True},
                         {"source": "exp1 modules", "label": "mod", "sheet": False}],
              "where": WHERE, "common_only": False}
    win._run_link(params)
    n = len(META_DOWN_SIG & MODULE_3)
    assert win.tabs == [(f"Linked: meta, mod ({n} genes)", "comparison")]
    assert len(win.tables[0]) == n
    assert win.recipes[0] == {"kind": "comparison", "comparison_type": "link",
                              "dataset_names": ["exp1 modules"], "link_params": params}
    assert win.messages[0].startswith(f"Linked {n} of {N} genes")
    # project restore: replay from the saved recipe
    win._replay_comparison(["exp1 modules"], "link", win.recipes[0])
    assert win.tabs[-1] == win.tabs[0] and len(win.tables[-1]) == n
    # missing input on replay → logged, no sheet
    win.presenter.datasets.pop("exp1 modules")
    win._run_link(params, quiet=True)
    assert len(win.tabs) == 2


def test_enrichment_dialog_reads_real_table_model_and_prefills_linked_sheet(qtbot, monkeypatch):
    from PyQt6.QtWidgets import QTableView
    from gui.enrichment_analysis_dialog import EnrichmentAnalysisDialog
    from gui.pandas_table_model import DataFrameTableModel
    linked = link_datasets([meta_ds(), module_ds()], ["meta", "mod"], where=WHERE)
    view = QTableView()
    view.setModel(DataFrameTableModel(linked.table))
    tabs = SimpleNamespace(currentIndex=lambda: 0, tabText=lambda _i: "Linked: meta, mod (x)",
                           currentWidget=lambda: view)
    main = SimpleNamespace(presenter=SimpleNamespace(datasets={}), data_tabs=tabs, settings=None)
    dlg = EnrichmentAnalysisDialog(main)
    qtbot.addWidget(dlg)
    assert dlg._current_meta_df() is not None            # real model: dataframe() is a method
    assert dlg.source_tabs.currentIndex() == 1
    assert dlg.paste_edit.toPlainText().splitlines() == list(linked.table["symbol"])
