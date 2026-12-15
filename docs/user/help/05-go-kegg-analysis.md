# 5. GO/KEGG Analysis

## 5.1 Overview

CMG-SeqViewer provides specialized tools for Gene Ontology (GO) and KEGG pathway enrichment analysis.

## 5.2 Loading GO/KEGG Data

Load enrichment results via **File → Open GO/KEGG Results... (Ctrl+G)**. The loader recognizes
common clusterProfiler/gseapy/Enrichr header conventions (`GO ID`, `KEGG.Pathway`, `p.adjust`,
`core_enrichment`, and similar variants) automatically. If a file's headers aren't recognized —
e.g. output from a different enrichment tool — a **Column Mapping** dialog opens automatically so
you can map the file's columns (term/description, gene count, FDR) to the required fields by hand
instead of the load silently failing.

## 5.3 Filtering GO/KEGG Results

Filter Panel provides specialized options:

- **FDR Threshold:** Maximum adjusted p-value (default: 0.05)

- **Ontology:** BP (Biological Process), MF (Molecular Function), CC (Cellular Component), KEGG, or All

- **Gene Set:** the gene sets the result holds, i.e. which DEG group was
 analyzed. In-app enrichment results use `UP` / `DOWN` / `TOTAL` (with the
 ontology in its own column); pipeline results keep their sheet names, such as
 `UP_BP`, `DOWN_BP` or `KEGG_UP`.

*Note: "Gene Set" is different from the DE filter's "Direction" - it shows which DEG group was used for GO analysis.*

## 5.4 GO Term Clustering

Jaccard-similarity hierarchical clustering merges redundant GO terms:

1. Filter the GO/KEGG dataset to one gene set (e.g. FDR ≤ 0.05 and Gene Set
 `UP_BP`, or Ontology BP and Gene Set `UP` for an in-app result)

2. Select **Analysis → Cluster GO Terms**

3. Choose **Cut by** — only the relevant control is enabled:

 - **Similarity threshold** (default) — data-driven; keeps all clusters +
 singletons:
 **Similarity** spinbox/slider 0.0–1.0
 (default 0.7 — higher is stricter: tighter clusters, more singletons)

 - **Number of clusters (k)** — cuts the tree at exactly **k**
 (2–100) clusters (cutree); good for compact summaries

4. **Top N terms** (optional) — 0 uses all filtered terms; N > 0 pre-selects
 the top N terms by FDR before clustering — e.g. combine 50 +
 "Number of clusters (k)" for an easy-to-read compact summary.
 Changing this requires **Run Clustering** again (the tree must be recomputed)

5. **Min / Max Terms** (Valid Cluster Size Range) — clusters outside this
 range are flagged separately (default Min 2, Max 100)

6. Run **Run Clustering** and inspect the 5 result tabs:

 ![GO Network Visualization](assets/05-go-network@2x.png)

 - **Network Visualization:** per-cluster Jaccard network grid; click a cell to zoom in the Cluster Detail tab

 - **Summary:** total terms, valid cluster count, singleton count

 - **Clustered Terms:** every term gets a C001/C002… cluster ID

 - **Representatives:** representative term (lowest FDR) per valid cluster

 - **Cluster Detail:** enlarged single-Jaccard-network view of the selected cluster

7. **Live threshold re-cutting:** after Run, changing **Similarity** or **k**
 reclassifies/redraws immediately without full recomputation (the hierarchy
 tree is cached), so you can compare thresholds quickly

8. Click **Apply** to create the Clustered tab (with cluster ID column)

### Best practices for clustering

- Cluster one ontology and one gene set at a time (e.g. BP, UP), after an FDR
 filter.
- Keep the default **Similarity** 0.7 for the first run, then read the
 **Threshold sweep** line under the results. A lower similarity merges more
 terms into each cluster and leaves fewer singletons; a higher one gives
 tighter clusters and more singletons. Too low merges different themes.
