"""TF names → genes, TF integration (chromVAR, motif, footprint, target genes, RNA), CLI."""
import json

import numpy as np
import pandas as pd
import pytest

import cli
from models.data_models import Dataset, DatasetType as T
from models.standard_columns import StandardColumns as SC
from services import tf_integration as tfi
from services.tf_integration import integrate_tfs, motif_targets, read_sites
from utils.tf_symbols import TFResolver, parse_tf_name, tf_family


# ── names ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name, genes", [
    # HOMER
    ("PU.1(ETS)/ThioMac-PU.1-ChIP-Seq(X)/Homer", ["SPI1"]),
    ("NFkB-p65(RHD)/GM12787-p65-ChIP-Seq(X)/Homer", ["RELA"]),
    ("NFkB-p50,p52(RHD)/Monocyte-p50-ChIP-Chip(X)/Homer", ["NFKB1", "NFKB2"]),
    ("Fra1(bZIP)/BT549-Fra1-ChIP-Seq(X)/Homer", ["FOSL1"]),
    ("Nkx2.1(Homeobox)/LungAC-Nkx2.1-ChIP-Seq(X)/Homer", ["Nkx2-1"]),
    ("c-Myc(bHLH)/LNCAP-cMyc-ChIP-Seq(X)/Homer", ["MYC"]),
    ("HIF-1a(bHLH)/MCF7-HIF1a-ChIP-Seq(X)/Homer", ["HIF1A"]),
    ("COUP-TFII(NR)/K562-NR2F1-ChIP-Seq(X)/Homer", ["NR2F2"]),
    ("Oct4(POU,Homeobox)/mES-Oct4-ChIP-Seq(X)/Homer", ["POU5F1"]),
    ("Tcf4(HMG)/Hct116-Tcf4-ChIP-Seq(X)/Homer", ["TCF7L2"]),
    ("E2A(bHLH)/proBcell-E2A-ChIP-Seq(X)/Homer", ["TCF3"]),
    ("p53(p53)/Saos-p53-ChIP-Seq/Homer", ["TP53"]),
    ("STAT6(Stat)/Macrophage-Stat6-ChIP-Seq(X)/Homer", ["STAT6"]),
    ("ISRE(IRF)/ThioMac-LPS-Expression(X)/Homer", ["STAT1", "STAT2", "IRF9"]),
    ("GFY(?)/Promoter/Homer", []), ("Unknown(Homeobox)/Limb-p300-ChIP-Seq/Homer", []),
    # JASPAR
    ("Ahr::Arnt", ["Ahr", "Arnt"]), ("RARA(var.2)", ["RARA"]), ("NKX2-5", ["NKX2-5"]),
    ("SMAD2::SMAD3::SMAD4", ["SMAD2", "SMAD3", "SMAD4"]), ("TCF4", ["TCF4"]),
    ("EWSR1-FLI1", ["FLI1"]), ("mix-a", ["MIXL1"]), ("FOS::JUN(var.2)", ["FOS", "JUN"]),
    # TOBIAS, HOCOMOCO, bare IDs, nothing
    ("MA0002.2_RUNX1", ["RUNX1"]), ("RUNX1_MA0002.2", ["RUNX1"]),
    ("SPI1_HUMAN.H11MO.0.A", ["SPI1"]), ("MA0002.2", []), ("", []), (None, []), (float("nan"), []),
])
def test_motif_names(name, genes):
    assert parse_tf_name(name) == genes


def test_genes_are_found_in_either_species():
    mouse = TFResolver(["Rela", "Trp53", "Zfp143", "Bmal1", "Spi1"])
    assert mouse.genes("RELA") == [("RELA", "Rela")]
    assert mouse.genes("TP53") == [("TP53", "Trp53")]              # named differently in mouse
    assert mouse.genes("GFY-Staf(?,Zf)/HeLa/Homer")[0][1] == "Zfp143"
    assert mouse.genes("ARNTL") == [("BMAL1", "Bmal1")]            # one gene, not two
    assert mouse.genes("Ahr::Rela") == [("Ahr", None), ("Rela", "Rela")]
    assert TFResolver(["TP53"]).genes("p53(p53)/x") == [("TP53", "TP53")]


@pytest.mark.parametrize("symbol, family", [
    ("Junb", "AP-1"), ("SPI1", "ETS"), ("Irf8", "IRF"), ("NFKB1", "NF-κB"), ("Tcf4", ""),
    ("Klf4", "KLF/SP"), ("Nr3c1", "Nuclear receptor (steroid)"), ("NKX2-1", "HOX and other homeobox"),
    ("Actb", ""), ("STAT5A", "STAT")])
