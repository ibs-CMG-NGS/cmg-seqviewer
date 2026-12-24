## CMG-SeqViewer v1.8.0

This release corrects several analyses, so **some results differ from earlier
versions**. It also shows which analyses your data allows, opens ATAC-seq results from
CSV, and adds use cases with demo data to the help.

### Results that change: run these again

- **GO/KEGG enrichment with the local GO engine** (all mouse GO) with two or three of
  BP, CC and MF ticked: every term was listed once per library, also under the wrong one.
- **GO term clustering** of large gene sets: terms sharing 128 or more genes were never
  merged.
- **Gene meta-analysis** with the default cutoffs: the FDR counted only the listed genes
  and was too small.
- **Term meta-analysis** with UP / DOWN / TOTAL gene sets: rows of different gene sets
  could be combined.
- **Meta-signature enrichment** with "Only meta_direction concordant rows": no gene was
  selected.
- **Integrate RNA + ATAC** on results annotated with different versions: renamed genes
  looked as if they had no peak. Genes are now matched by gene ID first.
- **Cell-Type Composition** of a propeller result: a decrease could look like an increase.
- **PCA** of VST or rlog values: log2 was applied twice.

### New

- **Available Analyses**: menus grey out what your data does not allow and say why.
  Help → Available Analyses lists everything.
- **ATAC-seq results open from CSV and TSV**, including DiffBind and limma tables without
  a peak ID column. All open dialogs and drag-and-drop accept the same formats.
- **Use cases** (help 1a): five analyses step by step, with demo data.
- **Forest plot of one gene** for meta-analysis.
- **Meta-signature enrichment** split into UP, DOWN and TOTAL.
- Filter an RNA + ATAC sheet by concordance category.
- CLI: `integrate`, `datasets edit`, `capabilities`.

### Other fixes

- Plots fill their window on high-DPI screens; the volcano plot's axis label is not cut off.
- Compare Datasets with empty Term IDs compares every term.
- Exported RNA + ATAC tables open again.
- CLI on Windows: redirected output no longer stops with an encoding error.

### Validation

- `877 passed, 4 deselected`; `mkdocs build --strict` succeeds
- The GUI was checked on Windows

### Upgrade

Replace the v1.7.0 installation with v1.8.0. No migration is needed. Meta-analysis results
saved to the database open as they were; use Recompute from Recipe for the new values.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.7.0...v1.8.0
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.8.0.md
