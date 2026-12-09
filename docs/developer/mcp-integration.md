# MCP Integration (v1)

> Status: v1.2 headless server implemented and Claude Code E2E verified
> (2026-11-15). Phase 1 services/CLI are shared; the optional GUI bridge is not
> v1.2. Read [MCP privacy](mcp-privacy.md) before enabling anything beyond
> `schema_only`.

## Install and run

`setup.py`'s `install_requires` is the headless core only — GUI (PyQt6) and
the MCP SDK are both independent `extras_require` on top of it, not the
other way around. This is intentional: CLI/MCP's service layer (`src/services/`)
has no Qt imports, so a plain base install already gives you `cmg-seqviewer-cli`
and almost all of `cmg-seqviewer-mcp` (everything except the `mcp` package
import itself) with zero Qt dependency — verified by blocking PyQt6 at the
import-hook level and running `cli.py`'s full command set plus
`MCPToolService` end-to-end with no PyQt6 installed (2026-12-05;
`test/test_version_consistency.py::test_pyqt6_is_gui_extra_not_base_dependency`
pins this as a regression test against PyQt6 leaking back into
`install_requires`).

```bash
# development checkout
pip install -e ".[mcp]"
cmg-seqviewer-mcp

# released wheel/sdist
pip install "rna-seq-data-analyzer[mcp]"
cmg-seqviewer-mcp

# GUI + MCP in the same environment
pip install -e ".[gui,mcp]"
```

The server uses **stdio only** and keeps dataset handles in memory for the
session. It does not open a port and does not call an LLM.

### Workspace and policy

```bash
export CMG_MCP_WORKSPACE=/path/to/project
export CMG_MCP_POLICY=/path/to/project/.cmg-mcp-policy.json   # optional
cmg-seqviewer-mcp
```

If `CMG_MCP_WORKSPACE` is unset, the process working directory is the workspace.
A `.cmg-mcp-policy.json` in the workspace is loaded automatically. Without one,
the server starts in `schema_only` mode.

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

- `data_policy`: `schema_only` (default), `aggregate`, or `preview`.
- `preview` implies `allow_row_preview=true`; setting `allow_row_preview=true`
  without `data_policy=preview` is a configuration error.
- `allow_images`, `allow_write`, `allow_network`, and `allow_database` are
  separate opt-ins.
- `allow_database` is different in kind from the others: it is not
  workspace-scoped. Turning it on exposes the **entire local database
  catalog on this machine** (every project previously imported via the GUI's
  Database Browser) to the AI client, not just files under
  `CMG_MCP_WORKSPACE`. See "Local database" below before enabling it.
- `max_preview_rows` is capped at 100.
- `CMG_MCP_DISABLE=1` is the kill switch; `enabled: false` also disables the
  server.

## Interface boundary (GUI / CLI / MCP)

| Capability | GUI | CLI | MCP |
|---|---|---|---|
| Interactive exploration, dialogs, column mapping | yes | no | no |
| Load / filter / headless plot / export | yes | yes | yes |
| Recipes and batch processing | no | yes | no |
| Database list/describe/load | yes | yes | `allow_database` opt-in |
| Database import/edit/delete | yes | no | no |
| DE comparison | yes | yes | yes |
| GO/KEGG ORA (dataset source) | yes | yes | yes |
| GO/KEGG paste/meta/prerank | yes | yes | yes |
| Expression Summary gene search/lookup | yes | yes | yes |
| Project save/load, tabs, pinned plots | yes | no | no |
| IGV, gene annotation, multi-omics | yes | no | no |
| GUI bridge / live GUI control | future | no | future |

MCP is the standard integration path for AI clients. The CLI is for humans,
shell scripts, HPC, and CI; it is not a superset of MCP, and MCP is not a
superset of the CLI. Both call the shared service layer.

## Local database

