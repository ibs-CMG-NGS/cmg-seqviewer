#!/usr/bin/env python
"""Regenerate the GUI screenshots in the help and the README at 2x resolution.

    venv/bin/python scripts/make_screenshots.py            # all shots
    venv/bin/python scripts/make_screenshots.py --list
    venv/bin/python scripts/make_screenshots.py --only main-window go-dot-plot

Every shot is the real app window or dialog, drawn offscreen (no window appears)
at QT_SCALE_FACTOR=2 and saved as ``<name>@2x.png``. The help dialog and the help
website show ``@2x`` images at half their pixel size, so they stay sharp on
high-DPI screens.

The data is the synthetic demo of scripts/make_demo_data.py (the repository is
public), the same data users download for the use cases in Help section 1a;
the single-cell shots (Help 20-22) use the synthetic tables of scrna_demo.py. The
script never touches your database or settings: the app's data folder and
QSettings point into a temporary folder, deleted at the end. The use-case shots
run the app's own GO enrichment, which needs GO annotation files: they are kept
in ``--annotation-cache`` (default ``~/.cache/cmg-seqviewer-shots``, not the
app's own cache) and downloaded there on the first run (a few minutes).

Run it on Linux (WSL is fine). The app uses the Fusion style on every OS, so the
shots look as they do on Windows; when the Windows fonts are reachable
(``/mnt/c/Windows/Fonts``), Segoe UI and Arial are used as on Windows.
Re-run it before a release when a pictured window has changed.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HELP_ASSETS = REPO / "docs" / "user" / "help" / "assets"
README_IMAGES = REPO / "docs" / "images"
WINDOWS_FONTS = Path("/mnt/c/Windows/Fonts")

ANNOTATION_CACHE = Path.home() / ".cache" / "cmg-seqviewer-shots"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_demo_data import RELEASE, TIMES, build_collection, build_demo  # noqa: E402

HUMAN = "Human MDM LPS 24h vs Unstim DE"
PERITONEAL = "Peritoneal LPS 24h vs PBS DE"
THREE_STUDIES = ["LPS 24h vs Ctrl DE", PERITONEAL, HUMAN]


# ── Qt helpers ───────────────────────────────────────────────────────────────
def settle(app, seconds: float = 0.3) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def save(widget, app, name: str, folder: Path) -> Path:
    settle(app)
    pixmap = widget.grab()
    path = folder / f"{name}@2x.png"
    assert pixmap.devicePixelRatio() == 2, "run with QT_SCALE_FACTOR=2"
    pixmap.save(str(path))
    shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
    print(f"  {shown}  {pixmap.width()}x{pixmap.height()}")
    return path


class Shots:
    """Each method draws one or more screenshots. Order matters (shared state)."""

    def __init__(self, app, work: Path, help_dir: Path, readme_dir: Path):
        self.app, self.work, self.help, self.readme = app, work, help_dir, readme_dir
        from utils.database_manager import DatabaseManager
        from services.collection_sync import CollectionCopy, apply, preview

        self.projects = build_demo(work / "demo")
        self.release1 = build_collection(self.projects, work / "collection-r1", RELEASE)
        self.db = DatabaseManager()                       # the app's (temporary) data folder
        with CollectionCopy([self.release1]) as copy:
            apply(self.db, copy, preview(self.db, copy))
        self.ids = {m.alias: m.dataset_id for m in self.db.metadata_list}
        self.main = None

    def dataset(self, alias):
        return self.db.load_dataset(self.ids[alias])

    def main_window(self):
        if self.main is None:
            from gui.main_window import MainWindow
            self.main = MainWindow()
            self.main.resize(1360, 800)
            self.main.show()
            order = ["LPS 24h vs Ctrl DE", "LPS 6h vs Ctrl DE", "LPS 3d vs Ctrl DE",
                     "LPS 24h vs Ctrl GO+KEGG", "LPS time course modules", "LPS 24h vs Ctrl DA"]
            self.main._on_database_datasets_selected([self.ids[a] for a in order])
            self.main._on_column_level_changed("de")          # View → Columns: DE
            if not self.main.tree_container.isVisible():
                self.main._toggle_tree_panel()                 # show the Datasets tree
            settle(self.app, 0.8)
        return self.main

    # README + help 1
    def shot_main_window(self):
        win = self.main_window()
        # Split View: the Datasets tree and the Filter panel side by side
        win._act_split_btn.setChecked(True)
        win._on_act_split_toggled(True)
        fp = win.filter_panel
        fp.filter_tabs.setCurrentIndex(1)                     # 📊 Statistical
        fp.adj_pvalue_input.setValue(0.05)
        fp.log2fc_input.setValue(1.0)
        settle(self.app, 0.8)
        save(win, self.app, "01-main-window", self.help)
        save(win, self.app, "main-window", self.readme)
        win._act_split_btn.setChecked(False)
        win._on_act_split_toggled(False)
        win._on_act_dataset_clicked(True)
        win._act_dataset_btn.setChecked(True)
        settle(self.app, 0.4)

    # help 3
    def shot_database_browser(self):
        from gui.database_browser import DatabaseBrowserDialog
        dlg = DatabaseBrowserDialog(self.db)
        dlg.resize(1180, 720)
        dlg.show()
        settle(self.app)
        table = dlg.table
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item and item.text() == "LPS 24h vs Ctrl DE":
                table.selectRow(row)
                break
        save(dlg, self.app, "03-database-browser", self.help)
        dlg.close()

    def shot_sync_collection(self):
        from gui.collection_sync_dialog import CollectionSyncDialog
        import numpy as np
        import pandas as pd
        # release 2: one file changed, one metadata change, one new dataset;
        # plus an edit in the app that the collection also changed (a conflict)
        rna = self.projects["rna"]
        de3 = pd.read_parquet(rna / "datasets" / "LPS_3d_vs_Ctrl_DE.parquet")
        de3["log2fc"] = np.round(de3["log2fc"] * 1.03, 4)
        de3.to_parquet(rna / "datasets" / "LPS_3d_vs_Ctrl_DE.parquet", index=False)
        extra = de3.copy()
        extra["log2fc"] = np.round(extra["log2fc"] * 0.4, 4)
        extra.to_parquet(rna / "datasets" / "LPS_12h_vs_Ctrl_DE.parquet", index=False)
        manifest_path = rna / "seqviewer_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for item in manifest["datasets"]:
            if item["alias"] == "LPS 6h vs Ctrl GO+KEGG":
                item["notes"] = "clusterProfiler 4.10"
                item["tissue"] = "Bone marrow"
            if item["alias"] == "LPS 24h vs Ctrl DE":
                item["experiment_condition"] = "LPS 100 ng/mL 24h vs Ctrl"
        manifest["datasets"].append({**manifest["datasets"][0],
                                     "alias": "LPS 12h vs Ctrl DE",
                                     "original_filename": "LPS_12h_vs_Ctrl_DE.parquet",
                                     "experiment_condition": "LPS 12h vs Ctrl",
                                     "timepoint": "12h", "contrast_case": "LPS_12h"})
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        release2 = build_collection(self.projects, self.work / "collection-r2", "2027-01-15")
        edited = self.db.get_metadata(self.ids["LPS 24h vs Ctrl DE"])
        edited.experiment_condition = "LPS 24h vs Ctrl (batch 2)"
        self.db._save_metadata()

        dlg = CollectionSyncDialog(self.db)
        dlg.resize(1180, 560)
        dlg.show()
        dlg.load_copy([release2])
        # the real path is a temporary folder; show what a downloaded copy looks like
        dlg.source_label.setText(r"C:\Users\me\Downloads\seqviewer-demo-data-2027-01-15.zip")
        save(dlg, self.app, "03-sync-collection", self.help)
        dlg.close()

    def plot_dialog(self, dlg, name, folder, size=(1000, 640)):
        dlg.show()
        settle(self.app)
        dlg.resize(*size)                 # after show: showEvent restores a remembered size
        settle(self.app, 0.3)
        redraw = getattr(dlg, "_update_plot", None) or getattr(dlg, "_refresh", None)
        if redraw:
            redraw()                      # lay the figure out again at the final size
        settle(self.app, 0.6)
        save(dlg, self.app, name, folder)
        dlg.close()

    # help 5
    def shot_go_plots(self):
        from gui.go_bar_chart_dialog import GOBarChartDialog
        from gui.go_dot_plot_dialog import GODotPlotDialog
        for cls, name in ((GODotPlotDialog, "05-go-dot-plot"), (GOBarChartDialog, "05-go-bar-chart")):
            self.plot_dialog(cls(self.dataset("LPS 24h vs Ctrl GO+KEGG")), name, self.help,
                             (1100, 660))

    def shot_go_clustering(self):
        """Analysis → Cluster GO Terms (its Network tab), then the Cluster Dot Plot."""
        from gui.go_clustering_dialog import GOClusteringDialog
        from gui.go_network_dialog import GONetworkDialog
        dlg = GOClusteringDialog(self.dataset("LPS 24h vs Ctrl GO+KEGG"))
        dlg.show()
        settle(self.app)
        dlg.resize(1560, 760)              # the network grid is at least 8 inches wide
        dlg._run_clustering()
        end = time.time() + 60
        while dlg.worker.isRunning() and time.time() < end:
            settle(self.app, 0.1)
        settle(self.app, 0.5)
        dlg._update_network_graph()        # redraw at the final size
        settle(self.app, 1.0)
        save(dlg, self.app, "05-go-network", self.help)
        clustered = self.dataset("LPS 24h vs Ctrl GO+KEGG")
        clustered.dataframe = dlg._build_clean_result_df()     # what Apply hands to the app
        clustered.name = "LPS 24h vs Ctrl GO+KEGG (Clustered)"
        dlg.close()
        self.plot_dialog(GONetworkDialog(clustered), "05-go-clustering", self.help, (1180, 680))

    # help 6
    def shot_enrichment(self):
        from gui.enrichment_analysis_dialog import EnrichmentAnalysisDialog
        win = self.main_window()
        dlg = EnrichmentAnalysisDialog(win)
        assert dlg._species() == "mouse"            # follows the mouse dataset
        dlg.show()
        settle(self.app)
        dlg.resize(860, 600)
        save(dlg, self.app, "06-enrichment-dialog", self.help)
        dlg.source_tabs.setCurrentIndex(3)
        dlg.resize(860, 820)
        save(dlg, self.app, "06-multi-group-tab", self.help)
        dlg.close()

    # help 13, 14, 15
    def shot_atac_and_multi_group(self):
        from gui.concordance_heatmap_dialog import ConcordanceHeatmapDialog
        from gui.genomic_distribution_dialog import GenomicDistributionDialog
        from gui.multi_group_heatmap_dialog import MultiGroupHeatmapDialog
        from utils.multi_omics_integrator import MultiOmicsIntegrator

        atac = self.dataset("LPS 24h vs Ctrl DA")
        self.plot_dialog(GenomicDistributionDialog(atac), "13-atac-genomic-distribution",
                         self.help, (1120, 640))
        rna = self.dataset("LPS 24h vs Ctrl DE")
        integrated = MultiOmicsIntegrator().integrate_by_nearest_gene(rna.dataframe, atac.dataframe)
        dlg = ConcordanceHeatmapDialog(integrated, title="LPS 24h: RNA vs ATAC")
        print("    concordance:", integrated["concordance"].value_counts().to_dict())
        dlg.max_genes_spin.setValue(dlg.max_genes_spin.maximum())   # show every category
        self.plot_dialog(dlg, "14-multi-omics-concordance", self.help, (1000, 700))
        from gui.da_deg_association_dialog import DaDegAssociationDialog
        from services.da_deg_association import associate
        result = associate(rna, atac)
        print(result.table[["test", "deg_with_da_peak", "deg_without_da_peak", "adjusted_odds_ratio",
                            "adjusted_ci_low", "adjusted_ci_high"]].round(2).to_string())
        print("    direction:", result.direction, "background:", result.settings["background_genes"])
        self.plot_dialog(DaDegAssociationDialog(result, "DA–DEG association: LPS 24h vs Ctrl"),
                         "14-da-deg-association", self.help, (1200, 720))
        # help 14b: TF activity next to expression
        from gui.tf_activity_dialog import TFActivityDialog, TFSetupDialog
        from make_demo_data import MOTIF_SITES
        from services.tf_integration import integrate_tfs, read_sites
        chromvar = self.dataset("LPS 24h vs Ctrl chromVAR")
        setup = TFSetupDialog({d.name: d for d in (rna, atac, chromvar)})
        setup.resize(640, 640)
        setup.show()
        settle(self.app)
        save(setup, self.app, "14b-tf-setup", self.help)
        setup.close()
        plain = integrate_tfs(rna, chromvar=chromvar)
        print("    TF calls:", plain.counts())
        self.plot_dialog(TFActivityDialog(plain.table, "TF activity: LPS 24h vs Ctrl"),
                         "14b-tf-activity", self.help, (1200, 760))
        full = integrate_tfs(rna, chromvar=chromvar, atac=atac, sites=read_sites(MOTIF_SITES))
        print(full.table[["tf", "tf_call", "n_evidence", "opened_targets", "opened_target_effect",
                          "opened_target_fdr"]].head(12).round(3).to_string())
        dlg = MultiGroupHeatmapDialog(self.dataset("LPS time course modules"))
        dlg.top_n_spin.setValue(60)              # few enough rows for readable gene labels
        self.plot_dialog(dlg, "15-multi-group-heatmap", self.help, (1240, 720))

    # help 1a — the use cases. These shots run the analyses the text describes and
    # print what they found, so the text can be checked against the same data.
    def load_studies(self):
        win = self.main_window()
        if HUMAN not in win.presenter.datasets:
            win._on_database_datasets_selected([self.ids[a] for a in (PERITONEAL, HUMAN)])
            settle(self.app, 0.5)
        return win

    def wait(self, worker, seconds=1800):
        end = time.time() + seconds
        while worker is not None and worker.isRunning() and time.time() < end:
            settle(self.app, 0.2)
        settle(self.app, 0.5)

    def enrich(self, dlg):
        """Run Analysis in the enrichment dialog; return the registered result."""
        before = set(self.main.presenter.datasets)
        dlg._on_run_clicked()
        self.wait(dlg._worker)
        print("    " + dlg.summary_label.text().replace("\n", " | "))
        new = [n for n in self.main.presenter.datasets if n not in before]
        assert new, "the enrichment registered no result"
        return self.main.presenter.datasets[new[-1]]

    @staticmethod
    def top_terms(ds, by, n=5):
        df = ds.dataframe
        for key, g in df.groupby(by):
            g = g.sort_values("fdr")
            print(f"      {key}: {int((g['fdr'] < 0.05).sum())} terms FDR<0.05 — "
                  + "; ".join(g["description"].head(n)))

    @staticmethod
    def subset(ds, **where):
        """What the GO Filter panel gives (Ontology, Gene Set): matching terms only."""
        import copy
        df = ds.dataframe
        for column, value in where.items():
            df = df[df[column] == value]
        part = copy.copy(ds)
        part.dataframe = df.reset_index(drop=True)
        part.name = f"{ds.name} ({', '.join(where.values())})"
        return part

    def shot_uc_clustering(self):
        """1a.1: the UP_BP terms (what the Filter panel gives with FDR ≤ 0.05 and Gene
        Set UP_BP) at the default similarity, then a broader cut."""
        from gui.go_clustering_dialog import GOClusteringDialog
        from gui.go_network_dialog import GONetworkDialog
        go = self.dataset("LPS 24h vs Ctrl GO+KEGG")
        df = go.dataframe
        go.dataframe = df[(df["gene_set"] == "UP_BP") & (df["fdr"] <= 0.05)].reset_index(drop=True)
        print(f"    {len(df)} terms; UP_BP with FDR <= 0.05: {len(go.dataframe)}")
        dlg = GOClusteringDialog(go)
        dlg.show()
        settle(self.app)
        dlg._run_clustering()
        self.wait(dlg.worker, 60)
        print("    " + dlg.results_label.text())
        print("    " + dlg.sweep_label.text())
        dlg.similarity_spin.setValue(0.4)
        settle(self.app, 0.5)
        print("    " + dlg.results_label.text())
        clustered = self.dataset("LPS 24h vs Ctrl GO+KEGG")
        clustered.dataframe = dlg._build_clean_result_df()
        clustered.name = "LPS 24h vs Ctrl GO+KEGG (Clustered)"
        for cid, members in clustered.dataframe.groupby("cluster_id"):
            print(f"      {cid} ({len(members)}): "
                  + "; ".join(members.sort_values("fdr")["description"].head(3)))
        dlg.close()
        plot = GONetworkDialog(clustered)
        plot._include_singletons_check.setChecked(False)     # the summary: clusters only
        self.plot_dialog(plot, "01a-go-cluster-dot-plot", self.help, (1180, 640))

    def shot_uc_enrichment(self):
        """1a.2: GO enrichment of a DE table that came without GO results."""
        from gui.enrichment_analysis_dialog import EnrichmentAnalysisDialog
        from gui.go_dot_plot_dialog import GODotPlotDialog
        from models.enrichment_models import DIRECTION_ALL
        win = self.load_studies()
        dlg = EnrichmentAnalysisDialog(win)
        dlg.source_tabs.setCurrentIndex(0)
        dlg.dataset_combo.setCurrentIndex(dlg.dataset_combo.findData(HUMAN))
        assert dlg._species() == "human"
        dlg.engine_combo.setCurrentIndex(dlg.engine_combo.findData("local"))
        dlg.direction_combo.setCurrentIndex(dlg.direction_combo.findData(DIRECTION_ALL))
        dlg.show()
        settle(self.app)
        dlg.resize(860, 640)
        save(dlg, self.app, "01a-enrichment-settings", self.help)
        result = self.enrich(dlg)
        dlg.close()
        self.top_terms(result, ["gene_set", "ontology"])
        self.plot_dialog(GODotPlotDialog(self.subset(result, gene_set="UP", ontology="BP")),
                         "01a-enrichment-dot-plot", self.help, (1100, 660))

    def shot_uc_meta(self):
        """1a.3: meta-analysis of three independent studies, two species."""
        from gui.enrichment_analysis_dialog import EnrichmentAnalysisDialog
        from gui.meta_analysis_dialog import MetaAnalysisDialog
        from gui.meta_forest_dialog import MetaForestDialog
        from gui.meta_volcano_dialog import MetaVolcanoDialog
        win = self.load_studies()
        dlg = MetaAnalysisDialog(win.presenter.datasets, win)
        dlg.set_checked(THREE_STUDIES)
        dlg.cross_species_check.setChecked(True)
        assert (dlg.log2fc_spin.value(), dlg.padj_spin.value()) == (0.0, 1.0)   # every gene
        dlg.show()
        settle(self.app)
        dlg.resize(700, 860)
        save(dlg, self.app, "01a-meta-analysis-dialog", self.help)
        params = dlg.params()
        dlg.close()
        win._run_meta_analysis(THREE_STUDIES, params)
        settle(self.app, 0.5)
        df = win.data_tabs.currentWidget().model().dataframe()
        sig = df[df["meta_fdr_stouffer"] < 0.05]
        print(f"    {win.data_tabs.tabText(win.data_tabs.currentIndex())}: {len(df)} genes, "
              f"{len(sig)} with Stouffer FDR < 0.05, "
              f"{int((sig['meta_direction'] == 'concordant').sum())} of them concordant")
        self.plot_dialog(MetaVolcanoDialog(df, win), "01a-meta-volcano", self.help, (1000, 700))
        # one study drives the cell-cycle signal (1a.3 "Look at the heterogeneity")
        self.plot_dialog(MetaForestDialog(df, win, gene="MKI67"), "01a-meta-forest", self.help,
                         (1000, 620))
        # help 11a: the same meta-analysis with REML and the modified Hartung-Knapp interval
        win._run_meta_analysis(THREE_STUDIES, {**params, "tau2_method": "REML",
                                               "ci_method": "hksj_mod"})
        settle(self.app, 0.5)
        df = win.data_tabs.currentWidget().model().dataframe()
        for gene in ("TRIM21", "STAT1", "MKI67"):
            row = df[df["symbol"] == gene].iloc[0]
            print(f"    {gene}:", {c: round(float(row[c]), 2) for c in (
                "meta_effect_log2fc", "meta_ci_low", "meta_ci_high", "meta_i2")})
        print("    random-effects FDR < 0.05:", int((df["meta_fdr_re"] < 0.05).sum()))
        self.plot_dialog(MetaForestDialog(df, win, gene="STAT1"), "11a-forest-stat1", self.help,
                         (1000, 620))
        # meta-signature enrichment (concordant genes), as the text suggests
        dlg = EnrichmentAnalysisDialog(win)
        dlg.source_tabs.setCurrentIndex(2)                 # Meta-analysis: Genes
        assert dlg._species() == "human"
        dlg.meta_concordant_check.setChecked(True)
        dlg.engine_combo.setCurrentIndex(dlg.engine_combo.findData("local"))
        result = self.enrich(dlg)
        dlg.close()
        self.top_terms(result, ["gene_set", "ontology"])

    def shot_uc_modules(self):
        """1a.4: one enrichment per time-course module."""
        from gui.enrichment_analysis_dialog import MULTI_GROUP_TAB, EnrichmentAnalysisDialog
        from gui.go_dot_plot_dialog import GODotPlotDialog
        win = self.main_window()
        dlg = EnrichmentAnalysisDialog(win)
        dlg.source_tabs.setCurrentIndex(MULTI_GROUP_TAB)
        dlg.mg_combo.setCurrentIndex(dlg.mg_combo.findText("LPS time course modules"))
        assert dlg._species() == "mouse"
        result = self.enrich(dlg)
        dlg.close()
        print("    gene sets:", sorted(result.dataframe["gene_set"].unique()))
        self.top_terms(result, ["module", "ontology"])
        self.plot_dialog(GODotPlotDialog(self.subset(result, module="2", ontology="BP")),
                         "01a-module-enrichment", self.help, (1100, 600))

    def shot_uc_rna_atac(self):
        """1a.5: RNA + ATAC at 24h in the Integration Workbench."""
        from gui.multi_omics_workbench_dialog import MultiOmicsWorkbenchDialog
        dlg = MultiOmicsWorkbenchDialog(rna_dataset=self.dataset("LPS 24h vs Ctrl DE"),
                                        atac_dataset=self.dataset("LPS 24h vs Ctrl DA"))
        self.plot_dialog(dlg, "01a-rna-atac-workbench", self.help, (1240, 740))
        print("    workbench:", dlg.status_label.text())

    # README
    @staticmethod
    def volcano(df):
        """A volcano plot with the top 10 genes labelled."""
        from gui.visualization_dialog import VolcanoPlotDialog
        dlg = VolcanoPlotDialog(df)
        dlg._widget.annot_mode_combo.setCurrentIndex(1)            # Top N (by significance)
        return dlg

    def shot_readme_plots(self):
        from gui.venn_dialog import VennDiagramDialog
        # Visualization → Volcano Plot renames these columns before opening the dialog
        df = self.dataset("LPS 24h vs Ctrl DE").dataframe.rename(
            columns={"log2fc": "log2FC", "adj_pvalue": "padj"})
        self.plot_dialog(self.volcano(df), "volcano-plot", self.readme, (1040, 720))
        dlg = VennDiagramDialog([self.dataset(f"LPS {t} vs Ctrl DE") for t in TIMES])
        dlg.filter_combo.setCurrentIndex(1)                         # DEG only
        self.plot_dialog(dlg, "venn-diagram", self.readme, (980, 700))

    # help 2, 7, 9, 11 — loading a file with unusual column names, comparing
    # datasets, and the basic plots
    def shot_sections(self):
        import pandas as pd
        from gui.column_mapper_dialog import ColumnMapperDialog
        from gui.compare_dialog import CompareDialog
        from gui.go_comparison_dot_plot_dialog import GOComparisonDotPlotDialog
        from gui.venn_dialog import VennDiagramDialog
        from models.data_models import DatasetType
        from utils.data_loader import DataLoader

        # 2: a limma-style table whose column names the app does not recognise
        de = self.dataset("LPS 24h vs Ctrl DE").dataframe
        raw = pd.DataFrame({"Gene": de["gene_id"], "Symbol": de["symbol"],
                            "logFC": de["log2fc"].round(3), "AveExpr": de["base_mean"].round(1),
                            "P.Value": de["pvalue"].map(lambda v: float(f"{v:.3g}")),
                            "BH_adj": de["adj_pvalue"].map(lambda v: float(f"{v:.3g}"))})
        auto = DataLoader()._map_columns(raw, DatasetType.DIFFERENTIAL_EXPRESSION)
        print(f"    auto-detected: {auto}")
        dlg = ColumnMapperDialog(raw, DatasetType.DIFFERENTIAL_EXPRESSION, auto)
        for std, col in {"gene_id": "Gene", "log2fc": "logFC", "pvalue": "P.Value",
                         "adj_pvalue": "BH_adj", "base_mean": "AveExpr"}.items():
            combo = dlg.mapping_combos[std]
            combo.setCurrentIndex(combo.findData(col))
        dlg.show()
        settle(self.app)
        dlg.resize(760, 640)
        save(dlg, self.app, "02-column-mapper", self.help)
        dlg.close()

        # 11: the Compare Datasets dialog, the three time points ticked
        win = self.main_window()
        names = [f"LPS {t} vs Ctrl DE" for t in TIMES]
        dlg = CompareDialog(win.presenter.datasets, win, preselect=names,
                            defaults={"log2fc_min": 1.0, "adj_pvalue_max": 0.05})
        dlg.show()
        settle(self.app)
        dlg.resize(640, 680)
        save(dlg, self.app, "11-compare-dialog", self.help)
        params = dlg.params()
        dlg.close()
        win._perform_basic_comparison(params["dataset_names"], params["comparison_type"], params)
        settle(self.app, 0.5)
        print(f"    {win.data_tabs.tabText(win.data_tabs.currentIndex())}: "
              f"{win.data_tabs.currentWidget().model().rowCount()} genes")
        save(win, self.app, "11-comparison-sheet", self.help)

        # 7: the GO lists of the three time points side by side
        go_names = [f"LPS {t} vs Ctrl GO+KEGG" for t in TIMES]
        missing = [a for a in go_names if a not in win.presenter.datasets]
        if missing:
            win._on_database_datasets_selected([self.ids[a] for a in missing])
            settle(self.app, 0.5)
        win._perform_basic_comparison(go_names, "go_term", {
            "comparison_type": "go_term", "dataset_names": go_names, "term_ids": []})
        settle(self.app, 0.5)
        go_cmp = win.tab_data[win.data_tabs.currentIndex()]["dataset"]
        print(f"    {go_cmp.name}: {len(go_cmp.dataframe)} rows")
        part = self.subset(go_cmp, gene_set="UP", ontology="BP")
        part.metadata = dict(go_cmp.metadata)
        dlg = GOComparisonDotPlotDialog(part)
        dlg._auto_color_range()                   # the colour range of the plotted terms
        self.plot_dialog(dlg, "07-go-comparison-dot-plot", self.help, (1180, 720))

        # 9: the volcano plot and Venn diagram (also in the README)
        df = self.dataset("LPS 24h vs Ctrl DE").dataframe.rename(
            columns={"log2fc": "log2FC", "adj_pvalue": "padj"})
        self.plot_dialog(self.volcano(df), "09-volcano-plot", self.help, (1040, 720))
        dlg = VennDiagramDialog([self.dataset(f"LPS {t} vs Ctrl DE") for t in TIMES])
        dlg.filter_combo.setCurrentIndex(1)                         # DEG only
        self.plot_dialog(dlg, "11-venn-diagram", self.help, (980, 700))


    # help 20, 21, 22 — single-cell views, on the synthetic tables of scrna_demo.py
    def shot_scrna(self):
        import scrna_demo
        from gui.composition_dialog import CompositionDialog
        from gui.expression_distribution_dialog import ExpressionDistributionDialog
        from gui.expression_summary_dialog import ExpressionSummaryDialog
        from utils.composition_loader import CompositionLoader
        from utils.expression_distribution_loader import ExpressionDistributionLoader
        from utils.expression_summary_loader import ExpressionSummaryLoader

        comp = CompositionLoader().load_from_dataframe(
            scrna_demo.composition(), name="Cortex LPS vs Control composition")
        print(f"    composition: {int((comp.dataframe['fdr'] <= 0.05).sum())} of "
              f"{len(comp.dataframe)} cell types FDR<=0.05")
        self.plot_dialog(CompositionDialog(comp), "20-composition-ratio", self.help, (1100, 660))
        dlg = CompositionDialog(comp)
        dlg.means_radio.setChecked(True)
        self.plot_dialog(dlg, "20-composition-means", self.help, (1100, 660))

        pb = scrna_demo.pseudobulk()
        dist = ExpressionDistributionLoader().load_from_dataframe(
            pb, name="Cortex LPS pseudobulk",
            distribution_schema={"layout": "pseudobulk", "pct_scale": "0-100",
                                 "sample_unit": "biological_replicate"})
        dlg = ExpressionDistributionDialog(dist, initial_genes=["Il1b", "Lcn2"])
        dlg.plot_combo.setCurrentText("Box + points")      # one point per sample
        self.plot_dialog(dlg, "21-expression-distribution", self.help, (1240, 800))

        summary = ExpressionSummaryLoader().load_from_dataframe(
            scrna_demo.summary(pb), name="Cortex LPS mean expression",
            expression_schema={"pct_scale": "0-100"})
        markers = ["Slc17a7", "Gad1", "Pvalb", "Sst", "Aqp4", "P2ry12", "Ms4a7",
                   "Mbp", "Pdgfra", "Cldn5"]
        dlg = ExpressionSummaryDialog(summary, initial_genes=markers)
        dlg.cell_type_list.selectAll()
        self.plot_dialog(dlg, "22-expression-dot-plot", self.help, (1240, 800))
        dlg = ExpressionSummaryDialog(summary, initial_genes=markers)
        dlg.cell_type_list.selectAll()
        dlg.view_combo.setCurrentIndex(1)                          # Top-N heatmap
        self.plot_dialog(dlg, "22-expression-heatmap", self.help, (1240, 800))


SHOTS = {
    "main-window": "shot_main_window",
    "database-browser": "shot_database_browser",
    "go-plots": "shot_go_plots",
    "go-clustering": "shot_go_clustering",
    "enrichment": "shot_enrichment",
    "atac-multi-group": "shot_atac_and_multi_group",
    "readme-plots": "shot_readme_plots",
    "sections": "shot_sections",
    "scrna": "shot_scrna",
    "uc-clustering": "shot_uc_clustering",
    "uc-enrichment": "shot_uc_enrichment",
    "uc-meta": "shot_uc_meta",
    "uc-modules": "shot_uc_modules",
    "uc-rna-atac": "shot_uc_rna_atac",
    "sync-collection": "shot_sync_collection",      # last: it edits the demo database
}


def _isolate(work: Path, annotation_cache: Path) -> None:
    """Point every place the app writes to into ``work`` (before Qt is imported);
    the GO annotation cache into ``annotation_cache``."""
    if not sys.platform.startswith("linux"):
        sys.exit("Run this on Linux (WSL is fine): elsewhere QSettings would use your "
                 "real settings store.")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_SCALE_FACTOR"] = "2"
    os.environ["XDG_CONFIG_HOME"] = str(work / "config")          # QSettings
    os.environ["CMG_SEQVIEWER_APP_DATA_DIR"] = str(annotation_cache)   # GO annotation files
    sys.path.insert(0, str(REPO / "src"))
    from utils.data_path_config import DataPathConfig
    DataPathConfig.get_external_data_dir = staticmethod(lambda: work / "data")
    DataPathConfig.get_legacy_database_dir = staticmethod(lambda: work / "database")


def _quiet_message_boxes() -> None:
    from PyQt6.QtWidgets import QMessageBox

    def note(*args, **_kw):
        if len(args) > 2:
            print(f"    (message: {str(args[2]).splitlines()[0][:90]})")
        return QMessageBox.StandardButton.Ok
    QMessageBox.information = staticmethod(note)
    QMessageBox.warning = staticmethod(note)
    QMessageBox.critical = staticmethod(note)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def _use_windows_fonts(app) -> None:
    from PyQt6.QtGui import QFont, QFontDatabase
    if not (WINDOWS_FONTS / "segoeui.ttf").is_file():
        print("  Windows fonts not found: using the default font")
        return
    for name in ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf"):
        QFontDatabase.addApplicationFont(str(WINDOWS_FONTS / name))
    app.setFont(QFont("Segoe UI", 9))
    try:
        from matplotlib import font_manager
        for name in ("arial.ttf", "arialbd.ttf", "ariali.ttf"):
            if (WINDOWS_FONTS / name).is_file():
                font_manager.fontManager.addfont(str(WINDOWS_FONTS / name))
    except Exception as e:  # noqa: BLE001 — figures fall back to DejaVu Sans
        print(f"  matplotlib fonts: {e}")


def _apply_app_look(app) -> None:
    """Same style and palette as src/main.py."""
    from PyQt6.QtGui import QColor, QPalette
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(240, 240, 240))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(0, 0, 0))
    palette.setColor(QPalette.ColorRole.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(245, 245, 245))
    palette.setColor(QPalette.ColorRole.Text, QColor(0, 0, 0))
    palette.setColor(QPalette.ColorRole.Button, QColor(240, 240, 240))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(0, 0, 0))
    app.setPalette(palette)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", nargs="+", choices=sorted(SHOTS), help="shots to draw")
    parser.add_argument("--list", action="store_true", help="list the shots and exit")
    parser.add_argument("--help-dir", type=Path, default=HELP_ASSETS)
    parser.add_argument("--readme-dir", type=Path, default=README_IMAGES)
    parser.add_argument("--annotation-cache", type=Path, default=ANNOTATION_CACHE,
                        help="where the GO annotation files are kept between runs")
    parser.add_argument("--keep-work", action="store_true",
                        help="keep the temporary folder (demo data) for inspection")
    args = parser.parse_args(argv)
    if args.list:
        print("\n".join(SHOTS))
        return 0
    work = Path(tempfile.mkdtemp(prefix="seqviewer-shots-"))
    try:
        _isolate(work, args.annotation_cache)
        _draw(args, work)
        return 0
    finally:
        gc.collect()          # windows write their settings when destroyed: before rmtree
        if args.keep_work:
            print(f"work folder: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


def _draw(args, work: Path) -> None:
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RNA-Seq Data Analyzer")
    app.setOrganizationName("RNA-Seq Analysis Team")
    _apply_app_look(app)
    _use_windows_fonts(app)
    _quiet_message_boxes()
    args.help_dir.mkdir(parents=True, exist_ok=True)
    args.readme_dir.mkdir(parents=True, exist_ok=True)
    shots = Shots(app, work, args.help_dir, args.readme_dir)
    for key, method in SHOTS.items():
        if args.only and key not in args.only:
            continue
        print(key)
        getattr(shots, method)()
    app.closeAllWindows()
    settle(app, 0.2)

if __name__ == "__main__":
    sys.exit(main())
