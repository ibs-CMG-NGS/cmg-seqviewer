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

## What the AI can do

- List loaded datasets and inspect schema, dtypes, counts, and metadata.
- Summarize a dataset and apply a filter to create a child dataset.
- Compare two or more DE datasets: overlap counts by default; gene lists need
  `aggregate`/`preview`, and a comparison table needs `preview`.
- Run GO/KEGG ORA on a DE dataset, a pasted gene list, or a loaded
  meta-signature dataset (and GSEA prerank on the meta-signature path); this
  needs `allow_network=true` and an `aggregate`/`preview` data policy.
- Render a plot to a file (only when images and writes are enabled).
- Export a table to CSV/TSV/XLSX/Parquet (only when writes are enabled).
- Search the in-app help and read a help section.
- Read the pipeline integration spec and short workflow notes.
- List, describe, and load datasets from your local database — only if you
  turn on `allow_database` (see "Local database" below; this one is
  different from the others).

The AI **cannot** read full tables through MCP, access files outside the
workspace (unless you opt into the local database), or control the GUI. For
full data, use the [command-line interface](19-command-line-interface.md) or
the app itself.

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

Analyst initials (`researcher`), free-text `notes`, and `project_name` are
hidden unless `data_policy` is `aggregate` or `preview`, same as everywhere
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
GUI's Volcano Plot dialog — the PNG below was produced this way:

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
`allow_images` is a separate opt-in. Plot artifacts also need `allow_write`;
table exports need `allow_write` as well. Comparison gene lists and enrichment
results are data values, so they require `data_policy=aggregate` or `preview`;
a comparison/enrichment table requires `preview`. Enrichment also needs
`allow_network=true` because even local runs may need annotation caches.
Local-database tools need the separate `allow_database` opt-in regardless of
`data_policy` (it controls whether the catalog is visible at all, not how
much of it); `researcher`/`notes`/`project_name` still follow the same
`aggregate`/`preview` rule as everything else once it's on.
The local audit log at `~/.cmg-seqviewer/mcp_audit.jsonl` records tool names,
handle hashes, policy, and response sizes — not row values or absolute paths.

## v1.2 limitations

- No GUI bridge or live GUI control.
- No in-app chat; use your own MCP client.
- The meta-signature enrichment path expects a dataset that already has
  meta-analysis columns (`meta_fdr_fisher`/`meta_pvalue_fisher`,
  `meta_log2fc_mean`, `symbol`), e.g. one exported from the GUI's
  Compare > Statistics Filtering. MCP does not compute the meta-analysis
  combination itself.
- `expression_lookup` only sees `pct_expressing`/`n_cells` if the handle came
  with companion data attached. Use `load_from_database` (needs
  `allow_database`) for full fidelity; a bare file loaded with `load_dataset`
  usually has no companions, so `expression_lookup` degrades to mean-only
  ranking in that case.

---
**See also**: [Command-Line Interface](19-command-line-interface.md) ·
[Export, Clipboard, and Bundle](10-export-clipboard.md) ·
[FAQ](24-faq.md) · [User Guide](../user-guide.md)
