#!/usr/bin/env python
"""Audit the local database for cross-dataset meta-analysis readiness (roadmap P0).

Usage:
    python scripts/audit_metadata.py                       # aggregate report to stdout
    python scripts/audit_metadata.py --out report.md       # write to a file
    python scripts/audit_metadata.py --details             # + per-dataset names

The aggregate report contains counts only and is safe to commit. ``--details``
lists dataset aliases and contrasts; keep that output out of public docs.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from services.database_service import DatabaseService  # noqa: E402
from utils.meta_audit import audit, render_markdown  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--database-dir", help="Database directory (default: the app's database)")
    ap.add_argument("--out", help="Write the Markdown report here instead of stdout")
    ap.add_argument("--details", action="store_true", help="Include per-dataset names")
    args = ap.parse_args(argv)

    logging.disable(logging.INFO)
    svc = DatabaseService(database_dir=args.database_dir)

    def load_df(dataset_id):
        try:
            return svc.load(dataset_id).dataframe
        except Exception as exc:  # unreadable file: count as not loaded
            print(f"warning: could not load {dataset_id}: {exc}", file=sys.stderr)
            return None

    summary = audit(svc.list(), load_df)
    text = render_markdown(summary, details=args.details,
                           date=_dt.date.today().isoformat())
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
