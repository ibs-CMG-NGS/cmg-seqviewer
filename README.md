# CMG-SeqViewer - Multi-omics Data Analysis & Visualization

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyQt6](https://img.shields.io/badge/PyQt-6-green.svg)](https://www.riverbankcomputing.com/software/pyqt/)
[![Release](https://img.shields.io/badge/release-v1.8.1-brightgreen.svg)](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases)
[![Docs](https://img.shields.io/badge/docs-online%20guide-blue.svg)](https://ibs-cmg-ngs.github.io/cmg-seqviewer/)

---

## Overview

**CMG-SeqViewer** is a desktop application for multi-omics data analysis and visualization. It supports RNA-seq differential expression (DE), ATAC-seq differential accessibility (DA), and GO/KEGG pathway enrichment results. Built with Python and PyQt6, it provides an Excel-like interface for biologists to explore genomic data without programming.

📖 **[Online user guide](https://ibs-cmg-ngs.github.io/cmg-seqviewer/)** — the same content as the in-app F1 help, browsable without installing.

![CMG-SeqViewer main window](docs/images/main-window@2x.png)

*Main window in Split View — the Datasets tree, the Filter panel (statistical cutoffs for the current sheet) and the Excel-like data view.*

---

## Screenshots

| Volcano plot | Venn diagram |
|---|---|
| ![Volcano plot](docs/images/volcano-plot@2x.png) | ![Venn diagram](docs/images/venn-diagram@2x.png) |
| Interactive DE/DA visualization with adjustable thresholds | Gene / peak overlap across multiple datasets |

> Screenshots live in [`docs/images/`](docs/images/) and use synthetic demo data.
> To refresh them (and the help screenshots), run
> `venv/bin/python scripts/make_screenshots.py` on Linux or WSL.

---

## Latest Update: v1.8.1 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.8.1.md)
- [FIX] F1 help: the text below a picture was not shown on 14 pages, among them the use cases (1a)

### Previous: v1.8.0 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.8.0.md)
- [FIX] **Some results change: run them again** ([list](docs/deployment/release-notes-v1.8.0.md#results-that-change-run-these-again)) — local GO enrichment with several libraries, GO clustering of large gene sets, meta-analysis FDR, term meta-analysis with UP / DOWN gene sets, RNA + ATAC integration across annotation versions, propeller composition plots, PCA of VST values
- [NEW] **Available Analyses**: the menus show which analyses your data allows and why the others are not available (Help → Available Analyses, CLI `capabilities`)
- [NEW] **ATAC-seq results open from CSV / TSV**, including DiffBind and limma tables without a peak ID column
- [NEW] **Use cases with demo data** in the help (section 1a)
- [NEW] **Forest plot of one gene** for meta-analysis, and meta-signature enrichment split into UP / DOWN / TOTAL
- [NEW] CLI `integrate`, `datasets edit`, `capabilities`

### Previous: v1.7.0 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.7.0.md)
- [NEW] **📚 Sync Collection** (Database Browser): bring the database in step with a downloaded dataset collection (a folder or zip files with `collection.json`). A preview lists new, changed and unchanged datasets; Apply imports new ones, replaces changed files after checking their checksums, and updates metadata. Nothing is deleted, and your edits are kept unless the collection changed the same field.
- [NEW] **Entries imported before a collection move to its IDs** (matched by identical file or an ID mapping CSV); the old IDs keep working, so saved projects and Recompute from Recipe still find them
- [NEW] CLI `datasets sync-collection <folder|zip>... [--apply] [--mapping]`
- [FIX] Import Folder: the run-folder naming rule fills project / researcher / date only for the datasets being imported (it used to fill other entries too), and the manifest's source, accession and sample / subject ID fields are kept
- [DOC] Collection format (pipeline integration §9.10); help 3.15

### Previous: v1.6.0 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.6.0.md)
- [CHANGE] **Compare and Meta-analysis are separate tools**: Compare (Analysis → Compare Datasets, or ▶ Compare… under the Datasets tree) puts datasets side by side; Meta-analysis (Analysis → 🧮 Meta-analysis…) combines *different experiments*, with **Stouffer FDR** (direction-aware) as the default significance and one representative comparison per experiment. Re-run meta-analysis results from v1.5.4 or earlier before reporting them.
- [NEW] **Projects and experiments**: Experiment ID / Contrast fields and Database Browser → 🧪 Suggest Experiments…
- [NEW] **Link Results**: meta-analysis, time-series, module and DE results on one gene axis, filtered by a condition
- [NEW] **Saved meta-analysis results**: Ctrl+I saves a result with its recipe; 🔁 Recompute from Recipe… reruns it and says why a result differs
- [NEW] **Multi-Group modules**: module list sheet and per-module GO/KEGG enrichment
- [NEW] **Compare Datasets dialog**, and an error dialog instead of a crash for unexpected errors
- [NEW] CLI `meta genes|terms|link|recompute`, `modules`, `datasets annotate`; MCP `meta_genes`, `meta_terms`, `link_results`, `list_modules`, `run_enrichment_modules`

### Previous: v1.5.4 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.5.4.md)
- [FIX] **Local/offline GO enrichment no longer reports FDR = 1.0 for every term** when a pasted gene list or meta-signature is analyzed without a background file. The default background is now all GO-annotated genes of the organism (like clusterProfiler), and `bg_ratio` shows the counts actually tested. Re-run affected v1.5.3-and-earlier results.
- [NEW] **MCP `plot` returns a PNG preview to the AI** (with `allow_images`), so the agent can check what it drew; `return_image: false` opts out
- [NEW] **MCP enrichment/comparison results become dataset handles** (`result_handle`) that can be plotted, queried, and exported in the same conversation
- [DOC] F1 AI Agent help: "What you can ask" request → tool → policy tables

### Previous: v1.5.3 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.5.3.md)
- [NEW] **MCP: paste/meta-signature GO/KEGG enrichment** (`run_enrichment_paste`, `run_enrichment_meta` with GSEA prerank) — previously dataset-source ORA only
- [NEW] **MCP: Expression Summary gene search/lookup** (`search_genes`, `expression_lookup`) — gene x cell-type values without a GUI session
- [NEW] **MCP: local database access** (`list_database`/`describe_database`/`load_from_database`), gated by a new `allow_database` opt-in since it is not workspace-scoped (it is the whole local catalog, same as the GUI's Database Browser)
- [NEW] **CLI parity**: `enrichment` (dataset/paste/meta/prerank), `expression search-genes|lookup`, and `datasets load` — mirror the new MCP tools, built on the same headless service layer
- [CHANGE] **PyQt6 is now `extras_require["gui"]`, not a base dependency** — `pip install rna-seq-data-analyzer` (CLI) and `pip install "rna-seq-data-analyzer[mcp]"` no longer pull in Qt; add `[gui]` for the desktop app. Verified by blocking PyQt6 at the import level and running the full CLI/MCP command set. If you relied on the base install also giving you the GUI, add `[gui]` explicitly.
- [DOC] Multi-client MCP setup (Claude Desktop/Cursor/Claude Code/Codex/OpenCode/Antigravity), worked examples with real tool-call transcripts, and a rendered-plot screenshot in both the CLI and MCP help pages

### Previous: v1.5.2 (Dec 2026)

- [Release notes](docs/deployment/release-notes-v1.5.2.md)
- [REFACTOR] **GUI font sizes centralized** into `src/gui/ui_theme.py`; removed a dead, unreferenced backup file.
- [PERF] **Busy cursor** during dataset load/filter; **linkage caching** for the multi-group heatmap; removed hot-path `O(n^2)` loops and redundant DataFrame copies.

### Previous: v1.5.1 (Nov 2026)

- [Release notes](docs/deployment/release-notes-v1.5.1.md)
- [FIX] **About dialog version** now reads `src/version.py` instead of a hardcoded string; v1.5.0 GUI builds showed `1.4.1` in About. Use v1.5.1 GUI assets.
- [TEST] Added a version-consistency regression test for the About dialog.

### Previous: v1.5.0 (Nov 2026)

- [Release notes](docs/deployment/release-notes-v1.5.0.md)
- [NOTE] v1.5.0 GUI About dialog showed `1.4.1`; fixed in v1.5.1
- [NEW] **Headless MCP server** (`cmg-seqviewer-mcp`, optional `[mcp]` extra): Claude Desktop/Cursor/Claude Code can load and inspect datasets, filter, compare DE results, render headless plots, export tables, run dataset-source GO/KEGG ORA, and read F1 help/workflows
- [NEW] **MCP privacy controls**: `schema_only` default, row/image/write/network opt-ins, workspace path guard, JSONL audit log, `CMG_MCP_DISABLE` kill switch
- [NEW] **Expanded CLI**: `summary`, `query`, `plot`, `export`, `datasets list|describe`, `compare`, `schema`, and `help`; `filter` now supports statistical, gene-list, keyword, and column-subset modes
- [NEW] **Shared headless services**: `DatasetService`, `DatabaseService`, `FilterEngine`, `AnalysisService`, `EnrichmentService`, `PlotService`, and `HelpService` are used by both CLI and MCP
- [REFACTOR] **Pure `FilterEngine`**: GUI `MainPresenter`, CLI, and MCP now share one filtering implementation
- [DOC] **AI Agent / MCP guide**, expanded CLI guide, and GUI/CLI/MCP feature-boundary documentation
- [NOTE] **GUI installers remain GUI-only**; CLI/MCP are available from source/pip. Install MCP with `pip install "rna-seq-data-analyzer[mcp]"`

### Previous: v1.4.1 (Oct 2026)

- [NEW] **Gene Expression Distribution (violin/box)** (`Visualization → 🧬 Single-cell RNA-seq → 🎻 Gene Expression Distribution`): per-sample pseudobulk or quantile summary, grouped by condition/dataset/sample, with violin/box/strip, n_cells/% expressing filters, and export/bundle/pin
- [NEW] **`expression_distribution` bundle support**: manifest `distribution_schema`, `sample_unit`, `gene_index`/`cell_type_summary` companions, and `*_pseudobulk.parquet` auto-detection; the 70-dataset pilot bundle imports 70/70
- [NEW] **CLI `--type expression_distribution`** for `load --json` validation and auto-detection
- [DOC] **F1 help section 21** for Expression Distribution and pipeline integration §9.9 schema reference

### Previous: v1.4.0 (Oct 2026)

- [NEW] **Command-line interface** — `cmg-seqviewer-cli load/filter/export` with `--json` machine-readable validation, plus recipe-driven `run`/`batch`; supports DE/GO/Multi-Group/ATAC/Composition/Expression Summary CSV, TSV, and Parquet inputs without opening the GUI
- [NEW] **Cell-Type Composition datasets + view** (`Visualization → 🧬 Single-cell RNA-seq → 🧫 Cell-Type Composition`): propeller/limma `cell_type` / `PropMean.<condition>` / `PropRatio` / `FDR` results render as PropRatio bars or grouped mean-proportion bars, with FDR filtering and `--type composition`
- [NEW] **Expression Summary datasets + view** (`Visualization → 🧬 Single-cell RNA-seq → 🧬 Gene × Cell-Type Expression`): HypoMap-style wide mean/pct matrices, long-format pivot up to 5M rows, optional gene_index/cell_type_summary companions, gene search, % expressing dot plot, top-N heatmap, and `--type expression_summary`
- [NEW] **HypoMap/pipeline bundle support**: pipeline-specific `manifest.json` (`table=expression`) is auto-recognized; `expression_summary` bundles are auto-detected even without a manifest; `cell_type_count` is preserved
- [NEW] **Single-cell submenu** groups composition, expression summary, and future single-cell views under `Visualization → 🧬 Single-cell RNA-seq`
- [FIX] **WSLg mixed-DPI** menu/popup ghosting and invisible cursors mitigated (Wayland default, opt-in xcb path); Windows builds use a Per-Monitor V2 manifest
- [FIX] Expression dot-plot labels stay fully visible, transpose/colormap are shared with the heatmap, and selection state persists across refresh; import column auto-mapping and validation are more robust

### Previous: v1.3.2 (Oct 2026)

- [NEW] **Online user guide** at [ibs-cmg-ngs.github.io/cmg-seqviewer](https://ibs-cmg-ngs.github.io/cmg-seqviewer/) — the same `docs/user/help/*.md` content as the in-app F1 help, published automatically on every change so the app and the website never drift apart
- [FIX] An internal "See also" link in the F1 help (GO/KEGG Enrichment Analysis section) now correctly jumps to the referenced section instead of silently doing nothing

### Previous: v1.3.1 (Oct 2026)

- [NEW] **GO/KEGG enrichment analysis engine**: run ORA (over-representation analysis) against online (Enrichr/Speedrichr) or local (GOATOOLS / KEGG GMT) libraries directly from a DEG list, with results normalized into the standard GO dataframe schema
- [NEW] **F1 help content migrated to Markdown** (`docs/user/help/`), consolidating the in-app help dialog and the standalone user docs into one maintained source
- [FIX] Multi-Group dataset detection now recognizes coexpression-module output (`cluster_id` + numeric sample columns, no `padj`)

### Previous: v1.2.11 (Aug 2026)

- [NEW] **GO Clustering live tuning + upstream-compatible export**: adjust FDR / k-cut / Top-N thresholds interactively and export in the upstream clustered-GO format (see `docs/UPSTREAM_CLUSTERED_GO_FORMAT.md`)
- [NEW] **Open Cluster Dot Plot directly on any dataset with a `cluster_id` column** — no need to re-run clustering first
- [NEW] **Project window title shows the loaded project; Save vs Save As** — opening a project starts a fresh session with a Save / Discard / Cancel prompt
- [NEW] **Multi-group Heatmap group reordering** (Display → Group order) plus a reproducible bundle export; per-sample include/exclude from v1.2.10
- [NEW] **Export remembers the last-used folder** across all save/export dialogs
- [FIX] GO import recognizes the `core_enrichment` column and stamps KEGG sheets missing an Ontology column as `KEGG`; duplicate gene labels no longer crash the Multi-Group Heatmap; Gene Expression Bar+Scatter **Export Data** now includes individual scatter values

### Previous: v1.2.10 (Aug 2026)

- [NEW] **Non-destructive Column Subset sheet**: keeps all rows while showing only the selected columns
- [NEW] **Per-sample include/exclude** in the Multi-Group Heatmap and PCA (draw a subset of conditions/samples)
- [NEW] **GO Cluster Dot Plot**: color by fold enrichment, include singletons, choose Top N by FDR or fold enrichment
- [NEW] **Reproducible bundle export for the Multi-Group Heatmap**; customizable up/down bar colors in the DE/DA Count Summary
- [FIX] Generated datasets (GO clustering, etc.) now persist across project save/load; dataset rename cascades to all name references

### Previous: v1.2.9 (Aug 2026)

- [NEW] **Ctrl+F keyword search bar** — compact live find across DE/ATAC/GO sheets, with a restorable search-filter recipe
- [NEW] **PCA for Multi-Group datasets** — group-colored with a Color-by control and an editable Sample Groups table
- [NEW] **Editable Sample Groups** as the default for the Multi-Group Heatmap

### Previous: v1.2.8 (Aug 2026)

- [FIX] Figure bundles now ship the matplotlib PDF/SVG backends (tolerating a missing one) and inline the render source from the frozen app's bundled `src/plots`

### Previous: v1.2.7 (Aug 2026)

- [NEW] **Transcriptome meta-analysis**: Fisher/Stouffer p-value combination with BH meta-FDR in dataset comparison, **Meta Volcano Plot** (M3), module-level meta-analysis on GO Term Comparison (M4a), and a random-effects effect-size model (M5)
- [NEW] **Cross-species ortholog harmonization (M2)**: bundled human ortholog map (4 species) for meta-analysis across organisms
- [NEW] **Figure Bundle Export** for 16+ plot types (renderers extracted as a single source of truth), with a user-renamable bundle folder
- [NEW] **adjustText auto label placement** (non-overlapping gene/sample labels) in Volcano and PCA plots
- [NEW] Hierarchical gene dendrogram option in the Heatmap; GO Cluster Dot Plot; minimum gene Count filter for GO/KEGG (default 3)

### Previous: v1.2.6 (Jul 2026)

- [NEW] **Cross-Dataset Comparison menu**: A new `Visualization → 🧩 Cross-Dataset Comparison` submenu groups every plot that combines multiple datasets. Pick datasets in a selection popup — no need to pre-build filtered tabs
- [NEW] **DE/DA Count Summary**: Stacked up/down significant-count bars across datasets, with in-dialog **FDR** / **|log2FC|** thresholds (3-decimal) and a % toggle. `Visualization → 🧩 Cross-Dataset Comparison → 📊 DE/DA Count Summary`
- [NEW] **Genomic Annotation Comparison (ATAC-seq)**: Per-dataset peak annotation composition as **Counts / Proportion** stacked bars, plus an **Enrichment (log2 significant/background)** mode that shows which genomic features the changes concentrate in
- [NEW] **"outside right" legend option** in the shared plot labels panel — places the legend beside the plot so it never covers the data
- [IMPROVED] **Visualization menu reorganized** into submenus: 🧬 GO/KEGG Enrichment, 🔓 ATAC-seq, 🧩 Cross-Dataset Comparison, and 🔗 RNA-ATAC Integration (formerly "Multi-Omics")
- [PERF] **Large table virtualization**: the central data view now uses a `QTableView` + model, so loading and switching 100k–180k-row ATAC datasets is instant instead of laggy (no more per-cell widget allocation)
- [DOCS] README screenshots added

### Previous: v1.2.5 (Jul 2026)

- [NEW] **Researcher / Type / Analysis-date metadata** in the Database Browser: new columns and filters; text search now also matches tags and researcher; researcher & date are inferred from the `/YYYY-initials-organism-type/` folder name when a manifest is absent
- [IMPROVED] **GO clustering**: "Network Chart" renamed to **Cluster Dot Plot**, added a Cluster Detail tab, zero-padded cluster IDs, full dot-plot customization; help text updated
- [FIX] Dot plot figure width now matches the canvas; cross-organism import no longer blocked by a filename collision

### Previous: v1.2.4 (Jun 2026)

- [NEW] **chromVAR** results and **`seqviewer_manifest.json`** recognized during database import
- [FIX] Numeric table sort: correct NaN ordering and header-click sort direction

### Previous: v1.2.3 (Jun 2026)

- [NEW] **Gene Expression Bar + Scatter (Grouped)**: Per-gene grouped bar (mean) + individual replicate points for DE / Multi-Group datasets. Most useful on a *Filtered* sheet (small gene set). Features: significance stars vs a reference group (Welch t-test / Mann-Whitney U), **manual group reassignment**, **per-group colors**, sort by Original / Symbol / Mean / |log2FC|, log-scale toggle, raw counts by default. Supports **3+ groups** (incl. Multi-Group datasets). `Visualization → 📊 Gene Expression Bar+Scatter (Grouped)`
- [NEW] **Initial group auto-detection**: Sample columns are grouped automatically from dataset metadata → dataset name (`A vs B`) → column-name prefix, so balanced 3:3 / 4:4 designs are recognized on open
- [NEW] **Rename derived sheets**: Filtered / Comparison / Clustered sheets can now be renamed directly in the Dataset Tree (previously only root datasets)
- [FIX] **Filtered tabs no longer overwrite across datasets**: Applying the same filter to two different datasets keeps both result tabs (overwrite is now scoped to the same parent dataset)
- [FIX] Clicking a root dataset in the tree reliably switches to its **Whole Dataset** view

### Previous: v1.2.2 (May 2026)

- [NEW] **Dataset Tree Panel**: Hierarchical tree of datasets and their derived sheets (Filtered / Comparison / Clustered / Plot). Click a node to switch tabs; drag & drop files to load; rename / remove from the tree
- [NEW] **Pin Plot to Tab**: Keep Volcano / Heatmap plots as persistent tabs registered under their parent dataset; restored when the project is reopened
- [NEW] **Plot Settings Dock**: Right-side panel with live controls that appears automatically when a pinned plot tab is active

### Previous: v1.2.1 (Apr 2026)

- [NEW] **Multi-Omics Integration (RNA-seq + ATAC-seq)**: Integrate DE and DA results on shared genes — **Quadrant Plot** (log2FC RNA vs ATAC), **Integrated Volcano**, and concordance views; export integrated tables
- [NEW] **IGV Integration**: Send peaks / genes to a running IGV session via the HTTP remote-control API (host / port configurable in IGV Settings)

### Previous: v1.2.0 (Apr 2026)

- [NEW] **ATAC-seq DA Support**: Load and explore ATAC-seq differential accessibility results (Excel / Parquet). Auto-detected from `peak_id` column; supports HOMER-annotated DESeq2 output format
- [NEW] **ATAC-seq Filters**: Annotation category (Intergenic / Intron / Promoter-TSS / …), Distance to TSS (|TSS| ≤ N bp), Peak Width range — all in the Statistical filter tab
- [NEW] **Genomic Distribution Plot**: Pie chart of peak annotation categories (broad categories, HOMER strings auto-normalized)
- [NEW] **TSS Distance Plot**: Histogram of peak–TSS distances with ±2 kb / ±5 kb reference lines
- [NEW] **MA Plot**: log₂(base mean) vs log₂FC scatter plot with threshold coloring, gene labels, and hover tooltips
- [IMPROVED] **Column Display Level**: renamed to **Basic / Stat / Full** — applies uniformly to both RNA-seq and ATAC-seq datasets
- [FIX] ATAC-seq data correctly recognized on initial load (filter panel and viz menu activate immediately)
- [FIX] Tab index shift bug when re-applying filters to existing filtered tabs

### Previous: v1.1.6 (Apr 2026)

- [NEW] **GO Term List Filtering**: Paste `GO:XXXXXXX` IDs into the Filter Panel to filter any GO/KEGG dataset to a specific set of terms; results in a new *"Filtered: GO Term List"* tab
- [NEW] **GO Term Comparison**: Compare enriched GO/KEGG terms across ≥2 datasets side by side — union of terms collected, per-dataset FDR / gene count / fold enrichment in wide-format table
- [NEW] **GO Term Comparison Dot Plot**: Interactive dot plot for GO comparison results (X = datasets, Y = terms; dot size = Gene Count or Fold Enrichment; dot color = FDR)
- [IMPROVED] **Dot Plot Size Legend**: 3-tier biologically meaningful reference markers with correct area→diameter formula; consistent across sessions

### Previous: v1.1.5 (Apr 2026)

- [NEW] Multi-Group Heatmap (LRT omnibus result → Z-score clustermap with group colour bars and gene cluster cutting)
- [NEW] Gene List Filtering on Multi-Group sheets
- [FIX] Gene list order preservation, cluster_id dtype, save figure error handling

[Full Release Notes](docs/archive/recent-updates.md)

---

## System Requirements

### Windows
- OS: Windows 10 (64-bit) or later
- Architecture: x64
- Memory: 4 GB RAM minimum, 8 GB recommended
- Display: 1280x720 minimum resolution

### macOS
- OS: macOS 13.0 Ventura or later
- Architecture: Intel (x86_64) or Apple Silicon (via Rosetta 2)
- Memory: 4 GB RAM minimum, 8 GB recommended
- Note: PyQt6 requires macOS 13.0+

---

## Key Features

### Data Management
- **Multi-dataset Support**: Load and manage multiple datasets simultaneously (RNA-seq DE, ATAC-seq DA, GO/KEGG)
- **Auto-detection**: Dataset type is detected automatically on load — no manual selection needed
- **Smart Column Mapping**: Automatic detection of 30+ column name variants (including dot-separator formats)
- **Drag & Drop**: Drop Excel/CSV/parquet files directly onto the application
- **Recent Files**: Quick access to last 10 loaded datasets
- **Dataset Renaming**: Change names anytime — updates everywhere automatically

### Filtering
- **Statistical Filter (DE/DA)**: adj. p-value, |log2FC|, regulation direction (Up/Down/Both)
- **ATAC-seq Filters**: Annotation category, Distance to TSS, Peak Width
- **Gene List Filter**:
  - DE data: exact match on gene ID/symbol
  - ATAC-seq data: match on `nearest_gene` (gene symbol)
  - GO/KEGG data: finds GO terms containing any of the input genes; sorted by overlap count
- **Advanced GO Filter**: FDR, gene count range, description keyword search, ontology and direction selection

### ATAC-seq Analysis
- **Differential Accessibility (DA)**: Load DESeq2-based DA results with HOMER annotation
- **Genomic Distribution**: Pie chart of peak categories (Intergenic, Intron, Promoter-TSS, Exon, …)
- **TSS Distance Plot**: Histogram with ±2 kb / ±5 kb reference lines
- **MA Plot**: log₂(base mean) vs log₂FC with threshold coloring, gene labels, hover tooltips
- **Column levels**: Basic (coordinates) → Stat (+log2fc/padj) → Full (all annotation columns)

### GO/KEGG Analysis
- **Clustering**: Jaccard similarity, Kappa statistic, hierarchical clustering (average/complete/single/ward)
- **Network Visualization**: Color-coded clusters, convex hulls, hover tooltips, pan/zoom
- **Dot Plot**: Configurable dot size (Gene Count / Gene Ratio / Fold Enrichment) and color (FDR / p-value)
- **Bar Chart**: Top enriched terms
- **GO Term List Filtering**: Filter GO datasets to a predefined set of `GO:XXXXXXX` IDs
- **GO Term Comparison**: Compare terms across ≥2 GO datasets with wide-format table and companion dot plot

### Multi-dataset Comparison
- **Gene List Comparison**: Wide-format table showing log2FC and padj across datasets
- **Statistics Comparison**: Common/Unique DEG identification with |log2FC| >= threshold and padj <= threshold
- **GO Term Comparison**: Side-by-side GO/KEGG enrichment comparison across multiple datasets
- **Venn Diagrams**: 2-3 dataset overlap visualization

### Visualizations
- **Volcano Plot**: log2FC vs -log10(padj) — works for both RNA-seq and ATAC-seq
- **MA Plot**: log₂(base mean) vs log₂FC — ATAC-seq and RNA-seq
- **Heatmap**: Expression patterns with hierarchical clustering
- **Gene Expression Bar + Scatter (Grouped)**: Per-gene grouped bar (mean) + replicate points with significance stars, manual group reassignment, and per-group colors (DE / Multi-Group)
- **Cell-Type Composition**: PropRatio bars or grouped mean-proportion bars from propeller/limma results, with FDR significance marks and filtering
- **Expression Summary (Gene × Cell Type)**: HypoMap-style atlas summary with a % expressing dot plot and top-N heatmap
- **P-adj Histogram**: Distribution of significance values

### Meta-analysis Across Experiments
- **Genes and GO/KEGG terms**: direction-aware Stouffer FDR, Fisher, and random-effects pooled log2FC, with one comparison per experiment and optional mapping to human orthologs
- **Statistical options**: REML, Hartung–Knapp intervals for few studies, prediction interval, and Stouffer weights by sample size
- **Meta volcano and forest plots**, meta-signature enrichment, and saved results that can be recomputed from their recipe

### Multi-Omics Integration (RNA-seq + ATAC-seq)
- **Quadrant Plot**: log2FC (RNA) vs log2FC (ATAC) on shared genes, with concordance quadrants
- **Integrated Volcano**: Combined RNA + ATAC significance view
- **TF Activity × Expression**: which transcription factors may drive the change? chromVAR, motif enrichment, footprints and target genes next to the expression of each TF
- **DA–DEG Association**: are genes near changed chromatin differentially expressed more often than chance? Odds ratios adjusted for peaks per gene, by TSS distance, and direction agreement
- **IGV Integration**: Send peaks / genes to a running IGV session via HTTP remote control

### Command Line Interface
- **`cmg-seqviewer-cli`**: Headless `load` / `filter` / `run` / `batch` / `summary` / `query` / `plot` / `export` / `compare` / `meta` / `integrate` / `tf` / `enrichment` / `expression` / `datasets` / `capabilities` commands — no GUI/display required, reuses the same loading, filtering, enrichment, and expression-lookup logic as the desktop app
- **Recipe files** (YAML/JSON): Record a confirmed load → filter → export procedure once, then replay it (`run`) or apply it across every file matched by a glob pattern (`batch`), with an optional JSON manifest of per-file results

---

## Installation

> **Note**: This public repository does not include internal research datasets. Load your own Excel/CSV/parquet files. For internal distribution with pre-loaded data, see [Internal Distribution Guide](docs/INTERNAL_DISTRIBUTION.md).

### Option 1: Download Pre-built Executable (Recommended)

**Windows**
1. Go to [Releases](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases)
2. Download `CMG-SeqViewer-Windows.zip`
3. Extract and run `CMG-SeqViewer.exe`

**macOS**
1. Go to [Releases](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases)
2. Download `CMG-SeqViewer-macOS.dmg`
3. Open DMG and drag app to Applications

### Option 2: Run from Source

#### Prerequisites
- Python 3.9 or higher
- Windows 10/11 or macOS 13.0+

#### Windows

```powershell
git clone https://github.com/ibs-CMG-NGS/cmg-seqviewer.git
cd cmg-seqviewer

python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt

python src\main.py
```

#### macOS / Linux

```bash
git clone https://github.com/ibs-CMG-NGS/cmg-seqviewer.git
cd cmg-seqviewer

python3 -m venv venv
source venv/bin/activate

pip install -r requirements.txt

python src/main.py
```

#### Install variants (pip)

`rna-seq-data-analyzer` is one package with everything optional except the
headless core, so the install you run matches what you actually need —
headless CLI/MCP users never pull in PyQt6:

| You want | Install | Gets you |
|---|---|---|
| CLI only (scripts, HPC, CI) | `pip install rna-seq-data-analyzer` | `cmg-seqviewer-cli` — no PyQt6, no `mcp` SDK |
| AI agent / MCP only | `pip install "rna-seq-data-analyzer[mcp]"` | `cmg-seqviewer-mcp` + everything above — still no PyQt6 |
| Desktop GUI | `pip install "rna-seq-data-analyzer[gui]"` | `rna-seq-analyzer` (the GUI) + everything above |
| GUI + AI agent (one env, both ways in) | `pip install "rna-seq-data-analyzer[gui,mcp]"` | all three entry points |
| Contributor / full dev setup | `pip install -e ".[gui,mcp,dev]"` | everything, editable, plus test/lint tools |

From a source checkout, use `-e .` with the same extras, e.g.
`pip install -e ".[mcp]"`. Running `python src/cli.py --help` or
`PYTHONPATH=src python -m cli --help` also works without installing the
package at all (same for `src/mcp_server.py`), as long as the base
dependencies (`pip install -r requirements.txt`, or just the non-GUI ones)
are present.

Running the GUI (`rna-seq-analyzer`, or `python src/main.py`) without the
`[gui]` extra / PyQt6 installed fails fast with a clear message telling you
to install it — it does not silently break partway through startup.

See [Command-Line Interface](docs/user/help/19-command-line-interface.md) and
[AI Agent / MCP](docs/user/help/19a-ai-agent-mcp.md) for the full command/tool
reference once installed.

---

## Quick Start

### 1. Loading Data

**RNA-seq Differential Expression**
```
File -> Open Dataset  (Ctrl+O)
```
Supports Excel (.xlsx, .xls), CSV, TSV, parquet.
Requires: gene_id, log2fc, adj_pvalue columns (auto-detects variants).

**ATAC-seq Differential Accessibility**
```
File -> Open ATAC-seq Dataset...
```
Supports Excel / Parquet. Auto-detected from `peak_id` column.
Requires: peak_id, log2fc, adj_pvalue (HOMER-annotated DESeq2 output).

**GO/KEGG Analysis Data**
```
File -> Open GO/KEGG Dataset
```
Requires: term_id, description, fdr, gene_count columns.
Supports multiple ontologies (BP, MF, CC, KEGG).

**Drag & Drop**
Drop a file anywhere on the window for automatic type detection.

### 2. Filtering

**Statistical Filter (DE / ATAC-seq data)**
```
Left Panel -> Statistical tab
  Adj. p-value <= 0.05
  |log2FC|     >= 1.0
  Regulation:  Both / Up / Down
```

**ATAC-seq Filters** (visible only when ATAC-seq tab is active)
```
Left Panel -> Statistical tab -> ATAC-seq Filtering
  Annot:   All / Intergenic / Intron / Promoter-TSS / ...
  |TSS| <= 2000 bp
  Peak Width: 200 – 2000 bp
```

**Statistical Filter (GO/KEGG data)**
```
Left Panel -> Statistical tab
  FDR   <= 0.05
  FE    >= 0  (Fold Enrichment minimum)
  Ontology:  All / BP / MF / CC / KEGG
  Gene Set:  All / UP / DOWN / TOTAL
```

**Gene List Filter**
```
Left Panel -> Gene List tab
  Paste gene IDs / symbols, one per line (Ctrl+V from Excel supported)
  Or load from .txt / .csv file
  Click "Apply Filter"
```

- DE data: exact match on gene ID or symbol
- ATAC-seq data: exact match on `nearest_gene` (gene symbol)
- GO/KEGG data: returns GO terms containing any of the listed genes in `gene_symbols`; sorted by overlap count

**Advanced GO Filter**
```
Statistical tab -> Advanced Filtering...
```
Additional controls: gene count range, description keyword search, case-sensitive toggle.

### 3. GO Term Clustering

```
1. Load GO/KEGG dataset
2. Filter to significant terms (e.g. FDR < 1e-5, BP ontology)
3. Select the filtered tab
4. Analysis -> Cluster GO Terms
5. Configure:
     Similarity:  Jaccard (default) or Kappa
     Threshold:   0.3 (higher = stricter)
     Clustering:  average (default)
6. View interactive network
7. Click "Apply" to create a "Clustered:" tab
```

### 4. GO Term Comparison

```
1. Load ≥2 GO/KEGG datasets (e.g. Ctrl_GO, KO_GO, OE_GO)
2. Enter GO term IDs in Filter Panel -> Gene List (one per line):
     GO:0006915
     GO:0007049
3. Open Comparison Panel (left panel)
4. Select the GO datasets to compare
5. Set Comparison Type: "GO Term Comparison"
6. Click "Apply"
   -> New tab: "Comparison: GO Terms"
7. Visualization -> GO/KEGG Dot Plot  (opens comparison dot plot)
```

### 5. ATAC-seq Visualizations

```
Visualization -> Genomic Distribution (ATAC)   Pie chart of annotation categories
Visualization -> TSS Distance Plot (ATAC)      Distance-to-TSS histogram
Visualization -> MA Plot (ATAC)                log2(base mean) vs log2FC
```

### 6. RNA-seq / GO Visualizations

```
Visualization -> Volcano Plot          (Ctrl+V)   DE / ATAC data
Visualization -> GO/KEGG Dot Plot                 GO data / Comparison: GO Terms tab
Visualization -> GO/KEGG Network Chart            Clustered GO data
Visualization -> Heatmap                          DE data
```

### 6. Export

```
File -> Export Current Tab  (Ctrl+E)
  Excel (.xlsx), CSV (.csv), TSV (.tsv)
```

### 7. Command Line Interface (headless)

Load/filter/export without opening the GUI — same detection and filtering
logic as the desktop app, so results match exactly. Useful for servers, HPC
nodes, or scripted pipelines.

```bash
# Inspect a file (type/rows/columns/validity)
cmg-seqviewer-cli load sample1_DE.xlsx

# Machine-readable validation for CI (works on CSV/TSV/Parquet too)
cmg-seqviewer-cli load sample1_DE.parquet --json

# One-off filter -> write a file
cmg-seqviewer-cli filter sample1_DE.xlsx \
  --adj-pvalue-max 0.05 --log2fc-min 1.0 --out sample1_filtered.xlsx

# Replay a confirmed procedure from a recipe file
cmg-seqviewer-cli run recipe.yaml

# Apply one recipe's filter/output settings across every matched file
cmg-seqviewer-cli batch recipe.yaml --inputs "data/*.xlsx" \
  --out-dir results/ --manifest manifest.json
```

GO/KEGG enrichment, Expression Summary gene lookup, and database list/describe/load
are also available — see
[Command-Line Interface](docs/user/help/19-command-line-interface.md) for the
full command reference.

A recipe (`recipe.yaml`) records an input file, a filter (fields match the
`FilterCriteria` used by the Filter Panel), and an output path:

```yaml
input: data/sample1_DE.xlsx
filter:
  adj_pvalue_max: 0.05
  log2fc_min: 1.0
output:
  table: results/sample1_filtered.xlsx
```

Full reference: [in-app / online help, § 19 Command Line Interface](https://ibs-cmg-ngs.github.io/cmg-seqviewer/19-command-line-interface/).

---

## Data Format Requirements

### Differential Expression Data (RNA-seq)

Required columns (case-insensitive, many variants supported):

| Column | Accepted names |
|--------|----------------|
| Gene ID | `gene_id`, `GeneID`, `symbol`, `Gene` |
| Log2 Fold Change | `log2FC`, `log2fc`, `logFC`, `log2FoldChange` |
| Adjusted P-value | `padj`, `adj_pvalue`, `FDR`, `adj.pvalue`, `Adjusted.P-value` |

Optional: `pvalue`, `baseMean`, `lfcSE`

Example:

| gene_id | log2fc | pvalue | padj | baseMean |
|---------|--------|--------|------|----------|
| BRCA1 | 2.54 | 0.0001 | 0.0023 | 1234.5 |
| TP53 | -1.87 | 0.0002 | 0.0045 | 987.3 |

### Differential Accessibility Data (ATAC-seq)

Auto-detected from `peak_id` column. Typical DESeq2 + HOMER output (14 columns):

| Column | Accepted names | Notes |
|--------|----------------|-------|
| `peak_id` | `peak_id`, `peakid`, `peak_name`, `interval` | **Required** — triggers ATAC detection |
| `chromosome` | `chr`, `chromosome`, `seqnames` | |
| `peak_start` / `peak_end` | `start` / `end` | Used to compute `peak_width` |
| `nearest_gene` | `gene_name`, `nearest_gene`, `symbol` | Gene symbol of nearest TSS |
| `annotation` | `annotation`, `peak_annotation` | HOMER format, e.g. `intron (ENSMUSG..., intron 2 of 4)` |
| `distance_to_tss` | `distancetotss`, `distance_to_tss` | Signed bp distance |
| `base_mean` | `baseMean`, `base_mean` | |
| `log2fc` | `log2FoldChange`, `log2fc` | **Required** |
| `adj_pvalue` | `padj`, `adj_pvalue`, `FDR` | **Required** |

Example:

| peak_id | chr | start | end | gene_name | annotation | log2FoldChange | padj |
|---------|-----|-------|-----|-----------|------------|---------------|------|
| peak_1 | chr1 | 1000 | 1500 | Actb | Promoter-TSS (Actb) | 1.23 | 0.001 |
| peak_2 | chr3 | 5000 | 5400 | Gata1 | intron (ENSMUSG..., intron 1 of 3) | -0.87 | 0.032 |

### GO/KEGG Analysis Data

Required columns:

| Column | Accepted names |
|--------|----------------|
| Term ID | `term_id`, `GO.ID`, `KEGG.ID`, `ID` |
| Description | `description`, `GO.Term`, `KEGG.Pathway` |
| Gene Count | `gene_count`, `Gene.Count`, `Count` |
| FDR | `fdr`, `Adjusted.P-value`, `padj` |

Recommended for full functionality:

| Column | Notes |
|--------|-------|
| `gene_symbols` / `Gene.Symbols` | Slash- or comma-separated gene list per term |
| `gene_set` / `Gene.Set` | UP / DOWN / TOTAL |
| `ontology` | BP / MF / CC / KEGG |
| `gene_ratio` / `Gene.Ratio` | e.g. "10/100" |
| `fold_enrichment` | Numeric |

Example:

| term_id | description | gene_count | fdr | gene_symbols | gene_set | ontology |
|---------|-------------|------------|-----|--------------|----------|----------|
| GO:0006955 | immune response | 25 | 1.2e-6 | BRCA1/TP53/MYC | UP | BP |
| GO:0008283 | cell proliferation | 18 | 3.4e-5 | TP53/EGFR | DOWN | BP |

---

## Project Structure

```
cmg-seqviewer/
|-- src/
|   |-- main.py                      # GUI application entry point
|   |-- cli.py                       # Headless CLI entry point (load/filter/run/batch)
|   |-- core/
|   |   |-- fsm.py                   # Finite State Machine (12 states)
|   |   +-- logger.py                # Logging system
|   |-- models/
|   |   |-- data_models.py           # Dataset, DatasetType (DE / ATAC / GO) classes
|   |   +-- standard_columns.py      # Column name standardization (RNA-seq + ATAC-seq)
|   |-- gui/
|   |   |-- main_window.py                   # Main window
|   |   |-- filter_panel.py                  # Filter controls (DE + ATAC + GO)
|   |   |-- comparison_panel.py              # Dataset/GO comparison panel
|   |   |-- dataset_manager.py               # Dataset switching/renaming
|   |   |-- go_clustering_dialog.py          # GO clustering UI
|   |   |-- go_dot_plot_dialog.py            # GO dot plot
|   |   |-- go_comparison_dot_plot_dialog.py # GO Term Comparison dot plot
|   |   |-- go_bar_chart_dialog.py           # GO bar chart
|   |   |-- go_network_dialog.py             # GO network chart
|   |   |-- go_filter_dialog.py              # Advanced GO filter
|   |   |-- visualization_dialog.py          # Volcano, Heatmap, P-adj plots
|   |   |-- ma_plot_dialog.py                # MA Plot (ATAC-seq / RNA-seq)
|   |   |-- genomic_distribution_dialog.py   # ATAC-seq annotation pie chart
|   |   |-- tss_distance_dialog.py           # ATAC-seq TSS distance histogram
|   |   |-- igv_settings_dialog.py           # IGV integration settings
|   |   |-- help_dialog.py                   # F1 help system
|   |   +-- workers.py                       # Async QThread workers
|   |-- presenters/
|   |   +-- main_presenter.py        # Business logic (MVP pattern)
|   +-- utils/
|       |-- data_loader.py           # Excel/CSV/parquet loading + type detection
|       |-- atac_seq_loader.py       # ATAC-seq DA loader (HOMER-annotated DESeq2)
|       |-- dataset_detection.py     # Qt-free file->Dataset detection, shared by GUI + CLI
|       |-- recipe.py                # CLI recipe (YAML/JSON) parsing for `run`/`batch`
|       |-- igv_connector.py         # IGV HTTP Remote Control API client
|       |-- go_kegg_loader.py        # GO/KEGG specific loader
|       |-- go_clustering.py         # Clustering algorithms
|       |-- statistics.py            # Fisher's test, GSEA
|       +-- database_manager.py      # SQLite session storage
|-- database/                        # Pre-loaded datasets (SQLite)
|-- logs/                            # Application and audit logs
|-- test/                            # Unit tests
|-- docs/                            # Documentation
|-- .github/workflows/build.yml      # CI/CD: Windows + macOS builds
|-- requirements.txt                 # Production dependencies
|-- requirements-dev.txt             # Development dependencies
|-- setup.py
+-- README.md
```

---

## Architecture

```
Main Window (View)
      |
      | user actions
      v
Main Presenter (Controller)
  - coordinates business logic
  - manages FSM state transitions
  - delegates to async workers
      |
      v
FSM (Finite State Machine)
  IDLE -> LOADING_DATA -> DATA_LOADED -> FILTERING -> FILTER_COMPLETE -> ...
      |
      +-- Workers (async QThread)
      +-- Models  (Dataset, DatasetType)
      +-- Utils   (statistics, clustering)
      +-- DB      (SQLite session storage)
```

Design patterns: MVP, FSM, Observer, async worker pool.

[Full FSM Diagram](docs/FSM_DIAGRAM.md)

---

## Testing

```powershell
# Run all tests
pytest test/

# With coverage
pytest --cov=src test/

# Specific file
pytest test/test_data_loader.py -v
```

---

## Roadmap

### v1.2 (Q2 2026) — released
- [x] ATAC-seq DA support (load, filter, visualize)
- [x] MA Plot dialog
- [x] Genomic Distribution + TSS Distance Plot
- [x] Column Display Level unified to Basic / Stat / Full
- [x] Multi-Omics Integration (RNA + ATAC) + IGV integration (v1.2.1)
- [x] Dataset Tree Panel: tree-based dataset/sheet navigation (v1.2.2)
- [x] Project save/load (.seqproj) + Pin Plot to Tab (v1.2.2)
- [x] Gene Expression Bar + Scatter (Grouped) visualization (v1.2.3)

### v1.3 (Q3 2026)
- [ ] Batch export (multiple visualizations at once)
- [ ] GO enrichment analysis (run enrichment from within app)
- [ ] Per-gene facet layout & z-score normalization for expression bar plot

### v2.0 (Future)
- [ ] KEGG pathway diagram overlay
- [ ] RNA-Seq count data analysis (DESeq2/edgeR integration)
- [ ] Single-cell RNA-Seq support
- [ ] Web version

---

## Known Issues

1. **Network Chart Performance**: Degrades with > 200 terms. Workaround: cluster first, then visualize.
2. **macOS Icon**: Requires manual `.icns` creation during build. Automated in CI workflow.
3. **Matplotlib Warnings**: Minor Qt5->Qt6 transition warnings -- cosmetic only.

[Report a Bug](https://github.com/ibs-CMG-NGS/cmg-seqviewer/issues)

---

## License

MIT License -- see [LICENSE](LICENSE).

---

## Acknowledgments

- **PyQt6** -- GUI framework
- **pandas / NumPy / SciPy** -- data processing and statistics
- **Matplotlib / Seaborn** -- visualization
- **NetworkX** -- GO term network analysis
- **openpyxl / pyarrow** -- Excel and parquet file support
- **ClueGO**, **EnhancedVolcano**, **clusterProfiler** -- conceptual inspiration

---

## Citation

```bibtex
@software{cmg_seqviewer,
  author  = {CMG-SeqViewer Contributors},
  title   = {CMG-SeqViewer: RNA-Seq Data Analysis and Visualization Tool},
  year    = {2026},
  url     = {https://github.com/ibs-CMG-NGS/cmg-seqviewer},
  version = {1.8.1}
}
```

---

## Quick Links

| Resource | Link |
|----------|------|
| Releases | [Download Latest](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases) |
| Documentation | [docs/](docs/) |
| Recent Updates | [RECENT_UPDATES.md](docs/archive/recent-updates.md) |
| Issue Tracker | [Issues](https://github.com/ibs-CMG-NGS/cmg-seqviewer/issues) |
| Internal Distribution | [INTERNAL_DISTRIBUTION.md](docs/INTERNAL_DISTRIBUTION.md) |
| Database Structure | [database/README.md](database/README.md) |
