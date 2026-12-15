# 24. FAQ

Scenario-based answers to the most common questions. Each answer links to the
section that explains the feature in depth.

## 24.1 Which engine should I use — online, local, offline, or auto?

**Auto** is the safe default: it uses Enrichr online when the network is
available and no custom background is set, and falls back to GOATOOLS local.
Choose **Online** for the widest database coverage (GO + KEGG), **Local /
Offline** when you want reproducible local statistics (or are behind a proxy /
no network), and **Offline** strictly when no network may be touched.
See **6. GO/KEGG Enrichment Analysis — Engine modes**.

## 24.2 Enrichment ran, but the dataset has no KEGG rows — is something wrong?

KEGG is analyzed **online only** in v1 (ADR-1 Option 1). In `Local`/`Offline`
mode the dialog shows "KEGG is inactive" and skips KEGG; run **Online** to
include KEGG. See **6. GO/KEGG Enrichment Analysis — Engine modes**.

## 24.3 Why are mouse GO results coming from the local engine even in Auto mode?

There is no mouse GO library on Enrichr (P0-7 finding), so mouse GO always runs
locally via GOATOOLS (taxid 10090). Mouse KEGG (`KEGG_2019_Mouse`) is available
online. See **6. GO/KEGG Enrichment Analysis — Mouse**.

## 24.4 Can I use my own background gene list?

Yes — load a background file in the analysis dialog. A custom background forces
the **local** engine (Enrichr does not support custom backgrounds;
ADR-2 2A). See **6. GO/KEGG Enrichment Analysis — Engine modes**.

## 24.5 What does "Done: N terms" mean, and where do the results go?

The dialog summarises the standardised result rows; the result is registered as
an `Enrichment: …` **GO_ANALYSIS dataset** and appears in the Dataset Tree with
the same standard columns (and order) as imported pipeline results. Open it with
the existing GO visualizations. See **6. GO/KEGG Enrichment Analysis** and
**5. GO/KEGG Analysis — Filtering GO/KEGG Results**.

## 24.6 The first run needs a download — can I work offline at all?

The first run downloads `go-basic.obo`, `gene2go`, `gene_info`, and GMT
snapshots into the AppData cache. Offline/uncached first run fails with a
"cache download" message; after any successful run the cache is reused
(sha256-verified, TTL auto-refresh, `HTTPS_PROXY` respected). See
**6. GO/KEGG Enrichment Analysis — Cache & reproducibility**.

## 24.7 My GO/KEGG terms aren't clustering — everything is a singleton?

Clustering uses the `_gene_set` column. If every row has an empty `_gene_set`
(the warning "all rows have empty _gene_set" in the log), the gene-list column
was not recognised. Imported/analyzed results normally carry `gene_symbols`, so
re-import or re-run through the standard path. See **5. GO/KEGG Analysis — GO
Term Clustering** and the **algorithm summary** there.

## 24.8 What is the difference between GSEA Lite and GSEA prerank?

**GSEA Lite (Wilcoxon)** is the built-in rank-based GSEA on predefined in-app
gene sets (Analysis menu). **GSEA prerank (gseapy)** is part of the GO/KEGG
enrichment pipeline — it runs `gseapy.prerank` with international gene sets
(GO/KEGG cached GMT) on a meta ranking. They are different features (A7
naming). See **8. Statistical Analysis — GSEA Lite** and **6. GO/KEGG
Enrichment Analysis — Meta-signature enrichment**.

## 24.9 Can I compare pipeline-imported GO results with in-app enrichment results?

Yes. Both go through the same standardisation (`term_id`, `description`,
`gene_set`, `fold_enrichment`, `_gene_set` with identical column order), so GO
Term Comparison and the visualization menus treat them identically. See
**7. GO Term Comparison**.

## 24.10 Will my enrichment results survive a project save/load?

The result table is saved like other GO_ANALYSIS datasets and opens again
with the project. The request that produced it (`enrichment_recipe`: genes,
libraries, engine, background) is kept only while the app is open — it is not
saved in the project or the database, and the result is not re-run when the
project opens. Export the table for long-term storage; the CLI's
`enrichment --json` output also records the request. See
**6. GO/KEGG Enrichment Analysis — Cache & reproducibility** and
**17. Project Save/Load**.

## 24.11 The in-app help — how is it maintained?

F1 opens the viewer that renders `docs/user/help/*.md` (one file per section,
English). Edit the markdown files directly; images live in
`docs/user/help/assets/`. The screenshots are drawn on synthetic demo data
by `scripts/make_screenshots.py` (run it on Linux or WSL after changing a
pictured window). An image named `name@2x.png` is shown at half its pixel
size, so it stays sharp on high-DPI screens. The long-form documentation is
`docs/user/user-guide.md`. See the **README/planning** docs for the overhaul
design (`docs/planning/archive/HELP_SYSTEM_OVERHAUL_PLAN.md`).

## 24.12 Can I run CMG-SeqViewer without opening the GUI — e.g. on a server?

Yes — the `cmg-seqviewer-cli` command loads, filters, and exports files
without ever creating a GUI/`QApplication`, so it runs headless on a server
or HPC node. It reuses the same loading/filtering logic as the desktop app,
and a YAML **recipe** file lets you replay a confirmed filtering procedure
across many files at once (`batch`). See **19. Command Line Interface**.

## 24.13 An "Unexpected error" dialog appeared — what now?

An action hit an error the app did not expect (a bug, or input it could not
handle). Instead of closing, the app shows this dialog and keeps running, so
your open datasets and sheets are still there:

- The action that failed may not have finished — check its result, and try it
  again or another way.
- If anything looks wrong afterwards, **save your project** (File → Save
  Project) and restart the app.
- The full error is written to the log file shown in the dialog (a `logs`
  folder, one file per session) and to the Log panel. **Show Details** shows the
  same text — select it and copy it (Ctrl+A, Ctrl+C) when you report the problem.

If the same error keeps happening (for example on every redraw), the dialog is
shown once and further repeats only go to the log.

## 24.14 Can I keep a meta-analysis result and check it later?

Yes. Press **Ctrl+I** on the *Meta-analysis* sheet to save it to the database
together with its settings and the database IDs of its inputs. Later,
right-click it in the Database Browser → **Recompute from Recipe…** runs it
again and tells you whether the new table is identical to the stored one
(Section 3.14). Inputs must come from the database for this to work — results
made from files opened directly are saved, but cannot be recomputed.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md)