`list_database`/`describe_database`/`load_from_database` read the same local
database the GUI's Database Browser and `cmg-seqviewer-cli datasets` use
(`DatabaseService`/`DatabaseManager`, `src/utils/data_path_config.py`'s
per-OS app-data directory by default, or `CMG_MCP_DATABASE_DIR` to point at a
different one — e.g. a project export, matching the CLI's `--database-dir`).

This is deliberately **not** gated by the workspace-root allowlist that
`load_dataset`/`plot`/`export_table` use. The workspace allowlist exists to
stop path traversal outside a folder you pointed `CMG_MCP_WORKSPACE` at; the
local database is a different kind of thing — a single catalog the
researcher built up across possibly many unrelated projects on one machine,
the same way the GUI's Database Browser always shows everything regardless
of which file is currently open. Scoping it to the workspace would not match
how the GUI already works, and there is no reliable way to filter catalog
entries by "belongs to this workspace" since entries aren't tied to a
workspace path.

Given that, access is gated by a dedicated opt-in instead:
`allow_database` (default `false`) in the policy file, separate from
`data_policy`. Turning it on means **the AI can see the researcher's entire
local catalog**, not just the current project — this should be a deliberate
choice, documented the same way as `allow_network`/`allow_write`. Within
that, the usual exposure tiers still apply to individual fields: `researcher`
(analyst initials), `notes` (free text), and `project_name` require
`aggregate`/`preview`; the internal `file_path` (a bare filename inside the
database's own storage, not a workspace path) is never returned at any tier.

`load_from_database(dataset_id)` goes through the same import path
(`ExpressionSummaryLoader`/manifest-aware loaders) the GUI's Database Browser
uses, so — unlike `load_dataset(path)` on a bare file — it brings along
companion data (`pct_matrix`/`gene_index`/`cell_type_summary` for Expression
Summary) when the entry was originally imported with a manifest. This is the
practical way to get full-fidelity `expression_lookup` results through MCP.

## Client configuration

`cmg-seqviewer-mcp` is a plain stdio MCP server with no Claude-specific
behavior, so any MCP-compliant client can launch it. The command and the
`CMG_MCP_WORKSPACE` env var are the same everywhere; only the config file's
shape differs per client. Use an absolute path to the environment's
`cmg-seqviewer-mcp` if the client does not inherit your shell `PATH`, and
restart the client after changing the config.

**`mcpServers` JSON map** — Claude Desktop (`claude_desktop_config.json`),
Cursor (`mcp.json`), Claude Code (`.mcp.json` / `claude mcp add`), and Google
Antigravity (`mcp_config.json`) all use this shape:

```json
{
  "mcpServers": {
    "cmg-seqviewer": {
      "command": "cmg-seqviewer-mcp",
      "args": [],
      "env": {
        "CMG_MCP_WORKSPACE": "/path/to/project"
      }
    }
  }
}
```

**OpenCode** (`opencode.json`, project root or `~/.config/opencode/opencode.json`)
nests servers under `mcp.servers` and takes `command` as a single array
(executable + args combined):

```json
{
  "mcp": {
    "servers": {
      "cmg-seqviewer": {
        "type": "local",
        "command": ["cmg-seqviewer-mcp"],
        "environment": {"CMG_MCP_WORKSPACE": "/path/to/project"}
      }
    }
  }
}
```

**OpenAI Codex CLI** (`~/.codex/config.toml`, or `.codex/config.toml` for a
single trusted project) uses TOML, one `[mcp_servers.<name>]` table per
server:

```toml
[mcp_servers.cmg-seqviewer]
command = "cmg-seqviewer-mcp"
args = []
env = { CMG_MCP_WORKSPACE = "/path/to/project" }
```

Or via the CLI: `codex mcp add cmg-seqviewer -- cmg-seqviewer-mcp`, then set
`CMG_MCP_WORKSPACE` in the generated `env` table.

Each client's exact field names (`env` vs `environment`, `args` as a separate
list vs folded into `command`) can change between releases — check that
client's current MCP docs if a config stops connecting. Server-side
behavior (tools, resources, prompts, policy) is identical regardless of
which client calls it.

### Manual E2E smoke test (Claude Code)

Claude Code and OpenCode both have a manual E2E pass recorded below (OpenCode:
2026-12-04). The Codex/Antigravity configs above are believed compatible
because the server speaks plain stdio MCP with no client-specific extensions,
but they have not been independently smoke-tested the same way — treat them
as untested until someone runs the equivalent check with that client.

```bash
claude mcp add --scope local cmg-seqviewer-e2e \
  -e CMG_MCP_WORKSPACE=/absolute/project/path \
  -- /absolute/venv/bin/cmg-seqviewer-mcp
claude mcp get cmg-seqviewer-e2e          # expect Status: Connected
```

Then, after logging in (`/login` in Claude Code), ask it to call
`list_datasets`, `load_dataset`, `summarize_dataset`, and `compare_datasets`.
Verified with Claude Code 2.1.197 on 2026-11-15: list/load/summarize/compare/
help/filter/plot, plus the `NETWORK_DENIED` enrichment policy gate. Automated
tests use a Python MCP client.

### Manual E2E smoke test (OpenCode)

Write an `opencode.json` in the project (OpenCode does not need a separate
`add` step once this file exists):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "cmg-seqviewer": {
        "type": "local",
        "command": ["/absolute/venv/bin/cmg-seqviewer-mcp"],
        "environment": {"CMG_MCP_WORKSPACE": "/absolute/project/path"}
      }
    }
  }
}
```

```bash
opencode mcp list   # expect "cmg-seqviewer ... connected"
opencode run --agent build "List the MCP tools you have for cmg-seqviewer, \
  then load de.csv as a differential_expression dataset via the \
  cmg-seqviewer MCP server, describe it, and summarize it."
