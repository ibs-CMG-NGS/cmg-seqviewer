# 19. Command Line Interface

## 19.1 Overview

CMG-SeqViewer ships a command-line interface for scripted / headless use — no
display or `QApplication` is ever created, so it runs on a server or HPC node
with no GUI available. It reuses the same import/auto-detection layer as the
desktop app and the same `FilterEngine` as the Filter Panel, so a CLI filter
produces the same result as applying the equivalent filter in the GUI.

The CLI is for **confirmed, repeatable procedures** — exploring a dataset
interactively still belongs in the GUI. Once a procedure is settled, a
**recipe** file lets you replay it on one file (`run`) or apply it across many
files at once (`batch`).

> **Using an AI client?** Use the MCP server, not shell commands. AI clients
> (Claude Desktop, Cursor, etc.) should call MCP tools; the CLI is intended for
> humans, shell scripts, HPC, and CI. The two share services but do not expose
> the same feature set. See [AI Agent / MCP](19a-ai-agent-mcp.md).

Because manual column mapping requires a dialog, the CLI never prompts for it:
if a file's columns cannot be auto-detected, the command fails immediately with
a clear error (listing the required columns and what was actually found) instead
of opening a GUI dialog.

### Installation and invocation

```bash
pip install rna-seq-data-analyzer
cmg-seqviewer-cli --help
```

This is the **base install — no PyQt6**. The CLI has no GUI dependency at
all (verified: it runs correctly with PyQt6 import blocked entirely), so a
plain `pip install rna-seq-data-analyzer` is enough; you do not need the
`[gui]` extra just to use the CLI. See **README → Installation → Install
variants** for the GUI/MCP/dev extras.

From a source checkout, the equivalent is:

```bash
python src/cli.py --help
```

If you run the package as a module, make `src/` importable first:

```bash
PYTHONPATH=src python -m cli --help
```

### Subcommands

| Command | Purpose |
|---|---|
| `load` | Inspect a file's detected type, row count, columns, and validity |
| `filter` | Load + filter (statistical, gene list, keyword, or column subset) + export |
| `run` | Replay one recipe against its `input:` file |
| `batch` | Apply one recipe's filter/output settings across many files |
| `summary` | Print a JSON-safe dataset summary |
| `query` | Select columns/rows without filtering |
| `plot` | Render a registered plot type headlessly |
| `export` | Write the loaded table as CSV/TSV/XLSX/Parquet |
| `datasets` | List, describe, load, or edit datasets from the pre-loaded database; suggest experiment labels; sync a dataset collection |
| `compare` | Compare two or more DE datasets (common/unique genes) |
| `capabilities` | Which analyses the datasets allow, and what is missing for the others ([section 2a](02a-available-analyses.md)) |
| `meta` | Cross-dataset meta-analysis: `meta genes` (DE) and `meta terms` (GO/KEGG); `meta link` lines results up by gene; `meta recompute` re-checks a saved result |
| `integrate` | Join a DE and an ATAC-seq result by gene and sort genes into concordance categories |
| `enrichment` | GO/KEGG enrichment — dataset, pasted gene list, meta-signature (+GSEA prerank), or Multi-Group modules / significant genes |
| `modules` | Module list of a Multi-Group result (size, pattern, top genes) |
| `expression` | Expression Summary gene search and gene x cell-type lookup |
| `schema` | List plot types and help sections |
| `help` | Search or print the built-in F1 help |

### General conventions

- `--type` forces a dataset type instead of auto-detection. It accepts
  `atac`, `differential_expression`, `go_analysis`, `multi_group`,
  `composition`, `expression_summary`, `expression_distribution`, `chromvar`,
  `motif`, and `footprint`.
- `--out` writes a table/image to a file; without it, table commands print to
  stdout.
- `--json` (where available) prints machine-readable JSON for CI and scripts.
- `--verbose` prints a traceback on failure instead of only the one-line error.
- Exit code `0` means success; `1` means failure (see **19.6**).

## 19.2 `load` — inspect a file

Loads a file through the same auto-detection used by **File → Open Dataset**,
and reports what was detected — without writing anything. Useful to sanity-check
a file (or a column-mapping fix) before scripting around it.

```bash
cmg-seqviewer-cli load sample1_DE.xlsx
```

```
type: differential_expression
rows: 1523
columns: gene_id, log2fc, pvalue, adj_pvalue, baseMean
valid: True
```

`--type atac` forces ATAC-seq routing instead of auto-detection (for files whose
headers do not otherwise self-identify as ATAC-seq) — the same purpose as
**File → Open ATAC-seq Dataset...** in the GUI:

```bash
cmg-seqviewer-cli load weird_headers.parquet --type atac
cmg-seqviewer-cli load diffbind_report.csv --type atac
```

