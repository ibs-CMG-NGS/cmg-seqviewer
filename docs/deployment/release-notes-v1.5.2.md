# CMG-SeqViewer v1.5.2 Release Notes

- **Release date**: 2026-12-03
- **Previous release**: [v1.5.1](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.5.1)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.1...v1.5.2
- **Branch**: `chore/release-v1.5.2` (from `master`)

## Refactor

### GUI font sizes centralized

GUI chrome font sizes (captions, panel titles, HTML body text, action
buttons, toolbar/activity-bar icons) were scattered as hardcoded,
inconsistent pt/px literals across ~16 dialog and panel files. They now
reference shared constants in `src/gui/ui_theme.py`. matplotlib figure
theming (`utils/figure_theme.py`) was already centralized and is unaffected.

A dead, unreferenced 5500-line corrupted backup file
(`src/gui/go_clustering_dialog_corrupted_backup.py`) was also removed.

## Performance

- **Busy cursor**: dataset load and filter operations now show a wait
  cursor instead of leaving the UI looking unresponsive while the main
  thread works.
- **Linkage caching**: the multi-group heatmap dialog now reuses the
  previously computed row dendrogram (`scipy.cluster.hierarchy.linkage`)
  when re-plotting with unchanged data/metric/method, instead of
  recomputing it on every redraw.
- **Removed hot-path `O(n^2)` loop**: GO/KEGG network-graph gene-overlap
  similarity now uses `itertools.combinations` over precomputed gene sets
  instead of a nested `.iterrows()` loop.
- **Vectorized DataFrame construction**: gene-mapping and figure-bundle
  export reshaping (`_gene_bar_long`, `_composition_long`) now use
  `pd.concat`/`drop_duplicates`/`df.melt` instead of row-wise `.iterrows()`.
- **Narrowed IO**: the significant-genes migration now reads only the
  `log2fc`/`adj_pvalue` parquet columns (not the full table) and persists a
  completion flag so it does not rescan on every app restart.
- **Fewer redundant copies**: `get_filtered_data()` no longer unconditionally
  copies the dataframe before filtering.
- **`draw_idle()` for spin-box-driven resizes**: figure-size change handlers
  in 4 plot dialogs now defer/coalesce repaints instead of forcing a
  synchronous redraw on every spin-box tick.

## Distribution

No packaging boundary changes:

- GUI installers remain **GUI-only**.
- CLI/MCP remain available from source/pip:
  - `pip install rna-seq-data-analyzer` → `cmg-seqviewer-cli`
  - `pip install "rna-seq-data-analyzer[mcp]"` → `cmg-seqviewer-mcp`
- MCP privacy defaults and feature coverage are unchanged from v1.5.1.

## Validation

- Full unit test suite passes (see CI run for this tag).
- Version-consistency test (`test/test_version_consistency.py`) covers
  `src/version.py`, `installer.iss`, and README badge/citation.

## Upgrade notes

- Replace the v1.5.1 GUI installation with v1.5.2.
- No dataset, project, or database migration is required; the
  significant-genes migration flag is written transparently on first load.

## Assets

The tag-triggered GitHub Actions workflow builds and publishes:

- `CMG-SeqViewer-Windows.zip`
- `CMG-SeqViewer-macOS.dmg`
