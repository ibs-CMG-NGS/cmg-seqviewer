"""DA-DEG association: the statistics, what counts as background, and GUI / CLI / MCP."""
import json

import numpy as np
import pandas as pd
import pytest

import cli
from models.data_models import Dataset, DatasetType as T
from services.capabilities import Context, capabilities
from services.da_deg_association import associate, fisher, mantel_haenszel

# UCBAdmissions, the example of R's mantelhaen.test (admitted/rejected x male/female, 6 departments)
UCB = [[[512, 89], [313, 19]], [[353, 17], [207, 8]], [[120, 202], [205, 391]],
       [[138, 131], [279, 244]], [[53, 94], [138, 299]], [[22, 24], [351, 317]]]


# ── the statistics, against published R output ───────────────────────────────
@pytest.mark.parametrize("table, odds_ratio, low, high, p", [
    ([[2, 10], [15, 3]], 0.04693661, 0.003325764, 0.363182271, 0.0005367),   # ?fisher.test, Convictions
    ([[3, 1], [1, 3]], 6.408309, 0.2117329, 621.9337505, 0.4857)])   # TeaTasting
def test_fisher_matches_r(table, odds_ratio, low, high, p):
    f = fisher(table)
    assert f.odds_ratio == pytest.approx(odds_ratio, rel=1e-5)
    assert (f.ci_low, f.ci_high) == pytest.approx((low, high), rel=1e-2)     # R stops at 1e-4
    assert f.pvalue == pytest.approx(p, rel=1e-3)


def test_mantel_haenszel_matches_r_and_statsmodels():
    m = mantel_haenszel(UCB)
    assert m.odds_ratio == pytest.approx(0.9046968, abs=1e-7)
    assert (m.ci_low, m.ci_high) == pytest.approx((0.7719074, 1.0603298), abs=1e-7)
    assert m.pvalue == pytest.approx(0.2323, abs=1e-4)
    from statsmodels.stats.contingency_tables import StratifiedTable
    s = StratifiedTable(np.array(UCB, float).transpose(1, 2, 0))
    assert m.pvalue == pytest.approx(s.test_null_odds(correction=True).pvalue, abs=1e-10)


def test_tables_without_information_give_nan_not_an_error():
    assert np.isnan(fisher([[0, 5], [0, 7]]).pvalue)
    assert np.isnan(mantel_haenszel([[[0, 0], [0, 0]], [[1, 0], [0, 0]]]).pvalue)
    assert mantel_haenszel([[[3, 0], [0, 4]]]).odds_ratio == np.inf


# ── the design ───────────────────────────────────────────────────────────────
def _pair(genes, peaks):
    """genes: (symbol, log2fc, padj); peaks: (gene, log2fc, padj, distance)."""
    rna = pd.DataFrame(genes, columns=["symbol", "log2fc", "adj_pvalue"])
    atac = pd.DataFrame(peaks, columns=["nearest_gene", "log2fc", "adj_pvalue", "distance_to_tss"])
    atac.insert(0, "peak_id", [f"p{i}" for i in range(len(atac))])
    return (Dataset(name="de", dataset_type=T.DIFFERENTIAL_EXPRESSION, dataframe=rna),
            Dataset(name="da", dataset_type=T.ATAC_SEQ, dataframe=atac))


def _simulated(seed=0, n=2500, odds=1.0, length=False, flip=False):
    r = np.random.default_rng(seed)
    g = np.array([f"G{i}" for i in range(n)])
    k = np.minimum(r.geometric(.15, n), 60)
    gi = np.repeat(np.arange(n), k)
    da, sign = r.random(len(gi)) < .05, r.choice([-1, 1], len(gi))
    has, net = np.zeros(n, bool), np.zeros(n)
    has[gi[da]] = True
    np.add.at(net, gi[da], sign[da])
    base = np.clip(.02 + .012 * k, 0, .6) if length else np.full(n, .08)
    o = base / (1 - base) * np.where(has, odds, 1)
    deg = r.random(n) < o / (1 + o)
    s = np.where(net == 0, r.choice([-1, 1], n), np.sign(net)) * (-1 if flip else 1)
    return _pair(list(zip(g, 2.0 * s, np.where(deg, .001, .5))),
                 list(zip(g[gi], 2.0 * sign, np.where(da, .001, .5),
                          (10 ** r.uniform(2, 5.6, len(gi))).astype(int))))


def test_background_is_tested_genes_with_a_tested_peak():
    genes = [("A", 2, .01), ("B", 2, .5), ("C", 2, np.nan), ("D", 2, .01), ("E", 0, .9)]
    peaks = [("A", 2, .01, 10), ("A", 0, .9, 10), ("B", 2, .01, 10), ("C", 2, .01, 10),
             ("E", 0, np.nan, 10), ("E", 0, .9, 10), ("Z", 2, .01, 10)]
    row = associate(*_pair(genes, peaks)).section("association").iloc[0]
    # C has no padj, D no peak, Z is not in the RNA result
    assert row["genes"] == 3
    assert row[["deg_with_da_peak", "deg_without_da_peak", "other_with_da_peak",
                "other_without_da_peak"]].tolist() == [1, 0, 1, 1]