```

Verified with OpenCode 1.19.5 (`deepseek-v4.1-flash` model) on 2026-12-04:
tool discovery (all 16 tools, listed as `cmg-seqviewer_<tool>`),
load/describe/summarize, the `NETWORK_DENIED` policy gate on
`run_enrichment_paste`, and `search_genes`/`expression_lookup` on an
expression_summary handle (correct gene match and correct top-N cell-type
ranking by mean expression).

## Tools (v1.2)

| Tool | Purpose | Policy |
|---|---|---|
| `list_datasets` | List handles loaded in this session. | always |
| `load_dataset` | Load a workspace file; return handle, schema, counts. | always |
| `describe_dataset` | Type, rows, columns, dtypes, required columns, metadata. | always |
| `summarize_dataset` | JSON-safe dataset summary. | always |
| `filter_dataset` | Apply a filter; return a new child handle and counts. | always |
| `compare_datasets` | Compare >=2 DE handles; counts by default. Registers the comparison table as `result_handle` (type `unknown`). | always (gene lists: `aggregate`/`preview`; table: `preview`) |
| `run_enrichment` | GO/KEGG ORA on a DE handle. Registers the result as `result_handle` (type `go_analysis`). | `allow_network` + `aggregate`/`preview`; table: `preview` |
| `run_enrichment_paste` | GO/KEGG ORA on a pasted gene list (no handle needed). Returns `result_handle`. | `allow_network` + `aggregate`/`preview`; table: `preview` |
| `run_enrichment_meta` | GO/KEGG ORA or GSEA prerank on a meta-signature handle (needs `meta_fdr_fisher`/`meta_pvalue_fisher`, `meta_log2fc_mean`, `symbol` columns). Returns `result_handle`. | `allow_network` + `aggregate`/`preview`; table: `preview` |
| `search_genes` | Substring search over gene_id/gene_name on an `expression_summary` handle. | always |
| `expression_lookup` | Gene x cell-type mean_expression/pct_expressing/n_cells on an `expression_summary` handle, ranked to the top N cell types. | `aggregate`/`preview` |
| `query_rows` | Small row preview (default 20, max 100). | `preview` |
| `plot` | Render a registered plot type to a workspace file and return a PNG preview image (`return_image=false` to skip). | `allow_images` + `allow_write` |
| `export_table` | Export a handle to CSV/TSV/XLSX/Parquet. | `allow_write` |
| `close_dataset` | Release a handle. | always |
| `list_database` | List the local database catalog (all local projects, not workspace-scoped). | `allow_database`; `researcher`/`notes`/`project_name`: `aggregate`/`preview` |
| `describe_database` | Describe one database entry by `dataset_id`, with schema. | `allow_database`; same field gating as `list_database` |
| `load_from_database` | Load a database entry into a handle (brings companion data along). | `allow_database` |
| `get_help` | List/search F1 help or return one section as Markdown. | always |

`plot` needs both `allow_images` and `allow_write` because the image is an artifact.
The response is a text block (the usual JSON) plus an MCP `image` content block:
a 100 dpi PNG preview rendered from the same figure as the artifact (PNG even
when the artifact is SVG/PDF), so the AI can look at what it drew. It is sent
under the existing `allow_images` consent — the same reason that flag exists.
Registered with `structured_output=False` via `_image_tool`; the tool method
itself still returns a plain dict (with the base64 under `image_preview`) so it
stays testable without the SDK.

`run_enrichment*` and `compare_datasets` register their result as a new handle
(`result_handle`), mirroring how the GUI registers enrichment results
(`presenter.register_enrichment_result`: `go_analysis` + `enrichment_recipe`
metadata). Registering a handle exposes nothing by itself — `query_rows`,
`plot`, and `export_table` on it keep their own policy gates.
`plot_type` is validated by `plots.registry`; v1 supports all registered
headless renderers, including `volcano`, `heatmap`, `pca`, `composition`,
`expression_dot`, `go_dot`, `go_bar`, `multi_group_heatmap`, and
`gene_expression_bar`. Plot parameters use the same names as the CLI
`--params-json`.

Successful responses include `schema_version` and `data_policy`. Artifacts
return a **workspace-relative** path plus SHA-256; absolute paths and row values
are not returned by default. `compare_datasets` returns overlap counts only
unless gene lists (`aggregate`/`preview`) or a table (`preview`) are explicitly
requested.

## Resources and prompts

Resources:

- `help://index` — JSON list of F1 help sections.
- `help://section/{slug}` — one help section as Markdown.
- `schema://dataset/{dataset_type}` — required standard columns.
- `docs://pipeline-integration` — pipeline integration specification.
- `workflow://de-analysis`, `workflow://expression-summary`,
  `workflow://composition`, `workflow://compare-datasets`, `workflow://enrichment` — short workflow notes.

