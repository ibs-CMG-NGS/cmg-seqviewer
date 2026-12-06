# CMG-SeqViewer v1.5.3 Release Notes

- **Release date**: 2026-12-05
- **Previous release**: [v1.5.2](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.5.2)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.2...v1.5.3
- **Branch**: `chore/release-v1.5.3` (from `master`)

## MCP: broader enrichment and expression coverage

GO/KEGG enrichment through MCP was previously dataset-source ORA only. It now
covers the same three sources the GUI's Enrichment Analysis dialog supports:

- `run_enrichment_paste` — ORA on a pasted gene list, no loaded dataset needed.
- `run_enrichment_meta` — ORA (or GSEA prerank with `prerank=true`) on a
  meta-signature handle (a dataset with `meta_fdr_fisher`/`meta_pvalue_fisher`,
  `meta_log2fc_mean`, `symbol` columns, e.g. one exported from the GUI's
  Compare > Statistics Filtering).

Expression Summary (gene x cell-type) datasets are also explorable headlessly
for the first time:

- `search_genes` — case-insensitive substring search over gene_id/gene_name.
- `expression_lookup` — mean_expression/pct_expressing/n_cells per cell type,
  ranked to the top N cell types by mean expression.

## MCP: local database access (new, opt-in)

Three new tools read the same local database the GUI's Database Browser
shows: `list_database`, `describe_database`, `load_from_database`. This is
gated by a new, separate policy flag, `allow_database` (default `false`),
**not** the workspace-root allowlist the rest of MCP uses — the local
database is a single catalog spanning every project a researcher has
imported on that machine, the same way the GUI's Database Browser always
shows everything regardless of which file is open, so it does not fit the
"one project folder" model the workspace allowlist enforces. Turning it on
means the AI can see the whole local catalog, not just the current project.

Within that, the existing exposure-tier rules still apply: `researcher`
(analyst initials), `notes`, and `project_name` require `aggregate`/`preview`;
the database's internal `file_path` (a bare filename, not a workspace path)
is never returned at any tier — this was caught and fixed after a
real-client (OpenCode) end-to-end test showed it leaking when the server's
working directory happened to coincide with the workspace root.

`load_from_database` also fixes a gap in `expression_lookup`: a dataset
loaded this way follows the GUI's manifest-aware import path, so companion
data (`pct_matrix`/`gene_index`/`cell_type_summary`) comes attached, unlike
`load_dataset` on a bare file.

See [AI Agent / MCP](../user/help/19a-ai-agent-mcp.md) for the full tool list,
exposure-level table, and worked examples with real tool-call transcripts.

## CLI: parity with the new MCP tools

The CLI gained three additions built on the same headless service layer as
the MCP tools above, so results match exactly:

- `cmg-seqviewer-cli enrichment` — `--mode dataset|paste|meta`, `--prerank`.
- `cmg-seqviewer-cli expression search-genes|lookup`.
- `cmg-seqviewer-cli datasets load <dataset_id> --out <file>` — exports a
  database entry so it can feed into `filter`/`plot`/`export`/`compare`/
  `enrichment`/`expression`.

## Multi-client MCP support

The MCP server was always a plain stdio server with no client-specific
behavior, but the docs only showed Claude Desktop/Cursor. They now cover
Claude Code, OpenAI Codex, OpenCode, and Google Antigravity, with config
examples for each client's shape (`mcpServers` JSON map / OpenCode's
`opencode.json` / Codex's TOML). OpenCode 1.19.5 was end-to-end verified
(tool discovery, load/describe/summarize, enrichment/expression/database
tools, policy gates) alongside the existing Claude Code verification; Codex
and Antigravity have config examples but no E2E pass yet.

## Packaging change: PyQt6 is no longer installed by default

**This changes what a plain `pip install rna-seq-data-analyzer` gives you.**

`setup.py`'s `install_requires` no longer includes PyQt6. CLI and MCP never
needed it — the service layer (`src/services/`) was already Qt-free by
design — so the base install is now headless, matching what CLI/MCP users
actually need:

```bash
pip install rna-seq-data-analyzer              # CLI only, no PyQt6
pip install "rna-seq-data-analyzer[mcp]"       # + MCP, still no PyQt6
pip install "rna-seq-data-analyzer[gui]"       # + the desktop GUI
pip install "rna-seq-data-analyzer[gui,mcp]"   # everything
```

This was verified dynamically, not just by inspecting imports: PyQt6 was
blocked at the import-hook level (any `import PyQt6*` raises) and the full
CLI command set (including `enrichment` against the real GOATOOLS/gseapy
engines) and `mcp_server.MCPToolService` (including the new database tools)
were run end-to-end with no PyQt6 installed. A regression test
(`test_pyqt6_is_gui_extra_not_base_dependency`) pins this going forward.

**If you relied on the base install also giving you the GUI** (e.g. a script
doing `pip install rna-seq-data-analyzer && rna-seq-analyzer`), add the
`[gui]` extra. Running the GUI entry point without PyQt6 installed now fails
fast with a clear message telling you to install `[gui]`, instead of a raw
traceback partway through startup.

GUI installers (the prebuilt Windows/macOS downloads) are unaffected — they
already bundled only the GUI and never included CLI/MCP.

## Documentation

- CLI and MCP help pages now include worked usage examples with real,
  reproducible output: an actual rendered volcano plot (produced via both
  the CLI and the MCP `plot` tool) and real tool-call transcripts captured
  from live OpenCode sessions, not hypothetical examples.

## Distribution

- GUI installers remain **GUI-only** (unchanged).
- CLI/MCP base install is now lighter (see packaging change above).

## Validation

- `474 passed, 4 deselected`.
- `mkdocs build --strict` succeeds.
- New: `test_pyqt6_is_gui_extra_not_base_dependency` (packaging), plus test
  coverage for every new CLI command and MCP tool added in this release.
- Dynamic (not just static) verification that PyQt6 is unreachable from the
  CLI/MCP import path.

## Upgrade notes

- If you install via pip for CLI/MCP use only: no action needed, the install
  just got lighter.
- If you install via pip and expect the GUI: add `[gui]` —
  `pip install "rna-seq-data-analyzer[gui]"`.
- GUI installer (Windows/macOS) users: no action needed.
- No dataset, project, or database migration is required.

## Assets

The tag-triggered GitHub Actions workflow builds and publishes:

- `CMG-SeqViewer-Windows.zip`
- `CMG-SeqViewer-macOS.dmg`
