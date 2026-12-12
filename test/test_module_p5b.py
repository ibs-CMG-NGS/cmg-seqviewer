"""Roadmap P5b (b): module-level features of Multi-Group results.

- module column detection, module gene sets, module list (size, representative pattern)
- padj-passing genes of a time-series / LRT result as an enrichment input
- per-module enrichment with the existing engine, background = the dataset's genes:
  a GO term planted in one synthetic module ranks top only in that module
  (local GOATOOLS on a synthetic gene2go — no network)
- CLI ``modules`` / ``enrichment --mode modules|significant``, GUI Multi-Group tab
"""
import gzip
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from models.data_models import Dataset, DatasetType
from services import module_service as ms
from services.enrichment_service import EnrichmentService
from test_enrichment_analyzer import StubCache
from utils.enrichment_analyzer import EnrichmentAnalyzer

PLANTED = "GO:0000005"          # immune response (mini-obo; no annotated descendants here)
GROUPS = ["T0", "T1", "T2"]
# module -> group where it peaks
PEAKS = {"1": "T0", "2": "T2", "3": "T1"}


def _multi_group():
    rng = np.random.default_rng(11)
    modules = ["1"] * 40 + ["2"] * 40 + ["3"] * 40 + ["0"] * 8
    n = len(modules)
    symbols = [f"GM{i}" for i in range(1, n + 1)]
    df = pd.DataFrame({"gene_id": [f"ENSG{i:011d}" for i in range(n)], "symbol": symbols,
                       "cluster_id": modules,
                       "padj": np.where(np.arange(n) < 60, 0.001, 0.5)})
    base = rng.uniform(5, 9, n)
    for g in GROUPS:
        for rep in (1, 2):
            peak = np.array([2.0 if PEAKS.get(m) == g else 0.0 for m in modules])
            df[f"{g}_{rep}"] = np.round(2 ** (base + peak + rng.normal(0, 0.2, n)))
    from utils.multi_group_loader import MultiGroupLoader
    return MultiGroupLoader().load_from_dataframe(df, name="synthetic modules")


def _analyzer(tmp_path, dataset):
    """Local GOATOOLS over a synthetic gene2go: PLANTED on 25 of module 2's 40 genes
    (+2 genes elsewhere); noise terms at random everywhere."""
    rng = np.random.default_rng(3)
    df = dataset.dataframe
    entrez = {s: 5000 + i for i, s in enumerate(df["symbol"])}
    names = {"GO:0000004": "heart contraction", "GO:0000005": "immune response",
             "GO:0000006": "muscle cell migration", "GO:0000008": "receptor binding"}
    rows = []
    in_two = 0
    for i, (sym, mod) in enumerate(zip(df["symbol"], df["cluster_id"])):
        ann = {"GO:0000008"}
        if mod == "2" and in_two < 25:
            ann.add(PLANTED)
            in_two += 1
        if i in (3, 95):
            ann.add(PLANTED)
        if rng.random() < 0.3:
            ann.add("GO:0000004")
        if rng.random() < 0.15:
            ann.add("GO:0000006")
        for go in sorted(ann):
            cat = "Function" if go == "GO:0000008" else "Process"
            rows.append(f"9606\t{entrez[sym]}\t{go}\tIDA\t\t{names[go]}\t\t{cat}")
    g2g = tmp_path / "gene2go_synthetic.gz"
    with gzip.open(g2g, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(rows) + "\n")
    cache = StubCache(tmp_path)
    cache.gene2go_sample = g2g
    cache.online = False
    analyzer = EnrichmentAnalyzer(cache=cache)
    reverse = {v: k for k, v in entrez.items()}

    class Mapper:
        def normalize_symbol(self, s):
            return str(s).strip().upper()

        def map_symbols(self, symbols):
            return {s: entrez.get(s) for s in symbols}

        def reverse_name(self, gid):
            return reverse.get(gid)
    analyzer._mapper_for = lambda organism: Mapper()
    return analyzer


@pytest.fixture
def planted(tmp_path):
    ds = _multi_group()
    return SimpleNamespace(dataset=ds, analyzer=_analyzer(tmp_path, ds))


# ── modules ──────────────────────────────────────────────────────────────────

def test_module_sets_and_list():
    ds = _multi_group()
    assert ms.module_column(ds.dataframe) == "cluster_id"
    sets = ms.module_gene_sets(ds)
    assert list(sets) == ["0", "1", "2", "3"]                # natural order
    assert [len(v) for v in sets.values()] == [8, 40, 40, 40]
    assert sets["2"][0] == "GM41"
    table = ms.module_summary(ds)
    assert list(table["module"]) == ["0", "1", "2", "3"]
    assert list(table["unassigned"]) == [True, False, False, False]
    by_mod = table.set_index("module")
    for mod, peak in PEAKS.items():
        assert by_mod.loc[mod, "high_in"] == peak
        assert by_mod.loc[mod, "pattern"].startswith(f"high in {peak}")
        top = by_mod.loc[mod, "top_genes"].split(", ")
        assert len(top) == 3 and set(top) <= set(sets[mod])
        assert by_mod.loc[mod, f"z_{peak}"] > 0.5
    assert {"z_T0", "z_T1", "z_T2", "median_padj"} <= set(table.columns)


