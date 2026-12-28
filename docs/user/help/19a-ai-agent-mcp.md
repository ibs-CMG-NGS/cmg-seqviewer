# 19a. AI Agent / MCP (experimental)

CMG-SeqViewer can expose a **headless MCP server** so an AI client you already
use (Claude Desktop, Cursor, Claude Code, OpenAI Codex, OpenCode, Google
Antigravity, or any other MCP-compliant client) can inspect datasets, apply
filters, render plots, export tables, and read the built-in help. The server
speaks plain stdio MCP with no client-specific behavior, so it is not tied to
one vendor. The AI stays in your client; the app does not include a chat
assistant and the AI cannot click the GUI.

> **Privacy warning.** MCP tool results are sent to your AI client and may be
> logged, retained, or used by the model provider. A local server does **not**
> mean the data stays local. Do not enable MCP for identifiable human data
> without institutional IRB/DPIA review. The default is **schema only** (no row
> values); row preview, images, writes, and local-database access are opt-in.

## Which interface should I use?

| Interface | Best for | AI agent? |
|---|---|---|
| GUI | Interactive exploration, dialogs, project state, IGV, annotation | No |
| CLI | Shell scripts, HPC/CI, recipes, batch processing | Not the standard AI path |
| MCP | Any MCP-compliant client (Claude Desktop, Cursor, Claude Code, Codex, OpenCode, Antigravity, ...) | **Yes** |
| GUI bridge | Future: hand results to a running GUI | Future |

AI clients should call the **MCP server**, not shell out to `cmg-seqviewer-cli`.
CLI and MCP share the same `src/services/` layer and have grown close to the
same analysis coverage (enrichment, expression lookup, database load), but
they are not identical surfaces: CLI has `run`/`batch` recipes for scripted
reuse, while MCP adds resources/prompts, a session-scoped handle model, and
privacy policy gating that the CLI (full local access, for humans/CI) does
not need. The GUI remains the place for interactive work.

## Install

```bash
pip install "rna-seq-data-analyzer[mcp]"
cmg-seqviewer-mcp
```

The `mcp` SDK is an optional extra; the base package has no GUI dependency
either (PyQt6 is its own separate `[gui]` extra), so this install stays
lightweight — no Qt pulled in just to run the MCP server. See
**README → Installation → Install variants** for the full extras matrix.

In a development checkout use `pip install -e ".[mcp]"`.

## Configure a workspace

Create `.cmg-mcp-policy.json` in the project folder you want the AI to access.
Start from this safe default:

```json
{
  "data_policy": "schema_only",
  "allow_row_preview": false,
  "allow_images": false,
  "allow_write": false,
  "allow_network": false,
  "allow_database": false,
  "max_preview_rows": 20,
  "enabled": true
}
```

Point your MCP client at the server and set the workspace explicitly. Claude
Desktop, Cursor, Claude Code, and Antigravity all use an `mcpServers` JSON map:

```json
{
  "mcpServers": {
    "cmg-seqviewer": {
      "command": "cmg-seqviewer-mcp",
      "args": [],
      "env": {"CMG_MCP_WORKSPACE": "/path/to/project"}
    }
  }
}
```

OpenCode and Codex use a different config shape (JSON `mcp.servers` block and
TOML `[mcp_servers.*]` respectively) — see `docs/developer/mcp-integration.md`
in the source tree for the full examples. Whichever client you use, it just
needs to run the `cmg-seqviewer-mcp` command with `CMG_MCP_WORKSPACE` set;
nothing else changes.

`CMG_MCP_DISABLE=1` turns the server off. The optional
`CMG_MCP_POLICY` variable selects a different policy file.

## What you can ask

You don't call tools yourself — you ask in plain language and the AI picks
the tool. The tables below show typical requests, the tool the AI ends up
calling, and the policy setting it needs (see "Exposure levels" below).
"default" means it works with the safe `schema_only` starting policy.

**Explore**

| You can ask… | Tool | Needs |
|---|---|---|
| "Open de.csv in this folder and summarize it" | `load_dataset`, `describe_dataset`, `summarize_dataset` | default |
| "What HypoMap datasets are in my database?" | `list_database`, `describe_database`, `load_from_database` | `allow_database` |
| "Show me the first 20 rows" | `query_rows` (max 100 rows) | `preview` |
| "Find genes containing Nkx" | `search_genes` | default |
| "Which cell types express Agrp the most?" | `expression_lookup` | `aggregate` |
| "How do I set volcano plot thresholds?" | `get_help` (searches this help) | default |