def test_directions_are_tested_separately():
    genes = [("A", 2, .01), ("B", -2, .01), ("C", 2, .01), ("D", 0, .9)]
    peaks = [("A", 2, .01, 10), ("B", 2, .01, 10), ("C", 0, .9, 10), ("D", -2, .01, 10)]
    result = associate(*_pair(genes, peaks))
    _, up, down = result.section("association").to_dict("records")
    assert (up["deg_with_da_peak"], up["deg_without_da_peak"], up["other_with_da_peak"]) == (1, 1, 1)
    assert (down["deg_with_da_peak"], down["deg_without_da_peak"], down["other_with_da_peak"]) == (0, 1, 1)
    d = result.direction
    assert (d["up_opened"], d["down_opened"], d["agreement_pct"]) == (1, 1, 50.0)


def test_distance_bands_use_only_their_own_peaks():
    genes = [("A", 2, .01), ("B", 0, .9)]
    peaks = [("A", 2, .01, -900), ("A", 0, .9, 1001), ("B", 0, .9, 1000), ("B", 2, .01, 250_000)]
    bands = associate(*_pair(genes, peaks)).section("distance").set_index("test")
    assert bands["genes"].to_dict() == {"0–1 kb": 2, "1–5 kb": 1, ">100 kb": 1}
    assert bands.loc["0–1 kb", "deg_with_da_peak"] == 1 and bands.loc["1–5 kb", "deg_with_da_peak"] == 0


def test_genes_are_linked_by_id_as_in_the_integration():
    rna, atac = _pair([("Ccn2", 2, .01), ("X", 0, .9)], [("Ctgf", 2, .01, 5), ("X", 0, .9, 5)])
    rna.dataframe["gene_id"] = ["ENSMUSG00000000001", "ENSMUSG00000000002"]
    atac.dataframe["gene_id"] = ["ENSMUSG00000000001.4", "ENSMUSG00000000002"]
    assert associate(rna, atac).section("association").iloc[0]["deg_with_da_peak"] == 1


def test_false_positives_stay_near_the_level_and_a_planted_association_is_found():
    null = np.array([associate(*_simulated(i, n=800)).table["adjusted_pvalue"][0]
                     for i in range(100)])
    assert (null < .05).mean() <= .11                       # 99.5% of Binomial(100, .05)
    planted = associate(*_simulated(1, odds=2.0)).section("association").iloc[0]
    assert planted["adjusted_pvalue"] < .001
    assert planted["adjusted_ci_low"] < 2.0 < planted["adjusted_ci_high"]


def test_peak_rich_genes_alone_do_not_make_an_association():
    row = associate(*_simulated(3, length=True)).section("association").iloc[0]
    assert row["pvalue"] < .001                              # the plain test is fooled
    assert row["adjusted_pvalue"] > .05 and row["adjusted_ci_low"] < 1 < row["adjusted_ci_high"]


# ── what it tells the user ───────────────────────────────────────────────────
def test_only_significant_peaks_or_genes_are_reported():
    rna, atac = _simulated(2, odds=2.0)
    atac.dataframe = atac.dataframe[atac.dataframe.adj_pvalue <= .05]
    assert any("only significant peaks" in n for n in associate(rna, atac).notices)
    rna, atac = _simulated(2, odds=2.0)
    rna.dataframe = rna.dataframe[rna.dataframe.adj_pvalue <= .05]
    assert any("only significant genes" in n for n in associate(rna, atac).notices)


def test_opposite_directions_are_reported():
    assert not any("opposite" in n for n in associate(*_simulated(2, odds=2.0)).notices)
    flipped = associate(*_simulated(2, odds=2.0, flip=True))
    assert any("opposite directions" in n for n in flipped.notices)


def test_missing_distances_and_window():
    rna, atac = _simulated(2)
    atac.dataframe = atac.dataframe.drop(columns="distance_to_tss")
    result = associate(rna, atac, method="promoter_only")
    assert result.section("distance").empty and result.settings["method_used"] == "nearest_gene"
    assert any("by distance" in n for n in result.notices)
    near = associate(*_simulated(2), method="promoter_only", tss_window=5000)
    assert near.settings["method_used"] == "promoter_only" and len(near.section("distance")) == 5


@pytest.mark.parametrize("side, column", [(0, "adj_pvalue"), (1, "log2fc"), (1, "nearest_gene")])
def test_missing_columns_are_named(side, column):
    pair = _simulated(1, n=50)
    pair[side].dataframe = pair[side].dataframe.drop(columns=column)
    with pytest.raises(ValueError, match=column):
        associate(*pair)