Use `--type` for any supported type when auto-detection is ambiguous:

```bash
cmg-seqviewer-cli load data.csv --type go_analysis
cmg-seqviewer-cli load data.parquet --type chromvar
```

### Machine-readable output (`--json`)

For scripted/CI validation, add `--json` to print the same verdict as a JSON
object instead of human-readable lines:

```bash
cmg-seqviewer-cli load sample1_DE.parquet --json
```

```json
{
  "dataset_type": "differential_expression",
  "rows": 1523,
  "columns": ["gene_id", "log2fc", "adj_pvalue", "baseMean"],
  "valid": true,
  "required_columns": ["gene_id", "log2fc", "adj_pvalue"],
  "missing_required_columns": [],
  "file": "sample1_DE.parquet"
}
```

`missing_required_columns` being empty and `valid` being `true` means the file
is safe to import into the database. Auto-detection works for `.xlsx`, `.csv`,
`.tsv`, and `.parquet` inputs.

## 19.3 `filter` — load + filter one file

Applies a one-off filter and writes (or prints) the result. The default mode is
`statistical`; the same command also supports gene-list, keyword, and
column-subset modes.

### Statistical mode (default)

Statistical flag names and defaults match the Filter Panel's Statistical tab:

```bash
cmg-seqviewer-cli filter sample1_DE.xlsx \
  --adj-pvalue-max 0.05 --log2fc-min 1.0 --regulation both \
  --out sample1_filtered.xlsx
```

For GO/KEGG results:

```bash
cmg-seqviewer-cli filter go_result.xlsx --type go_analysis \
  --fdr-max 0.05 --ontology BP --go-direction UP \
  --go-min-gene-count 3 --out go_filtered.csv
```

For ATAC-seq:

```bash
cmg-seqviewer-cli filter atac.parquet --type atac \
  --adj-pvalue-max 0.05 --log2fc-min 1.0 \
  --atac-annotation Promoter --atac-distance-max 1000 \
  --out atac_filtered.csv
```

For Multi-Group results:

```bash
cmg-seqviewer-cli filter multi_group.csv --type multi_group \
  --mg-padj-max 0.05 --mg-basemean-min 10 \
  --out multi_group_filtered.csv
```

### Gene-list mode

One gene symbol per line; input order is preserved in the output:

```bash
cmg-seqviewer-cli filter sample1_DE.xlsx --mode gene_list \
  --gene-list-file genes.txt --out gene_filtered.csv
```

For GO/KEGG data you can filter by term ID instead of gene symbol:

```bash
cmg-seqviewer-cli filter go_result.xlsx --type go_analysis --mode gene_list \
  --term-id GO:0006955 --term-id GO:0006954 --out terms.csv
```

`--gene-list-file` and `--term-id` are mutually exclusive.

### Keyword mode

Case-insensitive substring search. If `--search-column` is omitted, the CLI
chooses the identifier column automatically (GO/KEGG: description/term ID; other
types: symbol/gene ID):

```bash
cmg-seqviewer-cli filter sample1_DE.xlsx --mode keyword \
  --keyword hypoxia --search-column description --out keyword.csv
```

### Column-subset mode

Keeps only the requested columns (original column order is preserved; row count
is unchanged):

```bash
cmg-seqviewer-cli filter sample1_DE.xlsx --mode column_subset \
  --columns gene_id log2fc adj_pvalue --out subset.csv
```

`gene-list` and `column-subset` are accepted as aliases. Omit `--out` to print
the filtered table to stdout instead of writing a file. Output format is chosen
from the `--out` extension: `.xlsx`, `.csv`, `.tsv`, or `.parquet`. If a filter
matches no rows, the command still succeeds and writes an empty table; adjust
the thresholds if that was not intended.

### Filter flag reference

| Flag | Applies to | Meaning |
|---|---|---|
| `--type` | all | Force dataset type instead of auto-detecting |
| `--mode` | all | `statistical` (default), `gene_list`, `keyword`, `column_subset` |
| `--gene-list-file`, `--term-id` | gene_list | Gene symbols file or GO/KEGG term IDs |
| `--keyword`, `--search-column` | keyword | Substring and optional target column |
| `--columns` | column_subset | Columns to keep, in original order |
| `--adj-pvalue-max` | DE / ATAC | Filter Panel "Padj" |
| `--log2fc-min` | DE / ATAC | Filter Panel "log2FC" |
| `--regulation` | DE / ATAC | `up`, `down`, or `both` |
| `--fdr-max`, `--fold-enrichment-min`, `--go-min-gene-count`, `--ontology`, `--go-direction` | GO/KEGG | Advanced GO Filter |
| `--mg-padj-max`, `--mg-basemean-min` | Multi-Group | Multi-Group statistical filter |
| `--atac-annotation`, `--atac-distance-max`, `--atac-peak-width-min`/`--atac-peak-width-max` | ATAC-seq | ATAC-seq Filtering section |

