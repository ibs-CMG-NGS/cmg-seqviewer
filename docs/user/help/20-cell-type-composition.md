# 20. Cell-Type Composition

## 20.1 Overview

The **Cell-Type Composition** view visualizes how the proportions of cell
types change between conditions — the output of propeller / limma-style
composition analyses (e.g. scRNA-seq pseudobulk pipelines).

It answers a different question from the expression views: not "which genes
change?" but "which cell populations expand or shrink?".

## 20.2 Input format

A composition table is auto-detected when it contains:

- a **cell type** column (`cell_type`, `CellType`, `population`, `cluster`,
  or propeller's `BaselineProp.clusters`)
- **condition mean** columns named `PropMean.<condition>` (at least two), or a
  `PropRatio` column
- a **p-value / FDR** column (`P.Value`, `pvalue`, `FDR`, `padj`, ...)

Typical pipeline output:

| cell_type | PropMean.Control | PropMean.Treatment | PropRatio | P.Value | FDR |
|-----------|------------------|--------------------|-----------|---------|-----|
| T cell    | 0.45             | 0.55               | 0.10      | 0.001   | 0.003 |
| B cell    | 0.30             | 0.20               | -0.10     | 0.020   | 0.030 |
| NK cell   | 0.25             | 0.25               | 0.00      | 0.900   | 0.950 |

`PropMean.*` columns keep their original names; the condition labels are read
from the name after `PropMean.` (or `prop_mean_`).

A file written from R by `write.csv(propeller(...))` loads as it is: its
`BaselineProp.clusters` column gives the cell types.

### What PropRatio means

Tools write `PropRatio` in two ways:

- **a ratio** of the two mean proportions, Treatment / Control (propeller
  does this): 1 means no change, 2 means twice as many cells;
- **a difference**, Treatment − Control (as in the table above): 0 means no
  change.

The app tells them apart by comparing `PropRatio` with the two `PropMean.*`
columns (which also gives the direction). Without `PropMean.*` columns, a
`PropRatio` column with no negative value is read as a ratio. The x-axis label
says which one it is and in which direction, e.g.
`log2 PropRatio (LPS / Control)`.

## 20.3 Opening the view

**Visualization → 🧬 Single-cell RNA-seq → 🧫 Cell-Type Composition** (the current tab must be a
composition dataset).

## 20.4 Plot modes

- **PropRatio (change between conditions)** — one horizontal bar per cell
  type, sorted by the absolute change. A ratio is drawn as **log2**, so a
  doubling (+1) and a halving (−1) are the same length; a difference is drawn
  as it is. Bars are **red** for significant increases, **blue**
  for significant decreases, and **grey** for non-significant changes
  (FDR ≤ threshold). Significance stars (`*`, `**`, `***`) are shown at the
  bar ends.
- **Mean proportion by condition** — grouped bars per cell type, one bar per
  `PropMean.<condition>` column, optionally shown as percentages.

![Cell-Type Composition: PropRatio](assets/20-composition-ratio@2x.png)
*PropRatio view of a synthetic mouse cortex experiment (4 control and 4 LPS
samples): microglia, infiltrating macrophages and astrocytes increase, and
the neuron share drops. `ns` marks cell types with FDR above the threshold.*

![Cell-Type Composition: mean proportion by condition](assets/20-composition-means@2x.png)
*The same table in the Mean proportion by condition view, shown as %.*

**Changed in this version:** a propeller `PropRatio` (a ratio) is drawn as
log2 around 0. Earlier versions drew every `PropRatio` as a difference, so the
bars of a ratio all pointed right and a decrease looked like an increase.
Figure bundles of composition plots also run again: their script failed with a
`NameError`.

Controls:

| Control | Meaning |
|---------|---------|
| Significant only | keep only rows with FDR ≤ threshold |
| FDR ≤ | significance threshold (default 0.05) |
| Top N | maximum number of cell types shown |
| Sort by | Ratio / Max mean, FDR, or cell type name |
| Show as % | display mean proportions as percentages (means mode) |
| Show significance marks | draw `*`/`**`/`***` at bar ends (ratio mode) |

Use **Export Data** to save the currently displayed rows as CSV/TSV/Excel,
and **Export Bundle** to create a reproducible figure bundle.

## 20.5 Filtering and CLI

The Filter Panel's **Statistical** tab shows an **FDR** cutoff for
composition datasets. Applying it creates a filtered child sheet.

```bash
# Inspect a composition file
cmg-seqviewer-cli load composition.parquet --json

# Filter by FDR
cmg-seqviewer-cli filter composition.parquet --fdr-max 0.05 --out sig.csv
```

Composition data can also be imported through the database by setting
`"dataset_type": "composition"` in `seqviewer_manifest.json`.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [Command Line Interface](19-command-line-interface.md)
