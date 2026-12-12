# CMG-SeqViewer v1.6.0 Release Notes

- **Release date**: 2026-12-12
- **Previous release**: [v1.5.4](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.5.4)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.4...v1.6.0
- **Branch**: `chore/release-v1.6.0` (from `master`)

This release reworks cross-dataset meta-analysis. **The experiment is now the
unit of combination**, significance accounts for direction, and meta results
can be linked with time-series and module results, saved to the database, and
checked later. It also adds a Compare dialog, keeps the app running after an
unexpected error, and reorganizes the left panels.

## Changes you will notice

- **Compare and Meta-analysis are separate tools.**
  - **Compare** (Analysis → Compare Datasets, or **▶ Compare…** under the
    Datasets tree) puts datasets side by side and never adds meta columns.
  - **Meta-analysis** (Analysis → 🧮 Meta-analysis (across experiments)…)
    combines evidence across *different* experiments.
  - Statistics / GO Term sheets saved by earlier versions contained meta
    columns. They are restored as Meta-analysis sheets, so their content does
    not change.
- **Meta-analysis significance now defaults to Stouffer FDR**
  (`meta_fdr_stouffer`, direction-aware) instead of Fisher. Fisher remains as
  an any-direction view. Tables saved before this change have no Stouffer
  column and fall back to Fisher.
- **Comparisons from one experiment count once.** Datasets sharing a recorded
  Experiment ID contribute one representative comparison (chosen in the
  dialog; the default is the first selected). The others stay in the table but
  are not combined.
- **Significant-only GO lists** are left out of GO-term meta-analysis by
  default (a warning suggests re-running enrichment from the source DE).
- **Analysis → Compare Datasets** used to compare every loaded dataset; it now
  opens the Compare dialog.
- **RNA + ATAC integration** is now **Analysis → Integrate RNA + ATAC…** (a
  setup dialog, then the Integration Workbench). The Filter panel filters the
  current sheet only and is narrower.
- **Multi-Group Heatmap** moved from Analysis to **Visualization**.

**Action:** if you report meta-analysis results computed with v1.5.4 or
earlier, set Experiment IDs (below) and re-run them in v1.6.0.

## Projects and experiments

An experiment is a set of results that share samples: the "X vs Control" DE
results of one study, the GO results derived from them, and the time-series /
module result of the same samples.

- New fields: **Experiment ID** and **Contrast** (case / control), next to
  Project. All are optional; older databases open with them empty.
- Database Browser → **🧪 Suggest Experiments…** proposes values from the
  project, import batch and dataset names in an editable table. Only ticked
  rows are saved, and empty cells never overwrite existing values.
- Import Folder takes the Project from a pipeline-named folder and reports
  missing key fields.
- CLI `datasets annotate` (suggestions only; `--apply` saves).

## Meta-analysis

- **Dialog**: genes (DE) or GO/KEGG terms; per-experiment representative;
  warnings for *Same experiment* (recorded) and *Possible shared control*
  (guessed from names). Warnings only inform; they never change what is
  computed.
- **New columns**: `meta_fdr_stouffer`, `meta_fdr_re` (random effects),
  `meta_n_experiments`, and, with 3+ experiments, leave-one-out
  `meta_loo_max_delta` / `meta_loo_dataset`.
- With two experiments the result is labelled preliminary (3+ recommended).
- **Faster**: 13 DE datasets went from about 25 s to 0.4 s.

## Link Results

**Analysis → 🔗 Link Results** lines up meta-analysis, time-series / LRT,
co-expression module and DE results on one gene axis and keeps the genes that
meet a condition, e.g. `meta.dir == "down" and meta.fdr < 0.05 and mod.module
== "3"`. The *Linked: …* sheet is rebuilt when a project is reopened, and
GO/KEGG Enrichment on it starts with its genes filled in.

## Saved meta-analysis results (Recompute from Recipe)

- **Ctrl+I** on a Meta-analysis sheet saves the result to the database with
  its recipe: settings, input datasets (database IDs, names, Experiment IDs,
  and each input file's row count and checksum), app version and date.
- Database Browser → right-click → **🔁 Recompute from Recipe…** reruns it
  from the same inputs and compares the tables cell by cell. If they differ,
  the message says why: an input file changed (with rows before → now), or the
  inputs are the same and the calculation changed (app or library version).
- Older app versions still open the database and show a saved result as an
  `unknown`-type table.

## Multi-Group modules

- Module list sheet: size, expression pattern (highest / lowest group) and
  representative genes per module.
- GO/KEGG Enrichment → new **Multi-Group: Modules** tab: enrichment per
  module, or on padj-passing genes (time-series / LRT). The background is all
  genes of that dataset. Only over-represented terms are kept.

## Compare dialog and error handling

- One **Compare Datasets** dialog for every entry point: the type first, then
  the matching datasets; thresholds prefilled from the Filter panel; union or
  intersection. Ctrl/Shift+click datasets in the tree → **▶ Compare (N)…**.
  Comparison sheets store the dialog settings and replay with them.
- **The app keeps running after an unexpected error.** An *Unexpected error*
  dialog shows a summary, the log path and the traceback; previously the app
  could close (`Aborted (core dumped)`).

## CLI and MCP

- CLI: `meta genes|terms` (files and/or `--db-id`, `--representative`,
  `--save-db`), `meta link`, `meta recompute` (exit 0 identical, 1 differs,
  2 cannot), `modules`, `enrichment --mode modules|significant`,
  `datasets annotate`.
- MCP: `meta_genes`, `meta_terms`, `link_results`, `list_modules`,
  `run_enrichment_modules`, each with a `result_handle`. Under `schema_only`,
  Experiment IDs and a saved result's input names are withheld.

## Fixes

- A saved meta table (CSV / Parquet / XLSX) loaded again was detected as a DE
  dataset and emptied.
- GO/KEGG Enrichment's meta-signature source always reported that the current
  sheet had no meta columns, even on a valid sheet.
- Ctrl+I on a comparison sheet saved the previously selected dataset instead.
  Meta-analysis sheets are now saved as results; other cross-dataset sheets
  show a note.
- Multi-Group files counted `module` / `module_id` / `r_squared` as sample
  columns.
- Local GO printed progress lines to stdout, breaking CLI `--json` output.
- Meta-analysis showed an error dialog when only one dataset had genes passing
  the filter.

## Documentation

- F1 help: new 3.13 (Projects and Experiments), 3.14 (Saved Meta-analysis
  Results), 11.7 (Meta-analysis, rewritten), 11.8 (Linking Results), FAQ
  24.13 (the error dialog); updates across sections 1, 3–7, 9, 11, 13–15, 17,
  19, 19a, 23, 24.
- Help 3.9: a code block that hid section 3.10 is closed; the 3.10 manifest
  example uses `"dataset_type": "differential_expression"` (`"DE"` was
  imported as unknown).
- Help 6 and FAQ 24.10: `enrichment_recipe` is kept only while the app is open
  and in CLI `--json` output, not in the database or a project.

## Validation

- `671 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- Meta-analysis goldens from v1.5.4 still match for the columns that existed
  before; new columns are the only additions.
- Real data, on a copy of the database (original verified unchanged): saved
  gene meta-analyses (9 inputs; 8 cross-species) and a GO-term meta-analysis
  (4 inputs) recompute identically through the CLI and the GUI, and the GUI and
  CLI tables match.

## Upgrade

Replace the v1.5.4 installation with v1.6.0. No data or project migration is
needed. To get experiment-level meta-analysis, fill Experiment IDs with
Database Browser → 🧪 Suggest Experiments… (or `datasets annotate`).