## 19.4 Recipes — `run` and `batch`

A **recipe** is a YAML (or JSON) file that records an input file, a filter, and
an output — the same idea as `EnrichmentRequest.to_recipe_dict()` already used
for GO/KEGG enrichment cache reproducibility (see **6. GO/KEGG Enrichment
Analysis — Cache & reproducibility**), extended to the general load → filter →
export pipeline.

```yaml
# recipe.yaml
input: data/sample1_DE.xlsx
# type: atac              # optional — force dataset type, skips auto-detection
# name: MyDataset          # optional — dataset name (default: filename)
filter:
  mode: statistical         # statistical / gene_list / keyword / column_subset
  adj_pvalue_max: 0.05
  log2fc_min: 1.0
  regulation_direction: both
output:
  table: results/sample1_filtered.xlsx
```

Keys under `filter:` are the `FilterCriteria` field names — the same values the
`filter` flags above set. An unknown top-level key, an unknown `filter:` key, or
an invalid `mode` all fail immediately with the offending key named, rather than
being silently ignored.

Other recipe examples:

```yaml
# Gene list
filter:
  mode: gene_list
  gene_list: [G1, G2, G3]
```

```yaml
# Keyword
filter:
  mode: keyword
  search_keyword: hypoxia
  search_column: description
```

```yaml
# Column subset
filter:
  mode: column_subset
  subset_columns: [gene_id, log2fc, adj_pvalue]
```

**`run`** replays one recipe against its own `input:` file:

```bash
cmg-seqviewer-cli run recipe.yaml
```

**`batch`** applies one recipe's `filter:`/`output:` settings across many files
at once — write the recipe once a procedure is confirmed, then run it over an
entire dataset collection. The recipe's own `input:` is ignored in this mode;
files come from `--inputs` glob pattern(s) instead:

```bash
cmg-seqviewer-cli batch recipe.yaml \
  --inputs "data/*.xlsx" \
  --out-dir results/ \
  --manifest manifest.json
```

Each matched file is processed independently — one file's failure prints
`[FAIL] <file>: <error>` to stderr and does not stop the rest. A summary line
(`batch complete: N/M succeeded`) is printed at the end, and the process exits
with code `1` if any file failed. `--manifest` additionally writes a JSON array
with one entry per file (`input`, `status`, `dataset_type`, `rows_total`,
`rows_filtered`, `output`, or `error`) — a machine-readable record of what was
run, suitable for checking into a results folder alongside the filtered tables.

## 19.5 Headless inspection, comparison, and plotting

These commands use the shared `src/services/` layer, so they behave the same way
as the CLI filtering path and can be called by an AI client or a pipeline.

### `summary`

Prints a JSON-safe dataset summary. Text output shows the main fields; `--json`
returns the full summary:

```bash
cmg-seqviewer-cli summary data/DE.xlsx
cmg-seqviewer-cli summary data/DE.xlsx --json
```

### `query`

Selects columns and a row range without filtering. `--offset` is 0-based;
without `--out`, the result is printed to stdout:

```bash
cmg-seqviewer-cli query data/DE.xlsx \
  --columns gene_id log2fc adj_pvalue --limit 100 --offset 0 \
  --out preview.csv
```

### `plot`

Renders any registered plot type with the same renderers as the GUI. Run
`schema --json` to discover the current `plot_type` names:

```bash
cmg-seqviewer-cli schema --json
cmg-seqviewer-cli plot data/DE.xlsx --plot-type volcano \
  --params-json '{"log2fc_threshold": 1.0, "padj_threshold": 0.05}' \
  --out figures/volcano.png --dpi 300 --figsize 10x7
```

`--out` is required. The plot is rendered headlessly with matplotlib Agg; no
`QApplication` is created. Use `--figsize WIDTHxHEIGHT` and `--dpi` for output
size/resolution.

### `export`

Writes the loaded table as CSV/TSV/Excel/Parquet. The format defaults to the
`--out` extension; override it with `--format`:

```bash
cmg-seqviewer-cli export data/DE.xlsx --out exported/de.csv
cmg-seqviewer-cli export data/DE.xlsx --out exported/de.dat --format parquet
```

### `datasets`

Lists or describes datasets in the pre-loaded database. Use `--database-dir` to
point at a non-default database (useful for a project export or a CI fixture):

```bash
cmg-seqviewer-cli datasets list --json
cmg-seqviewer-cli datasets list --query hypoxia --type differential_expression
cmg-seqviewer-cli datasets list --organism "Homo sapiens" --tag pilot
cmg-seqviewer-cli datasets describe <dataset_id> --json
```

