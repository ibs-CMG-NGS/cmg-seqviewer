# CMG-SeqViewer v1.7.0 Release Notes

- **Release date**: 2026-12-14
- **Previous release**: [v1.6.0](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.6.0)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.6.0...v1.7.0
- **Branch**: `release/v1.7.0` (from `master`)

This release adds **collection sync**. A dataset collection is a set of
project folders, each one an Import Folder folder, with a `collection.json`
index that gives every dataset a fixed ID and a checksum. A lab can share one,
for example in a shared Drive folder, and publish new releases of it. Sync
brings your database in step with a downloaded copy in one step: it imports
new datasets, replaces changed files and updates metadata. Researchers who sync
from the same collection have the same dataset IDs.

## Sync Collection

Database Browser → **📚 Sync Collection...** (help 3.15), or the CLI
`datasets sync-collection` (help 19).

- **The copy**: the downloaded folder, or its zip files. A large download that
  arrives as several zip files is selected all at once, and there is no need to
  unzip. A copy without `collection.json` is refused, with a hint to download
  it together with the project folders. The app reads only this local copy; it
  does not connect to Drive.
- **Preview first**: each dataset is listed as *New*, *Content updated* (rows
  and added or removed columns shown), *Metadata updated*, *Unchanged*, *Not in
  this copy* (a partial download), *File not ready* (size or checksum differs
  from `collection.json`), *Invalid* (manifest missing or disagrees with the
  index) or *Dropped from collection* (with the collection's reason). Nothing
  changes until you click Apply, and you can untick any dataset.
- **Apply**:
  - imports new datasets
  - replaces a changed file only after its checksum matches
  - updates the collection's metadata fields
  - never deletes anything
- **Your edits**: notes and tags are always yours. An edit to a field the
  collection manages (type, alias, organism, project, Experiment ID, contrast,
  condition and so on) is kept until the collection changes that field too.
  When both changed, the field is listed under **Conflicts**. The collection's
  value is used unless you tick **Keep my value**.
- **Saved results**: a content update names the saved meta-analysis results
  that use the dataset. Recompute from Recipe then reports *input files
  changed* for that input.
- **Older copies**: a copy older than the release already synced is not
  applied unless you confirm it, because it would undo newer changes.
- **Details**: each synced dataset's details show the collection release it
  came from (**Collection** row).

## Datasets imported before the collection

A dataset you imported before the collection existed has a different ID from
the one the collection gives it. Sync pairs the two, so the dataset is not
imported twice. A pair is made in one of three ways:

- the files are identical
- the collection lists the dataset as renamed
- an **ID mapping CSV** (columns `dataset_id`, `collection_dataset_id`) says so

On Apply, the entry moves to the collection's ID and is then updated like any
other. **The old ID keeps working**: saved `.cmgproj` files and Recompute from
Recipe still find the dataset, and Import Folder treats the old ID as already
present.

- `metadata.json` is copied to the database's `backups` folder before the
  first ID move.
- When several of your entries match one collection dataset, none is moved.
  The preview warns and names them.

## Fixes

- **Import Folder's folder-name fallback** now follows the pipelines' real
  run-folder rule:
  - export names `<run folder>_<comparison>` give the run folder as the
    project; the comparison used to be included
  - public-data names `GSE<number>-<description>-<species>` are recognized
  - researcher initials and the month are read from four-part folder names
- **The fallback fills only the datasets being imported.** Import Folder
  without a manifest also filled project, researcher and date on other
  database entries that lacked them.
- **Manifest fields kept**: the optional `source`, `accession`,
  `samples_case` / `samples_control`, `subjects_case` / `subjects_control`,
  `samples` and `subjects` fields of `seqviewer_manifest.json` are now kept.
  Earlier versions dropped them silently. `accession` is searchable.
- **Delivery check** (`scripts/check_manifest.py`, for pipeline teams):
  - accepts every dataset type the app imports; chromVAR results were
    rejected as an unknown type
  - requires Experiment ID only for the results that make up an experiment
    (DE, GO/KEGG, ATAC differential accessibility, Multi-Group)

## CLI and MCP

- CLI: `datasets sync-collection <folder|zip>... [--apply] [--mapping CSV]
  [--allow-older] [--json]`. Without `--apply` it only previews. Exit code 2
  means the copy can't be read. Exit code 1 means an older copy was refused or
  an item failed.
- MCP: under `schema_only`, the sync record, accession and sample / subject IDs
  are withheld, like other identifying fields.

## Documentation

- F1 help: new 3.15 (Sync Collection); 3.8 says Import Folder never brings in a
  newer version of a dataset you have; 3.14 explains how a sync can change a
  saved result's input; 19 covers `datasets sync-collection`.
- Pipeline integration guide: §9.10 defines the collection format
  (`collection.json`, release numbering, `retired[]`). It also lists the values
  the app shows on screen, which should be written in English. §10 collects the
  CMG delivery rules.

## Validation

- `739 passed, 4 deselected`
- `mkdocs build --strict` succeeds
- **A real collection release** (20 projects, 163 datasets; one 373 MB web zip
  download) was synced into a copy of a working database. The copy had 46
  entries imported before the collection, and the original database was
  verified unchanged.
  - Preview: 120 new, 18 content updated, 25 metadata updated, 43 entries
    paired (37 by mapping CSV, 6 by identical file), no warnings.
  - Apply: 0 failures, in about 15 seconds.
  - All 163 files match their checksums, the 43 old IDs resolve, and every
    dataset opens.
  - A second preview shows all 163 unchanged.
- The same check, through the Sync Collection dialog, on a Windows build of
  this version.

## Upgrade

Replace the v1.6.0 installation with v1.7.0. No data or project migration is
needed.

Older app versions still open the database. They ignore the new `collection`
(sync record) and `previous_ids` (old IDs) fields, and they drop both if they
rewrite the database's metadata file. Once you have synced, use v1.7.0 or later
on that database.

- A lost sync record makes the next sync treat your edits as conflicts again.
- Lost old IDs mean a project saved before the ID move no longer finds those
  datasets.
