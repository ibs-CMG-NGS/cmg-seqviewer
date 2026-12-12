## CMG-SeqViewer v1.6.0

Cross-dataset meta-analysis, reworked: **the experiment is the unit of
combination**, significance accounts for direction, and results can be linked
with time-series and module results, saved, and checked later. Plus a Compare
dialog and an app that keeps running after an unexpected error.

### Changes you will notice

- **Compare and Meta-analysis are separate tools.** Compare (Analysis →
  Compare Datasets, or ▶ Compare… under the Datasets tree) puts datasets side
  by side; Meta-analysis (Analysis → 🧮 Meta-analysis…) combines different
  experiments. Old project sheets with meta columns reopen as Meta-analysis
  sheets, unchanged.
- **Meta-analysis significance defaults to Stouffer FDR** (direction-aware)
  instead of Fisher, and comparisons from one experiment count once.
- RNA + ATAC integration is **Analysis → Integrate RNA + ATAC…**; Multi-Group
  Heatmap moved to **Visualization**; the Filter panel is narrower.

**If you report meta-analysis results from v1.5.4 or earlier, set Experiment
IDs and re-run them.**

### New

- **Projects and experiments**: Experiment ID and Contrast fields, and
  Database Browser → 🧪 Suggest Experiments….
- **Link Results** (Analysis → 🔗): meta-analysis, time-series, module and DE
  results on one gene axis, filtered by a condition.
- **Saved meta-analysis results**: Ctrl+I saves a result with its recipe;
  Database Browser → 🔁 Recompute from Recipe… reruns it, compares cell by
  cell and says why a result differs.
- **Multi-Group modules**: module list sheet and per-module GO/KEGG
  enrichment (background = all genes of the dataset).
- **Compare Datasets dialog** for every entry point, including Ctrl/Shift+click
  in the tree.
- **Error dialog instead of a crash** for unexpected errors.
- **Faster meta-analysis**: 13 DE datasets in 0.4 s instead of about 25 s.
- CLI: `meta genes|terms|link|recompute`, `modules`, `enrichment --mode
  modules|significant`, `datasets annotate`. MCP: `meta_genes`, `meta_terms`,
  `link_results`, `list_modules`, `run_enrichment_modules`.

### Fixes

- A saved meta table loaded again was detected as DE and emptied.
- GO/KEGG Enrichment's meta-signature source rejected valid sheets.
- Ctrl+I on a comparison sheet saved the previously selected dataset.
- Multi-Group files counted `module` / `r_squared` columns as samples.
- Local GO broke CLI `--json` output with progress lines.

### Validation

- `671 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- Saved meta-analyses recompute identically on real data (CLI and GUI)

### Upgrade

Replace the v1.5.4 installation with v1.6.0. No data/project migration needed;
older app versions can still open the database.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.4...v1.6.0
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.6.0.md