`datasets describe` loads the parquet to include its schema; add `--no-schema`
to read metadata only. `--query` searches alias, condition, notes, tags,
researcher and accession;
`--cell-type`, `--organism`, `--researcher`, and `--tag` add filters.

`datasets load` exports a database entry to a plain file so it can feed into
`filter`/`plot`/`export`/`compare`/`enrichment`/`expression`:

```bash
cmg-seqviewer-cli datasets load <dataset_id> --out de.parquet
cmg-seqviewer-cli filter de.parquet --adj-pvalue-max 0.05 --log2fc-min 1.0
```

`datasets annotate` proposes Project / Experiment ID / contrast / timepoint
for DE, GO/KEGG, ATAC and Multi-Group entries — the same suggestions as the
Database Browser's **🧪 Suggest Experiments...** (Section 3.13). It only prints
them unless you add `--apply`; empty values never overwrite existing ones:

```bash
cmg-seqviewer-cli datasets annotate                      # review all suggestions
cmg-seqviewer-cli datasets annotate --json
cmg-seqviewer-cli datasets annotate <id1> <id2> --project 2026-05-abc-rna --apply
cmg-seqviewer-cli datasets annotate <id> --experiment-id 2026-05-abc-rna/atac --apply
```

`--project` sets the project of the given entries and, unless
`--experiment-id` is also given, uses it as their Experiment ID.

`datasets edit` sets metadata fields, the same as the Database Browser's
**✏️ Edit Metadata** and **Bulk Edit** (Section 3.4). It prints every change as
old → new and saves only with `--apply`:

```bash
cmg-seqviewer-cli datasets edit <id> --organism mouse --genome-build mm10
cmg-seqviewer-cli datasets edit <id1> <id2> --contrast-case 6H --contrast-control Ctrl --apply
cmg-seqviewer-cli datasets edit <id1> <id2> --tags pilot --add --apply
cmg-seqviewer-cli datasets edit <id> --clear timepoint --apply
```

Fields: `--alias` (one dataset only), `--condition`, `--cell-type`,
`--organism`, `--tissue`, `--timepoint`, `--contrast-case`,
`--contrast-control`, `--project`, `--experiment-id`, `--genome-build`,
`--n-case`, `--n-control` (number of samples),
`--notes`, `--researcher`, `--tags`. Only the fields you give change, and an
empty value never overwrites an existing one; use `--clear FIELD` to empty a
field. `--researcher` and `--tags` take comma-separated values and replace the
list, or add to it with `--add`.

The exported file is a plain table — Expression Summary companion data
(`pct_matrix`/`gene_index`/`cell_type_summary`) does not travel with it, so
`expression lookup` on a file loaded this way degrades to mean-only ranking
the same way it would on any bare file (see `expression` below).

`datasets sync-collection` keeps the database in step with a dataset
collection, the same as the Database Browser's **📚 Sync Collection...**
(Section 3.15). A collection is a set of project folders (each one an Import
Folder folder, Section 3.8) with a `collection.json` index. Give it a local copy of the
collection: the downloaded folder, or the downloaded zip file. When a download
arrives as several zip files, give all of them at once. When you download only
some project folders from the web, select `collection.json` together with them.
Without `--apply` it only prints a preview:

```bash
cmg-seqviewer-cli datasets sync-collection ~/Downloads/collection.zip
cmg-seqviewer-cli datasets sync-collection part-001.zip part-002.zip --apply
cmg-seqviewer-cli datasets sync-collection ~/Downloads/collection --json
cmg-seqviewer-cli datasets sync-collection collection.zip --mapping id_mapping.csv
```

Each dataset gets one status. Lines marked `*` in the preview are what
`--apply` does:

| Status | Meaning | With `--apply` |
|---|---|---|
| new | Not in the database yet | Imported |
| content updated | The collection's file changed | File replaced, metadata updated |
| metadata updated | Only the metadata changed | Metadata updated |
| unchanged | Nothing changed | Nothing |
| not in this copy | Listed in `collection.json`, but its project or file was not downloaded | Skipped |
| file not ready | Size or checksum differs from `collection.json` (download incomplete or damaged) | Skipped |
| invalid | The project's manifest is missing or disagrees with `collection.json` | Skipped |
| dropped from collection | Synced before, no longer in the collection | Kept; only reported, with the reason the collection gives |

The collection decides the experiment fields (type, alias, organism, project,
Experiment ID, contrast, condition, timepoint, cell type, tissue, researcher,
dates, genome build, source, accession, sample and subject IDs). A value you
edited in the app is kept as long as the collection does not change that
field. When both changed, the preview lists the field as a conflict, and
`--apply` uses the collection's value. Notes and tags stay yours; the
collection only adds tags it has not given before.