# ── output ───────────────────────────────────────────────────────────────────
def test_json_is_strict_and_excel_has_every_section(tmp_path):
    result = associate(*_simulated(2, n=300))
    json.dumps(result.to_dict(), allow_nan=False)
    sheets = pd.read_excel(result.write(tmp_path / "a.xlsx"), sheet_name=None)
    assert list(sheets) == ["Association", "Direction", "Distance", "Settings"]
    assert len(pd.read_csv(result.write(tmp_path / "a.csv"))) == len(result.table)
    with pytest.raises(ValueError):
        result.write(tmp_path / "a.docx")


def _files(tmp_path):
    rna, atac = _simulated(2, odds=2.0)
    rna.dataframe["pvalue"] = atac.dataframe["pvalue"] = .01
    rna.dataframe["gene_id"], rna.dataframe["base_mean"] = rna.dataframe["symbol"], 50.0
    rna.dataframe.to_csv(tmp_path / "de.csv", index=False)
    atac.dataframe.to_parquet(tmp_path / "da.parquet")
    return rna, atac, ["--rna", str(tmp_path / "de.csv"), "--atac", str(tmp_path / "da.parquet")]


def test_cli_gives_the_service_result(tmp_path, capsys):
    rna, atac, files = _files(tmp_path)
    plot, table = tmp_path / "a.png", tmp_path / "a.csv"
    assert cli.main(["integrate", *files, "--association-out", str(table),
                     "--association-plot", str(plot), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)["association"]["tests"]
    want = associate(rna, atac).to_dict()["tests"]
    assert [r["adjusted_odds_ratio"] for r in got] == pytest.approx(
        [r["adjusted_odds_ratio"] for r in want])
    assert plot.stat().st_size > 5000 and table.exists()
    assert cli.main(["integrate", *files, "--association"]) == 0
    assert "DA-DEG association" in capsys.readouterr().out
    assert cli.main(["integrate", *files, "--json"]) == 0
    assert "association" not in json.loads(capsys.readouterr().out)


def test_mcp_gives_the_service_result():
    from mcp_server import MCPToolService
    service = MCPToolService()
    pair = _simulated(2, odds=2.0)
    handles = [service.registry.add(d, d.name) for d in pair]
    out = service.integrate_rna_atac(*handles)
    assert out["association"]["tests"] == associate(*pair).to_dict()["tests"]
    assert service.registry.get(out["result_handle"]).dataset_type == T.MULTI_OMICS
    assert service.integrate_rna_atac(*handles[::-1])["error_code"] == "WRONG_TYPE"
    assert "association" not in service.integrate_rna_atac(*handles, association=False)


def test_available_only_while_the_source_results_are_loaded():
    rna, atac = _simulated(2, n=50)
    sheet = Dataset(name="s", dataset_type=T.MULTI_OMICS, dataframe=pd.DataFrame({"symbol": []}),
                    metadata={"rna_dataset": "de", "atac_dataset": "da"})

    def state(*loaded):
        caps = capabilities(Context(current=sheet, loaded=(sheet, *loaded)))
        return next(c for c in caps if c.key == "da_deg_association")
    assert state(rna, atac).state == "ready"
    assert not state(rna).available and "not loaded" in state(rna).reasons[0]
    atac.dataframe = atac.dataframe.drop(columns="distance_to_tss")
    assert state(rna, atac).state == "limited"


def test_menu_opens_the_dialog_with_the_cutoffs_of_the_sheet(qtbot, monkeypatch):
    import gui.da_deg_association_dialog as dialog_module
    from gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "closeEvent", lambda self, event: event.accept())
    shown = []
    monkeypatch.setattr(dialog_module.DaDegAssociationDialog, "exec",
                        lambda self: shown.append(self))
    win = MainWindow()
    qtbot.addWidget(win)
    for ds in _simulated(2, odds=2.0):
        win.presenter.datasets[ds.name] = ds
    win.presenter.integrate_datasets("de", "da", rna_lfc=1.5)
    assert win.da_deg_association_action.isEnabled()
    win.da_deg_association_action.trigger()
    dialog = shown[0]
    assert dialog.result.settings["rna_log2fc_min"] == 1.5
    assert "Adjusted odds ratio" in dialog.summary_label.text()
    dialog.raw_check.setChecked(False)                       # redraws


def test_bundle_script_redraws_the_figure(tmp_path):
    from plots.registry import is_supported
    from utils.figure_bundle_export import _build_da_deg_association_plot_script
    assert is_supported("da_deg_association")
    (tmp_path / "inputs").mkdir(), (tmp_path / "outputs").mkdir(), (tmp_path / "scripts").mkdir()
    associate(*_simulated(2, n=300)).write(tmp_path / "inputs" / "data.csv")
    script = tmp_path / "scripts" / "plot.py"
    script.write_text(_build_da_deg_association_plot_script("fig", repr({"title": "t"})),
                      encoding="utf-8")
    import subprocess
    import sys
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-600:]
    assert (tmp_path / "outputs" / "fig.png").exists()
