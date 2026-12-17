# 7. GO Term Comparison

## 7.1 Overview

GO Term Comparison lets you compare enriched GO/KEGG terms **across multiple datasets**
side by side. It collects a union of terms from all selected datasets, builds a
comparison table with FDR, gene count, and fold enrichment per dataset, and then
optionally visualizes the result as an interactive dot plot.

## 7.2 Requirements

- At least **2 GO/KEGG datasets** loaded in the session
- A **GO term ID list** entered in the Filter Panel (Gene List input area) — the
 comparison is scoped to these terms only

*If no GO term IDs are provided, the app shows an error and cancels.*

## 7.3 Step-by-Step Workflow

1. Load 2 or more GO/KEGG datasets (e.g., `Ctrl_GO`, `KO_GO`, `OE_GO`) — either
 pipeline-imported files or in-app enrichment results (`Enrichment: …`).
2. Enter the GO term IDs you want to compare in **Filter Panel → Gene List**:

```
GO:0006915
GO:0007049
GO:0008150
```

3. Open **Analysis → Compare Datasets** (or **▶ Compare…** under the Datasets
   tree) and choose **GO/KEGG terms** as the comparison type.
4. Tick the GO datasets to compare. Paste the term IDs into the dialog's
   *Term IDs* box, or leave it empty to compare every term.
5. Click **Compare** — a new tab **"Comparison: GO Terms"** appears.

> **Workflow example**: compare an imported pipeline result with an in-app
> enrichment result on the same DEG background — because both share the standard
> column contract (`term_id`, `description`, `gene_set`, `fold_enrichment`, `_gene_set`),
> the comparison table and dot plot treat them identically.

## 7.4 Comparison Results Table

The result tab contains one row per GO term (and gene set) with columns for
each dataset:

| Column | Description |
|---|---|
| `term_id` | GO/KEGG term identifier (e.g., `GO:0006915`) |
| `gene_set` | UP / DOWN / TOTAL (or a module), when the GO results have gene sets: a term is compared within its gene set |
| `description` | Term name / description |
| `ontology` | BP / MF / CC / KEGG |
| `<Dataset>_fe` | Fold enrichment in each dataset |
| `<Dataset>_fdr` | Adjusted p-value (FDR) in each dataset |
| `<Dataset>_gene_count` | Number of enriched genes |

Terms not found in a dataset receive `NaN` for that dataset's columns. To
combine the evidence across datasets (combined p-values, FDR), use
**Analysis → Meta-analysis** with GO/KEGG terms (Section 11.7).

## 7.5 GO Term Comparison Dot Plot

After running a GO Term Comparison, visualize the result as a dot plot:

![GO/KEGG Term Comparison dot plot](assets/07-go-comparison-dot-plot@2x.png)
*UP / BP terms of three time points side by side: colour = −log10(FDR) (range
set with **Auto**), size = fold enrichment, an empty circle = not in that list.*

1. Switch to the **"Comparison: GO Terms"** tab
2. Click **Visualization → GO/KEGG Dot Plot**

### Plot layout

- **X-axis:** datasets (one column per dataset)
- **Y-axis:** GO terms
- **Dot color:** FDR value (low FDR = deep color)
- **Dot size:** Gene Count or Fold Enrichment (selectable)

### Dot plot controls

| Control | Description |
|---|---|
| **Dot Size Metric** | What determines dot area: **Gene Count** (absolute number of enriched genes), **Fold Enrichment** (score relative to background), or **Gene Ratio** (fraction of genes in the term, if available) |
| **Top N Terms** | Limit the plot to the N most significant GO terms (ranked by minimum FDR across datasets) |
| **Transpose** | Swap axes: X = GO Terms, Y = Datasets |
| **Color Map** | Matplotlib colormap for FDR values (default: `RdYlBu_r`) |
| **FDR range** | Min/max FDR cutoff for the color scale |
| **Figure Size** | Width and height in inches |

### Legend

The dot-size legend uses three biologically meaningful reference values
(small / medium / large) derived from the chosen metric's typical range, so dot
sizes are consistent across datasets and plots.

### Export

- **💾 Save Figure** — PNG / SVG / PDF
- Right-click the comparison result table to copy or export as CSV

## 7.6 Tips

- GO Term Comparison merges the tables only. For combined statistics per term
 across **different experiments**, use **Analysis → Meta-analysis (across
 experiments)** with *GO/KEGG terms* (Section 11.7).

- Pre-filter each GO dataset by FDR before running a comparison — this reduces noise
 in the result table.
- Enter only biologically relevant GO term IDs (e.g., terms from a published pathway
 list) to keep the comparison focused.
- Use **Transpose** when you have many datasets but few terms.
- Terms with `NaN` FDR appear as empty (no dot) in the plot — this visually
 highlights dataset-specific enrichment.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [6.2 Meta-signature enrichment](06-go-enrichment-analysis.md#62-meta-signature-enrichment-meta-analysis-genes)