Entries you imported before the collection carry other IDs. The preview pairs
each of them with its collection dataset, so it is not imported a second
time. An entry is paired by a mapping file (`--mapping`, a CSV with the
columns `dataset_id` and `collection_dataset_id`), by a rename the collection
lists, or by an identical file. `--apply` then moves the entry to the
collection's ID and updates it like any other entry. The old ID keeps working,
so saved project files and **Recompute from Recipe** still find the dataset.
Before the first ID move, `metadata.json` is copied to the `backups` folder of
the database. When several entries match one collection dataset, none is
moved: the dataset is listed as new but not marked `*`, and a warning names
the entries.

A content update names any saved meta-analysis result that uses the dataset
as an input; **Recompute from Recipe** will then report that input as changed.
A copy from an older release than the one already synced is not applied
(`--allow-older` applies it anyway). After a sync the downloaded copy can be
deleted. The database keeps what it needs for the next sync. If the app is
open while you sync, click **🔄 Refresh** in the Database Browser afterwards.

### `compare`

Compares two or more DE datasets using the same `StatisticalAnalyzer` as the
GUI. It reports common genes, per-dataset unique genes, and an optional
comparison table:

```bash
cmg-seqviewer-cli compare a_DE.csv b_DE.csv --json
cmg-seqviewer-cli compare a_DE.csv b_DE.csv --json --include-table
cmg-seqviewer-cli compare a_DE.csv b_DE.csv --out comparison.csv
```

`--gene-list` restricts the comparison to a text file of genes (one per line);
`--adj-pvalue-max` / `--log2fc-min` set the significance cutoffs.
`--include-table` includes the table in JSON (limited by `--table-limit`,
default 50); `--out` writes the full table and adds its path to JSON as
`artifact`.

### `integrate`

Joins an RNA-seq DE result with an ATAC-seq DA result by gene, as **Analysis →
Integrate RNA + ATAC…** does ([Section 14](14-multi-omics-integration.md)):

```bash
cmg-seqviewer-cli integrate --rna DE.csv --atac DA.parquet --out integrated.csv
cmg-seqviewer-cli integrate --rna DE.csv --atac DA.parquet \
    --method promoter-only --tss-window 3000 --out integrated.xlsx --json
cmg-seqviewer-cli integrate --rna-db-id <id1> --atac-db-id <id2> --out integrated.parquet

# plot the result
cmg-seqviewer-cli plot integrated.csv --plot-type quadrant --out quadrant.png
```

Add `--association` to test whether DEGs have a changed peak nearby more often than
chance, as **DA–DEG Association** does ([Section 14.8](14-multi-omics-integration.md)):

```bash
cmg-seqviewer-cli integrate --rna DE.csv --atac DA.parquet --association
cmg-seqviewer-cli integrate --rna DE.csv --atac DA.parquet \
    --association-out association.xlsx --association-plot association.png
```

`--association-out` (`.xlsx`, `.csv`, `.tsv`) and `--association-plot` save the numbers
and the figure; each also turns the test on. With `--json` the numbers are under
`association`.

Give each side as a file (`--rna`, `--atac`) or a database ID (`--rna-db-id`,
`--atac-db-id`). The cutoffs are `--rna-padj-max`, `--rna-log2fc-min`,
`--atac-padj-max` and `--atac-log2fc-min` (defaults 0.05 and 1.0). An `.xlsx`
output has one sheet per category, as **File → Export Multi-Omics Results…**;
other formats hold one table with all genes.

Read the warnings. If the promoter window cannot be applied (no
`distance_to_tss` values, or no peak inside the window), all peaks are linked
by nearest gene instead, and `method_used` in the JSON says so. If the two
results share no gene, the warning suggests why.

### `tf`

TF activity next to TF expression, as **Analysis → TF Activity × Expression…**
([Section 14b](14b-tf-activity-step-by-step.md)):

```bash
cmg-seqviewer-cli tf --rna DE.csv --chromvar diff_tf.csv --out tf.xlsx --plot tf.png
cmg-seqviewer-cli tf --rna DE.csv --motif-up up/knownResults.txt --motif-down down/knownResults.txt
# with target genes: which peak contains which motif (peak_id, motif_id; optional tf, score)
cmg-seqviewer-cli tf --rna DE.csv --chromvar diff_tf.csv --atac DA.parquet \
    --sites motif_sites.parquet --json
```

`--rna`, `--chromvar`, `--motif-up`, `--motif-down`, `--footprint` and `--atac` take a file or a
database ID. The cutoffs are `--rna-padj-max` (0.05), `--rna-log2fc-min` (0.5),
`--min-base-mean` (10), `--activity-padj-max` (0.05), `--atac-padj-max` (0.05),
`--atac-log2fc-min` (1) and `--site-top-percent` (10). Read the warnings: a chromVAR result of
few samples may only allow a ranking.

### `meta`

