## CMG-SeqViewer v1.7.0

**Collection sync**: bring your database in step with a shared dataset
collection in one step. A collection is a set of project folders with a
`collection.json` index, such as your lab's shared collection. Download it,
point the app at the folder or zip files, review the preview, and Apply.

### New

- **📚 Sync Collection** (Database Browser; help 3.15).
  - Choose the downloaded folder or zip files. A download split into several
    zips is selected all at once, with no unzipping.
  - The preview lists new, changed and unchanged datasets.
  - Apply imports new datasets, replaces changed files after checking their
    checksums, and updates metadata. Nothing is deleted.
- **Your edits are kept** unless the collection changed the same field; such
  fields are listed as conflicts, and you choose per field. Notes and tags are
  always yours.
- **Datasets imported before the collection** are paired with it, by identical
  file or an ID mapping CSV, instead of being imported twice. They move to the
  collection's IDs, and the old IDs keep working for saved projects and
  Recompute from Recipe. `metadata.json` is backed up before the first move.
- CLI: `datasets sync-collection <folder|zip>... [--apply] [--mapping CSV]`.

### Fixes

- Import Folder's folder-name fallback follows the pipelines' real run-folder
  rule. It fills project, researcher and date only for the datasets being
  imported; it used to fill other entries too.
- The manifest's `source`, `accession` and sample / subject ID fields are kept;
  they were dropped.
- `scripts/check_manifest.py` accepts every dataset type the app imports
  (chromVAR results were rejected).

### Validation

- `739 passed, 4 deselected`; `mkdocs build --strict` succeeds
- A real collection release (20 projects, 163 datasets, one 373 MB zip) synced
  into a copy of a working database:
  - 120 new, 18 replaced, 25 metadata updated, 43 entries moved to collection
    IDs
  - 0 failures; all checksums match; every dataset opens
  - checked on Linux and on a Windows build

### Upgrade

Replace the v1.6.0 installation with v1.7.0. No migration is needed. After you
sync, keep using v1.7.0 or later on that database: older versions drop the
sync record and old IDs if they rewrite the database's metadata file.

### Full changes

- Compare: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.6.0...v1.7.0
- Release notes: https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/deployment/release-notes-v1.7.0.md