- Read the representative term of each cluster, then the member terms.
- A worked example: [1a.1](01a-use-cases.md#1a1-which-themes-are-in-a-long-go-list-go-term-clustering).

### Figure Style & Export

Click the **🎨 Figure Style & Export...** button in the left panel to open a
small popup dialog for theme/colors and export size·DPI·format
(opened as a separate window to save panel space). Style changes apply
immediately to the Network Visualization grid.

### Algorithm summary

9. Jaccard similarity: shared genes of two terms ÷ union genes

10. Hierarchical clustering (average linkage); Similarity mode uses a distance
 threshold = 1 − Similarity Threshold; k mode cuts the tree at exactly k clusters

11. Clusters below Min Terms are classified as singletons (no cluster ID)

12. Representative term = lowest-FDR term in each cluster

13. Cluster IDs: C001, C002… format (0-padded, string-sortable)

### Post-clustering visualization

14. With the Clustered tab active, run **Visualization → Cluster Dot Plot**

15. Each dot = cluster representative term; dot size = member count, color = FDR

## 5.5 GO/KEGG Visualization

### Dot Plot:

![GO Dot Plot](assets/05-go-dot-plot@2x.png)

16. Select **Visualization → GO/KEGG Dot Plot**

17. Dot size: gene count, gene ratio or fold enrichment

18. Dot colour: -log10(FDR), red = more significant. With **Auto range
 (plotted terms)** ticked (the default) the colour bar runs from the least to
 the most significant term shown, so an FDR of 1e-3 and one of 1e-20 get
 different colours. Untick it to set the range yourself (in -log10 units:
 1.3 = FDR 0.05, 10 = FDR 1e-10), e.g. to give two plots the same scale.

19. Shows the top N terms by FDR; **Sort by** only changes their order

### Bar Chart:

![GO Bar Chart](assets/05-go-bar-chart@2x.png)

20. Select **Visualization → GO/KEGG Bar Chart**

21. Shows -log10(FDR) for top terms

22. Color-coded by ontology

### Cluster Dot Plot:

![GO Clustering](assets/05-go-clustering@2x.png)

23. Select **Visualization → GO/KEGG Cluster Dot Plot**

24. Requires Clustered tab (run GO Clustering first)

25. One dot per cluster representative term

26. Dot size = cluster member count, color = FDR

27. X axis: -log10(FDR), Gene Ratio, or Fold Enrichment

## 5.6 End-to-end workflow example (pipeline results)

A complete round trip with pipeline-generated results, from import to a clustered
dot plot.

1. **Import** a pipeline result: *File → Load Data...* →
 `final_go_result.xlsx` (multi-sheet: `DOWN_BP`, `TOTAL_BP`, `KEGG_DOWN`, ...).
 The loader standardizes columns and derives `direction`/`ontology`/`_gene_set`
 exactly like in-app results — the same standard column order.

2. **Filter** (*Filter Panel*): FDR ≤ 0.05, Gene Set = `DOWN_BP` (the
 Gene Set list shows the pipeline's sheet names).

3. **Cluster** (*Analysis → Cluster GO Terms*): keep the defaults
 (Similarity threshold 0.7, Min/Max 2–100) and click **Run Clustering**, then
 **Apply**.

4. **Visualize** — the four views share the same registered dataset:

 - *Visualization → GO/KEGG Dot Plot* — ![Dot Plot](assets/05-go-dot-plot@2x.png)
 - *Visualization → GO/KEGG Bar Chart* — ![Bar Chart](assets/05-go-bar-chart@2x.png)
 - *Visualization → GO/KEGG Cluster Dot Plot* (requires the Clustered tab) — ![Clustering](assets/05-go-clustering@2x.png)
 - The **Network Visualization** tab inside the clustering dialog — ![Network](assets/05-go-network@2x.png)

5. **Export**: *Export* the active tab to Excel/CSV/Parquet or save the figure
 (PNG/SVG/PDF) from the plot panels.

> **Screenshot note**: the pictures in this help are the app's own windows,
> drawn on synthetic demo data, not on real results. You can load the same
> data yourself (Section 1a, *Get the demo data*).


## 5.7 Worked examples

Question-driven walk-throughs on the demo data are in Section 1a:
[1a.1](01a-use-cases.md#1a1-which-themes-are-in-a-long-go-list-go-term-clustering)
clusters a pipeline GO result into themes, and
[1a.2](01a-use-cases.md#1a2-what-do-my-de-genes-do-go-enrichment-in-the-app)
runs GO enrichment on a DE table in the app.

## 5.8 GO Term List Filtering

Filter a GO/KEGG dataset to a specific set of GO term IDs — useful when you already know
 which terms you want to compare across datasets.

### How to use

1. Make sure a **GO/KEGG dataset tab** is active

2. Open the **Filter Panel** and select the **Gene List** tab

3. Under **Filter GO terms by**, choose **GO Term ID**, then enter the term IDs
 (one per line), e.g.:

```text
GO:0006915
GO:0007049
GO:0008150
```

4. Click **Apply Filter**. A new tab appears:
 *Filtered: GO Term IDs (N terms)*.

### Notes

- The IDs must match the dataset's `term_id` column exactly (`GO:0006955`;
 KEGG pathways as the dataset writes them, e.g. `mmu04060`).
- **Gene Symbol** (the other choice) keeps the terms that contain any of the
 listed genes instead.
- Filtered results can be passed directly to the GO Term Comparison workflow.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [6.3 Engine modes](06-go-enrichment-analysis.md#63-engine-modes-summary)
