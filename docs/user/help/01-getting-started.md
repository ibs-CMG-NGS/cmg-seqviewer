# 1. Getting Started

## 1.1 Table of Contents

All sections of this guide (numbers match the first/second-level headings; click any entry to open it):

- [1. Getting Started](01-getting-started.md)
- [1a. Use Cases (Worked Examples)](01a-use-cases.md)
- [2. Loading Data](02-loading-data.md)
- [2a. Available Analyses](02a-available-analyses.md)
- [3. Dataset Database](03-dataset-database.md)
- [4. Data Filtering](04-data-filtering.md)
- [5. GO/KEGG Analysis](05-go-kegg-analysis.md)
- [6. GO/KEGG Enrichment Analysis](06-go-enrichment-analysis.md)
- [7. GO Term Comparison](07-go-term-comparison.md)
- [8. Statistical Analysis](08-statistical-analysis.md)
- [9. Visualization](09-visualization.md)
- [10. Export & Clipboard](10-export-clipboard.md)
- [11. Dataset Comparison](11-dataset-comparison.md)
- [11a. Meta-analysis Step by Step](11a-meta-analysis-step-by-step.md)
- [12. Gene Annotation](12-gene-annotation.md)
- [13. ATAC-seq Analysis](13-atac-seq-analysis.md)
- [14. Multi-Omics Integration](14-multi-omics-integration.md)
- [14a. DA–DEG Association Step by Step](14a-da-deg-association-step-by-step.md)
- [14b. TF Activity × Expression Step by Step](14b-tf-activity-step-by-step.md)
- [15. Multi-Group Heatmap](15-multi-group-heatmap.md)
- [16. PCA Plot](16-pca-plot.md)
- [17. Project Save/Load](17-project-save-load.md)
- [18. IGV Integration](18-igv-integration.md)
- [19. Command Line Interface](19-command-line-interface.md)
- [19a. AI Agent / MCP (Experimental)](19a-ai-agent-mcp.md)
- [20. Cell-Type Composition](20-cell-type-composition.md)
- [21. Expression Distribution (Violin/Box)](21-expression-distribution.md)
- [22. Expression Summary (Gene × Cell Type)](22-expression-summary.md)
- [23. Tips & Shortcuts](23-tips-shortcuts.md)
- [24. FAQ](24-faq.md)

> **New here?** [1a. Use Cases](01a-use-cases.md) walks through five common
> analyses (GO term clustering, GO enrichment, meta-analysis, module
> enrichment, RNA + ATAC) on demo data you can load in one step.


## 1.1 Overview

![Main Window](assets/01-main-window@2x.png)
*Main window with six datasets loaded, in Split View: the Datasets panel, the Filter panel (Statistical tab) and a DE table.*


CMG-SeqViewer is a comprehensive tool for analyzing and visualizing
 genomic sequencing data. This application provides:

- Multi-dataset management and comparison

- Flexible filtering options (statistical, gene list, annotation-based)

- Statistical analysis tools (Fisher's Exact, GSEA)

- Interactive visualizations (Volcano, MA Plot, Heatmap, Dot Plot, Venn)

- **RNA-seq** differential expression (DE) analysis results

- **ATAC-seq** differential accessibility (DA) analysis results

- **GO/KEGG** enrichment analysis results

## 1.2 Main Interface

The interface consists of four main areas:

- **Left side:** two panels, switched with the icons on the far-left bar
 (☰ Datasets, ⊟ Filter); **∥** at the bottom of the bar (Split View) shows
 them side by side, as in the picture above:

 - **Datasets** — tree of all loaded datasets and their derived sheets
 (Filtered, Comparison, Plot); click a node to switch tabs. The **▶ Compare…**
 button under the tree opens the Compare Datasets dialog (Section 11).

 - **Filter** — filters the current sheet (shown as *Applies to: dataset ›
 sheet*) by a gene list or by statistics; each tab has its own
 **Apply Filter** button (Section 4)

- **Center:** Data View - Tabbed display of datasets and results

- **Right (auto-shown):** Plot Settings Dock — appears when a Plot tab is active;
 lets you adjust visualization parameters without opening a dialog

- **Bottom:** Log Terminal - System messages and status updates

Toggle the left/right panels from the **Panels** menu or their shortcuts:
 **Ctrl+1** (Datasets tree), **Ctrl+2** (Filter), **Ctrl+\\** (Split View).

## 1.3 Find in Sheet (Ctrl+F)

Press **Ctrl+F** anywhere (or click the 🔍 icon in the top-right corner of the
 tab bar) to open a compact search bar above the data table:

- Type a keyword — matching rows stay visible, non-matching rows are hidden
 live as you type (substring, case-insensitive)

- Searches one column per dataset type: `description`/`term_id`
 for GO/KEGG data, otherwise gene `symbol` (falls back to
 `gene_id`) — shown next to the match count

- **→ Sheet** creates a filtered child sheet from the current matches

- Press **Esc** or click **✕** to close and unhide all rows

*Note: this is different from **Apply Filter** (Ctrl+Shift+F), which creates
 a new filtered sheet based on statistical or gene-list criteria — see section 4.*

## 1.4 Menu Bar

All menus are always accessible. The application will show appropriate error messages
 if an operation cannot be performed in the current context.

- **File:** Open datasets, database browser, recent files, export data,
 **Save/Open Project** (.seqproj)

- **Analysis:** Filtering, Fisher's Exact Test, GSEA, GO/KEGG enrichment,
 dataset comparison, meta-analysis, **🔗 Link Results**

- **View:** Column display level, decimal precision

- **Visualization:** Volcano plots, histograms, heatmaps,
 **🌡️ Multi-Group Heatmap**, PCA plots, dot plots, Venn diagrams,
 **📊 Gene Expression Bar+Scatter (Grouped)**

- **Help:** About dialog and user documentation

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
