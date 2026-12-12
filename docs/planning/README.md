# Planning Documentation

> Current plans, verified against the v1.4.1 codebase (2026-10-23).
> Completed or superseded plans are retired to [archive/](archive/README.md).

## Active plans

| Document | Description | Status | Remaining work |
|---|---|---|---|
| [Cross-dataset meta-analysis roadmap](META_ANALYSIS_ROADMAP.md) | Meta-analysis as the core direction: service extraction, CLI/MCP exposure, metadata, experiment-level statistics (within-experiment comparisons left to pipeline time-series/module results), linking meta with time-series/module results, gene atlas, pathway meta, group comparison | P0–P2 done (2026-12-09) | P3 metadata schema (`experiment_id`) → P4–P8 |
| [Analysis protocols (CLI first)](PROTOCOL_RECIPE_PLAN.md) | Multi-step analysis procedures (select → filter → enrichment → meta → link → export) written once as a YAML protocol and applied to other projects; a run record per execution for rerun checks. Restores the undocumented 2026-10 CLI plan (Phases 0–3) | Design draft (2026-12-12); implementation on hold until a real repeated procedure appears (§10.1) | That procedure defines P1 → P2–P5 |
| [MCP / AI Agent integration](MCP_AGENT_INTEGRATION_PLAN.md) | Headless CLI/MCP first; optional GUI bridge later | Phase 1 partial (services + CLI inspection/plot/export) | AnalysisService/datasets/compare, MCP server, privacy/audit; GUI live control is a non-goal |
| [Figure bundle handoff](FIGURE_QUALITY_REPRODUCIBILITY_PLAN.md) | Reproducible per-panel bundles for fig-atlas (contract) and cmg-figure (project layout) | P1 + P4 done; fig-atlas contract accepted (22/22); next cmg-figure real bundles | coverage complete; metadata contract + headless validation ([audit](FIGURE_BUNDLE_COVERAGE.md)) |
| [Expression Distribution](EXPRESSION_DISTRIBUTION_PLAN.md) | Per-sample pseudobulk/quantile violin-box view | **v1.4.1 released** | Phase 3 cell-level store, full-atlas lazy DuckDB query, full-atlas export scope |
| [ATAC pipeline packaging](ATAC_PIPELINE_SEQVIEWER_PACKAGING.md) | Requirements for the external ATAC 3rd-party pipeline | External coordination | Pipeline-side manifest/companion fields |
| [RNA pipeline packaging](RNA_PIPELINE_SEQVIEWER_PACKAGING.md) | Requirements for the external RNA-seq 3rd-party pipeline | External coordination | Pipeline-side metadata/manifest fields |
| [External pipeline requirements](external_pipeline_requirements.md) | Figure-atlas external pipeline contract | Reference | Maintained with pipeline teams |
| [Figure-atlas handoff checklist](FIGURE_ATLAS_HANDOFF_CHECKLIST.md) | Bundle ingest/metadata/FigureSpec confirmation items | Review | Send with the sample ZIP |
| [fig-atlas reply 2026-10-24](FIGURE_ATLAS_REPLY_2026-10-24.md) | Second contract review: four exporter changes + remaining mappings | Review | Applied; 7/7 check |
| [cmg response 2026-10-24](FIGURE_ATLAS_RESPONSE_2026-10-24.md) | Changes applied + validation + 22-type mapping request | Draft | Send to fig-atlas |
| [fig-atlas reply 2026-11-09](FIGURE_ATLAS_REPLY_2026-11-09.md) | Four changes confirmed; 22-type mapping request | Review | Mapping table pending |
| [cmg response 2026-11-09](FIGURE_ATLAS_RESPONSE_2026-11-09.md) | Column-role table + 8 sample tables | Draft | Superseded by -2 |
| [Column-role table](FIG_ATLAS_COLUMN_ROLES.md) | 22 remaining types; final mapping + sample bundles | ✅ Implemented | 22/22 check |
| [fig-atlas reply 2026-11-09-2](FIGURE_ATLAS_REPLY_2026-11-09-2.md) | Final mapping for 22 types | Review | Implemented |
| [cmg response 2026-11-09-2](FIGURE_ATLAS_RESPONSE_2026-11-09-2.md) | 22 mappings + validation | Draft | Superseded by -3 |
| [fig-atlas reply 2026-11-09-3](FIGURE_ATLAS_REPLY_2026-11-09-3.md) | 22/22 verified; PCA and lint questions resolved | ✅ Accepted | Next: cmg-figure |
| [cmg response 2026-11-10](FIGURE_ATLAS_RESPONSE_2026-11-10.md) | Contract closure + reference-set freeze + cmg-figure next step | Draft | Send to fig-atlas |

## Recently retired

The following plans were completed/superseded and moved to
[archive/](archive/README.md) on 2026-10-23:

- ATAC-seq integration plan (phases 1–3D)
- Multi-Group Heatmap (v1.2.1)
- Header standardization (v1.2.0)
- Dataset Tree Panel (v1.2.1)
- Online GO/KEGG enrichment plan + implementation plan (v1.3.x)
- Figure bundle export + Figure quality P1 implementation
- Meta-analysis (M1–M5)
- Project save/load
- F1 help system overhaul
- Expression Distribution analysis-team request (pilot completed; v1.4.1)

See [archive/README.md](archive/README.md) for the full list and completion
versions.

## Backlog (not scheduled)

These are ideas from earlier planning notes; none are committed to a release.

- Dark mode and user-selectable color themes
- Filter presets and expanded recent-files list
- Plugin system for custom analysis modules
- Cloud storage / collaboration links
- R script integration
- GPU acceleration
- ChIP-seq / Hi-C / multi-omics network extensions

## Notes

- Planning docs are intentionally not part of the MkDocs user-help site.
- The user-facing F1 help source is `docs/user/help/*.md`.
- Pipeline schema references live in
  [`docs/developer/pipeline-integration.md`](../developer/pipeline-integration.md).