def test_significant_genes_and_label_column():
    ds = _multi_group()
    assert ms.significance_column(ds.dataframe) == "padj"
    assert ms.significant_genes(ds, 0.05) == [f"GM{i}" for i in range(1, 61)]
    assert len(ms.dataset_genes(ds)) == 128
    # gene_id of symbols (no symbol column) is usable; Ensembl IDs alone are not
    df = pd.DataFrame({"gene_id": ["Tp53", "Jun"], "module": [1, 1]})
    assert ms.gene_label_column(df) == "gene_id"
    df = pd.DataFrame({"gene_id": ["ENSMUSG00000059552", "ENSMUSG00000052684"]})
    assert ms.gene_label_column(df) is None
    # numeric module labels read as text ("1.0" -> "1")
    ds2 = Dataset(name="x", dataset_type=DatasetType.MULTI_GROUP,
                  dataframe=pd.DataFrame({"symbol": list("ABCDEF"),
                                          "module": [1.0, 1.0, 2.0, 2.0, np.nan, 2.0]}))
    assert ms.module_gene_sets(ds2) == {"1": ["A", "B"], "2": ["C", "D", "F"]}


# ── per-module enrichment ────────────────────────────────────────────────────

def test_planted_term_ranks_top_only_in_its_module(planted):
    ds = planted.dataset
    sets = {m: g for m, g in ms.module_gene_sets(ds).items() if not ms.is_unassigned(m)}
    result = ms.run_set_enrichment(
        sets, dataset_name=ds.name, libraries=["BP"], engine="local",
        background=ms.dataset_genes(ds), service=EnrichmentService(analyzer=planted.analyzer))
    df = result.dataframe
    assert set(df["gene_set"]) <= {"Module 1", "Module 2", "Module 3"}
    two = df[df["module"] == "2"].sort_values("pvalue")
    assert two.iloc[0]["term_id"] == PLANTED and two.iloc[0]["fdr"] < 0.01
    assert two.iloc[0]["gene_set"] == "Module 2"
    for other in ("1", "3"):
        hit = df[(df["module"] == other) & (df["term_id"] == PLANTED)]
        assert hit.empty or (hit["fdr"] >= 0.05).all()
    # every kept term is enriched (depleted terms are dropped, and counted)
    assert (pd.to_numeric(df["fold_enrichment"]) > 1).all()
    info = result.metadata["set_enrichment"]
    assert info["n_background"] == 128 and info["background"] == "custom"
    runs = {r["name"]: r for r in info["sets"]}
    assert runs["2"]["n_significant"] >= 1 and runs["1"]["n_depleted_dropped"] >= 1
    assert result.dataset_name == "Module Enrichment: synthetic modules"
    assert result.request.gene_list == []                 # recipe does not carry module 1


def test_small_sets_are_skipped_and_none_left_is_an_error(planted):
    svc = EnrichmentService(analyzer=planted.analyzer)
    sets = ms.module_gene_sets(planted.dataset)
    res = ms.run_set_enrichment({"0": sets["0"][:3], "2": sets["2"]}, dataset_name="x",
                                libraries=["BP"], engine="local",
                                background=ms.dataset_genes(planted.dataset), service=svc)
    runs = {r["name"]: r for r in res.metadata["set_enrichment"]["sets"]}
    assert runs["0"]["skipped"].startswith("fewer than")
    with pytest.raises(ms.SetEnrichmentError):
        ms.run_set_enrichment({"0": ["GM1"]}, dataset_name="x", libraries=["BP"],
                              engine="local", service=svc)


# ── CLI ──────────────────────────────────────────────────────────────────────

def _write_input(ds, tmp_path):
    path = tmp_path / "modules.csv"
    ds.dataframe.to_csv(path, index=False)
    return path


