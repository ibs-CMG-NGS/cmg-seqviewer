# 3. Dataset Database

CMG-SeqViewer maintains a **built-in Parquet database** that stores frequently
 used datasets so you don't have to re-import Excel files every session.
 Datasets saved here load in milliseconds, are automatically registered
 when you drop files into the data folder, and can be merged from
 pipeline output folders with one click.

## 3.1 Opening the Database Browser

Go to **File → 📚 Database → Browse Pre-loaded Datasets...**
 (or press **Ctrl+B**).

![Database Browser](assets/03-database-browser@2x.png)

The browser shows all registered datasets with columns:

- **Alias** – friendly name you assigned

- **Type** – DE, GO/KEGG, Multi-Group, ATAC, Composition, or Expression Summary

- **Researcher / Condition / Organism** – metadata

- **Sig. Genes** – number of significant genes

- **Analysis Date / Import Date / Tags**

Click any column header to sort. Use the **Search** box and the
 **Type / Organism / Researcher / Cell Type** dropdowns to filter the list.
Click a dataset to see all its details on the right (Statistics, Experiment,
Collection, Notes).

## 3.2 Loading a Dataset from the Database

1. Open the Database Browser

2. Select one or more rows (Shift/Ctrl+click for multi-select, same as a
 normal table)

3. Click **📂 Load Selected Dataset(s)** — each selected dataset opens
 as a new tab immediately

## 3.3 Right-Click Context Menu