Cross-dataset meta-analysis — the same computation as the GUI's
**Analysis → Meta-analysis (across experiments)** — `meta genes` for the
*Genes* level and `meta terms` for *GO/KEGG terms*; see Section 11.7 for what to combine. Inputs are files,
database entries (`--db-id`, repeatable), or both — at least two in total.

```bash
# genes: Stouffer / Fisher / random-effects across DE datasets
cmg-seqviewer-cli meta genes a_DE.csv b_DE.csv c_DE.csv --out meta.csv
cmg-seqviewer-cli meta genes --db-id <id1> --db-id <id2> --cross-species --json

# terms: GO/KEGG result tables; without --term-ids, every term with
# FDR <= --term-fdr-max in at least one table is used (up to --max-terms)
cmg-seqviewer-cli meta terms go_a.csv go_b.csv --out meta_terms.csv
cmg-seqviewer-cli meta terms go_a.csv go_b.csv --term-ids GO:0006955 hsa04110
```

`meta genes` takes `--log2fc-min` / `--adj-pvalue-max` (which genes are listed:
those passing in any dataset; default 0 and 1, every gene), `--common-only`,
`--no-unique`, and `--cross-species` (mouse/rat/macaque/marmoset → human
orthologs). The meta statistics and their FDR always use every gene the inputs
measured, whatever the cutoffs; `meta terms` likewise uses every term of the
combined lists. Inputs that share a recorded Experiment ID
count as one experiment; `--representative` (a dataset name, input file or
`--db-id`, repeatable) picks which comparison represents it, default the first.
`meta terms` leaves GO lists that keep only significant terms out of the
combination unless `--include-truncated`.

The statistical options are those of the dialog ([Section 11.7](11-dataset-comparison.md)):

```bash
# 3 studies: REML with a modified Hartung-Knapp interval, plus the prediction interval
cmg-seqviewer-cli meta genes a.csv b.csv c.csv \
    --random-effects reml --ci hksj-mod --prediction-interval --out meta.csv
# weight Stouffer by sample size (counts from the database metadata, or --n)
cmg-seqviewer-cli meta genes --db-id <id1> --db-id <id2> --weight-by-n
cmg-seqviewer-cli meta genes a.csv b.csv --n a=20,20 --n b=3,3
```

`--random-effects` is `dl` (default) or `reml`; `--ci` is `wald` (default), `hksj` or
`hksj-mod`. `--weight-by-n` and `--n NAME=CASE,CONTROL` also work with `meta terms`.

Both commands print counts — the number of experiments, genes or terms with
meta statistics, how many pass **Stouffer FDR** ≤ `--fdr-max` (direction-aware)
split into concordant up / concordant down / discordant, the any-direction
Fisher count, and the random-effects count — plus the top `--top-n` names per
group. `--json` prints the same as a JSON
object; `--include-table` adds the first `--table-limit` rows; `--out` writes
the full table, which can go straight into `plot --plot-type meta_volcano` or
`enrichment --mode meta`.

Notices go to stderr. **Possible Shared Control** means inputs without an
Experiment ID look like comparisons against one control group; their combined
p-values are underestimated. **One Comparison per Experiment** lists which
comparison represented each shared experiment (Section 11.7).

`--save-db <alias>` also saves the result to the database with its recipe
(GUI: Ctrl+I on the sheet, Section 3.14); the new `dataset_id` is printed to
stderr and is `saved_dataset_id` in `--json` output. Only inputs given with
`--db-id` can be reloaded later — file inputs are warned about. `meta
recompute` runs a saved result again from its recipe and compares it with the
stored table:

```bash
cmg-seqviewer-cli meta genes --db-id <id1> --db-id <id2> --save-db "meta 2 studies"
cmg-seqviewer-cli meta recompute <saved_id>          # exit 0 identical, 1 differs
cmg-seqviewer-cli meta recompute <saved_id> --json --out recomputed.csv
```

It prints the recipe summary and **Identical** or what differs (row count,
missing columns, cells that differ per column), then why: an input's database
file changed since saving, or every input file is the same (so the app or a
library version gave different numbers). In `--json` output this is `cause`
(`null` when identical, `"inputs"`, `"calculation"`, or `"unknown"` for a recipe
without file records) and `input_changes` (per input: `status` `same` /
`changed` / `missing` / `unrecorded`, `rows_then`, `rows_now`). Exit code 2
means it could not be recomputed (an input is missing from the database, or the
dataset is not a saved meta-analysis result).

`meta link` is **Analysis → Link Results** (Section 11.8): it lines up a meta
table, Multi-Group results (time-series / LRT `padj`, module `cluster_id`) and
DE results by gene and keeps the genes that meet `--where`. Give each input a
label as `label=path` (or `--db-id label=<id>`); without one, labels are
`meta`, `ts`, `mod`, `within`, `de`.