def test_cli_modules_and_module_enrichment(planted, tmp_path, capsys, monkeypatch):
    import cli
    import services.enrichment_service as es
    monkeypatch.setattr(es, "EnrichmentAnalyzer", lambda logger=None: planted.analyzer)
    path = _write_input(planted.dataset, tmp_path)

    assert cli.main(["modules", str(path), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["module_column"] == "cluster_id" and out["n_modules"] == 4
    assert out["modules"][2]["high_in"] == "T2"

    assert cli.main(["enrichment", str(path), "--mode", "modules", "--libraries", "BP",
                     "--engine", "local", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [s["name"] for s in out["sets"]] == ["1", "2", "3"]   # grey "0" left out
    assert out["metadata"]["set_enrichment"]["n_background"] == 128

    out_file = tmp_path / "sig.csv"
    assert cli.main(["enrichment", str(path), "--mode", "significant", "--sig-max", "0.01",
                     "--libraries", "BP", "--engine", "local", "--out", str(out_file)]) == 0
    text = capsys.readouterr().out
    assert "Significant padj ≤ 0.01: 60 genes" in text and out_file.exists()

    assert cli.main(["enrichment", str(path), "--mode", "modules", "--modules", "9",
                     "--libraries", "BP", "--engine", "local"]) == 2


# ── GUI ──────────────────────────────────────────────────────────────────────

def test_dialog_multi_group_tab_runs_one_analysis_per_module(planted, qtbot, monkeypatch):
    import services.enrichment_service as es
    from PyQt6.QtCore import Qt
    from gui.enrichment_analysis_dialog import MULTI_GROUP_TAB, EnrichmentAnalysisDialog
    from test_enrichment_dialog import StubMainWindow
    monkeypatch.setattr(es, "EnrichmentAnalyzer", lambda logger=None: planted.analyzer)
    main = StubMainWindow()
    main.presenter.datasets[planted.dataset.name] = planted.dataset
    main.presenter.current_dataset = planted.dataset
    opened = []
    main.open_module_list = lambda name, column: opened.append((name, column))
    dlg = EnrichmentAnalysisDialog(main)
    qtbot.addWidget(dlg)
    assert dlg.source_tabs.currentIndex() == MULTI_GROUP_TAB     # opened on a Multi-Group dataset
    assert dlg.mg_table.rowCount() == 4
    assert dlg._checked_modules() == ["1", "2", "3"]              # grey "0" starts unticked
    assert "128" in dlg.mg_bg_dataset_radio.text()
    assert dlg.mg_sig_count_label.text() == "60 genes"
    dlg.mg_sheet_btn.click()
    assert opened == [(planted.dataset.name, "cluster_id")]

    dlg.mg_table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)   # module 1 off
    for key, cb in dlg.lib_checks.items():
        cb.setChecked(key == "BP")
    dlg.engine_combo.setCurrentIndex(dlg.engine_combo.findData("local"))
    dlg.run_btn.click()
    qtbot.waitUntil(lambda: bool(main.presenter.registered), timeout=20000)
    reg = main.presenter.registered[0]
    assert set(reg.dataframe["module"]) <= {"2", "3"}
    assert reg.metadata["set_enrichment"]["module_column"] == "cluster_id"
    assert "2: " in dlg.summary_label.text()

    dlg.mg_sig_radio.setChecked(True)
    assert not dlg.mg_table.isEnabled() and dlg.mg_sig_spin.isEnabled()


def test_module_list_sheet_and_project_replay(qtbot, monkeypatch):
    import gui.main_window as mw
    monkeypatch.setattr(mw.MainWindow, "closeEvent", lambda self, event: event.accept())
    win = mw.MainWindow()
    qtbot.addWidget(win)
    ds = _multi_group()
    win.presenter.datasets[ds.name] = ds
    table = win.open_module_list(ds.name)
    idx = win.data_tabs.indexOf(table)
    assert win.data_tabs.tabText(idx) == f"Modules: {ds.name}"
    td = win.tab_data[idx]
    assert list(td["dataframe"]["module"]) == ["0", "1", "2", "3"]
    recipe = td["comparison_params"]
    assert recipe["comparison_type"] == "module_list" and recipe["module_column"] == "cluster_id"
    n = win.data_tabs.count()
    win._replay_comparison(recipe["dataset_names"], "module_list", recipe)
    assert win.data_tabs.count() == n + 1


# ── MCP ──────────────────────────────────────────────────────────────────────

def test_mcp_module_tools_follow_the_data_policy(planted, tmp_path):
    from mcp_server import MCPPolicy, MCPToolService
    path = _write_input(planted.dataset, tmp_path)

    def service(**policy):
        svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None, **policy))
        svc.enrichment = EnrichmentService(analyzer=planted.analyzer)
        return svc, svc.load_dataset(str(path), type_hint="multi_group")["handle"]

    svc, h = service()
    out = svc.list_modules(h)
    assert (out["module_column"], out["n_modules"]) == ("cluster_id", 4) and "modules" not in out
    svc, h = service(data_policy="aggregate", allow_network=True)
    out = svc.list_modules(h)
    assert out["modules"][2]["high_in"] == "T2" and "top_genes" not in out["modules"][2]
    res = svc.run_enrichment_modules(h, libraries=["BP"], engine="local")
    assert [s["name"] for s in res["sets"]] == ["1", "2", "3"]
    assert res["top_terms"][0]["module"] in {"1", "2", "3"}
    svc, h = service(data_policy="preview", allow_network=True)
    assert "top_genes" in svc.list_modules(h)["modules"][0]
    res = svc.run_enrichment_modules(h, mode="significant", sig_max=0.01, libraries=["BP"],
                                     engine="local")
    assert res["sets"][0]["n_genes"] == 60
    err = svc.run_enrichment_modules(h, modules=["9"], libraries=["BP"], engine="local")
    assert err["error_code"] == "UNKNOWN_MODULE" and "1, 2, 3" in err["hint"]