**Analyze**

| You can ask… | Tool | Needs |
|---|---|---|
| "Filter to padj < 0.05 and \|log2FC\| > 1" (also gene list, keyword, or column subset) | `filter_dataset` | default |
| "How many genes do A and B share? List them" | `compare_datasets` | counts: default; gene list: `aggregate`; table: `preview` |
| "Run GO/KEGG on the UP genes" | `run_enrichment` | `allow_network` + `aggregate` |
| "Run GO on this gene list: …" | `run_enrichment_paste` | `allow_network` + `aggregate` |
| "Which genes change in the same direction in the mouse study and the human study?" | `meta_genes` (add `cross_species=true` for mouse/rat → human) | counts: default; gene names: `aggregate`; table: `preview` |
| "Which GO terms are consistently enriched across these three GO results?" | `meta_terms` (term IDs optional) | counts: default; term names: `aggregate`; table: `preview` |
| "Which genes are down across experiments and in module 3 of our time course?" | `meta_genes` → `link_results` (meta `result_handle` + Multi-Group handles, `where=...`) | counts: default; gene names: `aggregate`; table: `preview` |
| "Do the genes that change also have changed chromatin nearby, more than by chance?" | `integrate_rna_atac` (DE + ATAC-seq handles) | default |
| "Which transcription factors may drive this change?" | `tf_activity` (DE + chromVAR, motif or footprint handles) | counts: default; TF names: `aggregate` |
| "Run GSEA prerank on this meta-analysis result" | `run_enrichment_meta` | `allow_network` + `aggregate` |
| "List the modules of this co-expression result and their patterns" | `list_modules` | counts: default; sizes/patterns: `aggregate`; top genes: `preview` |
| "Which GO terms is each module enriched for?" (or: the genes changing over time) | `run_enrichment_modules` (`mode="modules"` or `"significant"`; background = the dataset's genes) | `allow_network` + `aggregate` |

**Visualize and save**

| You can ask… | Tool | Needs |
|---|---|---|
| "Draw a volcano plot and save it" — also heatmap, PCA, composition, expression dot, GO dot/bar, multi-group heatmap, gene expression bar | `plot` (same renderer as the GUI) | `allow_images` + `allow_write` |
| "Save the filtered result as xlsx" (CSV/TSV/XLSX/Parquet) | `export_table` | `allow_write` |
| "Run GO on the UP genes, then draw a GO dot plot and save the terms as xlsx" | `run_enrichment` → `plot` / `export_table` on its `result_handle` | as above for each step |
| "Compare A and B and save the comparison table" | `compare_datasets` → `export_table` on its `result_handle` | `allow_write` |
| "Meta-analyze these DE results, draw a meta volcano, and save the table as xlsx" | `meta_genes` → `plot` (`meta_volcano`) / `export_table` on its `result_handle` | `allow_images` + `allow_write` |

Plots are saved as files in your workspace folder, and the AI also gets a
small PNG preview back so it can look at what it drew — you can ask it to
describe the plot or adjust it ("the labels overlap, show only the top 10
terms"). Enrichment, comparison and meta-analysis results come back as a new
dataset (`result_handle`), so you can keep working on them: plot, filter, or export.

Meta-analysis responses always carry the number of datasets and experiments,
the counts behind the result (significance = direction-aware Stouffer FDR;
`significant_fisher` counts any-direction change), and caveats the AI should
repeat to you. Handles sharing a recorded Experiment ID count as one experiment
(`representatives` picks which handle represents it); `meta_terms` leaves
significant-only GO lists out unless `include_truncated=true`. If inputs
without an Experiment ID look like comparisons against one shared control, the response
also carries a **Possible Shared Control** warning — see Section 11.7 for why
that matters and what to use instead.

**To explore freely with your own data**, open up the policy file in the
project folder (`.cmg-mcp-policy.json`):

```json
{
  "data_policy": "preview",
  "allow_images": true,
  "allow_write": true,
  "allow_network": true,
  "allow_database": true,
  "max_preview_rows": 100
}
```

With this, result values are sent to your AI provider — check the privacy
warning at the top of this page first.

The AI **cannot** read full tables through MCP, access files outside the
workspace (unless you opt into the local database), import/edit/delete
database entries, or control the GUI. See "Feature boundary" below for the
full list. For full data, use the
[command-line interface](19-command-line-interface.md) or the app itself.

## Local database

`list_database`, `describe_database`, and `load_from_database` read the same
local database the Database Browser shows you in the GUI. This is **not**
limited to the current project folder — it is every dataset you have ever
imported into the app on this machine, the same catalog the Database Browser
always shows regardless of which file happens to be open. That's why it has
its own switch, `allow_database` (default off), instead of being covered by
pointing `CMG_MCP_WORKSPACE` at one project folder.

Turn it on only if you're comfortable with the AI seeing your whole catalog,
not just the current project:

```json
{"allow_database": true}
```

Analyst initials (`researcher`), free-text `notes`, `project_name`,
`experiment_id` (often a project name), the public-data `accession` and the
sample / subject ID lists (`samples_case`, `subjects_case`, … `samples`,
`subjects`) are hidden unless `data_policy` is `aggregate` or `preview`, same as everywhere
else in this server. `load_from_database` is also the way to get full
Expression Summary fidelity (`pct_expressing`/`n_cells` in
`expression_lookup`) — it follows the same manifest-aware import path the
Database Browser uses, so companion data comes along, unlike loading a bare
file with `load_dataset`.

## Worked examples

You talk to your AI client in plain language; it decides which MCP tools to
call. These are real sessions (OpenCode 1.19.5, `deepseek-v4.1-flash`,
captured 2026-12-04) — the prompt is what you'd type, the tool calls are what
the AI chose to run, and the reply is what it got back.

**"Load this DE table and summarize it."**

```
> load de.csv as a differential_expression dataset, describe it, and summarize it

⚙ load_dataset {"path":"de.csv","type_hint":"differential_expression"}
⚙ describe_dataset {"handle":"2d4c6603-..."}
⚙ summarize_dataset {"handle":"2d4c6603-..."}
```

```json
{
  "schema_version": "1.0",
  "data_policy": "aggregate",
  "handle": "2d4c6603-477e-4ee3-b828-e54a65b67538",
  "summary": {
    "row_count": 5,
    "total_genes": 5,
    "significant_genes": 3,
    "upregulated": 2,
    "downregulated": 1
  }
}
```

**"Which cell types express this gene the most?"** (on an Expression Summary
dataset — see [Expression Summary](22-expression-summary.md)):

```
> search_genes for "nkx", then expression_lookup for Nkx2-4 with top_n_cell_types=2

⚙ search_genes {"handle":"...","query":"nkx"}
⚙ expression_lookup {"handle":"...","genes":["Nkx2-4"],"top_n_cell_types":2}
```

| cell_type | mean_expression |
|---|---|
| C2_GABA-neuron | 5.5 |
| C3_Glut-neuron | 1.0 |

**"Render a volcano plot."** (needs `allow_images=true` and
`allow_write=true` in the policy file):

```
⚙ plot {"handle":"...","plot_type":"volcano","params":{"log2fc_threshold":1.0,"padj_threshold":0.05},"out_path":"volcano.png"}
```

This calls the exact same renderer as the CLI's `plot` subcommand and the
GUI's Volcano Plot dialog — the PNG below was produced this way. The tool
also returns a smaller PNG preview to the AI, so in the same chat you can
ask "how many UP and DOWN genes does the legend show?" (verified with a real
client: the model read the legend counts off the preview correctly). Add
`"return_image": false` to only save the file.

![Volcano plot rendered through the MCP `plot` tool](assets/19a-mcp-plot-example.png)

**"What's in my database, and can you load one?"** (needs `allow_database=true`;
real session, OpenCode 1.19.5, captured 2026-12-05):

```
> call list_database, then load_from_database on the dataset_id it returns

⚙ list_database {}
⚙ load_from_database {"dataset_id":"13179ee6-..."}
```

```json
{
  "dataset_id": "13179ee6-cb67-441b-abd4-166ccf515074",
  "alias": "Demo DE dataset",
  "dataset_type": "differential_expression",
  "row_count": 3,
  "significant_genes": 2
}
```

Loaded handle: `9fda006a-...` — 3 rows. From here it behaves like any other
handle (`query_rows`, `plot`, `filter_dataset`, ...).

## Feature boundary (v1.2)

Supported through MCP:

- Dataset load/inspect/summary/query preview (preview is opt-in)
- Filtering (statistical, gene list, keyword, column subset)
- Headless plot rendering and table export (opt-in)
- DE dataset comparison
- Cross-dataset meta-analysis: gene level (`meta_genes`) and GO/KEGG term
  level (`meta_terms`), with the same numbers as the GUI's **Analysis → Meta-analysis**
  and its statistical options (REML, Hartung–Knapp, prediction interval, weights by
  sample size)
- Result linking (`link_results`): a meta result next to Multi-Group
  (time-series / module) and DE results by gene, same as **Analysis → Link Results**
- RNA + ATAC integration with the DA–DEG association test (`integrate_rna_atac`), same as
  **Analysis → Integrate RNA + ATAC** and **DA–DEG Association**
- TF activity next to expression (`tf_activity`), same as **Analysis → TF Activity × Expression**
- Module list (`list_modules`) and per-module / padj-gene enrichment
  (`run_enrichment_modules`) of a Multi-Group result, same as the GUI's
  **Multi-Group: Modules** enrichment tab
- Saved meta-analysis results load like any database entry; at `schema_only`
  their recipe shows only counts (no input dataset names)
- GO/KEGG ORA from a DE dataset, a pasted gene list, or a meta-signature
  dataset; GSEA prerank on the meta-signature path (network opt-in)
- Gene search (always) and gene x cell-type expression values
  (`aggregate`/`preview` opt-in) on an Expression Summary dataset
- Local database list/describe/load (`allow_database` opt-in, not
  workspace-scoped — see "Local database" above)
- F1 help and schema/workflow resources

Not supported through MCP:

- Clicking or controlling the GUI; no GUI bridge yet
- Interactive column mapping
- Database import/edit/delete (list/describe/load only)
- Project save/load, tabs, pinned plots, session state
- IGV integration, gene annotation, multi-omics integration
- Expression Distribution (violin/box) dialog-specific workflows
- Full-table transfer (`L3`); use `export_table` or the CLI for local files

## Exposure levels

| Level | Meaning | Default |
|---|---|---|
| `schema_only` | column names, dtypes, counts, metadata | yes |
| `aggregate` | group counts/means/top-N aggregates | opt-in |
| `preview` | a small row preview (default 20, max 100) | opt-in |
| full table | not available through MCP | never |

Images can contain gene symbols, cell types, and condition names, so
`allow_images` is a separate opt-in — with it on, `plot` both saves the image
and sends a PNG preview to your AI client. Plot artifacts also need `allow_write`;
table exports need `allow_write` as well. Comparison gene lists and enrichment
results are data values, so they require `data_policy=aggregate` or `preview`;
a comparison/enrichment table requires `preview`. Meta-analysis follows the
same rule: counts at `schema_only`, gene/term names at `aggregate`, table rows
at `preview`. Enrichment also needs
`allow_network=true` because even local runs may need annotation caches.
Local-database tools need the separate `allow_database` opt-in regardless of
`data_policy` (it controls whether the catalog is visible at all, not how
much of it); `researcher`/`notes`/`project_name`/`experiment_id` still follow the same
`aggregate`/`preview` rule as everything else once it's on.
The local audit log at `~/.cmg-seqviewer/mcp_audit.jsonl` records tool names,
handle hashes, policy, and response sizes — not row values or absolute paths.

## v1.2 limitations

- No GUI bridge or live GUI control.
- No in-app chat; use your own MCP client.
- The meta-signature enrichment path expects a dataset with meta-analysis
  columns (`meta_fdr_stouffer`, or `meta_fdr_fisher` in older tables; `meta_log2fc_mean`,
  `symbol`) — the `result_handle` of `meta_genes`, or a table exported from
  a GUI *Meta-analysis: Genes* sheet or the CLI's `meta genes`.
- `expression_lookup` only sees `pct_expressing`/`n_cells` if the handle came
  with companion data attached. Use `load_from_database` (needs
  `allow_database`) for full fidelity; a bare file loaded with `load_dataset`
  usually has no companions, so `expression_lookup` degrades to mean-only
  ranking in that case.

---
**See also**: [Command-Line Interface](19-command-line-interface.md) ·
[Export, Clipboard, and Bundle](10-export-clipboard.md) ·
[FAQ](24-faq.md) · [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md)
