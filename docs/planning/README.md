# Planning Documentation

> Plans were last checked as a whole against v1.4.1 (2026-10-23); the status of each row is current.
> Completed or superseded plans are retired to [archive/](archive/README.md).

## Principles

Every plan serves two directions (full text in [CLAUDE.md](../../CLAUDE.md)):

1. **Generalization.** Anyone's RNA-seq / ATAC-seq results in the import format
   can be used, and once imported every feature works on them, however they came in.
2. **CMG pipeline results come in more easily** — manifest, run-folder names and
   the delivery check ([pipeline-integration.md §10](../developer/pipeline-integration.md#10-cmg-파이프라인-납품-규약),
   `scripts/check_manifest.py`).

Known gaps against direction 1 (2026-12-13):

- `source`, `accession` and the sample / subject ID lists can only come in
  through a manifest; the app has no way to enter them yet. Add one before an
  analysis uses them (planned: a subject-overlap check across experiments).
- Experiment metadata (`experiment_id`, contrast) lives on database entries only.
  A dataset opened straight from a file counts as its own experiment in
  Meta-analysis, with name-based warnings only.
- Species: in-app GO/KEGG enrichment supports human and mouse; Meta-analysis maps
  mouse, rat, macaque and marmoset genes to human. Other species are not covered.

## Active plans

| Document | Description | Status | Remaining work |
|---|---|---|---|
| [Cross-dataset meta-analysis roadmap](META_ANALYSIS_ROADMAP.md) | Meta-analysis as the core direction: service extraction, CLI/MCP exposure, metadata, experiment-level statistics (within-experiment comparisons left to pipeline time-series/module results), linking meta with time-series/module results, gene atlas, pathway meta, group comparison | P0–P2 done (2026-12-09) | P3 metadata schema (`experiment_id`) → P4–P8 |
| Analysis depth (v1.8–v1.11) | RNA + ATAC integration and cross-study meta-analysis at the depth used in the field, reachable from the CLI and with visible availability of each analysis | v1.8.0: Available Analyses, CLI `integrate` / `datasets edit`, matching by gene ID, ATAC-seq CSV. For v1.9: meta-analysis statistics and the DA–DEG association test | TF integration (chromVAR, motif sites, RNA), then peak–gene linking by regulatory domains; data requests: [RNA](DATA_REQUEST_RNA_PIPELINE.md), [ATAC](DATA_REQUEST_ATAC_PIPELINE.md) |
| [Dataset collection sync](COLLECTION_SYNC_PLAN.md) | Keep the database in step with a local copy (folder or zip) of a dataset collection (the CMG lab collection first; the format is documented so anyone can build one): import new datasets, update changed files and metadata by fixed `dataset_id` + `sha256`, move existing entries to collection IDs (old IDs still resolve), so researchers share the same IDs | P1 done (2026-12-13): service + CLI `datasets sync-collection`; P2 done (2026-12-14): ID move, `--mapping`; P3 done (2026-12-14): Database Browser → Sync Collection; checked with a real copy; in v1.7.0 | P4 project info (optional) |
| [Analysis protocols (CLI first)](PROTOCOL_RECIPE_PLAN.md) | Multi-step analysis procedures (select → filter → enrichment → meta → link → export) written once as a YAML protocol and applied to other projects; a run record per execution for rerun checks. Restores the undocumented 2026-10 CLI plan (Phases 0–3) | Design draft (2026-12-12); implementation on hold until a real repeated procedure appears (§10.1) | That procedure defines P1 → P2–P5 |
| [MCP / AI Agent integration](MCP_AGENT_INTEGRATION_PLAN.md) | Headless CLI/MCP first; optional GUI bridge later | Phase 1 partial (services + CLI inspection/plot/export) | AnalysisService/datasets/compare, MCP server, privacy/audit; GUI live control is a non-goal |
| [Figure bundle handoff](FIGURE_QUALITY_REPRODUCIBILITY_PLAN.md) | Reproducible per-panel bundles for fig-atlas (contract) and cmg-figure (project layout) | P1 + P4 done; fig-atlas contract accepted (22/22); next cmg-figure real bundles | coverage complete; metadata contract + headless validation ([audit](FIGURE_BUNDLE_COVERAGE.md)) |
| [Expression Distribution](EXPRESSION_DISTRIBUTION_PLAN.md) | Per-sample pseudobulk/quantile violin-box view | **v1.4.1 released** | Phase 3 cell-level store, full-atlas lazy DuckDB query, full-atlas export scope |
| [ATAC pipeline packaging](ATAC_PIPELINE_SEQVIEWER_PACKAGING.md) | Requirements for the ATAC-seq pipeline (2026-10). Current delivery rules: [pipeline-integration.md §10](../developer/pipeline-integration.md#10-cmg-파이프라인-납품-규약) | Manifest rules not yet applied (planned to follow §10) | Apply §10 in the ATAC pipeline |
| [RNA pipeline packaging](RNA_PIPELINE_SEQVIEWER_PACKAGING.md) | Requirements for the RNA-seq pipeline (2026-10). Current delivery rules: [pipeline-integration.md §10](../developer/pipeline-integration.md#10-cmg-파이프라인-납품-규약) | §10 manifest applied (2026-12-12) | Backfill mapping for already-delivered runs (target list sent 2026-12-13) |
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