Right-click any row (selecting it first if it wasn't already selected) for a
 quick menu with the same actions as the buttons below:
 **📂 Load Selected Dataset(s)**, **✏️ Edit Metadata** / **Bulk Edit**,
 **📤 Export Selected**, **🗑️ Delete Selected**.
 On a saved meta-analysis result (type `meta_analysis`) the menu also has
 **🔁 Recompute from Recipe…** (Section 3.14).

## 3.4 Editing Metadata — Single vs. Bulk

4. **1 dataset selected:** the **✏️ Edit Metadata** button/menu item opens
 the single-dataset editor (alias, condition, cell type, organism, tissue,
 timepoint, contrast, project, experiment ID, genome build, samples, researcher, tags,
 notes — see 3.13 for contrast / project / experiment ID). **Samples** is the number of
 case and control samples; Meta-analysis uses it to weight studies by size (Section 11.7)

5. **2+ datasets selected:** the same button becomes
 **✏️ Bulk Edit (N)** and opens the **Bulk Edit** dialog:

 - Each field (Condition, Cell Type, Organism, Tissue, Timepoint, Project,
 Experiment ID, Genome Build, Samples (case / control), Researcher, Tags, Notes) has its own checkbox — only
 **checked** fields are overwritten on every selected dataset;
 unchecked fields are left untouched

 - **Alias** is excluded from bulk edit (must stay unique per dataset)

 - **Researcher** and **Tags** are list fields with a
 **Replace** / **Add** mode: *Replace* overwrites the
 existing list, *Add* appends the entered values to whatever
 each dataset already has

 - Click **💾 Apply to N Dataset(s)** to commit

6. **Command line:** `cmg-seqviewer-cli datasets edit` changes the same fields
 (see [Command Line Interface](19-command-line-interface.md))

## 3.5 Importing a New Dataset into the Database

Go to **File → 📚 Database → Import Current Dataset to Database...**
 (or press **Ctrl+I**):

1. Select an Excel (.xlsx / .xls) or CSV file

2. Map columns to standard names in the Column Mapper dialog

3. Fill in metadata (alias, organism, cell type, notes — optional)

4. Click **Import** — the file is converted to Parquet and registered

**Tip:** Once imported, the original Excel file is no longer needed.

**On a Meta-analysis sheet**, Ctrl+I saves that meta-analysis result together
with the settings that produced it (Section 3.14). On other cross-dataset
sheets (Compare, Linked, Modules) Ctrl+I does nothing but explain that the
sheet is not a dataset — switch to a dataset's sheet to import it.

## 3.6 Export All / Export Selected — Sharing Datasets

Use these to hand off part or all of your local database to a colleague
 (e.g. via a shared network drive or a synced cloud folder):

5. **📤 Export Selected** — exports only the checked/selected rows

6. **📤 Export All** — exports every dataset in the database (asks for
 confirmation first)

7. Both prompt for a destination folder, then write each dataset's
 `metadata.json` entry and its `.parquet` file
 there — i.e. the same folder layout **Import Folder** (below) expects

8. The recipient merges the exported folder back in with
 **📥 Import Folder** (see below) — duplicate `dataset_id`s
 are automatically skipped, so re-importing is always safe

## 3.7 Auto-Registration (Orphan Parquet Files)

If you copy `.parquet` files directly into the
 `datasets/` subfolder of the external data directory,
 click **🔄 Refresh** in the Database Browser.
 The app will:

9. Detect files that are not yet registered

10. Read their columns to auto-determine DE vs GO type

11. Register them with an automatically generated alias
 (derived from the filename)

12. Save the new entries to `metadata.json`

No manual editing of `metadata.json` is needed.

## 3.8 📥 Import Folder — Merging Pipeline Output

When your analysis pipeline produces a separate output folder
 (containing `metadata.json`, `seqviewer_manifest.json`, or a pipeline
 `manifest.json`, plus a `datasets/` folder)
 for each run, use **Import Folder** to merge everything in one step.

### How to use

1. Open the Database Browser
 (**File → Database → Browse Database**)

2. Click the **📥 Import Folder** button in the top toolbar

3. Select the pipeline output folder
 (the folder that contains the manifest and a `datasets/` sub-folder)

4. The app reads every dataset entry from the manifest
 (`seqviewer_manifest.json` / `metadata.json`, or the pipeline's
 `manifest.json`), copies the matching `.parquet` files into the app
 database, and registers them — **duplicate datasets are automatically
 skipped**

5. A summary dialog shows how many datasets were
 imported / skipped. It also tells you when imported datasets are missing the
 fields Meta-analysis uses (organism, contrast, Experiment ID) — the import
 is never blocked; fill them in with **🧪 Suggest Experiments...** (3.13)

The app keeps the Project, Researcher and Analysis Date written in the
manifest. When a dataset has none, the app takes them from the folder name if
it follows a pipeline run name:

- `YYYY-MM-initials-[organism-]type`, e.g. `2026-05-abc-mouse-rna` or
 `2026-07-abc-rna-human`
- the older `YYYY-initials-organism-type`, e.g. `2026-abc-mouse-rna`
- `GSE<number>-<description>-<species>` for public data

The folder name becomes the **Project**, the initials the **Researcher**, and
the year and month the **Analysis Date** (the 1st of that month). Public-data
folders give only the Project. Other folder names (such as `results`) are not
used.

### When there is no manifest

If the selected folder has no manifest, the app
 falls back to auto-detection: it scans all `.parquet` files,
 determines the type from columns (DE / GO / Multi-Group / Composition /
 ATAC), and registers them exactly like the **Refresh** button does.
 **Expression Summary** normally needs a manifest for full metadata, but a
 recognized companion set (`*_wide_mean` + `*_wide_pct` + `*_gene_index` +
 `*_cell_type_summary`) is also auto-detected on Refresh.

### Mixed bundles

A manifest may contain several dataset types. Supported types are imported;
unsupported types are skipped without rejecting the whole bundle. Composition
and Expression Summary are supported in the current version.

### Duplicate handling

6. Datasets with the same `dataset_id` or filename
 are **never overwritten**

7. Filename collisions receive a short UUID suffix
 (e.g. `ctrl_vs_trt_de_a1b2c3d4.parquet`)

Because existing datasets are never overwritten, Import Folder does not bring
in a newer version of a dataset you already have. For a dataset collection
(project folders with a `collection.json` index), use **📚 Sync Collection...**
instead (Section 3.15): it also replaces changed files and updates metadata.

## 3.9 merge_db.py — CLI Tool for Batch Merging

For server/scripted workflows, use the
 `merge_db.py` script at the project root:

```

# Merge one folder into the default app database
python merge_db.py path/to/pipeline_run/

# Merge multiple folders at once
python merge_db.py run1/ run2/ run3/

# Specify a custom target database directory
python merge_db.py run1/ --target D:/my_db/

# Preview without writing any files
python merge_db.py run1/ --dry-run
```

## 3.10 Pipeline Output Convention

For the smoothest workflow, have your R/Python pipeline write output in this
layout:

```
pipeline_run_2026-03-12/
├── seqviewer_manifest.json
└── datasets/
    ├── CtrlvsKO_de_xxxx.parquet
    └── CtrlvsKO_go_xxxx.parquet
```

`seqviewer_manifest.json` uses the same `datasets[]` shape as `metadata.json`
and adds support for Composition and Expression Summary. Expression Summary
companions (`pct`, `gene_index`, `cell_type_summary`) are referenced from
`expression_schema.companion_files` — see sections **20** and **21**.

The `metadata.json` format:

```json
{
  "version": "1.0",
  "datasets": [
    {
      "dataset_id": "...",
      "alias": "Ctrl vs KO — DE",
      "dataset_type": "differential_expression",
      "file_path": "CtrlvsKO_de_xxxx.parquet",
      "organism": "Mus musculus",
      "cell_type": "MEF",
      "project_name": "2026-ljh-mouse-rna",
      "experiment_id": "2026-ljh-mouse-rna",
      "contrast_case": "KO",
      "contrast_control": "Ctrl"
    }
  ]
}
```

## 3.11 Data Folder Location

Click **📂 Open Data Folder** in the Database Browser to open the external
data directory in your file explorer. The default path is:

- **Windows:** `%USERPROFILE%/CMG-SeqViewer/data/`
- **macOS / Linux:** `~/CMG-SeqViewer/data/`

Parquet files placed in the `datasets/` subfolder are picked up on the next
**Refresh**.

## 3.12 Deleting Datasets

Select one or more dataset rows → click **🗑️ Delete Selected** (confirmation
required) to remove them from the registry (the `.parquet` file is also
deleted).

See the Right-Click Context Menu and Editing Metadata sections above for
loading, editing (single/bulk), and exporting.

## 3.13 Projects and Experiments (for Meta-analysis)

Meta-analysis (Section 11.7) combines **experiments**. Results that share
samples — the "X vs Control" comparisons of one study, their GO results, and the
time-series / module result of the same samples — are one experiment. Three
fields record this:

| Field | Meaning | Example |
|---|---|---|
| **Project** | The study / pipeline run the result belongs to | `2026-05-abc-rna` |
| **Experiment ID** | Results with the same ID share samples. Usually the project name; split it when one project holds several experiments (RNA and ATAC, or two control groups) | `2026-05-abc-rna`, `2026-05-abc-rna/atac` |
| **Contrast** | Case and control labels of a comparison | `6H` vs `Ctrl` |

When the selected datasets carry Experiment IDs, the Meta-analysis dialog uses
them to tell experiments apart; without them it can only guess from dataset
names.

### Filling them in

- **🧪 Suggest Experiments...** (Database Browser, right panel): proposes the
 fields for the selected datasets (or all DE, GO/KEGG, ATAC and Multi-Group
 datasets when none is selected) in an editable table:
 - from the **Project** when set, split by assay (RNA / ATAC) and control label
 when a project mixes them;
 - otherwise from the **import batch** (same import day and organism), named
 after a project-like dataset name in that batch (e.g. a Multi-Group result
 `2026-05-abc-rna Multi-Group`) when there is one;
 - contrast and timepoint from the "X vs Control" name (`6H vs Ctrl` → case
 `6H`, control `Ctrl`, timepoint `6h`).

 Suggested values are shown in *italics*. Edit any cell, tick the rows to save,
 and click **Apply Ticked Rows**. Empty cells never overwrite existing values,
 and an existing Experiment ID is kept as it is.
- **Bulk Edit**: tick **Project** and type it — Experiment ID is filled with the
 same value (edit it if the project holds more than one experiment).
- **Command line**: `cmg-seqviewer-cli datasets annotate` (Section 19).

## 3.14 Saved Meta-analysis Results (Recompute from Recipe)

A *Meta-analysis: Genes* or *Meta-analysis: GO Terms* sheet (Section 11.7) can
be kept in the database like any dataset:

1. Open the sheet and press **Ctrl+I** (File → 📚 Database → Import Current
 Dataset to Database...).
2. Give it an alias (the sheet title is filled in) and click **Import**.

The database stores the table **and its recipe**: the meta-analysis settings
(thresholds, cross-species, which comparison represented each experiment), the
input datasets (their database IDs, names, the Experiment ID each had at the
time, and a record of each input's database file: its row count and checksum),
the app version and the date. Its type is shown as `meta_analysis`, and
**Sig. Genes** counts the rows with Stouffer FDR < 0.05.

- **Opening it again**: load it from the Database Browser. A GO Terms result
 opens as a GO term comparison table, so the GO comparison plots work as they
 did on the original sheet.
- **Recompute from Recipe…** (right-click the row): reloads the inputs from the
 database **by the same IDs**, runs the meta-analysis again with the stored
 settings and compares the new table with the stored one cell by cell. The
 message says **Identical** or lists what differs, and then why: *input files
 changed* (the file stored under an input's ID is no longer the one the result
 was made from; rows before → now are shown), or *the inputs did not cause the
 difference* (every input file is the same, so the app version — shown — or an
 updated library gave different numbers). Use it to check a result before you
 report it, or after updating the app.
- **What it does not check**: importing the same data again (Ctrl+I or Import
 Folder) creates a new database entry, or is skipped as a duplicate — it does
 not replace the input the result was made from. Recompute still reads the old
 entry (or reports it missing if you deleted it). To see the effect of new
 input data, run the meta-analysis again on the new datasets and save that.
- **Sync Collection** (Section 3.15) is different: it can replace the file of
 an input under the same ID. Recompute then reports *input files changed* for
 that input, and the sync preview names the saved results that use it before
 you apply.
- If an input's Experiment ID was changed after the result was saved, the
 recomputation uses the recorded one (so the experiment grouping is the same)
 and says so.
- **Inputs opened from files** (not from the database) are recorded by name
 only, so such a result cannot be recomputed. You are asked before saving —
 import the inputs to the database first to make the result reproducible.
- **Older app versions** still open the database normally and show a saved
 result as an `unknown`-type table. A copy of the recipe is kept inside the
 result file, so this version restores it even after an older version has
 rewritten the database's metadata file.
- Recompute only compares: the stored result is not changed.
- Command line: `meta genes|terms … --save-db <alias>` and
 `meta recompute <dataset_id>` (Section 19).

## 3.15 📚 Sync Collection — Keeping Up with a Dataset Collection

A **dataset collection** is a set of project folders, each one a folder that
Import Folder can read (Section 3.8), with a `collection.json` index that lists
every dataset with a checksum. Your lab may share one, for example in a shared
Drive folder, and announce each new release by email. **Sync Collection**
brings your database in step with it. It imports new datasets, replaces files
that changed, and updates metadata. It never deletes anything.

### Getting a copy

- Download the whole collection folder, or the project folders you need
 **together with `collection.json`**. Without `collection.json` the copy
 cannot be read.
- A large download may arrive as several zip files. Keep all of them. You do
 not need to unzip them.
- After the sync you can delete the download. The database keeps what it
 needs for the next sync.

### How to use

1. In the Database Browser, click **📚 Sync Collection...**
2. Click **Choose Folder...** (the downloaded or extracted folder) or
 **Choose Zip Files...** (select all the zip files at once).
3. Review the preview. Nothing has changed yet.
4. Untick any dataset you do not want, and decide each conflict (see below).
5. Click **Apply** and confirm.

The dialog remembers where you picked the copy last time. Each dataset's
details in the Database Browser show the collection release it came from
(**Collection** row).

### What the preview shows

![Sync Collection preview](assets/03-sync-collection@2x.png)

| Status | Meaning | Apply |
|---|---|---|
| New | Not in your database yet | Imports it |
| Content updated | The collection's file changed (rows and added or removed columns are shown) | Replaces the file and updates the metadata |
| Metadata updated | Only the metadata changed | Updates the metadata |
| Unchanged | Nothing changed | Nothing |
| Not in this copy | Listed in `collection.json`, but its project or file was not downloaded | Skips it |
| File not ready | The file's size or checksum differs from `collection.json` (download incomplete or damaged) | Skips it; download it again |
| Invalid | The project's manifest is missing or disagrees with `collection.json` | Skips it |
| Dropped from collection | You synced it before, but the collection no longer has it | Keeps it; shows the collection's reason |

Unchanged and not-in-copy datasets are hidden unless you tick **Show
unchanged and not-in-copy datasets**. A content update also names any saved
meta-analysis result (Section 3.14) that uses the dataset.

### Your edits and conflicts

The collection decides the experiment fields: type, alias, organism,
project, Experiment ID, contrast, condition, timepoint, cell type, tissue,
researcher, dates, genome build, source, accession, and sample and subject
IDs. If you edit one of them in the app, your value is kept as long as the
collection does not change that field. When both changed, the field is listed
under **Conflicts**. The collection's value is used unless you tick **Keep my
value**. To make a correction permanent, ask the collection's maintainer to
change it in the collection. Notes and tags are always yours. The collection
only adds tags it has not given before.

### Datasets you imported before the collection

A dataset you imported earlier, before the collection existed, has a different
ID from the one the collection gives it. The preview pairs it with its
collection dataset, so the dataset is not imported twice. A dataset is paired
when its file is identical, when the collection lists it as renamed, or when an
ID mapping file says so. Your collection's maintainer can give you a mapping
file. Load it with **ID mapping (optional): Choose CSV...**; it needs the
columns `dataset_id` and `collection_dataset_id`.

On **Apply**, a paired dataset moves to the collection's ID and is then
updated like any other. The old ID keeps working, so saved project files and
**Recompute from Recipe** still find the dataset. Before the first ID move,
the database's `metadata.json` is copied to its `backups` folder. When several
of your datasets match one collection dataset, none is moved: the dataset is
listed as new but not ticked, and a warning names the datasets.

### Other notes

- A copy older than the release you already synced is not applied, because it
 would undo newer changes. Tick **Apply even though this copy is older** to
 apply it anyway.
- The same sync runs from the command line: `datasets sync-collection`
 (Section 19).

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md) · [Cell-Type Composition](20-cell-type-composition.md) · [Expression Distribution](21-expression-distribution.md) · [Expression Summary](22-expression-summary.md)