def test_families(symbol, family):
    assert tf_family(symbol) == (family or ("bHLH (E-box)" if symbol == "Tcf4" else ""))


# ── evidence ─────────────────────────────────────────────────────────────────
GENES = ["Rela", "Stat1", "Irf1", "Klf4", "Spi1", "Gata1", "Jun", "Fos", "Runx1", "Actb"]


def _rna(**changes):
    df = pd.DataFrame({"symbol": GENES, "log2fc": 0.0, "adj_pvalue": 0.9, "pvalue": 0.9,
                       "base_mean": 500.0})
    for gene, (lfc, padj, level) in changes.items():
        df.loc[df.symbol == gene, ["log2fc", "adj_pvalue", "base_mean"]] = lfc, padj, level
    return Dataset(name="de", dataset_type=T.DIFFERENTIAL_EXPRESSION, dataframe=df)


def _chromvar(rows, pvalue=None):
    df = pd.DataFrame(rows, columns=[SC.CHROMVAR_TF_NAME, SC.CHROMVAR_DELTA, SC.CHROMVAR_PADJ])
    df[SC.CHROMVAR_MOTIF_ID] = [f"MA{i:04d}.1" for i in range(len(df))]
    df[SC.CHROMVAR_PVALUE] = df[SC.CHROMVAR_PADJ] if pvalue is None else pvalue
    return Dataset(name="cv", dataset_type=T.CHROMVAR_DIFF_TF, dataframe=df)


def _motif(rows):
    return Dataset(name="m", dataset_type=T.MOTIF_ENRICHMENT, dataframe=pd.DataFrame(
        rows, columns=[SC.MOTIF_NAME, SC.MOTIF_QVALUE, SC.MOTIF_PVALUE]))


def test_calls():
    rna = _rna(Rela=(1.2, .001, 900), Stat1=(-1, .001, 900), Gata1=(0, .9, 0.5), Klf4=(2, .001, 900))
    cv = _chromvar([("RELA", 5, .01), ("STAT1", 4, .01), ("Irf1", -3, .01), ("GATA1", 6, .01),
                    ("Klf4", .1, .8), ("Runx1", .1, .9), ("FOXP3", 7, .01)])
    t = integrate_tfs(rna, chromvar=cv).table.set_index("tf")
    assert t["tf_call"].to_dict() == {
        "Rela": tfi.AGREE, "Stat1": tfi.OPPOSITE, "Irf1": tfi.ACTIVITY_ONLY, "Gata1": tfi.NOT_EXPRESSED,
        "Klf4": tfi.EXPRESSION_ONLY, "Runx1": tfi.NO_CHANGE, "FOXP3": tfi.NOT_EXPRESSED}
    assert t.loc["Rela", ["activity", "n_evidence"]].tolist() == ["up", 2]
    assert t.loc["Irf1", ["activity", "n_evidence"]].tolist() == ["down", 1]
    assert t.index[0] == "Rela"                                  # most evidence first


def test_kinds_of_evidence_add_up_and_can_disagree():
    cv = _chromvar([("RELA", 5, .01), ("Stat1", 5, .01)])
    up = _motif([("NFkB-p65(RHD)/x/Homer", .001, 1e-9), ("PU.1(ETS)/x/Homer", .3, .1)])
    down = _motif([("STAT1(Stat)/x/Homer", .001, 1e-9)])
    t = integrate_tfs(_rna(Rela=(1, .01, 99)), chromvar=cv, motif_up=up, motif_down=down
                      ).table.set_index("tf")
    assert t.loc["Rela", "n_evidence"] == 3
    assert t.loc["Stat1", ["activity", "n_evidence", "tf_call"]].tolist() == ["mixed", 0, tfi.NO_CHANGE]
    assert t.loc["Spi1", "motif_up_q"] == .3


def test_each_result_works_alone():
    rna = _rna()
    fp = Dataset(name="fp", dataset_type=T.TF_FOOTPRINT, dataframe=pd.DataFrame({
        SC.FOOTPRINT_MOTIF_NAME: ["RELA"] + [f"KLF{i}" for i in range(1, 18)],
        SC.FOOTPRINT_CHANGE: [.9] + [.01] * 17, SC.FOOTPRINT_PVALUE: 1e-9}))
    assert integrate_tfs(rna, footprint=fp).table.iloc[0]["tf"] == "Rela"
    assert integrate_tfs(rna, motif_up=_motif([("Rela", .01, .01)])).table.iloc[0]["activity"] == "up"
    with pytest.raises(ValueError, match="At least one"):
        integrate_tfs(rna)
    with pytest.raises(ValueError, match="tf_variability"):
        integrate_tfs(rna, chromvar=_chromvar([("MA0002.2", 3, .01)]))


