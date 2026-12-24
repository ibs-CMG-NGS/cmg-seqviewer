# CMG-SeqViewer v1.8.0 Release Notes

- **Release date**: 2026-12-24
- **Previous release**: [v1.7.0](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.7.0)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.7.0...v1.8.0
- **Branch**: `release/v1.8.0` (from `master`)

This release corrects several analyses, so some results differ from earlier
versions: see the first section. It also shows which analyses your data allows and
why the others are not available, opens ATAC-seq results from CSV, and adds use cases
with demo data to the help.

## Results that change: run these again

| If you used | What was wrong | What to do |
|---|---|---|
| **GO/KEGG enrichment with the local GO engine** (all mouse GO; human in Local/Offline mode or with a background file) with two or three of BP, CC and MF ticked | Every term was listed once per ticked library, also under the wrong library | Run the enrichment again |
| **GO term clustering** of large gene sets | Two terms sharing 128 or more genes were never merged, so they showed as singletons or split clusters | Cluster again |
| **Term meta-analysis** (GO/KEGG terms) of results with UP / DOWN / TOTAL gene sets | The first row of a term was used, whatever its gene set, so UP and DOWN rows could be combined | Run it again, or use Recompute from Recipe |
| **Gene meta-analysis** with the default cutoffs (\|log2FC\| ≥ 1, padj ≤ 0.05) | The FDR counted only the listed genes and was too small for them. Genes with a moderate change in every experiment were not tested | Run it again, or use Recompute from Recipe |
| **Meta-signature enrichment** with "Only meta_direction concordant rows" | No gene was ever selected | Run it again |
| **Integrate RNA + ATAC** on results annotated with different versions | Genes were matched by name only. A gene renamed between versions (`Ctgf` / `Ccn2`) looked as if it had no peak | Run the integration again |
| **Cell-Type Composition** bars of a propeller result | `PropRatio` is a ratio but was drawn as a difference, so a decrease looked like an increase | Open the plot again |
| **PCA** of values already on a log scale (VST, rlog) | log2 was applied a second time | Open the plot again |

## Which analyses can I run?

- An analysis whose data is missing is now greyed out in the **Analysis** and
  **Visualization** menus. Its tooltip says what it needs. Before, most were always
  enabled and gave a warning after the click.
- **Help → Available Analyses** lists every analysis with its state: ready, limited
  (it runs, but part of the result is missing) or not available, with the reason.
- CLI: `capabilities FILES`. Help section 2a.

## Opening your own files

- **ATAC-seq results open from CSV and tab-separated files**, not only Excel and
  parquet.
- Tables without a peak ID column open too. The ID is made from chromosome, start and
  end (DiffBind), or taken from the row names that R's `write.csv` leaves. Open such
  files with **File → Open ATAC-seq Dataset**.
- The columns of DiffBind (`p-value`) and limma (`adj.P.Val`) are recognised.
- Open Dataset, Open ATAC-seq Dataset, Add Dataset and drag-and-drop accept the same
  formats. Dropping a parquet file used to be refused.
- An integrated RNA + ATAC table exported by the app opens again as an integrated
  sheet.
- **Genome Build** can be entered in Edit Metadata and Bulk Edit.

## Meta-analysis and enrichment

- The gene meta-analysis lists and tests every measured gene by default. The cutoffs
  only choose which rows are listed.
- **Forest plot of one gene** (Visualization → Cross-Dataset Comparison): each
  dataset's log2FC with its 95% CI and the pooled estimate.
- **Meta-signature enrichment by direction**: UP, DOWN and TOTAL in one run.
- The enrichment dialog sets the species from the selected dataset or meta-analysis
  sheet.
- **GO dot plot**: colour is −log10(FDR), scaled to the plotted terms. Pinned figures
  keep their old colours.

## RNA + ATAC integration

- Genes are matched by Ensembl gene ID first (version suffix ignored), then by name.
- The app now tells you when Promoter Only could not be applied, and when the two
  results have no gene in common.
- The Filter panel filters an integrated sheet by concordance category.

## Command line and MCP

- `integrate`: RNA + ATAC integration, with the same result as the app.
- `datasets edit`: change metadata of database entries. It only previews unless
  `--apply` is given.
- `capabilities`: which analyses the given files allow.
- `enrichment --mode meta --direction UP|DOWN|TOTAL`, and `direction` in the MCP tool
  `run_enrichment_meta`.
- `meta genes` and the MCP tool `meta_genes` list every gene by default.

## Other fixes

- Compare Datasets: empty Term IDs compare every term, as the dialog says. The result
  sheet opens in front.
- Plots fill their window on high-DPI screens. The volcano plot's y-axis label is no
  longer cut off.
- The GO cluster dot plot no longer shows parts of an earlier plot below it.
- The Database Browser shows the number of datasets; it always said 0.
- A propeller table saved with `write.csv` opens.
- The Column Mapping dialog and the remaining Korean messages are in English.
- Links to a section of another help page work in the F1 help.
- CLI on Windows: redirecting output to a file or another program no longer stops with an
  encoding error when the text has a character the Windows code page lacks.

## Documentation

- **1a. Use Cases**: five analyses step by step, with a
  [demo dataset](https://ibs-cmg-ngs.github.io/cmg-seqviewer/assets/seqviewer-demo-data.zip)
  you can add to your database and remove again.
- **2a. Available Analyses**: every analysis and the data it needs.
- Sharp screenshots, and new ones for the single-cell sections (20–22), column mapping,
  comparison and the Filter panel.

## Validation

- `877 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- The GUI was checked on Windows
- Every tab analysis was compared with its availability on every dataset type; this is
  now part of the tests.
- RNA + ATAC on five comparisons of one study annotated with two versions: significant
  genes linked to a peak went from 1,484 to 1,729 of 2,136. Genes significant in both
  went from 47 to 50.

## Upgrade

Replace the v1.7.0 installation with v1.8.0. No data or project migration is needed.

- Meta-analysis results saved to the database open as they were. **Recompute from
  Recipe** gives the new values and says why they differ.
- Integration and meta-analysis sheets in a saved project (`.cmgproj`) are computed
  again when the project opens, so they show the new values.
