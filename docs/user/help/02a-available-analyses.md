# 2a. Available Analyses

## 2a.1 Which analyses can I run?

What you can run depends on the data you have loaded. The menus show it: an
analysis whose data is missing is greyed out, and its tooltip says what it
needs.

**Help → Available Analyses...** lists every analysis with its state:

- **Available**: the data it needs is there.
- **Limited**: it runs, but part of the result is missing. For example, a
  meta-analysis of DE results without an lfcSE column, or a t or Wald statistic
  to calculate it from, has no random-effects estimates.
- **Not available**: **What is missing** says what to load or open.

It makes no difference how a dataset came in: from the database, from an
imported folder with a manifest, or from your own file through **Column
Mapping** (section 2.4). Only the dataset type and its columns count.

## 2a.2 What each analysis needs

"The open tab" means the analysis works on the tab you have open, so switch to
the right tab first. "The loaded datasets" means it looks at everything you
have loaded.

| Analysis | Menu | Needs | Looks at |
|----------|------|-------|----------|
| GO/KEGG Enrichment Analysis | Analysis → GO/KEGG Enrichment Analysis | a DE result | the loaded datasets |
| Compare Datasets | Analysis → Compare Datasets | 2 or more datasets | the loaded datasets |
| Meta-analysis | Analysis → Meta-analysis | 2 or more DE results, or 2 or more GO/KEGG results; lfcSE for random effects | the loaded datasets |
| Cluster GO Terms | Analysis → Cluster GO Terms | a filtered GO/KEGG sheet | the open tab |
| Filter GO/KEGG Results | Analysis → Filter GO/KEGG Results | a GO/KEGG result | the open tab |
| Integrate RNA + ATAC | Analysis → Integrate RNA + ATAC | a DE result and an ATAC-seq DA result with nearest_gene (distance_to_tss for the promoter window) | the loaded datasets |
| TF Activity × Expression | Analysis → TF Activity × Expression | a DE result and a chromVAR, motif enrichment or footprint result (or an ATAC-seq DA result with a motif site table) | the loaded datasets |
| Volcano Plot | Visualization → Volcano Plot | a DE or ATAC-seq DA result (log2FC and adjusted p-value) | the open tab |
| P-adj Histogram | Visualization → P-adj Histogram | a result with adjusted p-values (DE, ATAC-seq DA, Multi-Group) | the open tab |
| Heatmap | Visualization → Heatmap | a DE, ATAC-seq DA or Multi-Group table with per-sample columns | the open tab |
| PCA Plot | Visualization → PCA Plot | a DE or Multi-Group table with per-sample columns | the open tab |
| Multi-Group Heatmap | Visualization → Multi-Group Heatmap | a Multi-Group table | the open tab |
| Cell-Type Composition | Visualization → Single-cell RNA-seq → Cell-Type Composition | a cell-type composition table | the open tab |
| Gene × Cell-Type Expression | Visualization → Single-cell RNA-seq → Gene × Cell-Type Expression | an expression summary | the open tab |
| Gene Expression Distribution | Visualization → Single-cell RNA-seq → Gene Expression Distribution | an expression distribution (pseudobulk) | the open tab |
| GO/KEGG Dot Plot | Visualization → GO/KEGG Enrichment → Dot Plot | a GO/KEGG result | the open tab |
| GO/KEGG Bar Chart | Visualization → GO/KEGG Enrichment → Bar Chart | a GO/KEGG result | the open tab |
| GO Cluster Dot Plot | Visualization → GO/KEGG Enrichment → Cluster Dot Plot | a clustered GO/KEGG sheet (cluster_id column) | the open tab |
| Genomic Distribution Plot | Visualization → ATAC-seq → Genomic Distribution Plot | an ATAC-seq DA result | the open tab |
| TSS Distance Plot | Visualization → ATAC-seq → TSS Distance Plot | an ATAC-seq DA result with distance_to_tss | the open tab |
| MA Plot | Visualization → ATAC-seq → MA Plot | an ATAC-seq DA result with base_mean | the open tab |
| TF Motif Enrichment Plot | Visualization → ATAC-seq → TF Motif Enrichment Plot | TF motif enrichment results (HOMER, AME) | the open tab |
| TF Activity Plot (Footprint) | Visualization → ATAC-seq → TF Activity Plot (Footprint) | TF footprint results (TOBIAS) | the open tab |
| chromVAR TF Activity Plot | Visualization → ATAC-seq → chromVAR TF Activity Plot | chromVAR results | the open tab |
| Dot Plot (Comparison sheet) | Visualization → Cross-Dataset Comparison → Dot Plot | a Comparison or Meta-analysis: Genes sheet | the open tab |
| Venn Diagram | Visualization → Cross-Dataset Comparison → Venn Diagram | a Comparison sheet, or 2 or more datasets | the loaded datasets |
| DA Peak Overlap | Visualization → Cross-Dataset Comparison → DA Peak Overlap | 2 or more ATAC-seq DA results | the loaded datasets |
| DE/DA Count Summary | Visualization → Cross-Dataset Comparison → DE/DA Count Summary | 2 or more DE or ATAC-seq results | the loaded datasets |
| Genomic Annotation Comparison | Visualization → Cross-Dataset Comparison → Genomic Annotation Comparison | 2 or more ATAC-seq results with an annotation column | the loaded datasets |
| Meta Volcano Plot | Visualization → Cross-Dataset Comparison → Meta Volcano Plot | a Meta-analysis sheet | the open tab |
| Forest Plot of a Gene | Visualization → Cross-Dataset Comparison → Forest Plot of a Gene | a Meta-analysis: Genes sheet | the open tab |
| Quadrant Plot | Visualization → RNA-ATAC Integration → Quadrant Plot | an RNA + ATAC integration sheet | the open tab |
| Concordance Heatmap | Visualization → RNA-ATAC Integration → Concordance Heatmap | an RNA + ATAC integration sheet | the open tab |
| Concordance Bar Chart | Visualization → RNA-ATAC Integration → Concordance Bar Chart | an RNA + ATAC integration sheet | the open tab |
| Integrated Volcano Plot | Visualization → RNA-ATAC Integration → Integrated Volcano Plot | an RNA + ATAC integration sheet | the open tab |
| DA–DEG Association | Visualization → RNA-ATAC Integration → DA–DEG Association | an RNA + ATAC integration sheet, with its DE and ATAC-seq results loaded (all tested genes and peaks, not only significant ones) | the open tab |
| TF Activity Plot | Visualization → RNA-ATAC Integration → TF Activity Plot | a TF sheet (from TF Activity × Expression) | the open tab |

## 2a.3 From the command line

```bash
# the analyses these files allow
cmg-seqviewer-cli capabilities DE.xlsx DA.parquet

# also the ones that are not available, and why
cmg-seqviewer-cli capabilities DE.xlsx DA.parquet --all

# everything as JSON
cmg-seqviewer-cli capabilities DE.xlsx --json
```

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [Loading Data](02-loading-data.md) · [Command Line Interface](19-command-line-interface.md)