Prompts:

- `de-analysis`
- `expression-summary`
- `composition`
- `compare-datasets`
- `enrichment`

## Errors

Tool errors are structured and contain no data values:

```json
{"error_code": "ROW_PREVIEW_DENIED", "message": "...", "hint": "..."}
```

Common codes: `MCP_DISABLED`, `WRITE_DENIED`, `ROW_PREVIEW_DENIED`,
`IMAGES_DENIED`, `NETWORK_DENIED`, `ENRICHMENT_POLICY_DENIED`,
`PATH_OUTSIDE_WORKSPACE`, `UNKNOWN_HANDLE`, `BAD_TYPE`, `BAD_FILTER_MODE`,
`BAD_FILTER_KEY`, `FILTER_EMPTY`, `ENRICHMENT_NO_INPUT_GENES`, `INTERNAL_ERROR`.

## Audit log

The default audit log is `~/.cmg-seqviewer/mcp_audit.jsonl` (local JSONL). Each
line records timestamp, tool, a truncated dataset-handle hash, data policy, and
response size. It does **not** record row values, absolute paths, or user names.

## v1.2 limitations

- `compare_datasets` returns counts only by default; set `include_genes=true`
  with `aggregate`/`preview`, or `include_table=true` with `preview`.
- `run_enrichment_meta` expects a handle whose dataframe already has
  meta-analysis columns (`meta_fdr_fisher`/`meta_pvalue_fisher`,
  `meta_log2fc_mean`, `symbol`); MCP does not compute the meta combination.
- `aggregate` is accepted by policy, but `summarize_dataset` returns the
  metadata summary; grouped aggregate tools are future work.
- `expression_lookup`/`search_genes` only see companion data
  (`pct_matrix`/`gene_index`/`cell_type_summary`) if the handle came with it
  attached. `load_from_database(dataset_id)` (needs `allow_database`) brings
  companions along when the entry was originally imported with a manifest —
  this is the full-fidelity path. A plain `load_dataset(path)` call on a bare
  wide-matrix file does not attach companions, so `expression_lookup`
  degrades to mean-only ranking (constant placeholder `pct_display`, no
  `n_cells` threshold) in that case.
- No full-table transfer (`L3`); use `export_table` and a local file.
- No GUI bridge or live GUI control.
- No in-app chat assistant; the AI stays in the researcher's MCP client.

See [MCP privacy](mcp-privacy.md) and the
[planning document](../planning/MCP_AGENT_INTEGRATION_PLAN.md).