def test_homer_file_keeps_the_family(tmp_path):
    from utils.motif_loader import MotifLoader
    path = tmp_path / "knownResults.txt"
    path.write_text(
        "Motif Name\tConsensus\tP-value\tLog P-value\tq-value (Benjamini)\n"
        "Tcf4(HMG)/Hct116-Tcf4-ChIP-Seq(X)/Homer\tACWTC\t1e-20\t-46\t0.0000\n"
        "NFkB-p50,p52(RHD)/x/Homer\tGGG\t1e-10\t-23\t0.0000\n")
    t = integrate_tfs(_rna(), motif_up=MotifLoader().load(path)).table
    assert set(t["tf"]) == {"TCF7L2", "NFKB1", "NFKB2"} and (t["activity"] == "up").all()


def test_dimers_count_for_both_and_the_strongest_motif_is_kept():
    t = integrate_tfs(_rna(), chromvar=_chromvar(
        [("FOS::JUN", -4, .01), ("JUN(var.2)", -9, .01)])).table.set_index("tf")
    assert t["chromvar_delta"].to_dict() == {"Fos": -4, "Jun": -9}
    assert t.loc["Jun", "motif"] == "JUN(var.2)"


def test_a_rank_test_that_cannot_reach_significance_is_ranked_instead():
    n = 200
    p = np.where(np.arange(n) < 90, .0809, np.linspace(.1, 1, n))
    delta = np.linspace(20, .1, n)
    names = ["RELA"] + [f"ZNF{i}" for i in range(1, n)]
    result = integrate_tfs(_rna(), chromvar=_chromvar(
        list(zip(names, delta, np.full(n, .15))), pvalue=p))
    assert (result.table["activity"] == "up").sum() == 20                      # top 10%
    assert any("not a test" in n for n in result.notices)
    # an ordinary table without a hit is not ranked
    plain = integrate_tfs(_rna(), chromvar=_chromvar(
        list(zip(names, delta, np.full(n, .5))), pvalue=np.linspace(.01, 1, n)))
    assert (plain.table["activity"] == "").all() and any("No motif passes" in n for n in plain.notices)


# ── target genes ─────────────────────────────────────────────────────────────
def _simulated(seed=0, n=3000, motifs=60, planted=0.0, opened=.35):
    """Genes near opened peaks go up for every motif; motif M0's targets go up by ``planted`` more."""
    r = np.random.default_rng(seed)
    g = np.array([f"G{i}" for i in range(n)])
    gi = np.repeat(np.arange(n), np.minimum(r.geometric(.25, n), 25))
    peaks = np.array([f"p{i}" for i in range(len(gi))])
    da, sign = r.random(len(gi)) < .12, r.choice([-1, 1], len(gi))
    lfc = r.normal(0, 1, n)
    np.add.at(lfc, gi, opened * da * sign)
    sites = [np.flatnonzero(r.random(len(gi)) < f) for f in r.uniform(.1, .3, motifs)]
    hit = sites[0][da[sites[0]] & (sign[sites[0]] > 0)]
    lfc[np.unique(gi[hit])] += planted
    table = pd.DataFrame({"peak_id": np.concatenate([peaks[s] for s in sites]),
                          "motif_id": np.repeat([f"M{i}" for i in range(motifs)], [len(s) for s in sites])})
    table["tf"] = table["motif_id"].map({"M0": "RELA"}).fillna("ZNF" + table["motif_id"].str[1:])
    rna = pd.DataFrame({"symbol": [*g, "Rela"], "log2fc": [*lfc, 0], "adj_pvalue": .5, "pvalue": .5,
                        "base_mean": 50.0})
    atac = pd.DataFrame({"peak_id": peaks, "nearest_gene": g[gi], "log2fc": 2.0 * sign, "pvalue": .5,
                         "adj_pvalue": np.where(da, .001, .6)})
    return (Dataset(name="de", dataset_type=T.DIFFERENTIAL_EXPRESSION, dataframe=rna),
            Dataset(name="da", dataset_type=T.ATAC_SEQ, dataframe=atac), table)