```bash
cmg-seqviewer-cli meta link meta=results/meta.csv mod=exp1_modules.csv \
  ts=exp1_timeseries.csv \
  --where 'meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"' \
  --out results/linked.csv
```

It prints each input's label, kind and fields, `genes: N of M`, module counts,
and the first `--top-n` genes; `--json`, `--include-table` and `--out` work as
above. `--common-only` keeps genes present in every input, `--genes` /
`--gene-list` restrict to given genes. A condition that cannot be read (for
example an unknown column — the message lists the available ones) exits 2.

### `enrichment`

GO/KEGG enrichment from three sources, mirroring the MCP
`run_enrichment`/`run_enrichment_paste`/`run_enrichment_meta` tools and the
GUI's Enrichment Analysis dialog:

```bash
# dataset source (ORA on a DE file's significant genes)
cmg-seqviewer-cli enrichment de.xlsx --fc-min 1.0 --fdr-max 0.05 \
  --libraries BP KEGG --out results/go_terms.csv

# pasted gene list (no dataset needed)
cmg-seqviewer-cli enrichment --mode paste --gene-list-file genes.txt \
  --libraries BP --json --include-table

# meta-signature source (needs meta_fdr_stouffer — or meta_fdr_fisher in older
# tables — plus meta_log2fc_mean/symbol columns,
# e.g. exported from a GUI Meta-analysis: Genes sheet or `meta genes --out`)
cmg-seqviewer-cli enrichment meta_signature.csv --mode meta \
  --meta-cutoff 0.05 --out results/meta_go.csv

# only the genes whose meta effect goes up (or DOWN); TOTAL (default) = both
cmg-seqviewer-cli enrichment meta_signature.csv --mode meta \
  --meta-direction-required --direction UP --out results/meta_go_up.csv

# GSEA prerank instead of ORA on the same meta-signature source
cmg-seqviewer-cli enrichment meta_signature.csv --mode meta --prerank
```

Multi-Group results (Section 6.5): one enrichment per module, or of the
genes passing padj; the background is every gene of the input unless
`--engine-background` (or a `--background-file`) is given:

```bash
cmg-seqviewer-cli modules exp1_modules.csv            # module list
cmg-seqviewer-cli enrichment exp1_modules.csv --mode modules --libraries BP \
  --out results/module_go.csv                          # all modules but grey/0
cmg-seqviewer-cli enrichment exp1_modules.csv --mode modules --modules 2 5
cmg-seqviewer-cli enrichment exp1_timeseries.csv --mode significant --sig-max 0.01
cmg-seqviewer-cli enrichment --db-id <id> --mode modules --json
```

`--module-column` picks the module column when it is not detected
automatically. Each module's rows carry `module` and `gene_set` = `Module N`;
the text output lists, per module, its genes, terms and terms with FDR ≤ 0.05.

`--mode` selects the source (`dataset` default, `paste`, `meta`, `modules`,
`significant`); `file` is required for `dataset`/`meta` (and for
`modules`/`significant` unless `--db-id`) and omitted for `paste`. `--engine` is
`auto`/`online`/`local`/`offline` — use `offline` for a CI run with no
network, which routes to the local GOATOOLS/gseapy path and cached
annotations only. `--background-file` sets a custom background gene list
(forces the local engine). Without it, local GO uses every gene in the input
table for `dataset` mode, and all GO-annotated genes of the organism for
`paste`/`meta` mode. `--include-table` adds the result table to
JSON/text output (capped by `--table-limit`, default 50); `--out` writes the
full table to a file regardless of `--include-table`.

### `expression`

Gene search and gene x cell-type lookup on an Expression Summary (wide
gene x cell-type matrix) dataset, mirroring the MCP
`search_genes`/`expression_lookup` tools:

```bash
cmg-seqviewer-cli expression search-genes atlas.parquet --query nkx
cmg-seqviewer-cli expression lookup atlas.parquet \
  --genes Nkx2-4 Sim1 --top-n-cell-types 10 --json
```

`search-genes` is a case-insensitive substring match over `gene_id`/`gene_name`
(`--limit`, default 20). `lookup` returns one row per (gene, cell type) with
`mean_expression`/`pct_expressing`/`n_cells`, ranked to the top N cell types
by mean expression (`--top-n-cell-types 0` keeps all); `--min-pct-expressing`
and `--min-n-cells` mark low-confidence rows. Without companion data
(`pct_matrix`/`cell_type_summary` — only attached by the GUI's manifest-based
Import Folder, not a bare file) `pct_expressing`/`n_cells` stay empty and
ranking falls back to mean expression alone.

### `schema` and `help`

`schema` lists plot types and help sections; `help` searches or prints the
Markdown F1 help:

