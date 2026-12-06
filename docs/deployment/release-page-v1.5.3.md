## CMG-SeqViewer v1.5.3

CLI/MCP feature release: enrichment (paste/meta/prerank), Expression Summary
lookup, and local database access, now available in both CLI and MCP with
matching coverage — plus a packaging change that makes the CLI/MCP install
lighter.

### New: MCP enrichment and expression coverage

- `run_enrichment_paste` / `run_enrichment_meta` (+ GSEA `prerank`) — GO/KEGG
  enrichment from a pasted gene list or a meta-signature dataset, not just a
  loaded DE dataset.
- `search_genes` / `expression_lookup` — gene search and gene x cell-type
  values on Expression Summary datasets.

### New: MCP local database access (opt-in)

`list_database` / `describe_database` / `load_from_database` read the same
catalog the GUI's Database Browser shows. This is **not** workspace-scoped —
it's every project imported on that machine — so it needs a separate,
explicit `allow_database` policy flag (default off), distinct from the
workspace-root allowlist the rest of MCP uses.

### New: CLI parity

`cmg-seqviewer-cli enrichment` (dataset/paste/meta/prerank),
`expression search-genes|lookup`, and `datasets load` — same service layer
as the MCP tools above, so results match exactly.

### Changed: PyQt6 is now an optional extra, not a base dependency

```bash
pip install rna-seq-data-analyzer              # CLI only, no PyQt6
pip install "rna-seq-data-analyzer[mcp]"       # + MCP, still no PyQt6
pip install "rna-seq-data-analyzer[gui]"       # + the desktop GUI
```

If you relied on the base install also giving you the GUI, add `[gui]`.
Verified dynamically with PyQt6 import-blocked (not just inspected): the full
CLI command set and `MCPToolService` (incl. the new database tools) run with
no PyQt6 installed.

### Documentation

Multi-client MCP setup (Claude Desktop/Cursor/Claude Code/Codex/OpenCode/
Antigravity), plus worked examples with real tool-call transcripts and a
rendered-plot screenshot in the CLI/MCP help pages.

### Distribution

GUI installers remain **GUI-only** and are unaffected by the packaging
change above.

### Validation

- `474 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- New regression test pins PyQt6 out of `install_requires`

### Upgrade

Replace the v1.5.2 GUI installation with v1.5.3 — no data/project migration
needed. pip users: see the packaging change above if you expected the base
install to include the GUI.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.5.2...v1.5.3
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.5.3.md
