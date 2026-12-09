# CMG-SeqViewer v1.5.4 Release Notes

- **Release date**: 2026-12-09
- **Previous release**: [v1.5.3](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.5.3)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.3...v1.5.4
- **Branch**: `chore/release-v1.5.4` (from `master`)

## Fix: local/offline GO enrichment reported FDR = 1.0 for every term

**Who is affected:** anyone who ran GO enrichment with the **local** or
**offline** engine (GOATOOLS), or with **auto** where it fell back to local
(always the case for mouse), on a **pasted gene list** or a
**meta-signature** without a background file. This applies to the GUI, CLI,
and MCP. Runs from a loaded DE dataset and runs with a custom background
file were not affected, and neither were online (Enrichr) runs.

**What went wrong:** with no background, the engine used the input genes
themselves as the population. Every term then had the same proportion in
the input as in the background, so every p-value and FDR came out as 1.0
and nothing could look enriched.

**What changed:**

- With no background file, local GO now uses all GO-annotated genes of the
  organism as the population. This is the same default universe as
  clusterProfiler. A warning says so; load a background file to restrict it
  to the genes your experiment actually tested.
- Background priority is unchanged otherwise: custom background file > all
  genes in the DE table (dataset source) > annotated genome.
- `bg_ratio` now shows the term size and population size GOATOOLS actually
  tested, so it matches the p-value. It previously fell back to the hit
  count (e.g. `39/4033` instead of `58/4022`).
- The recurring warning `GOATOOLS assoc term-size computation failed` is
  gone. It came from a goatools API rename (`get_assoc_nss` →
  `get_ns2assc`).

**Example** (40 DNA-replication genes, human):

| Condition | v1.5.3 | v1.5.4 |
|---|---|---|
| No background | FDR 1.0 for all terms | DNA replication FDR 6e-85 |
| 4,000-gene background | FDR 2e-74 | FDR 2e-74 (unchanged) |

**Action:** re-run any affected enrichment result from v1.5.3 or earlier.
Results saved before this fix keep their old numbers.

## MCP: plot previews the AI can see

`plot` still saves the figure file, and now also returns a small PNG preview
of the same figure as MCP image content. The AI agent can read legends,
thresholds, and labels and adjust the plot without the user describing it.
The preview requires the existing `allow_images` policy; pass
`return_image: false` to save the file only.

Verified with a real client (OpenCode + Claude Haiku 5.5): from the preview
alone, the model read the volcano legend counts (UP 41 / DOWN 41 / NS 218),
which match the data.

## MCP: analysis results become dataset handles

`run_enrichment`, `run_enrichment_paste`, `run_enrichment_meta`, and
`compare_datasets` now register their result table and return a
`result_handle`. That handle works with `plot` (e.g. `go_dot`, `go_bar`),
`query_dataset`, and `export_table`, so "run GO → draw a dot plot → save as
xlsx" works in one conversation. Every call on the handle still goes through
the policy checks; a handle exposes nothing extra.

## Documentation

- F1 help, AI Agent / MCP: new "What you can ask" section with request →
  tool → policy tables for exploration, analysis, and visualization.
- F1 help §6.3 and the CLI help explain the default enrichment background.

## Validation

- `483 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- New regression tests for the enrichment fix fail on v1.5.3 code and pass now