```bash
cmg-seqviewer-cli schema --json
cmg-seqviewer-cli help filter --json
cmg-seqviewer-cli help --section 01-getting-started
```

## 19.6 Exit codes and scripting

Every subcommand returns `0` on success and `1` on failure (an unrecognized
file, missing required columns, a bad recipe, or — for `batch` — at least one
file failing), so the CLI composes normally with shell `&&` / CI pipelines.
Pass `--verbose` to any subcommand for a full traceback instead of the one-line
`Error: ...` message on stderr.

Examples:

```bash
# Stop the shell pipeline if load fails
cmg-seqviewer-cli load data.csv --json > load.json

# Run a batch and keep the per-file manifest for CI
cmg-seqviewer-cli batch recipe.yaml --inputs "data/*.csv" \
  --out-dir results/ --manifest results/manifest.json
```

## 19.7 Common workflows

### DE: load → filter → volcano → export

```bash
cmg-seqviewer-cli load data/DE.xlsx
cmg-seqviewer-cli filter data/DE.xlsx \
  --adj-pvalue-max 0.05 --log2fc-min 1.0 --out results/DE_filtered.csv
cmg-seqviewer-cli plot results/DE_filtered.csv --plot-type volcano \
  --out results/volcano.png
cmg-seqviewer-cli export results/DE_filtered.csv --out results/DE_filtered.xlsx
```

`load` and `filter` each print one line; `plot` prints the file it wrote:

```
type: differential_expression
rows: 400
columns: gene_id, log2fc, pvalue, adj_pvalue, baseMean
valid: True
filtered: 66/400 rows
wrote: results/DE_filtered.csv
wrote: results/volcano.png
```

`results/volcano.png` (rendered here with
`--params-json '{"log2fc_threshold": 1.0, "padj_threshold": 0.05}'`):

![Volcano plot rendered by `cmg-seqviewer-cli plot`](assets/19-cli-volcano-example.png)

### Gene list → filtered table

```bash
cmg-seqviewer-cli filter data/DE.xlsx --mode gene_list \
  --gene-list-file genes.txt --out results/gene_list.csv
```

### GO/KEGG: filter terms → plot

```bash
cmg-seqviewer-cli filter data/GO.xlsx --type go_analysis \
  --fdr-max 0.05 --ontology BP --out results/GO_filtered.csv
cmg-seqviewer-cli plot results/GO_filtered.csv --plot-type go_dot \
  --out results/go_dot.png
```

### Many files with one recipe

```bash
cmg-seqviewer-cli batch recipe.yaml --inputs "data/*.xlsx" \
  --out-dir results/ --manifest results/manifest.json
```

### Compare two DE results

```bash
cmg-seqviewer-cli compare results/A_DE.csv results/B_DE.csv \
  --json --include-table --out results/comparison.csv
```

### Meta-analysis → volcano → enrichment

```bash
cmg-seqviewer-cli meta genes study1_DE.csv study2_DE.csv study3_DE.csv \
  --out results/meta.csv
cmg-seqviewer-cli plot results/meta.csv --plot-type meta_volcano \
  --out results/meta_volcano.png
cmg-seqviewer-cli enrichment results/meta.csv --mode meta --meta-cutoff 0.05 \
  --meta-direction-required --direction UP --out results/meta_go_up.csv
cmg-seqviewer-cli enrichment results/meta.csv --mode meta --meta-cutoff 0.05 \
  --meta-direction-required --direction DOWN --out results/meta_go_down.csv
```

### Meta-analysis next to a time course

```bash
cmg-seqviewer-cli meta genes study1_DE.csv study2_DE.csv study3_DE.csv \
  --out results/meta.csv
cmg-seqviewer-cli meta link meta=results/meta.csv ts=study1_timeseries.csv \
  --where 'meta.fdr < 0.05 and ts.padj < 0.05' --out results/linked.csv
```

## 19.8 Troubleshooting

- **`No module named ...`** — use the installed `cmg-seqviewer-cli`, or run
  from the repository with `python src/cli.py` / `PYTHONPATH=src python -m cli`.
- **`Required columns not found`** — run `load` first to inspect the detected
  columns, then use `--type` or fix the input column names.
- **`Unsupported plot_type`** — run `cmg-seqviewer-cli schema --json` to see the
  current plot types.
- **`No data matches` / empty output** — loosen the filter thresholds; an empty
  result is still a successful command.
- **One file failed in `batch`** — the rest still ran; read the `[FAIL]` line
  and the `--manifest` entry for that file.
- **Paths with spaces** — quote them in the shell:
  `cmg-seqviewer-cli load "data/my sample.xlsx"`.
- **GUI is unavailable** — that is expected; all commands above run headlessly.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [AI Agent / MCP](19a-ai-agent-mcp.md)
