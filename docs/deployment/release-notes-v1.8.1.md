# CMG-SeqViewer v1.8.1 Release Notes

- **Release date**: 2026-12-24
- **Previous release**: [v1.8.0](https://github.com/ibs-CMG-NGS/cmg-seqviewer/releases/tag/v1.8.0)
- **Full diff**: https://github.com/ibs-CMG-NGS/cmg-seqviewer/compare/v1.8.0...v1.8.1
- **Branch**: `release/v1.8.1` (from `master`)

This release corrects the in-app help. The analyses are the same as in v1.8.0.

**Coming from v1.7.0 or earlier?** Some results differ since v1.8.0. See
[Results that change](release-notes-v1.8.0.md#results-that-change-run-these-again).

## Fix

- **F1 help: text below a picture was not shown.** On 14 pages, among them the use cases
  (1a), only the tables were visible below the first picture. The help website was not
  affected.

## Validation

- `878 passed, 4 deselected`. A new test opens every help page and checks that all of its
  text is shown.
- `mkdocs build --strict` succeeds

## Upgrade

Replace the v1.8.0 installation with v1.8.1. No data or project migration is needed.
