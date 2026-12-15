# 6. GO/KEGG Enrichment Analysis

Extracts DEGs from a loaded DE dataset (or a pasted gene list, a
Meta-analysis: Genes sheet, or the modules of a Multi-Group result) and runs
on-the-fly GO (BP/CC/MF) and KEGG pathway enrichment.

1. Prepare a DE dataset (or the current Meta-analysis: Genes sheet), then select
 **Analysis → GO/KEGG Enrichment Analysis...**
2. Choose the input source tab (Current DE / Paste / Meta-analysis /
 Multi-Group), thresholds,
 species (Human/Mouse), libraries, and engine mode. The species follows the
 selected DE or Multi-Group dataset (its Organism, or else its Ensembl gene
 IDs); you can still change it
3. On completion an "Enrichment: …" Dataset is registered and can be reused in the
 existing Bar / Dot / Clustering / Network visualizations

![Enrichment Analysis dialog](assets/06-enrichment-dialog@2x.png)
*Enrichment Analysis dialog on the Current DE Dataset tab; Species follows the mouse dataset.*

## 6.1 End-to-end workflow example

A complete round trip from a DE result to a published dot plot. The names below
(`LPS 24h vs Ctrl`, a mouse dataset) are from the demo data in the screenshots;
use any DE dataset of your own. A worked example with the results explained is
[1a.2](01a-use-cases.md#1a2-what-do-my-de-genes-do-go-enrichment-in-the-app).

1. **Load the DE result** from the Database Browser (**Ctrl+B**) or with
 *File → Load Data...*.

2. **Open the analysis dialog.** `Analysis → GO/KEGG Enrichment Analysis...`
 (enabled whenever a DE dataset is present).

3. **Choose the source and thresholds** (Current DE tab):
 - DE Dataset: `LPS 24h vs Ctrl DE`
 - |log2FC| ≥ 1.0, adj_pvalue ≤ 0.05, Direction: **TOTAL only**
 - Species: Mouse (set from the dataset); Libraries: GO BP/CC/MF + KEGG

 The **Direction** dropdown has four choices: **TOTAL only** (all significant
 genes regardless of sign), **UP**, **DOWN**, or **UP + DOWN + TOTAL** (runs
 all three and merges them into a single dataset — use this to match the
 pipeline-import Excel format, which always has UP/DOWN/TOTAL sheets side by
 side). UP/DOWN/TOTAL-combined is only available for the Current DE Dataset
 source, since Paste/Comparison inputs are a flat gene list with no
 per-gene fold-change to split by direction.

4. **Engine mode — pick your context:**
 - **Auto** (recommended): online Enrichr when the network is available and no
 custom background is set; otherwise GOATOOLS local.
 - **Online**: Enrichr for GO + KEGG (enrichr fixed universe is the background).
 - **Local / Offline**: GOATOOLS with the full DE table as the population;
 KEGG is inactive offline (v1, ADR-1 Option 1).
 - A **custom background file** forces the local engine (ADR-2 2A).

5. **Run.** The progress bar advances through DEG extraction → mapping →
 enrichment → standardization. On success the dialog shows
 `Done: N terms (engine=...)` and registers **`Enrichment: LPS 24h vs Ctrl DE`**
 under *GO_ANALYSIS*.

6. **Visualize with the existing tools** (the new dataset feeds the same pipeline
 as imported GO/KEGG results — identical standard columns and order):
 - *Visualization → GO/KEGG Dot Plot* (or the other GO menus)
 - Terms carry a plain `gene_set` value of `UP` / `DOWN` / `TOTAL`, with the
 ontology in its own column: choose both in the Filter panel (**Gene Set**,
 **Ontology**). Pipeline-imported results keep their sheet names as the gene
 set (`UP_BP`, `KEGG_DOWN` …), so there the Gene Set alone picks one sheet.

7. **Export** the result tab (Excel/CSV/Parquet) — the exported file includes the
 standard contract columns plus `_gene_set`.

> **Interpretation note**: online (Enrichr), local (GOATOOLS), and prerank engines
> use different statistical methods and backgrounds — numbers differ across modes
> by design; compare trends, not absolute p-values (engine-difference caveat, plan P3-4).

## 6.2 Meta-signature enrichment (Meta-analysis: Genes)

1. Run *Analysis → Meta-analysis (across experiments)* with 2+ DE datasets;
 open the **Meta-analysis: Genes** tab (Section 11.7).
2. Open the enrichment dialog and switch to the **Meta-analysis: Genes** tab.
3. Set the meta FDR cutoff (default 0.05) — applied to `meta_fdr_stouffer`
 (direction-aware; sheets saved before it existed use `meta_fdr_fisher`);
 optionally require `meta_direction` concordant rows.
4. Choose the **Direction**, by the sign of the meta effect
 (`meta_log2fc_mean`): **UP + DOWN + TOTAL** (the default) runs the up genes,
 the down genes and both together into one result, with Gene Set `UP`,
 `DOWN` and `TOTAL`, like a pipeline GO result. Filter on Gene Set to see
 which terms go up and which go down; a response of the down genes can be
 lost among the up genes in `TOTAL`. **UP**, **DOWN** or **TOTAL only** runs
 one list.
5. Choose the analysis method:
 - **ORA (over-representation)** — meta-DEG → Enrichr/GOATOOLS ORA.
 - **GSEA prerank (gseapy, international gene sets)** — meta ranking
 (`meta_z` or `−log10(Stouffer p) × sign(effect)`) → `gseapy.prerank` against cached
 GMT snapshots (works offline). Results preserve **NES / FWER** columns.
 Prerank ranks the signed list as a whole, so Direction is not used.
6. The result registers as usual; metadata records `meta_combined_datasets` and
 `gsea_method`.

A worked example across three studies and two species is
[1a.3](01a-use-cases.md#1a3-which-changes-hold-across-studies-and-species-meta-analysis).

> **Name distinction (A7)**: *GSEA Lite (Wilcoxon)* in the Analysis menu is the
> built-in rank-based GSEA on predefined in-app gene sets; *GSEA prerank (gseapy)*
> above is the GO/KEGG enrichment pipeline's prerank path with international
> gene sets (GO/KEGG) and is a separate feature.

**From a Linked sheet.** With a *Linked: …* sheet (Analysis → Link Results,
Section 11.8) open, the enrichment dialog starts on the **Paste Gene List** tab
with that sheet's genes filled in.

## 6.3 Engine modes (summary)

- **Online (Enrichr)**: fastest, database-rich; sends only the DEG symbols; no
 custom background (2A forces local).
- **Local (GOATOOLS)**: full offline-capable GO; recommended for mouse (no online
 mouse GO library). Population (background) = the custom background file if set,
 else every gene in the DE table (dataset source), else — for a pasted gene list
 or a meta-signature — all GO-annotated genes of the organism (a warning notes
 this; load a background file to restrict it to the genes your experiment tested).
- **Offline**: no network; requires the cache (obo/gene2go) from any previous run;
 KEGG inactive.
- **Auto**: online when possible without a custom background, else local.
- **Background file**: custom gene list as population → local engine only.

## 6.4 Cache & reproducibility

- First run downloads `go-basic.obo`, `gene2go`, `gene_info`, and GMT snapshots into
 the AppData cache (`HTTPS_PROXY` respected, sha256-verified, TTL auto-refresh).
- While the app is open, every result's metadata keeps an `enrichment_recipe`
 (the serialized request: genes, libraries, engine, background); the CLI's
 `enrichment --json` output includes it too. It is **not** kept when the result
 is saved to the database or a project, and there is no re-run from it —
 export the table (and the CLI JSON if you need the request) for long-term
 storage.

**Annotation snapshot pinning (reproducibility)** — GO p-values depend on the
date of the `gene2go`/GMT annotation snapshot, so results shift when the cache
auto-refreshes (validated: pipeline vs current snapshot differ in term sizes M
and hit counts k, which shifts significance). For reproducible or
pipeline-comparable runs:

- Pin the snapshot: `CacheManager(..., pin_snapshots=True)` — an existing cached
  file is then never TTL-refreshed; the same sha256 snapshot is reused. Delete
  the cache file to refresh explicitly.
- Every result records the used snapshots under metadata `annotation_snapshots`
  ({kind: file, sha256, fetched_at, source}).
- To match an older pipeline exactly, pin the same annotation version it used
  (same-source `gene2go` date or the pipeline GMT snapshot).

**Statistic (one-sided vs two-sided)** — Local GOATOOLS uses **two-sided** Fisher
by default (more conservative). The pipeline/clusterProfiler convention is
**one-sided (enrichment)** Fisher; on identical annotation counts the two agree
(ρ=1.000). To match pipeline p-values, enable **“One-sided Fisher (enrichment,
matches pipeline statistics — local GO)”** in the analysis dialog
(`enrich_ora(..., one_sided=True)`). The used statistic is recorded in metadata
`stat_test` (`fisher_one_sided` / `fisher_two_sided`).

## 6.5 Module and time-series enrichment (Multi-Group: Modules)

For a **Multi-Group** result from a co-expression, clustering or time-series
pipeline — a table with a module / cluster column (`cluster_id`, `module`,
`module_id`, `moduleColor` …) and/or a `padj` column (LRT, maSigPro).

1. Open the Multi-Group dataset and select **Analysis → GO/KEGG Enrichment
 Analysis...**. The dialog starts on the **Multi-Group: Modules** tab.
2. Choose the input:
 - **Each module** — one enrichment per ticked module. The table lists each
 module's size, its **pattern** (the sample group where the module's genes
 are, on average, highest and lowest) and the genes that follow that pattern
 most closely. The unassigned module (`grey` / `0`) and modules with fewer
 than 5 genes start unticked.
 - **Significant genes** — the genes with `padj` (or `p_value` when there is
 no padj) at or below the cutoff, e.g. the genes that change over time.
3. **Background**: *All genes in this dataset* (default) tests each module
 against the other genes of the same analysis — the right comparison for "what
 is special about this module". It uses the local GO engine (GOATOOLS), so
 KEGG (online only) is skipped. Choose *As in Common Options* to use a
 background file or the engine's default instead.
![Multi-Group: Modules tab](assets/06-multi-group-tab@2x.png)
*Multi-Group: Modules tab — one enrichment per ticked module, background = all
genes of the dataset (synthetic example).*

4. **Run Analysis**. One result is registered, **Module Enrichment: …** (or
 **Significant Enrichment: …**): each module's terms carry `module` and
 `gene_set` = `Module N`. Use the Filter panel's **Gene Set** list to look at
 one module, then the usual Dot / Bar / Network plots.

Terms that a module has *fewer* of than the background (fold enrichment ≤ 1)
are left out: a module is described by what it is enriched for. The summary
line reports, per module, how many terms pass FDR ≤ 0.05, and any module that
was skipped.

**Open Module List as Sheet** opens the module table (size, pattern, top
genes, mean z-score per sample group, median padj) as a *Modules: …* sheet you
can sort, export or save with the project. The pattern is computed from the
sample columns (log2(count+1), then a z-score per gene, averaged within each
sample group); a dataset without sample columns lists sizes only.

Command line: `modules` and `enrichment --mode modules|significant`
(Section 19); MCP: `list_modules`, `run_enrichment_modules` (Section 19a).

A worked example on a time course is
[1a.4](01a-use-cases.md#1a4-what-does-each-time-course-module-do-module-enrichment).

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)
