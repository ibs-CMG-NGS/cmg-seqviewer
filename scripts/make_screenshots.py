#!/usr/bin/env python
"""Regenerate the GUI screenshots in the help and the README at 2x resolution.

    venv/bin/python scripts/make_screenshots.py            # all shots
    venv/bin/python scripts/make_screenshots.py --list
    venv/bin/python scripts/make_screenshots.py --only main-window go-dot-plot

Every shot is the real app window or dialog, drawn offscreen (no window appears)
at QT_SCALE_FACTOR=2 and saved as ``<name>@2x.png``. The help dialog and the help
website show ``@2x`` images at half their pixel size, so they stay sharp on
high-DPI screens.

The data is synthetic (a seeded mouse LPS time course built here), because the
repository is public. The script never touches your database or settings: the
app's data folder and QSettings point into a temporary folder, deleted at the end.

Run it on Linux (WSL is fine). The app uses the Fusion style on every OS, so the
shots look as they do on Windows; when the Windows fonts are reachable
(``/mnt/c/Windows/Fonts``), Segoe UI and Arial are used as on Windows.
Re-run it before a release when a pictured window has changed.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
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

RNA_PROJECT = "2026-05-abc-mouse-rna"
ATAC_PROJECT = "2026-05-abc-mouse-atac"
COLLECTION = "Demo Lab Collection"
TIMES = ["6h", "24h", "3d"]


# ── synthetic data ───────────────────────────────────────────────────────────
GO_THEMES = {
    # theme: (peak timepoint, direction, [(term_id, description, ontology)])
    "inflammation": ("6h", "UP", [
        ("GO:0006954", "inflammatory response", "BP"),
        ("GO:0006955", "immune response", "BP"),
        ("GO:0045087", "innate immune response", "BP"),
        ("GO:0032496", "response to lipopolysaccharide", "BP"),
        ("GO:0071222", "cellular response to lipopolysaccharide", "BP"),
        ("GO:0019221", "cytokine-mediated signaling pathway", "BP"),
        ("GO:0006935", "chemotaxis", "BP"),
        ("GO:0030593", "neutrophil chemotaxis", "BP"),
        ("GO:0050900", "leukocyte migration", "BP"),
        ("mmu04060", "Cytokine-cytokine receptor interaction", "KEGG"),
        ("mmu04668", "TNF signaling pathway", "KEGG"),
        ("mmu04064", "NF-kappa B signaling pathway", "KEGG"),
        ("mmu04620", "Toll-like receptor signaling pathway", "KEGG"),
    ]),
    "interferon": ("24h", "UP", [
        ("GO:0051607", "defense response to virus", "BP"),
        ("GO:0045071", "negative regulation of viral genome replication", "BP"),
        ("GO:0035458", "cellular response to interferon-beta", "BP"),
        ("GO:0071346", "cellular response to type II interferon", "BP"),
        ("GO:0002250", "adaptive immune response", "BP"),
        ("GO:0019882", "antigen processing and presentation", "BP"),
    ]),
    "cell_cycle": ("24h", "DOWN", [
        ("GO:0007049", "cell cycle", "BP"),
        ("GO:0051301", "cell division", "BP"),
        ("GO:0007059", "chromosome segregation", "BP"),
        ("GO:0006260", "DNA replication", "BP"),
        ("GO:0006281", "DNA repair", "BP"),
        ("mmu04110", "Cell cycle", "KEGG"),
    ]),
    "metabolism": ("3d", "DOWN", [
        ("GO:0006119", "oxidative phosphorylation", "BP"),
        ("GO:0006629", "lipid metabolic process", "BP"),
        ("GO:0006631", "fatty acid metabolic process", "BP"),
        ("GO:0006099", "tricarboxylic acid cycle", "BP"),
        ("mmu00190", "Oxidative phosphorylation", "KEGG"),
    ]),
    "remodeling": ("3d", "UP", [
        ("GO:0030198", "extracellular matrix organization", "BP"),
        ("GO:0001525", "angiogenesis", "BP"),
        ("GO:0016477", "cell migration", "BP"),
        ("GO:0007155", "cell adhesion", "BP"),
        ("GO:0042060", "wound healing", "BP"),
        ("mmu04510", "Focal adhesion", "KEGG"),
    ]),
}
TIME_WEIGHT = {  # how strongly each theme responds at each timepoint
    "6h": {"inflammation": 1.0, "interferon": 0.5, "cell_cycle": 0.2, "metabolism": 0.1, "remodeling": 0.1},
    "24h": {"inflammation": 0.6, "interferon": 1.0, "cell_cycle": 1.0, "metabolism": 0.5, "remodeling": 0.4},
    "3d": {"inflammation": 0.2, "interferon": 0.4, "cell_cycle": 0.5, "metabolism": 1.0, "remodeling": 1.0},
}


def build_demo(root: Path) -> dict:
    """Write two Import Folder project folders (RNA and ATAC) under ``root``."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(20260514)
    orth = pd.read_csv(REPO / "data" / "orthologs" / "ortholog_map.csv.gz")
    mouse = (orth[orth["species"] == "mouse"]
             .dropna(subset=["source_symbol", "source_ensembl"])
             .drop_duplicates("source_symbol"))
    mouse = mouse[~mouse["source_symbol"].str.startswith(("Gm", "Olfr", "Vmn", "Rik"))]
    picked = mouse.sample(n=4000, random_state=7).reset_index(drop=True)
    symbols = picked["source_symbol"].tolist()
    ensembl = picked["source_ensembl"].tolist()
    n = len(symbols)

    themes = list(GO_THEMES)
    theme_of = rng.choice(themes + ["none"] * 6, size=n)        # ~40% respond
    theme_sign = {t: (1 if GO_THEMES[t][1] == "UP" else -1) for t in themes}
    effect = np.where(theme_of == "none", 0.0, rng.gamma(2.2, 0.9, size=n))

    def bh(p):
        order = np.argsort(p)
        ranked = p[order] * len(p) / (np.arange(len(p)) + 1)
        out = np.minimum.accumulate(ranked[::-1])[::-1]
        res = np.empty_like(out)
        res[order] = np.clip(out, 0, 1)
        return res

    from scipy.stats import norm
    base_mean = np.round(rng.lognormal(5.5, 1.6, size=n), 2)
    de = {}
    for t in TIMES:
        weight = np.array([0.0 if th == "none" else TIME_WEIGHT[t][th] * theme_sign[th]
                           for th in theme_of])
        lfcse = np.clip(0.9 / np.sqrt(np.log1p(base_mean)), 0.08, 0.9)
        log2fc = effect * weight + rng.normal(0, 0.35, size=n)
        stat = log2fc / lfcse
        p = np.clip(2 * norm.sf(np.abs(stat)), 1e-300, 1)
        de[t] = pd.DataFrame({"gene_id": ensembl, "symbol": symbols,
                              "base_mean": base_mean, "log2fc": np.round(log2fc, 4),
                              "lfcse": np.round(lfcse, 4), "stat": np.round(stat, 4),
                              "pvalue": p, "adj_pvalue": bh(p)})

    rna = root / RNA_PROJECT
    (rna / "datasets").mkdir(parents=True)
    entries = []

    def entry(alias, file, dtype, **extra):
        meta = {"alias": alias, "original_filename": file, "dataset_type": dtype,
                "organism": "Mus musculus", "cell_type": "Macrophage",
                "tissue": "Bone marrow-derived", "project_name": RNA_PROJECT, **extra}
        return meta

    for t in TIMES:
        file = f"LPS_{t}_vs_Ctrl_DE.parquet"
        de[t].to_parquet(rna / "datasets" / file, index=False)
        sig = int(((de[t]["adj_pvalue"] < 0.05) & (de[t]["log2fc"].abs() > 1)).sum())
        entries.append(entry(f"LPS {t} vs Ctrl DE", file, "differential_expression",
                             experiment_condition=f"LPS {t} vs Ctrl", timepoint=t,
                             experiment_id=f"{RNA_PROJECT}/LPS", contrast_case=f"LPS_{t}",
                             contrast_control="Ctrl", row_count=n, gene_count=n,
                             significant_genes=sig))

    # GO/KEGG results: genes of each theme that are significant at that timepoint
    universe = 18000
    for t in TIMES:
        df = de[t]
        sig = df[(df["adj_pvalue"] < 0.05) & (df["log2fc"].abs() > 1)]
        rows = []
        for theme, (_peak, direction, terms) in GO_THEMES.items():
            want = (sig["log2fc"] > 0) if direction == "UP" else (sig["log2fc"] < 0)
            pool = sig[want & (theme_of[sig.index] == theme)]["symbol"].tolist()
            if len(pool) < 6:
                continue
            if len(pool) > 70:                    # term sizes like a typical DE gene set
                pool = list(rng.choice(pool, size=70, replace=False))
            strength = TIME_WEIGHT[t][theme]
            core = list(rng.choice(pool, size=max(5, int(len(pool) * 0.6)), replace=False))
            rest = [g for g in pool if g not in core]
            for k, (term_id, desc, onto) in enumerate(terms):
                extra = int(rng.integers(0, max(1, len(rest) // 4) + 1))
                genes = core + list(rng.choice(rest, size=min(extra, len(rest)), replace=False))
                bg = int(rng.integers(60, 600))
                log10p = strength * rng.uniform(6, 18) - k * 0.4
                if log10p < 1.4:
                    continue
                p = 10 ** -log10p
                rows.append({"term_id": term_id, "description": desc, "ontology": onto,
                             "gene_set": f"{direction}_{onto}",
                             "direction": direction, "gene_count": len(genes),
                             "gene_ratio": f"{len(genes)}/{len(sig)}",
                             "bg_ratio": f"{bg}/{universe}", "pvalue": p,
                             "gene_symbols": "/".join(genes)})
        go = pd.DataFrame(rows).sort_values("pvalue").reset_index(drop=True)
        go["fdr"] = np.clip(go["pvalue"] * len(go) / (np.arange(len(go)) + 1), 0, 1)
        go["qvalue"] = go["fdr"] * 0.9
        file = f"LPS_{t}_vs_Ctrl_GO.parquet"
        go.to_parquet(rna / "datasets" / file, index=False)
        entries.append(entry(f"LPS {t} vs Ctrl GO+KEGG", file, "go_analysis",
                             experiment_condition=f"LPS {t} vs Ctrl", timepoint=t,
                             experiment_id=f"{RNA_PROJECT}/LPS", contrast_case=f"LPS_{t}",
                             contrast_control="Ctrl", row_count=len(go)))

    # time-course modules (Multi-Group): normalized expression + LRT padj + module id
    samples = [f"{c}_{r}" for c in ["Ctrl"] + [f"LPS_{t}" for t in TIMES] for r in (1, 2, 3)]
    patterns = {1: [0, 3, 2, 1], 2: [0, 0.5, 2, 3], 3: [0, -1.5, -2.5, -2], 4: [0, 2.5, 0.5, 0]}
    rows = []
    module_genes = []
    for module, shape in patterns.items():
        for _ in range(45):
            module_genes.append((module, shape))
    for _ in range(12):
        module_genes.append((0, [0, 0.3, -0.2, 0.1]))
    chosen = rng.choice(n, size=len(module_genes), replace=False)
    for (module, shape), gi in zip(module_genes, chosen):
        base = rng.uniform(4, 10)
        values = []
        for level in shape:
            values += list(base + level * rng.uniform(0.7, 1.2) + rng.normal(0, 0.25, 3))
        rows.append([ensembl[gi], symbols[gi], *np.round(values, 3),
                     float(10 ** -rng.uniform(3, 20)) if module else 0.2, module])
    mg = pd.DataFrame(rows, columns=["gene_id", "gene_symbol", *samples, "padj", "cluster_id"])
    mg.to_parquet(rna / "datasets" / "LPS_time_course_modules.parquet", index=False)
    entries.append(entry("LPS time course modules", "LPS_time_course_modules.parquet",
                         "multi_group", experiment_condition="Ctrl / 6h / 24h / 3d",
                         experiment_id=f"{RNA_PROJECT}/LPS", row_count=len(mg)))
    (rna / "seqviewer_manifest.json").write_text(
        json.dumps({"datasets": entries}, indent=2), encoding="utf-8")

    # ATAC differential accessibility at 24h, following the RNA response
    atac = root / ATAC_PROJECT
    (atac / "datasets").mkdir(parents=True)
    m = 9000
    gene_idx = rng.integers(0, n, size=m)
    categories = ["Promoter (<=1kb)", "Promoter (1-2kb)", "5' UTR", "Exon", "Intron",
                  "3' UTR", "Downstream (<=300bp)", "Distal Intergenic"]
    share = [0.24, 0.06, 0.02, 0.05, 0.31, 0.02, 0.01, 0.29]
    annotation = rng.choice(categories, size=m, p=share)
    dist = np.where(np.char.startswith(annotation.astype(str), "Promoter"),
                    rng.integers(-2000, 2000, size=m), rng.integers(-80000, 80000, size=m))
    rna_lfc = de["24h"]["log2fc"].to_numpy()[gene_idx]
    linked = rng.random(m) < np.where(np.char.startswith(annotation.astype(str), "Promoter"), 0.7, 0.3)
    lfc = np.where(linked, 0.8 * rna_lfc, 0) + rng.normal(0, 0.45, size=m)
    se = rng.uniform(0.12, 0.4, size=m)
    p = np.clip(2 * norm.sf(np.abs(lfc / se)), 1e-300, 1)
    chrom = rng.choice([f"chr{i}" for i in range(1, 20)] + ["chrX"], size=m)
    start = rng.integers(3_000_000, 150_000_000, size=m)
    da = pd.DataFrame({"peak_id": [f"Peak_{i + 1:05d}" for i in range(m)], "chromosome": chrom,
                       "peak_start": start, "peak_end": start + rng.integers(200, 1500, size=m),
                       "base_mean": np.round(rng.lognormal(4.5, 1.0, size=m), 2),
                       "log2fc": np.round(lfc, 4), "lfcse": np.round(se, 4), "pvalue": p,
                       "adj_pvalue": bh(p), "nearest_gene": [symbols[i] for i in gene_idx],
                       "annotation": annotation, "distance_to_tss": dist})
    da.to_parquet(atac / "datasets" / "LPS_24h_vs_Ctrl_DA.parquet", index=False)
    (atac / "seqviewer_manifest.json").write_text(json.dumps({"datasets": [{
        "alias": "LPS 24h vs Ctrl DA", "original_filename": "LPS_24h_vs_Ctrl_DA.parquet",
        "dataset_type": "differential_accessibility", "organism": "Mus musculus",
        "cell_type": "Macrophage", "project_name": ATAC_PROJECT,
        "experiment_condition": "LPS 24h vs Ctrl", "timepoint": "24h",
        "experiment_id": f"{ATAC_PROJECT}/LPS", "contrast_case": "LPS_24h",
        "contrast_control": "Ctrl", "row_count": m}]}, indent=2), encoding="utf-8")
    return {"rna": rna, "atac": atac, "de": de}


def build_collection(projects: dict, out: Path, release: str) -> Path:
    """A collection copy (collection.json + projects/<id>/) of the demo projects."""
    if out.exists():
        shutil.rmtree(out)
    index = {"collection": COLLECTION, "release": release,
             "generated": f"{release}T09:00:00", "projects": [], "retired": []}
    for pid, src in ((RNA_PROJECT, projects["rna"]), (ATAC_PROJECT, projects["atac"])):
        dst = out / "projects" / pid
        shutil.copytree(src, dst)
        manifest = json.loads((dst / "seqviewer_manifest.json").read_text(encoding="utf-8"))
        datasets = []
        for item in manifest["datasets"]:
            item.setdefault("dataset_id", _uuid(pid, item["original_filename"]))
            item["file_path"] = item["original_filename"]
            data = (dst / "datasets" / item["file_path"]).read_bytes()
            datasets.append({"dataset_id": item["dataset_id"], "file_path": item["file_path"],
                             "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        (dst / "seqviewer_manifest.json").write_text(json.dumps(manifest, indent=2),
                                                     encoding="utf-8")
        index["projects"].append({"id": pid, "folder": f"projects/{pid}", "datasets": datasets})
    (out / "collection.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return out


def _uuid(project: str, file: str) -> str:
    import uuid
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"demo-collection/{project}/{file}"))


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
        self.release1 = build_collection(self.projects, work / "collection-r1", "2026-05-20")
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
        save(win, self.app, "01-main-window", self.help)
        save(win, self.app, "main-window", self.readme)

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
        release2 = build_collection(self.projects, self.work / "collection-r2", "2026-06-03")
        edited = self.db.get_metadata(self.ids["LPS 24h vs Ctrl DE"])
        edited.experiment_condition = "LPS 24h vs Ctrl (batch 2)"
        self.db._save_metadata()

        dlg = CollectionSyncDialog(self.db)
        dlg.resize(1180, 560)
        dlg.show()
        dlg.load_copy([release2])
        # the real path is a temporary folder; show what a downloaded copy looks like
        dlg.source_label.setText(r"C:\Users\me\Downloads\demo-lab-collection-20260603T090000Z-1-001.zip")
        save(dlg, self.app, "03-sync-collection", self.help)
        dlg.close()

    def plot_dialog(self, dlg, name, folder, size=(1000, 640)):
        dlg.show()
        settle(self.app)
        dlg.resize(*size)                 # after show: showEvent restores a remembered size
        settle(self.app, 0.3)
        if hasattr(dlg, "_update_plot"):
            dlg._update_plot()            # lay the figure out again at the final size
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
        dlg = MultiGroupHeatmapDialog(self.dataset("LPS time course modules"))
        dlg.top_n_spin.setValue(60)              # few enough rows for readable gene labels
        self.plot_dialog(dlg, "15-multi-group-heatmap", self.help, (1240, 720))

    # README
    def shot_readme_plots(self):
        from gui.venn_dialog import VennDiagramDialog
        from gui.visualization_dialog import VolcanoPlotDialog
        # Visualization → Volcano Plot renames these columns before opening the dialog
        df = self.dataset("LPS 24h vs Ctrl DE").dataframe.rename(
            columns={"log2fc": "log2FC", "adj_pvalue": "padj"})
        self.plot_dialog(VolcanoPlotDialog(df), "volcano-plot", self.readme, (1040, 720))
        dlg = VennDiagramDialog([self.dataset(f"LPS {t} vs Ctrl DE") for t in TIMES])
        dlg.filter_combo.setCurrentIndex(1)                         # DEG only
        self.plot_dialog(dlg, "venn-diagram", self.readme, (980, 700))


SHOTS = {
    "main-window": "shot_main_window",
    "database-browser": "shot_database_browser",
    "go-plots": "shot_go_plots",
    "go-clustering": "shot_go_clustering",
    "enrichment": "shot_enrichment",
    "atac-multi-group": "shot_atac_and_multi_group",
    "readme-plots": "shot_readme_plots",
    "sync-collection": "shot_sync_collection",      # last: it edits the demo database
}


def _isolate(work: Path) -> None:
    """Point every place the app writes to into ``work`` (before Qt is imported)."""
    if not sys.platform.startswith("linux"):
        sys.exit("Run this on Linux (WSL is fine): elsewhere QSettings would use your "
                 "real settings store.")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_SCALE_FACTOR"] = "2"
    os.environ["XDG_CONFIG_HOME"] = str(work / "config")          # QSettings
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
    parser.add_argument("--keep-work", action="store_true",
                        help="keep the temporary folder (demo data) for inspection")
    args = parser.parse_args(argv)
    if args.list:
        print("\n".join(SHOTS))
        return 0
    work = Path(tempfile.mkdtemp(prefix="seqviewer-shots-"))
    try:
        _isolate(work)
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
