# CLAUDE.md

Project-specific instructions for Claude Code when working in this repository.

## Two directions every change must serve

CMG-SeqViewer has two goals. Check new features, import changes and metadata
fields against both.

1. **Generalization.** Anyone's RNA-seq / ATAC-seq results that match the
   import formats (`docs/developer/pipeline-integration.md` §1–9, or a file
   mapped with the Column Mapper) can be used, and once a dataset is in the app
   every feature works on it, however it came in.
   - Missing metadata warns and never blocks an import. The user can fill it
     in inside the app (Edit, Bulk Edit, Suggest Experiments).
   - Any field an analysis uses must be enterable in the app (and in the CLI
     where one exists). A manifest only pre-fills it. Don't build a feature
     that works only for data that arrived with a CMG manifest.
2. **CMG pipeline results come in more easily.** Results of the CMG pipelines
   arrive with `seqviewer_manifest.json` and follow the run-folder naming rule,
   so they import with their metadata already filled in. The delivery rules
   are `docs/developer/pipeline-integration.md` §10 and
   `scripts/check_manifest.py` (the pipelines run a copy of it).
   - CMG naming conventions (run folder names, file-name prefixes) are only
     fallbacks: they fill empty values, never override the manifest or the
     user, never touch datasets other than the ones being imported, and a
     name that doesn't follow the rule gives nothing.
   - When the accepted dataset types or required fields change, change
     `scripts/check_manifest.py` and §10 together
     (`test/test_check_manifest.py` compares the script's types with the app),
     and send the pipeline team the new copy.

Known gaps against direction 1 are listed in `docs/planning/README.md`
("Principles").

## In-app help (F1) must stay in sync with GUI changes

The F1 help dialog (`src/gui/help_dialog.py`) is the only documentation most
users (non-programmer researchers) ever see. Since the Markdown migration
(`docs/planning/HELP_SYSTEM_OVERHAUL_PLAN.md`), its content lives entirely in
`docs/user/help/NN-slug.md` — one file per numbered section, rendered at
runtime via `QTextBrowser.setMarkdown()`. The dialog builds its table of
contents by listing that directory (filename order) and reading each file's
first `# ` heading as the title; there is no separate TOC list to maintain
in Python anymore.

**Whenever you add or change a user-visible GUI feature** — a new menu
action, dialog, keyboard shortcut, or a meaningfully changed workflow in
`src/gui/*.py` — check whether a `docs/user/help/*.md` file needs a matching
update:
- New menu action / shortcut → add it to the relevant section's `.md` AND to
  the shortcut table in `22-tips-shortcuts.md`.
- New dialog / workflow → add or extend the relevant file, or add a new
  `NN-slug.md` (the existing numbering has gaps from past insertions — match
  that pattern rather than renumbering everything).
- Changed workflow (e.g. a dialog that used to act immediately now opens a
  settings step first) → update the existing prose, don't just append.
- New images referenced via `![...](assets/foo.png)` go in
  `docs/user/help/assets/`.

`docs/user/*.md` **outside** the `help/` subfolder (e.g.
`docs/user/igv-integration-guide.md`,
`docs/user/atac-rna-integration-analysis-guide.md`, `user-guide.md`) is a
**separate, independently-maintained set of docs** that is not loaded by the
app and has drifted out of sync before. Only `docs/user/help/*.md` is the
synced source — don't assume an edit there is covered by also editing (or
not editing) the broader `docs/user/*.md` set, or vice versa.

## Help docs are also published as a website

`docs/user/help/*.md` — the exact same files the F1 dialog renders — are
also built into a static site (`mkdocs.yml`) and deployed to GitHub Pages by
`.github/workflows/docs.yml` on every push to `master` that touches
`docs/user/help/**`. `mkdocs.yml` has no `nav:` on purpose: MkDocs falls
back to auto-generating navigation from the file listing sorted by filename,
using each page's first `# ` heading — the same rule `help_dialog.py` uses
for its TOC. This means editing/adding `docs/user/help/*.md` files updates
both surfaces automatically; don't add a `nav:` list or an `index.md` to
`docs/user/help/` to fix a site-navigation issue, since either would
desync it from the in-app TOC (the one exception — the generated site's
root-redirect `index.html` — is injected at deploy time by the workflow
itself, not committed to `docs/user/help/`).

Known gap: every help page's "See also" line links to `../user-guide.md`,
which is outside `docs/user/help/` (and thus outside the website's scope) —
that link renders fine in-app but 404s on the website.
`mkdocs.yml`'s `validation.links.not_found: ignore` exists specifically to
keep that known, intentional gap from failing `mkdocs build --strict` in CI;
don't tighten it without also resolving the underlying link.
