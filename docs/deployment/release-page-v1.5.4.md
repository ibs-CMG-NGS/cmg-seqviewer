## CMG-SeqViewer v1.5.4

Bug-fix release for local/offline GO enrichment, plus two MCP upgrades.

### Fix: local GO enrichment reported FDR = 1.0 for every term

If you ran GO enrichment with the **local/offline** engine (or **auto** on
mouse) on a **pasted gene list** or **meta-signature** **without a
background file**, every term came out with p = FDR = 1.0. The input genes
were being used as their own background. This affected the GUI, CLI, and
MCP. Dataset-source runs, runs with a background file, and online (Enrichr)
runs were not affected.

- The default background is now all GO-annotated genes of the organism
  (same as clusterProfiler), with a warning. Load a background file to use
  the genes your experiment tested.
- `bg_ratio` now shows the counts actually tested, so it matches the p-value.
- The `GOATOOLS assoc term-size computation failed` warning is gone.

**Please re-run affected enrichment results.**

### New: MCP plot previews

`plot` returns a PNG preview of the figure to the AI agent (requires
`allow_images`), so it can check what it drew. `return_image: false` saves
the file only.

### New: MCP result handles

Enrichment and `compare_datasets` results come back as a `result_handle`
that can be plotted, queried, and exported in the same conversation. Policy
checks still apply to every call.

### Documentation

F1 help, AI Agent / MCP: "What you can ask" tables (request → tool → policy).

### Validation

- `483 passed, 4 deselected`
- `mkdocs build --strict` succeeds

### Upgrade

Replace the v1.5.3 installation with v1.5.4. No data/project migration needed.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.3...v1.5.4
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.5.4.md