def test_target_test_is_calibrated_when_every_opened_peak_raises_its_gene():
    p = np.concatenate([motif_targets(*_simulated(s))["pvalue"].dropna() for s in range(8)])
    assert len(p) > 700 and .025 < (p < .05).mean() < .075


def test_target_test_finds_the_planted_motif_and_adds_evidence():
    rna, atac, sites = _simulated(1, planted=1.0)
    t = motif_targets(rna, atac, sites).set_index(["motif_id", "direction"])
    assert t.loc[("M0", "opened"), "fdr"] < 1e-4 and t.loc[("M0", "opened"), "effect"] > .5
    assert t.loc[("M0", "closed"), "fdr"] > .05
    cv = _chromvar([("RELA", 5, .01)])
    with_targets = integrate_tfs(rna, chromvar=cv, atac=atac, sites=sites).table.set_index("tf")
    without = integrate_tfs(rna, chromvar=cv).table.set_index("tf")
    assert with_targets.loc["Rela", "n_evidence"] == without.loc["Rela", "n_evidence"] + 1


def test_only_the_best_scoring_sites_of_each_motif_are_used():
    rna, atac, sites = _simulated(2)
    sites["score"] = np.where(sites["motif_id"] == "M0", 1.0, 100.0) + np.arange(len(sites)) * 1e-6
    some = motif_targets(rna, atac, sites, top_percent=50).set_index(["motif_id", "direction"])["targets"]
    every = motif_targets(rna, atac, sites, top_percent=100).set_index(["motif_id", "direction"])["targets"]
    share = (some / every.reindex(some.index)).loc[pd.IndexSlice[:, "opened"]]
    assert share.between(.35, .75).all()                        # also M0, whose scores are low


def test_site_table_formats(tmp_path):
    _, _, sites = _simulated(3, n=200)
    sites.assign(evidence="motif_match").to_parquet(tmp_path / "s.parquet")
    sites.to_csv(tmp_path / "s.tsv", sep="\t", index=False)
    assert list(read_sites(tmp_path / "s.parquet")) == ["peak_id", "motif_id", "tf"]
    assert len(read_sites(tmp_path / "s.tsv")) == len(sites)
    sites.drop(columns="motif_id").to_csv(tmp_path / "bad.csv", index=False)
    with pytest.raises(ValueError, match="motif_id"):
        read_sites(tmp_path / "bad.csv")


