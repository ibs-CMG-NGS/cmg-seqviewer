## CMG-SeqViewer v1.5.2

Refactor + performance release: centralized GUI font sizes and several
responsiveness/performance fixes.

### Refactored

- GUI chrome font sizes centralized into `src/gui/ui_theme.py` (was
  scattered, inconsistent hardcoded pt/px values across ~16 files).
- Removed a dead, unreferenced 5500-line corrupted backup file.

### Performance

- Busy cursor during dataset load/filter so the UI doesn't look frozen.
- Row-dendrogram linkage caching in the multi-group heatmap dialog.
- Removed an `O(n^2)` `.iterrows()` loop in the GO/KEGG network graph.
- Vectorized gene-mapping and figure-bundle export reshaping
  (`pd.concat`/`drop_duplicates`/`df.melt` instead of row-wise loops).
- Significant-genes migration now reads only the needed parquet columns and
  persists a completion flag instead of rescanning every startup.
- `draw_idle()` instead of `draw()` for spin-box-driven figure resizes in 4
  plot dialogs.

### Distribution

GUI installers remain **GUI-only**. CLI/MCP are unchanged and remain available
from source/pip:

```bash
pip install rna-seq-data-analyzer
cmg-seqviewer-cli --help

pip install "rna-seq-data-analyzer[mcp]"
cmg-seqviewer-mcp
```

### Validation

- Full unit test suite passes
- Version consistency test covers `src/version.py`, `installer.iss`, README

### Upgrade

Replace the v1.5.1 GUI installation with v1.5.2. No data/project migration is
needed.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.1...v1.5.2
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.5.2.md