# ── output ───────────────────────────────────────────────────────────────────
def test_cli(tmp_path, capsys):
    rna, atac, sites = _simulated(1, planted=1.0)
    rna.dataframe.assign(gene_id=rna.dataframe.symbol).to_csv(tmp_path / "de.csv", index=False)
    atac.dataframe.to_parquet(tmp_path / "da.parquet")
    sites.to_parquet(tmp_path / "sites.parquet")
    (tmp_path / "x_diff_tf.csv").write_text(
        "motif,name,mean_compare,mean_base,delta,p_value,padj\nMA0107.1,RELA,4,-1,5,0.001,0.01\n")
    out = tmp_path / "tf.xlsx"
    args = ["tf", "--rna", str(tmp_path / "de.csv"), "--chromvar", str(tmp_path / "x_diff_tf.csv"),
            "--atac", str(tmp_path / "da.parquet"), "--sites", str(tmp_path / "sites.parquet")]
    assert cli.main([*args, "--out", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["top"][0]["tf"] == "Rela" and report["top"][0]["opened_target_fdr"] < .001
    assert list(pd.read_excel(out, sheet_name=None)) == ["TFs", "Target genes", "Settings"]
    assert cli.main(args) == 0 and "Rela" in capsys.readouterr().out
    assert cli.main(["tf", "--rna", str(tmp_path / "de.csv")]) == 1
    assert "At least one TF result" in capsys.readouterr().err


def test_mcp_withholds_names_by_default():
    from mcp_server import MCPPolicy, MCPToolService
    rna, cv = _rna(Rela=(1, .01, 99)), _chromvar([("RELA", 5, .01), ("Irf1", 1, .5)])
    for policy, shown in ((MCPPolicy(), False), (MCPPolicy(data_policy="aggregate"), True)):
        service = MCPToolService(policy)
        handles = [service.registry.add(d, d.name) for d in (rna, cv)]
        out = service.tf_activity(handles[0], chromvar_handle=handles[1])
        assert out["calls"][tfi.AGREE] == 1 and out["top"] == []
        named = service.tf_activity(handles[0], chromvar_handle=handles[1], include_tfs=True)
        assert (named.get("error_code") == "GENE_LIST_DENIED") != shown
        if shown:
            assert named["top"][0]["tf"] == "Rela"
        assert "tf_call" in service.registry.get(out["result_handle"]).dataframe
        assert "error_code" in service.tf_activity(handles[0])


def test_cli_draws_the_plot_and_the_bundle_redraws_it(tmp_path):
    import subprocess
    import sys
    from plots.registry import is_supported
    from utils.figure_bundle_export import _build_tf_activity_plot_script
    assert is_supported("tf_activity")
    _rna().dataframe.assign(gene_id=GENES).to_csv(tmp_path / "de.csv", index=False)
    (tmp_path / "x_diff_tf.csv").write_text(
        "motif,name,mean_compare,mean_base,delta,p_value,padj\nMA1,RELA,4,-1,5,0.001,0.01\n")
    assert cli.main(["tf", "--rna", str(tmp_path / "de.csv"), "--chromvar", str(tmp_path / "x_diff_tf.csv"),
                     "--plot", str(tmp_path / "p.png")]) == 0
    assert (tmp_path / "p.png").stat().st_size > 5000
    for folder in ("inputs", "outputs", "scripts"):
        (tmp_path / folder).mkdir()
    integrate_tfs(_rna(), chromvar=_chromvar([("RELA", 5, .01)])).write(tmp_path / "inputs" / "data.csv")
    script = tmp_path / "scripts" / "figure.py"
    script.write_text(_build_tf_activity_plot_script("fig", "{}"), encoding="utf-8")
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-600:]


# ── GUI ──────────────────────────────────────────────────────────────────────
def test_setup_asks_for_what_is_missing(qtbot):
    from PyQt6.QtWidgets import QDialogButtonBox
    from gui.tf_activity_dialog import TFSetupDialog
    rna, atac, _ = _simulated(1, n=50)
    dlg = TFSetupDialog({"de": rna, "da": atac})
    qtbot.addWidget(dlg)
    run = dlg.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert not run.isEnabled() and "at least one TF result" in dlg.status.text()
    dlg.sites_edit.setText("sites.parquet")
    assert not run.isEnabled() and "ATAC-seq result" in dlg.status.text()
    dlg.combos["atac"].setCurrentText("da")
    assert run.isEnabled() and dlg.params()["atac"] == "da" and dlg.params()["chromvar"] is None
    dlg = TFSetupDialog({"de": rna, "cv": _chromvar([("RELA", 5, .01)])})
    qtbot.addWidget(dlg)
    assert dlg.params()["chromvar"] == "cv"                       # the only one is chosen


def test_run_opens_a_sheet_with_its_plot_and_a_project_restores_it(qtbot, monkeypatch):
    import gui.tf_activity_dialog as module
    from PyQt6.QtWidgets import QDialog, QMessageBox
    from gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "closeEvent", lambda self, event: event.accept())
    said, plots = [], []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: said.append(a[2])))
    monkeypatch.setattr(module.TFSetupDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(module.TFActivityDialog, "exec", lambda self: plots.append(self))
    win = MainWindow()
    qtbot.addWidget(win)
    win.presenter.datasets.clear()
    win._refresh_capabilities()
    assert not win.tf_integration_action.isEnabled()
    win.presenter.datasets.update({"de": _rna(Rela=(1, .01, 99)), "cv": _chromvar(
        [("RELA", 5, .01), ("mystery-", 1, .5)])})
    win._refresh_capabilities()
    assert win.tf_integration_action.isEnabled() and not win.tf_plot_action.isEnabled()
    win.tf_integration_action.trigger()
    assert win.data_tabs.tabText(win.data_tabs.currentIndex()).startswith("TF activity: de")
    assert len(plots) == 1 and plots[0].df.iloc[0]["tf"] == "Rela"
    win._refresh_capabilities()
    assert win.tf_plot_action.isEnabled()
    plots[0].not_expressed_check.setChecked(False)                 # redraws

    tabs = win.data_tabs.count()
    win._replay_comparison(["de", "cv"], "tf_integration", {"tf_params": win._last_tf_params})
    assert win.data_tabs.count() == tabs + 1
    said.clear()
    win._replay_comparison(["de", "cv"], "tf_integration",
                           {"tf_params": {**win._last_tf_params, "sites": "/no/such/file.parquet",
                                          "atac": None}})
    assert win.data_tabs.count() == tabs + 1 and not said          # logged, not shown
