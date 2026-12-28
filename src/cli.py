"""
CMG-SeqViewer CLI — non-interactive load/filter/export.

Reuses exactly the same import/detection layer the GUI uses
(utils.dataset_detection.load_any_dataset) and the same filter dispatch
(presenters.main_presenter.MainPresenter.compute_filtered_df) — no separate
CLI-only reimplementation of either, so GUI and CLI results never drift apart
the way the GUI's own column-mapping logic once did (fixed in the
import-generality work this followed).

There is no interactive column-mapping fallback here (no GUI to show a
dialog): an unrecognized file either loads cleanly via the same auto-detection
the GUI uses, or fails with a clear, actionable error (missing columns +
what's actually in the file) — the CLI never silently produces a broken
dataset.

Subcommands:
    load        — report a file's detected type/rows/columns/validity
    filter      — load + apply a filter (statistical/gene list/keyword/columns)
    run         — load + filter + export, driven by a recipe file (utils/recipe.py)
    batch       — apply one recipe's filter/output settings across many input files
    summary     — JSON-safe dataset summary
    query       — select columns/rows and print or export
    plot        — render a registered plot type headlessly
    export      — write the loaded table as CSV/TSV/XLSX/Parquet
    datasets    — list/describe/load/edit the pre-loaded database; sync-collection
    compare     — compare >=2 DE datasets (common/unique genes)
    integrate   — join a DE and an ATAC-seq result by gene (concordance categories)
    meta        — cross-dataset meta-analysis (genes: DE, terms: GO/KEGG)
    enrichment  — GO/KEGG enrichment (dataset/paste/meta source, +GSEA prerank)
    expression  — Expression Summary gene search and gene x cell-type lookup
    schema      — list plot types and help sections
    help        — search/read the F1 help

Usage:
    python -m cli load data.xlsx
    python -m cli load data.parquet --json          # CI용 기계 판독 출력
    python -m cli filter data.xlsx --adj-pvalue-max 0.05 --log2fc-min 1.0 --out filtered.xlsx
    python -m cli filter data.xlsx --mode gene_list --gene-list-file genes.txt --out filtered.csv
    python -m cli filter data.xlsx --mode keyword --keyword hypoxia --out filtered.csv
    python -m cli filter data.xlsx --mode column_subset --columns gene_id log2fc --out subset.csv
    python -m cli filter atac.parquet --type atac --out filtered.csv
    python -m cli run recipe.yaml
    python -m cli batch recipe.yaml --inputs "data/*.xlsx" --out-dir results/ --manifest results/manifest.json
    python -m cli datasets list --json
    python -m cli datasets describe <dataset_id> --json
    python -m cli datasets load <dataset_id> --out de.parquet
    python -m cli datasets sync-collection ~/Downloads/collection.zip   # preview only
    python -m cli datasets sync-collection part-001.zip part-002.zip --apply
    python -m cli compare a.csv b.csv --json --include-table
    python -m cli integrate --rna de.csv --atac da.parquet --out integrated.csv
    python -m cli meta genes a.csv b.csv c.csv --out meta.csv --json
    python -m cli meta genes --db-id <id1> --db-id <id2> --cross-species --out meta.xlsx
    python -m cli meta terms go1.csv go2.csv --term-fdr-max 0.05 --out terms.csv
    python -m cli enrichment de.xlsx --fc-min 1.0 --fdr-max 0.05 --libraries BP KEGG
    python -m cli enrichment --mode paste --gene-list-file genes.txt --libraries BP
    python -m cli enrichment meta_signature.csv --mode meta --meta-cutoff 0.05 --prerank
    python -m cli expression search-genes atlas.parquet --query nkx
    python -m cli expression lookup atlas.parquet --genes Nkx2-4 Sim1 --top-n-cell-types 10

`load`/`filter` accept CSV/TSV/Parquet inputs as well as Excel. `--type`
accepts atac / differential_expression / go_analysis / multi_group / composition /
expression_summary / expression_distribution to bypass auto-detection (e.g. for
parquet exports from external pipelines).
"""

from __future__ import annotations

import argparse
import codecs
import glob
import json
import logging
import sys
from pathlib import Path
from typing import Optional

import pandas as pd


_TYPE_CHOICES = ["atac", "differential_expression", "go_analysis", "multi_group",
                 "composition", "expression_summary", "expression_distribution",
                 "chromvar", "motif", "footprint"]


def _dataset_type_hint(type_arg: Optional[str]):
    if not type_arg:
        return None
    from models.data_models import DatasetType
    mapping = {
        "atac": DatasetType.ATAC_SEQ,
        "differential_expression": DatasetType.DIFFERENTIAL_EXPRESSION,
        "go_analysis": DatasetType.GO_ANALYSIS,
        "multi_group": DatasetType.MULTI_GROUP,
        "composition": DatasetType.COMPOSITION,
        "expression_summary": DatasetType.EXPRESSION_SUMMARY,
        "expression_distribution": DatasetType.EXPRESSION_DISTRIBUTION,
        "chromvar": DatasetType.CHROMVAR_DIFF_TF,
        "motif": DatasetType.MOTIF_ENRICHMENT,
        "footprint": DatasetType.TF_FOOTPRINT,
    }
    if type_arg not in mapping:
        raise ValueError(f"--type must be one of {sorted(mapping)}, got {type_arg!r}")
    return mapping[type_arg]


def _load(file_path: Path, type_arg: Optional[str], logger: logging.Logger):
    """Load through the shared DatasetService (same path as the GUI/CLI)."""
    from services.dataset_service import DatasetService
    return DatasetService(logger).load(
        file_path, _dataset_type_hint(type_arg), column_mapper=None)


def _write_table(df: pd.DataFrame, out_path: Path) -> None:
    from services.dataset_service import DatasetService
    DatasetService().export(df, out_path)


def _dataset_report(dataset) -> dict:
    from services.dataset_service import DatasetService
    return DatasetService().describe(dataset)


def _parse_figsize(text: str) -> tuple[float, float]:
    try:
        w, h = str(text).lower().replace(" ", "").split("x", 1)
        return (float(w), float(h))
    except Exception as exc:
        raise ValueError(f"Invalid --figsize {text!r}; use WIDTHxHEIGHT, e.g. 10x7") from exc


def cmd_load(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.load")
    dataset = _load(Path(args.file), args.type, logger)
    if args.json:
        report = _dataset_report(dataset)
        report["file"] = str(args.file)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    df = dataset.dataframe
    print(f"type: {dataset.dataset_type.value}")
    print(f"rows: {len(df)}")
    print(f"columns: {list(df.columns)}")
    print(f"valid: {dataset.is_valid}")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.summary")
    dataset = _load(Path(args.file), args.type, logger)
    from services.dataset_service import DatasetService
    summary = DatasetService(logger).summary(dataset)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        for key in ("name", "type", "valid", "row_count", "column_count"):
            if key in summary:
                print(f"{key}: {summary[key]}")
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.query")
    dataset = _load(Path(args.file), args.type, logger)
    from services.dataset_service import DatasetService
    df = DatasetService(logger).query(
        dataset, columns=args.columns, limit=args.limit, offset=args.offset)
    if args.out:
        _write_table(df, Path(args.out))
        print(f"wrote: {args.out} ({len(df)} rows)")
    else:
        print(df.to_string(index=False))
    return 0


def cmd_plot(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.plot")
    dataset = _load(Path(args.file), args.type, logger)
    try:
        params = json.loads(args.params_json or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid --params-json: {exc}") from exc
    if not isinstance(params, dict):
        raise ValueError("--params-json must be a JSON object")
    from services.plot_service import PlotService
    out = PlotService(logger).render(
        dataset, args.plot_type, args.out, params=params,
        dpi=args.dpi, figsize=_parse_figsize(args.figsize))
    print(f"wrote: {out}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.export")
    dataset = _load(Path(args.file), args.type, logger)
    from services.dataset_service import DatasetService
    out = DatasetService(logger).export(dataset, args.out, fmt=args.format)
    print(f"wrote: {out} ({len(dataset.dataframe)} rows)")
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    from services.help_service import HelpService
    from services.plot_service import PlotService
    payload = {
        "plot_types": PlotService().list_plot_types(),
        "help_sections": HelpService().sections(),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("plot types:")
        for name in payload["plot_types"]:
            print(f"  {name}")
        print("help sections:")
        for section in payload["help_sections"]:
            print(f"  {section['slug']}: {section['title']}")
    return 0


def cmd_help(args: argparse.Namespace) -> int:
    from services.help_service import HelpService
    svc = HelpService()
    if args.section:
        print(svc.get(args.section))
        return 0
    sections = svc.search(args.query) if args.query else svc.sections()
    if args.json:
        print(json.dumps(sections, ensure_ascii=False, indent=2))
    else:
        for section in sections:
            print(f"{section['slug']}: {section['title']}")
    return 0


def _database_service(args: argparse.Namespace):
    from services.database_service import DatabaseService
    return DatabaseService(database_dir=getattr(args, "database_dir", None))


def cmd_datasets_list(args: argparse.Namespace) -> int:
    rows = _database_service(args).list(
        query=args.query or "", cell_type=args.cell_type or "",
        organism=args.organism or "", dataset_type=args.type or "",
        researcher=args.researcher or "", tags=args.tag or None)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("no datasets found")
        return 0
    for row in rows:
        print(f"{row['dataset_id']}\t{row['alias']}\t"
              f"{row['dataset_type']}\t{row['row_count']} rows")
    return 0


def cmd_datasets_describe(args: argparse.Namespace) -> int:
    row = _database_service(args).describe(
        args.dataset_id, include_schema=not args.no_schema)
    if args.json:
        print(json.dumps(row, ensure_ascii=False, indent=2))
        return 0
    for key in ("dataset_id", "alias", "dataset_type", "organism", "cell_type",
                "row_count", "gene_count", "file_path"):
        if key in row and row[key] not in ("", None):
            print(f"{key}: {row[key]}")
    if row.get("load_error"):
        print(f"load_error: {row['load_error']}")
    schema = row.get("schema")
    if schema:
        print(f"columns: {schema.get('columns', [])}")
        print(f"valid: {schema.get('valid')}")
    return 0


def cmd_datasets_load(args: argparse.Namespace) -> int:
    """DB 엔트리를 파일로 export — filter/plot/export/enrichment 등 후속 명령에 연계.

    주의: export된 파일은 평범한 표 포맷(parquet/csv/...)이라 companion 메타데이터
    (expression_summary의 pct_matrix/gene_index/cell_type_summary)는 따라오지 않는다.
    """
    dataset = _database_service(args).load(args.dataset_id)
    from services.dataset_service import DatasetService
    out = DatasetService().export(dataset, args.out, fmt=args.format)
    print(f"wrote: {out} ({len(dataset.dataframe)} rows)")
    return 0


def cmd_datasets_annotate(args: argparse.Namespace) -> int:
    """Suggest project / experiment_id / contrast / timepoint; save only with --apply."""
    from utils.experiment_suggest import apply_annotations, suggest_experiments
    if (args.project or args.experiment_id) and not args.dataset_id:
        print("error: --project / --experiment-id need the dataset IDs to label "
              "(they would otherwise apply to every entry)", file=sys.stderr)
        return 2
    service = _database_service(args)
    manager = service.db
    rows = suggest_experiments(manager.get_all_metadata())
    if args.dataset_id:
        wanted = set(args.dataset_id)
        rows = [r for r in rows if r["dataset_id"] in wanted]
    if args.project or args.experiment_id:
        for row in rows:
            if args.project:
                row["suggested_project"] = args.project
            row["suggested_experiment_id"] = (args.experiment_id or args.project
                                              or row["suggested_experiment_id"])
    changed: list = []
    if args.apply:
        changed = apply_annotations(manager.metadata_list, rows)
        if changed:
            manager._save_metadata()
    if args.json:
        print(json.dumps({"applied": bool(args.apply), "changed": changed, "rows": rows},
                         ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("no DE / GO / ATAC / multi-group datasets matched")
        return 0
    for row in rows:
        contrast = (f"{row['contrast_case']} vs {row['contrast_control']}"
                    if row["contrast_case"] else "-")
        print(f"{row['dataset_id']}\t{row['alias']}\t{row['dataset_type']}\t"
              f"experiment={row['suggested_experiment_id'] or '-'}\t"
              f"project={row['suggested_project'] or '-'}\t{contrast}\t"
              f"timepoint={row['timepoint'] or '-'}\t[{row['basis']}]")
    experiments = {r["suggested_experiment_id"] for r in rows if r["suggested_experiment_id"]}
    print(f"{len(rows)} datasets -> {len(experiments)} experiments")
    if args.apply:
        print(f"saved: {len(changed)} dataset(s) updated")
    else:
        print("(suggestions only; nothing saved — review, then re-run with --apply)")
    return 0


def cmd_datasets_edit(args: argparse.Namespace) -> int:
    """Set metadata fields (the GUI's Edit Metadata / Bulk Edit); save only with --apply."""
    from services.database_service import COUNT_FIELDS, LIST_FIELDS, TEXT_FIELDS
    values = {f: getattr(args, f) for f in TEXT_FIELDS + LIST_FIELDS + COUNT_FIELDS
              if getattr(args, f) is not None}
    rows = _database_service(args).edit(
        args.dataset_id, values, clear=[_EDIT_ALIASES.get(f, f) for f in args.clear or []],
        add_to_lists=args.add, apply=args.apply)
    changed = [r["dataset_id"] for r in rows if r["changes"]]
    if args.json:
        print(json.dumps({"applied": bool(args.apply), "changed": changed, "rows": rows},
                         ensure_ascii=False, indent=2))
        return 0
    for row in rows:
        print(f"{row['dataset_id']}\t{row['alias']}")
        for name, change in row["changes"].items():
            print(f"      {name}: {change['old']!r} -> {change['new']!r}")
        if not row["changes"]:
            print("      (no change)")
    if args.apply:
        print(f"saved: {len(changed)} dataset(s) updated")
    else:
        print("(preview only; nothing saved — review, then re-run with --apply)")
    return 0


# option name → metadata field, where they differ
_EDIT_ALIASES = {"condition": "experiment_condition", "project": "project_name",
                 "cell-type": "cell_type", "contrast-case": "contrast_case",
                 "contrast-control": "contrast_control", "experiment-id": "experiment_id",
                 "genome-build": "genome_build", "n-case": "n_case", "n-control": "n_control"}


_MOVE_LABELS = {"mapping": "mapping CSV", "renamed": "renamed in the collection",
                "sha256": "same file"}

_SYNC_LABELS = {
    "new": "new", "content_updated": "content updated", "metadata_updated": "metadata updated",
    "unchanged": "unchanged", "not_in_copy": "not in this copy",
    "file_not_ready": "file not ready", "invalid": "invalid", "dropped": "dropped from collection",
}


def _print_sync_plan(plan, result) -> None:
    print(f"collection: {plan.collection}  release {plan.release or '?'}"
          f" (generated {plan.generated or '?'})")
    print(f"last synced release: {plan.last_synced_release or '-'}")
    for warning in plan.warnings:
        print(f"WARNING: {warning}")
    counts = plan.counts()
    print("  ".join(f"{_SYNC_LABELS[k]}: {n}" for k, n in counts.items()))
    if plan.moves:
        by_basis = {}
        for move in plan.moves:
            by_basis[move["basis"]] = by_basis.get(move["basis"], 0) + 1
        print(f"existing entries paired with collection datasets: {len(plan.moves)} ("
              + ", ".join(f"{_MOVE_LABELS[b]} {n}" for b, n in by_basis.items())
              + "); their IDs move to the collection's, old IDs still work")
    conflicts = sum(len(i.conflicts) for i in plan.items)
    if conflicts:
        print(f"conflicts (edited in the app and changed in the collection): {conflicts}; "
              "the collection value is applied")
    for item in plan.items:
        if item.status in ("unchanged", "not_in_copy") and not item.move_from:
            continue
        mark = "*" if item.selected else " "
        print(f"{mark} [{_SYNC_LABELS[item.status]}] {item.dataset_id}\t{item.alias}\t"
              f"({item.project})")
        if item.move_from:
            print(f"      ID move: {item.move_from} -> {item.dataset_id} "
                  f"({_MOVE_LABELS.get(item.move_basis, item.move_basis)})")
        if item.detail:
            print(f"      {item.detail}")
        if item.rows:
            print(f"      rows {item.rows.get('database')} -> {item.rows.get('collection')}")
        if item.columns_added or item.columns_removed:
            print(f"      columns added {item.columns_added or '-'}, "
                  f"removed {item.columns_removed or '-'}")
        for change in item.changes:
            note = " (conflict: edited in the app)" if change["kind"] == "conflict" else ""
            print(f"      {change['field']}: {change['database']!r} -> "
                  f"{change['collection']!r}{note}")
        if item.kept_local:
            print(f"      kept app edits: {', '.join(item.kept_local)}")
        if item.new_tags:
            print(f"      new tags: {', '.join(item.new_tags)}")
        if item.saved_results:
            print(f"      saved results using it (Recompute will show the input changed): "
                  f"{', '.join(item.saved_results)}")
    if counts["not_in_copy"]:
        print(f"({counts['not_in_copy']} dataset(s) listed in collection.json are not in "
              "this copy; they are skipped)")
    if result is None:
        print("(preview only; nothing changed. '*' = applied by --apply. "
              "Review, then re-run with --apply)")
        return
    print(f"imported: {len(result['imported'])}  replaced: {len(result['replaced'])}  "
          f"metadata updated: {len(result['updated'])}  records refreshed: {result['recorded']}"
          f"  IDs moved: {len(result['moved'])}")
    if result.get("backup"):
        print(f"metadata.json before the ID move: {result['backup']}")
    for fail in result["failed"]:
        print(f"FAILED: {fail['dataset_id']} {fail['alias']}: {fail['error']}")


def cmd_datasets_sync_collection(args: argparse.Namespace) -> int:
    """Preview (default) or apply a sync from a local collection copy."""
    from services.collection_sync import (CollectionCopy, CollectionError, apply, preview,
                                          read_mapping)
    manager = _database_service(args).db
    try:
        mapping = read_mapping(args.mapping) if args.mapping else None
        with CollectionCopy([Path(p) for p in args.copy]) as copy:
            plan = preview(manager, copy, mapping=mapping)
            result = None
            if args.apply:
                if plan.older_release and not args.allow_older:
                    if not args.json:
                        _print_sync_plan(plan, None)
                    print("error: this copy is older than the release already synced; "
                          "nothing applied (use --allow-older to apply it anyway)",
                          file=sys.stderr)
                    return 1
                result = apply(manager, copy, plan, allow_older=args.allow_older)
    except CollectionError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.json:
        payload = plan.to_dict()
        payload["applied"] = result
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_sync_plan(plan, result)
    return 1 if result and result["failed"] else 0


def _read_gene_list(path: Optional[str]) -> Optional[list[str]]:
    if not path:
        return None
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    genes = [line.strip() for line in lines if line.strip()]
    return genes or None


def cmd_integrate(args: argparse.Namespace) -> int:
    """Join a DE and an ATAC-seq result by gene (GUI: Analysis → Integrate RNA + ATAC)."""
    from models.data_models import DatasetType
    from services.dataset_service import DatasetService
    from services.integration_service import IntegrationService, write_excel
    logger = logging.getLogger("cmg_cli.integrate")

    def read(path, expected):
        if expected == DatasetType.ATAC_SEQ:
            # --atac names the type, so headers detection does not know (no peak_id
            # column) are fine; anything else goes on to detection for a clearer error
            try:
                return _load(Path(path), "atac", logger)
            except ValueError:
                pass
        return _load(Path(path), None, logger)

    def load(path, db_id, expected, label):
        ds = _database_service(args).load(db_id) if db_id else read(path, expected)
        if ds.dataset_type != expected:
            raise ValueError(
                f"{label} input {db_id or path} is {ds.dataset_type.value}, "
                f"not {expected.value}"
                + ("; are --rna and --atac swapped?" if ds.dataset_type in (
                    DatasetType.ATAC_SEQ, DatasetType.DIFFERENTIAL_EXPRESSION) else ""))
        return ds
    rna = load(args.rna, args.rna_db_id, DatasetType.DIFFERENTIAL_EXPRESSION, "RNA-seq")
    atac = load(args.atac, args.atac_db_id, DatasetType.ATAC_SEQ, "ATAC-seq")
    result = IntegrationService(logger).integrate(
        rna, atac, method=args.method.replace("-", "_"), tss_window=args.tss_window,
        rna_padj=args.rna_padj_max, rna_lfc=args.rna_log2fc_min,
        atac_padj=args.atac_padj_max, atac_lfc=args.atac_log2fc_min)

    association = None
    if args.association or args.association_out or args.association_plot:
        from services.da_deg_association import associate
        association = associate(
            rna, atac, method=args.method.replace("-", "_"), tss_window=args.tss_window,
            rna_padj=args.rna_padj_max, rna_lfc=args.rna_log2fc_min,
            atac_padj=args.atac_padj_max, atac_lfc=args.atac_log2fc_min)
        result.notices += [n for n in association.notices
                           if not n.startswith("Promoter window")]      # said above already
        if args.association_out:
            association.write(args.association_out)
        if args.association_plot:
            from services.plot_service import PlotService
            PlotService(logger).render(association.table, "da_deg_association",
                                       args.association_plot, figsize=(9.0, 6.5))

    if args.out:
        if Path(args.out).suffix.lower() == ".xlsx":
            write_excel(result.table, args.out)          # one sheet per category, as the GUI
        else:
            DatasetService(logger).export(result.table, Path(args.out))
    for text in result.notices:
        print(f"WARNING: {text}", file=sys.stderr)
    if args.json:
        payload = {
            "rna": rna.name, "atac": atac.name, "method": args.method.replace("-", "_"),
            "method_used": result.method_used,
            "tss_window": args.tss_window if result.method_used == "promoter_only" else None,
            "cutoffs": {"rna_padj": args.rna_padj_max, "rna_log2fc": args.rna_log2fc_min,
                        "atac_padj": args.atac_padj_max, "atac_log2fc": args.atac_log2fc_min},
            "genes": len(result.table), "shared_genes": result.shared_genes,
            "concordance": result.counts, "notices": result.notices}
        if args.out:
            payload["artifact"] = str(args.out)
        if association is not None:
            payload["association"] = {k: v for k, v in association.to_dict().items()
                                      if k != "notices"}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"{rna.name} + {atac.name}: {len(result.table)} genes, "
          f"{result.shared_genes} in both (method: {result.method_used})")
    for category, n in result.counts.items():
        print(f"  {category}: {n}")
    if association is not None:
        _print_association(association)
    for path in (args.out, args.association_out, args.association_plot):
        if path:
            print(f"wrote: {path}")
    return 0


def _print_association(result) -> None:
    s, d = result.settings, result.direction
    print(f"DA-DEG association: {s['background_genes']} background genes, {s['degs']} DEGs, "
          f"{s['genes_with_da_peak']} genes with a DA peak")
    print(f"  {'test':<26}{'DEGs with DA peak':>19}{'OR':>7}{'adj. OR':>9}"
          f"{'95% CI':>15}{'p':>10}{'FDR':>10}")
    for r in result.table.to_dict("records"):
        n = r["deg_with_da_peak"] + r["deg_without_da_peak"]
        ci = f"{r['adjusted_ci_low']:.2f}-{r['adjusted_ci_high']:.2f}"
        fdr = f"{r['adjusted_fdr']:.2g}" if r["adjusted_fdr"] == r["adjusted_fdr"] else ""
        print(f"  {r['test']:<26}{r['deg_with_da_peak']:>12} of {n:<4}{r['odds_ratio']:>6.2f}"
              f"{r['adjusted_odds_ratio']:>9.2f}{ci:>15}{r['adjusted_pvalue']:>10.2g}{fdr:>10}")
    if d["genes"]:
        print(f"  direction: {d['agreement_pct']:.0f}% of {d['genes']} genes agree "
              f"({d['expected_agreement_pct']:.0f}% expected, p = {d['pvalue']:.2g})")


def cmd_tf(args: argparse.Namespace) -> int:
    """TF activity (chromVAR, motif enrichment, footprints, target genes) next to RNA."""
    from models.data_models import DatasetType as T
    from services.tf_integration import integrate_tfs, read_sites
    logger = logging.getLogger("cmg_cli.tf")
    db = None

    def load(value, expected, type_arg, option):
        nonlocal db
        if value is None:
            return None
        if Path(value).exists():
            ds = _load(Path(value), type_arg, logger)
        else:
            db = db or _database_service(args)
            ds = db.load(value)
        if ds.dataset_type != expected:
            raise ValueError(f"{option} {value} is {ds.dataset_type.value}, not {expected.value}")
        return ds
    result = integrate_tfs(
        load(args.rna, T.DIFFERENTIAL_EXPRESSION, None, "--rna"),
        chromvar=load(args.chromvar, T.CHROMVAR_DIFF_TF, None, "--chromvar"),
        motif_up=load(args.motif_up, T.MOTIF_ENRICHMENT, None, "--motif-up"),
        motif_down=load(args.motif_down, T.MOTIF_ENRICHMENT, None, "--motif-down"),
        footprint=load(args.footprint, T.TF_FOOTPRINT, None, "--footprint"),
        atac=load(args.atac, T.ATAC_SEQ, "atac" if args.atac and Path(args.atac).exists() else None,
                  "--atac"),
        sites=read_sites(args.sites) if args.sites else None,
        rna_padj=args.rna_padj_max, rna_lfc=args.rna_log2fc_min, min_base_mean=args.min_base_mean,
        activity_padj=args.activity_padj_max, activity_top_percent=args.activity_top_percent,
        atac_padj=args.atac_padj_max, atac_lfc=args.atac_log2fc_min,
        site_top_percent=args.site_top_percent)
    if args.out:
        result.write(args.out)
    if args.plot:
        from services.plot_service import PlotService
        PlotService(logger).render(result.table, "tf_activity", args.plot, figsize=(9.0, 7.0))
    if args.json:
        payload = result.to_dict(args.top_n)
        if args.out:
            payload["artifact"] = str(args.out)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    for text in result.notices:
        print(f"WARNING: {text}", file=sys.stderr)
    print(f"{len(result.table)} TFs")
    for call, n in result.counts().items():
        print(f"  {call}: {n}")
    show = [c for c in ("tf", "family", "tf_call", "n_evidence", "activity", "rna_log2fc",
                        "chromvar_delta") if c in result.table]
    if args.top_n > 0:
        print(result.table[show].head(args.top_n).round(2).to_string(index=False))
    for path in (args.out, args.plot):
        if path:
            print(f"wrote: {path}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.compare")
    from services.analysis_service import AnalysisService
    from services.dataset_service import DatasetService

    service = AnalysisService(logger)
    result = service.compare_files(
        [Path(p) for p in args.files], _dataset_type_hint(args.type),
        gene_list=_read_gene_list(args.gene_list),
        adj_pvalue_cutoff=args.adj_pvalue_max,
        log2fc_cutoff=args.log2fc_min)
    payload = service.result_to_dict(
        result, include_table=args.include_table,
        table_limit=args.table_limit)

    if args.out and result.comparison_table is not None:
        DatasetService(logger).export(result.comparison_table, Path(args.out))
        payload["artifact"] = str(args.out)
        if not args.json:
            print(f"wrote: {args.out} ({len(result.comparison_table)} rows)")

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    stats = payload["overlap_stats"]
    print(f"datasets: {stats['total_datasets']}")
    print(f"common genes: {stats['common_genes_count']}")
    for name, count in stats["unique_genes_per_dataset"].items():
        print(f"unique {name}: {count}")
    if args.include_table and "comparison_table" in payload:
        print(pd.DataFrame(payload["comparison_table"]).to_string(index=False))
    return 0


def cmd_capabilities(args: argparse.Namespace) -> int:
    """Which analyses the given datasets allow (the judgement that enables the GUI menus)."""
    from services.capabilities import UNAVAILABLE, for_datasets
    logger = logging.getLogger("cmg_cli.capabilities")
    datasets = [_load(Path(p), args.type, logger) for p in args.files]
    if args.db_id:
        db = _database_service(args)
        datasets += [db.load(dataset_id) for dataset_id in args.db_id]
    if not datasets:
        raise ValueError("give at least one file or --db-id")
    report = for_datasets(datasets)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    def show(rows):
        for cap in rows:
            if cap["state"] == UNAVAILABLE and not args.all:
                continue
            why = f" — {' '.join(cap['reasons'])}" if cap["reasons"] else ""
            print(f"  [{cap['state']}] {cap['title']}{why}")
    for entry in report["datasets"]:
        print(f"{entry['name']} ({entry['dataset_type']})")
        show(entry["analyses"])
    print("All datasets together")
    show(report["across_datasets"])
    if not args.all:
        print("(--all also lists the analyses that are not available, and why)")
    return 0


def _meta_datasets(args: argparse.Namespace, logger: logging.Logger) -> list:
    datasets, aliases = [], {}
    for p in args.files:
        ds = _load(Path(p), args.type, logger)
        datasets.append(ds)
        aliases[str(p)] = ds.name
    if args.db_id:
        db = _database_service(args)
        for dataset_id in args.db_id:
            ds = db.load(dataset_id)
            datasets.append(ds)
            aliases[dataset_id] = ds.name
    if len(datasets) < 2:
        raise ValueError("meta needs at least 2 datasets (files and/or --db-id)")
    # --representative accepts a dataset name, an input file path or a --db-id
    args.representatives = [aliases.get(r, r) for r in (args.representative or [])]
    return datasets


def _meta_report(args: argparse.Namespace, result, logger: logging.Logger) -> int:
    from services.meta_analysis_service import result_payload
    payload = result_payload(
        result, fdr_max=args.fdr_max, top_n=args.top_n, include_names=True,
        include_table=args.include_table, table_limit=args.table_limit)
    if args.out:
        from services.dataset_service import DatasetService
        DatasetService(logger).export(result.table, Path(args.out))
        payload["artifact"] = str(args.out)
    if getattr(args, "saved_dataset_id", None):
        payload["saved_dataset_id"] = args.saved_dataset_id
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0
    for notice in result.notices:
        print(f"[{notice.level}] {notice.title}: {notice.text}", file=sys.stderr)
    counts = payload["meta_counts"]
    print(f"datasets: {payload['n_datasets']}  rows: {payload['rows']}")
    print(f"experiments: {payload.get('n_experiments')}  "
          f"with meta stats: {counts['with_meta_stats']}")
    print(f"Stouffer FDR <= {counts['fdr_max']}: {counts['significant']} "
          f"(concordant up {counts['concordant_up']}, down {counts['concordant_down']}, "
          f"discordant {counts['discordant']})")
    print(f"Fisher FDR <= {counts['fdr_max']} (any direction): {counts['significant_fisher']}")
    if "significant_re" in counts:
        print(f"random-effects FDR <= {counts['fdr_max']}: {counts['significant_re']}")
    for key, names in payload.get("top", {}).items():
        if names:
            print(f"top {key}: {', '.join(names)}")
    if args.out:
        print(f"wrote: {args.out} ({payload['rows']} rows)")
    return 0


def _meta_save_db(args: argparse.Namespace, result, datasets) -> None:
    """--save-db ALIAS: store the result with its recipe (GUI: Ctrl+I on the sheet)."""
    if not getattr(args, "save_db", None):
        return
    from models.data_models import DatasetType, PreloadedDatasetMetadata
    from services.meta_recipe import inputs_not_in_database, meta_dataset
    db = _database_service(args).db
    dataset = meta_dataset(result, datasets, name=args.save_db,
                           fingerprint=db.input_fingerprint)
    recipe = dataset.metadata["analysis_recipe"]
    not_in_db = inputs_not_in_database(recipe)
    if not_in_db:
        print("warning: inputs not from the database (the saved result cannot be "
              "recomputed): " + ", ".join(not_in_db), file=sys.stderr)
    meta = PreloadedDatasetMetadata(
        dataset_id="", alias=args.save_db, original_filename=f"{args.save_db}.parquet",
        dataset_type=DatasetType.META_ANALYSIS,
        organism=str(dataset.metadata.get("organism") or ""),
        notes="Saved by cmg-seqviewer meta " + result.kind + "s (CLI)",
        analysis_recipe=recipe)
    if not db.import_dataset(dataset, meta):
        raise ValueError("saving the result to the database failed")
    args.saved_dataset_id = meta.dataset_id
    print(f"saved to database: {args.save_db} (id {meta.dataset_id})", file=sys.stderr)


def _meta_weighting(args, datasets) -> dict:
    """--weight-by-n and --n NAME=CASE,CONTROL as keyword arguments of the service."""
    sizes = {}
    for raw in args.n or []:
        name, sep, counts = raw.rpartition("=")
        parts = counts.split(",")
        if not sep or len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
            raise ValueError(f"--n {raw!r}: use NAME=CASE,CONTROL, e.g. --n study1=4,4")
        matches = [d.name for d in datasets
                   if name in (d.name, str((d.metadata or {}).get("dataset_id") or ""))]
        if not matches:
            raise ValueError(f"--n {raw!r}: no input is named {name!r} "
                             f"({', '.join(d.name for d in datasets)})")
        sizes[matches[0]] = [int(p) for p in parts]
    weighted = args.weight_by_n or bool(sizes)
    return {"stouffer_weights": "sample_size" if weighted else "equal", "sample_sizes": sizes}


def cmd_meta_genes(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.meta")
    from services.meta_analysis_service import MetaAnalysisService
    datasets = _meta_datasets(args, logger)
    result = MetaAnalysisService(logger).gene_meta(
        datasets, log2fc_min=args.log2fc_min,
        adj_pvalue_max=args.adj_pvalue_max, common_only=args.common_only,
        include_unique=not args.no_unique, cross_species=args.cross_species,
        representatives=args.representatives, tau2_method=args.random_effects.upper(),
        ci_method=args.ci.replace("-", "_"), prediction_interval=args.prediction_interval,
        **_meta_weighting(args, datasets))
    _meta_save_db(args, result, datasets)
    return _meta_report(args, result, logger)


def _split_label(raw: str):
    """'label=path_or_id' -> (label, value); a plain path / id -> (None, raw)."""
    import re
    m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$", raw)
    if m and not Path(raw).exists():
        return m.group(1), m.group(2)
    return None, raw


def cmd_meta_link(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.meta")
    from services.link_service import LinkError, link_datasets, summary_payload
    datasets, labels = [], []
    for raw in args.files:
        label, path = _split_label(raw)
        datasets.append(_load(Path(path), args.type, logger))
        labels.append(label)
    if args.db_id:
        db = _database_service(args)
        for raw in args.db_id:
            label, dataset_id = _split_label(raw)
            datasets.append(db.load(dataset_id))
            labels.append(label)
    if not datasets:
        raise ValueError("meta link needs at least 1 result (files and/or --db-id)")
    genes = list(args.genes or []) + (_read_gene_list(args.gene_list) or [])
    try:
        result = link_datasets(datasets, labels, where=args.where,
                               common_only=args.common_only, genes=genes or None,
                               logger=logger)
    except LinkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    payload = summary_payload(result, include_genes=True, include_table=args.include_table,
                              table_limit=args.table_limit, top_n=args.top_n)
    if args.out:
        from services.dataset_service import DatasetService
        DatasetService(logger).export(result.table, Path(args.out))
        payload["artifact"] = str(args.out)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0
    for note in result.notices:
        print(f"[info] {note}", file=sys.stderr)
    for layer in payload["layers"]:
        extra = f"  [{'; '.join(layer['notes'])}]" if layer["notes"] else ""
        print(f"{layer['label']}\t{layer['kind']}\t{layer['source']}\t"
              f"{layer['genes']} genes\tfields: {', '.join(layer['fields'])}{extra}")
    where = f"  where: {result.where}" if result.where else ""
    print(f"genes: {result.n_selected} of {result.n_universe}{where}")
    for col, counts in payload.get("module_counts", {}).items():
        print(f"{col}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    if payload.get("genes"):
        print(f"first {len(payload['genes'])}: {', '.join(payload['genes'])}")
    if args.out:
        print(f"wrote: {args.out} ({result.n_selected} rows)")
    return 0


def cmd_meta_terms(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.meta")
    from services.meta_analysis_service import MetaAnalysisService, select_term_ids
    datasets = _meta_datasets(args, logger)
    ids = list(args.term_ids or []) + (_read_gene_list(args.term_ids_file) or [])
    if not ids:
        ids = select_term_ids(datasets, fdr_max=args.term_fdr_max,
                              max_terms=args.max_terms)
    result = MetaAnalysisService(logger).term_meta(
        datasets, ids, representatives=args.representatives,
        include_truncated=args.include_truncated, **_meta_weighting(args, datasets))
    _meta_save_db(args, result, datasets)
    return _meta_report(args, result, logger)


def cmd_meta_recompute(args: argparse.Namespace) -> int:
    """Recompute a stored meta-analysis result from its recipe and compare (P5b).
    Exit 0 = identical, 1 = differs, 2 = cannot recompute."""
    logger = logging.getLogger("cmg_cli.meta")
    from services.meta_analysis_service import MetaAnalysisService
    from services.meta_recipe import (MetaRecipeError, compare_tables, describe_comparison,
                                      describe_recipe, difference_cause, input_changes,
                                      recompute)
    db = _database_service(args).db
    meta = db.get_metadata(args.dataset_id)
    if meta is None:
        print(f"error: dataset not found: {args.dataset_id}", file=sys.stderr)
        return 2
    recipe = meta.analysis_recipe or {}
    try:
        stored = db.load_dataset(args.dataset_id)
        if stored is None or stored.dataframe is None:
            raise MetaRecipeError("the stored result could not be read")
        result, notes = recompute(recipe, db.load_dataset, MetaAnalysisService(logger))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot recompute '{meta.alias}': {exc}", file=sys.stderr)
        return 2
    report = compare_tables(stored.dataframe, result.table)
    changes = input_changes(recipe, db.input_fingerprint)
    if args.out:
        from services.dataset_service import DatasetService
        DatasetService(logger).export(result.table, Path(args.out))
    if args.json:
        payload = {"dataset_id": args.dataset_id, "alias": meta.alias,
                   "level": recipe.get("level"), "n_inputs": len(recipe.get("inputs") or []),
                   "notes": notes, **report,
                   "cause": difference_cause(report, changes), "input_changes": changes}
        if args.out:
            payload["artifact"] = str(args.out)
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(describe_recipe(recipe))
        print(describe_comparison(report, changes, recipe))
        for note in notes:
            print(f"note: {note}")
        if args.out:
            print(f"wrote: {args.out} ({len(result.table)} rows)")
    return 0 if report["identical"] else 1


def cmd_enrichment(args: argparse.Namespace) -> int:
    """GO/KEGG enrichment — dataset/paste/meta source (mirrors MCP run_enrichment*)."""
    logger = logging.getLogger("cmg_cli.enrichment")
    from models.enrichment_models import EnrichmentRequest
    from services.enrichment_service import EnrichmentService

    background = _read_gene_list(args.background_file)
    libraries = list(args.libraries or [])
    service = EnrichmentService(logger=logger)

    if args.mode in ("modules", "significant"):
        return _cmd_set_enrichment(args, service, background, libraries, logger)
    if args.mode == "paste":
        genes = _read_gene_list(args.gene_list_file)
        if not genes:
            print("paste mode requires --gene-list-file.", file=sys.stderr)
            return 1
        request = EnrichmentRequest(
            source="paste", gene_list=genes, organism=args.organism,
            libraries=libraries, engine=args.engine, background=background,
            extra={"one_sided": args.one_sided},
        )
        result = service.run_paste(request)
    elif args.mode == "meta":
        if not args.file:
            print("meta mode requires the meta-signature input file.", file=sys.stderr)
            return 1
        dataset = _load(Path(args.file), args.type, logger)
        request = EnrichmentRequest(
            source="meta", meta_cutoff=args.meta_cutoff,
            meta_direction_required=args.meta_direction_required,
            direction=args.direction,
            organism=args.organism, libraries=libraries, engine=args.engine,
            background=background,
            extra={"one_sided": args.one_sided, "prerank": args.prerank},
        )
        result = service.run_meta(dataset, request)
    else:
        if not args.file:
            print("dataset mode requires an input file.", file=sys.stderr)
            return 1
        dataset = _load(Path(args.file), args.type, logger)
        request = EnrichmentRequest(
            source="dataset", dataset_name=dataset.name,
            fc_min=args.fc_min, fdr_max=args.fdr_max, direction=args.direction,
            organism=args.organism, libraries=libraries, engine=args.engine,
            background=background, extra={"one_sided": args.one_sided},
        )
        result = service.run_dataset(dataset, request)

    df = result.dataframe
    payload = {
        "dataset_name": result.dataset_name,
        "engine_used": result.engine_used,
        "n_terms": int(len(df)),
        "n_input_genes": result.metadata.get("n_deg"),
        "warnings": list(result.warnings),
        "metadata": result.metadata,
    }
    if args.out:
        _write_table(df, Path(args.out))
        payload["artifact"] = str(args.out)
    limit = max(0, int(args.table_limit))
    if args.include_table:
        payload["table"] = json.loads(df.head(limit).to_json(orient="records"))

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"terms: {payload['n_terms']}")
    print(f"input_genes: {payload['n_input_genes']}")
    print(f"engine_used: {payload['engine_used']}")
    for w in payload["warnings"]:
        print(f"warning: {w}")
    if args.out:
        print(f"wrote: {args.out}")
    if args.include_table and not df.empty:
        print(df.head(limit).to_string(index=False))
    return 0


def _multi_group_input(args: argparse.Namespace, logger: logging.Logger):
    """A Multi-Group dataset from the input file or --db-id."""
    if getattr(args, "db_id", None):
        return _database_service(args).load(args.db_id)
    if not args.file:
        raise ValueError("needs an input file or --db-id")
    return _load(Path(args.file), args.type or "multi_group", logger)


def _cmd_set_enrichment(args, service, background, libraries, logger) -> int:
    """enrichment --mode modules|significant (GUI: Enrichment → Multi-Group tab)."""
    from services import module_service as ms
    dataset = _multi_group_input(args, logger)
    if args.mode == "modules":
        column = args.module_column or ms.module_column(dataset.dataframe)
        sets = ms.module_gene_sets(dataset, column)
        if not sets:
            print("error: no module / cluster column in the input "
                  "(use --mode significant or --module-column).", file=sys.stderr)
            return 2
        wanted = [str(m) for m in (args.modules or [])]
        unknown = [m for m in wanted if m not in sets]
        if unknown:
            print(f"error: unknown module(s): {', '.join(unknown)} "
                  f"(available: {', '.join(sets)})", file=sys.stderr)
            return 2
        gene_sets = ({m: sets[m] for m in wanted} if wanted else
                     {m: g for m, g in sets.items() if not ms.is_unassigned(m)})
        label, info = "Module", {"input": "modules", "module_column": column}
    else:
        column = ms.significance_column(dataset.dataframe)
        genes = ms.significant_genes(dataset, args.sig_max, column)
        if not genes:
            print(f"error: no gene has {column} <= {args.sig_max:g}.", file=sys.stderr)
            return 2
        gene_sets = {f"{column} ≤ {args.sig_max:g}": genes}
        label, info = "Significant", {"input": "significant", "significance_column": column,
                                      "cutoff": args.sig_max}
    if background is None and not args.engine_background:
        background = ms.dataset_genes(dataset)
        info["background_source"] = "dataset"
    try:
        result = ms.run_set_enrichment(
            gene_sets, dataset_name=dataset.name, organism=args.organism,
            libraries=libraries or None, engine=args.engine, background=background,
            one_sided=args.one_sided, label=label, service=service,
            extra_metadata={"source_dataset": dataset.name, **info})
    except ms.SetEnrichmentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    df = result.dataframe
    sets_info = result.metadata["set_enrichment"]["sets"]
    payload = {"dataset_name": result.dataset_name, "engine_used": result.engine_used,
               "n_terms": int(len(df)), "sets": sets_info,
               "warnings": list(result.warnings), "metadata": result.metadata}
    if args.out:
        _write_table(df, Path(args.out))
        payload["artifact"] = str(args.out)
    if args.include_table:
        payload["table"] = json.loads(df.head(max(0, int(args.table_limit))).to_json(
            orient="records"))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0
    print(f"terms: {payload['n_terms']}  engine_used: {payload['engine_used']}")
    for run in sets_info:
        if run["skipped"]:
            print(f"{label} {run['name']}: skipped ({run['skipped']})")
        else:
            print(f"{label} {run['name']}: {run['n_genes']} genes, {run['n_terms']} terms, "
                  f"{run['n_significant']} FDR <= 0.05")
    for w in payload["warnings"]:
        print(f"warning: {w}")
    if args.out:
        print(f"wrote: {args.out}")
    return 0


def cmd_modules(args: argparse.Namespace) -> int:
    """Module list of a Multi-Group result (GUI: Enrichment → Multi-Group → Open Module List)."""
    logger = logging.getLogger("cmg_cli.modules")
    from services import module_service as ms
    dataset = _multi_group_input(args, logger)
    column = args.module_column or ms.module_column(dataset.dataframe)
    table = ms.module_summary(dataset, column)
    if column is None or table.empty:
        print("error: no module / cluster column in the input.", file=sys.stderr)
        return 2
    if args.out:
        _write_table(table, Path(args.out))
    if args.json:
        print(json.dumps({"module_column": column, "n_modules": int(len(table)),
                          "modules": json.loads(table.to_json(orient="records")),
                          **({"artifact": str(args.out)} if args.out else {})},
                         ensure_ascii=False, indent=2))
        return 0
    print(f"module column: {column}  modules: {len(table)}")
    print(table.to_string(index=False))
    if args.out:
        print(f"wrote: {args.out}")
    return 0


def cmd_expression_search_genes(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.expression")
    dataset = _load(Path(args.file), args.type, logger)
    from services.expression_summary_service import ExpressionSummaryService

    hits = ExpressionSummaryService(logger).search_genes(dataset, args.query, limit=args.limit)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return 0
    if not hits:
        print("no genes matched")
        return 0
    for hit in hits:
        print(f"{hit['gene_id']}\t{hit['gene_name']}")
    return 0


def cmd_expression_lookup(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.expression")
    dataset = _load(Path(args.file), args.type, logger)
    from services.expression_summary_service import ExpressionSummaryService

    long_df = ExpressionSummaryService(logger).lookup(
        dataset, args.genes, top_n_cell_types=args.top_n_cell_types,
        min_pct_expressing=args.min_pct_expressing, min_n_cells=args.min_n_cells,
    )
    if args.out:
        _write_table(long_df, Path(args.out))
        print(f"wrote: {args.out} ({len(long_df)} rows)")
        return 0
    limit = max(0, int(args.table_limit))
    if args.json:
        print(json.dumps(
            json.loads(long_df.head(limit).to_json(orient="records")),
            ensure_ascii=False, indent=2))
        return 0
    if long_df.empty:
        print("no expression rows (check gene names / thresholds)")
        return 0
    print(long_df.head(limit).to_string(index=False))
    return 0


def cmd_filter(args: argparse.Namespace) -> int:
    logger = logging.getLogger("cmg_cli.filter")
    dataset = _load(Path(args.file), args.type, logger)

    from models.data_models import FilterCriteria, FilterMode
    try:
        mode = FilterMode(str(args.mode).replace("-", "_"))
    except ValueError:
        print(f"Invalid --mode: {args.mode!r}", file=sys.stderr)
        return 1

    if mode == FilterMode.GENE_LIST:
        genes = _read_gene_list(args.gene_list_file)
        if args.term_id and genes:
            print("Use either --gene-list-file or --term-id, not both.",
                  file=sys.stderr)
            return 1
        if args.term_id:
            criteria = FilterCriteria(mode=mode, term_id_list=args.term_id)
        elif genes:
            criteria = FilterCriteria(mode=mode, gene_list=genes)
        else:
            print("gene_list mode requires --gene-list-file or --term-id.",
                  file=sys.stderr)
            return 1
    elif mode == FilterMode.KEYWORD:
        keyword = (args.keyword or "").strip()
        if not keyword:
            print("keyword mode requires --keyword.", file=sys.stderr)
            return 1
        criteria = FilterCriteria(
            mode=mode, search_keyword=keyword,
            search_column=args.search_column or "")
    elif mode == FilterMode.COLUMN_SUBSET:
        if not args.columns:
            print("column_subset mode requires --columns.", file=sys.stderr)
            return 1
        criteria = FilterCriteria(mode=mode, subset_columns=args.columns)
    else:
        criteria = FilterCriteria(
            mode=FilterMode.STATISTICAL,
            adj_pvalue_max=args.adj_pvalue_max,
            log2fc_min=args.log2fc_min,
            regulation_direction=args.regulation,
            fdr_max=args.fdr_max,
            fold_enrichment_min=args.fold_enrichment_min,
            go_min_gene_count=args.go_min_gene_count,
            ontology=args.ontology,
            go_direction=args.go_direction,
            mg_padj_max=args.mg_padj_max,
            mg_basemean_min=args.mg_basemean_min,
            atac_annotation=args.atac_annotation,
            atac_distance_max=args.atac_distance_max,
            atac_peak_width_min=args.atac_peak_width_min,
            atac_peak_width_max=args.atac_peak_width_max,
        )

    from services.filter_service import FilterService
    filtered = FilterService().filter(dataset, criteria)
    if filtered is None:
        print("Filter produced no result (unsupported dataset type/mode combination).",
              file=sys.stderr)
        return 1

    print(f"filtered: {len(filtered)}/{len(dataset.dataframe)} rows")
    if mode == FilterMode.COLUMN_SUBSET:
        print(f"columns: {len(filtered.columns)}/{len(dataset.dataframe.columns)}")
    if args.out:
        _write_table(filtered, Path(args.out))
        print(f"wrote: {args.out}")
    else:
        print(filtered.to_string(index=False))
    return 0


def _load_and_filter(file_path: Path, type_arg: Optional[str], criteria, logger: logging.Logger):
    """load_any_dataset + compute_filtered_df를 한 번에 — run/batch가 공유.

    Returns:
        (dataset, filtered_df). filtered_df는 지원 안 되는 타입/모드 조합이면 None.
    """
    dataset = _load(file_path, type_arg, logger)
    from services.filter_service import FilterService
    filtered = FilterService().filter(dataset, criteria)
    return dataset, filtered


def cmd_run(args: argparse.Namespace) -> int:
    """recipe 파일 하나를 recipe.input 단일 파일에 적용 — load -> filter -> export."""
    logger = logging.getLogger("cmg_cli.run")
    from utils.recipe import Recipe

    recipe = Recipe.load(Path(args.recipe))
    criteria = recipe.build_filter_criteria()
    dataset, filtered = _load_and_filter(Path(recipe.input), recipe.type, criteria, logger)

    print(f"loaded: {recipe.input} ({dataset.dataset_type.value}, {len(dataset.dataframe)} rows)")
    if filtered is None:
        print("Filter produced no result (unsupported dataset type/mode combination).",
              file=sys.stderr)
        return 1

    print(f"filtered: {len(filtered)}/{len(dataset.dataframe)} rows")
    out_table = recipe.output.get("table")
    if out_table:
        _write_table(filtered, Path(out_table))
        print(f"wrote: {out_table}")
    else:
        print(filtered.to_string(index=False))
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    """recipe의 filter/output 설정(recipe.input은 무시)을 --inputs 글롭에 매칭되는
    모든 파일에 반복 적용 — 탐색 단계에서 확정한 절차를 여러 데이터셋에 그대로
    재현할 때 쓴다. 한 파일이 실패해도 나머지는 계속 처리하고, 끝에 성공/실패
    개수로 exit code를 정한다(부분 실패 시 1)."""
    logger = logging.getLogger("cmg_cli.batch")
    from utils.recipe import Recipe

    recipe = Recipe.load(Path(args.recipe))
    criteria = recipe.build_filter_criteria()

    inputs = sorted({Path(p) for pattern in args.inputs for p in glob.glob(pattern)})
    if not inputs:
        print(f"No files matched: {args.inputs}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir) if args.out_dir else None
    out_suffix = Path(recipe.output.get("table", "filtered.xlsx")).suffix or ".xlsx"

    manifest = []
    failures = 0
    for f in inputs:
        entry: dict = {"input": str(f)}
        try:
            dataset, filtered = _load_and_filter(f, recipe.type, criteria, logger)
            if filtered is None:
                raise ValueError("Filter produced no result (unsupported type/mode)")
            entry.update(
                status="ok",
                dataset_type=dataset.dataset_type.value,
                rows_total=len(dataset.dataframe),
                rows_filtered=len(filtered),
            )
            if out_dir is not None:
                out_path = out_dir / f"{f.stem}{out_suffix}"
                _write_table(filtered, out_path)
                entry["output"] = str(out_path)
            print(f"[ok] {f.name}: {len(filtered)}/{len(dataset.dataframe)} rows")
        except Exception as exc:  # noqa: BLE001 — 한 파일 실패가 배치 전체를 막지 않게
            entry.update(status="failed", error=str(exc))
            failures += 1
            print(f"[FAIL] {f.name}: {exc}", file=sys.stderr)
        manifest.append(entry)

    if args.manifest:
        Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
        Path(args.manifest).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"wrote manifest: {args.manifest}")

    print(f"batch complete: {len(inputs) - failures}/{len(inputs)} succeeded")
    return 1 if failures else 0


def _add_filter_args(parser: argparse.ArgumentParser) -> None:
    """데이터셋 타입마다 다른 필터 파라미터 전부 — compute_filtered_df가 타입을 보고
    해당하는 것만 쓰고 나머지는 무시한다 (FilterCriteria 기본값과 동일)."""
    parser.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                        help="명시적 데이터셋 타입 힌트 (자동 감지를 건너뜀)")
    parser.add_argument("--mode", default="statistical",
                        choices=["statistical", "gene_list", "gene-list",
                                 "keyword", "column_subset", "column-subset"],
                        help="필터 모드 (default: statistical)")
    parser.add_argument("--gene-list-file", default=None,
                        help="gene_list 모드: 한 줄에 유전자 하나인 텍스트 파일")
    parser.add_argument("--term-id", action="append", default=None,
                        help="gene_list 모드: GO/KEGG term ID (여러 번 지정 가능)")
    parser.add_argument("--keyword", default=None,
                        help="keyword 모드: 부분문자열 검색어")
    parser.add_argument("--search-column", default=None,
                        help="keyword 모드: 검색할 컬럼 (기본: 자동 선택)")
    parser.add_argument("--columns", nargs="+", default=None,
                        help="column_subset 모드: 남길 컬럼 목록")
    parser.add_argument("--adj-pvalue-max", type=float, default=0.05,
                        help="DE/ATAC: adjusted p-value 상한 (default: 0.05)")
    parser.add_argument("--log2fc-min", type=float, default=1.0,
                        help="DE/ATAC: |log2FC| 하한 (default: 1.0)")
    parser.add_argument("--regulation", choices=["up", "down", "both"], default="both",
                        help="DE/ATAC: 방향 제한 (default: both)")
    parser.add_argument("--fdr-max", type=float, default=0.05,
                        help="GO/KEGG: FDR 상한 (default: 0.05)")
    parser.add_argument("--fold-enrichment-min", type=float, default=0.0,
                        help="GO/KEGG: fold enrichment 하한 (default: 0.0)")
    parser.add_argument("--go-min-gene-count", type=int, default=3,
                        help="GO/KEGG: term당 최소 유전자 수 (default: 3, 0=제한 없음)")
    parser.add_argument("--ontology", default="All",
                        help="GO/KEGG: All/BP/MF/CC/KEGG (default: All)")
    parser.add_argument("--go-direction", default="All",
                        help="GO/KEGG: All/UP/DOWN/TOTAL (default: All)")
    parser.add_argument("--mg-padj-max", type=float, default=0.05,
                        help="Multi-Group: adjusted p-value 상한 (default: 0.05)")
    parser.add_argument("--mg-basemean-min", type=float, default=10.0,
                        help="Multi-Group: baseMean 하한 (default: 10.0)")
    parser.add_argument("--atac-annotation", default="All",
                        help="ATAC: 주석 카테고리 (default: All)")
    parser.add_argument("--atac-distance-max", type=int, default=None,
                        help="ATAC: |distance_to_tss| 상한 (bp)")
    parser.add_argument("--atac-peak-width-min", type=int, default=None,
                        help="ATAC: peak width 하한 (bp)")
    parser.add_argument("--atac-peak-width-max", type=int, default=None,
                        help="ATAC: peak width 상한 (bp)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cmg-seqviewer-cli",
        description="CMG-SeqViewer non-interactive load/filter/export "
                    "(same import + filter logic as the GUI).",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="디버그 로그 출력")
    sub = parser.add_subparsers(dest="command", required=True)

    p_load = sub.add_parser("load", help="파일을 로드해 타입/행수/컬럼/유효성만 보고")
    p_load.add_argument("file", help="DE/GO/ATAC/chromVAR/motif/footprint 등 입력 파일")
    p_load.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                        help="명시적 데이터셋 타입 힌트 (자동 감지를 건너뜀)")
    p_load.add_argument("--json", action="store_true",
                        help="판정 결과를 JSON으로 출력 (CI 기계 판독용)")
    p_load.set_defaults(func=cmd_load)

    p_filter = sub.add_parser("filter", help="로드 + 필터 적용 + 결과 export")
    p_filter.add_argument("file", help="입력 파일")
    p_filter.add_argument("--out", default=None,
                          help="출력 파일 경로 (.xlsx/.csv/.tsv/.parquet) — 생략하면 표준출력")
    _add_filter_args(p_filter)
    p_filter.set_defaults(func=cmd_filter)

    p_run = sub.add_parser("run", help="recipe 파일(utils/recipe.py) 하나를 단일 입력에 적용")
    p_run.add_argument("recipe", help="recipe .yaml/.yml/.json 경로")
    p_run.set_defaults(func=cmd_run)

    p_batch = sub.add_parser(
        "batch", help="recipe의 filter/output 설정을 여러 입력 파일에 반복 적용")
    p_batch.add_argument("recipe",
                         help="recipe .yaml/.yml/.json 경로 (recipe의 input 키는 무시됨)")
    p_batch.add_argument("--inputs", nargs="+", required=True,
                         help="글롭 패턴(들) — 예: \"data/*.xlsx\" \"more/*.parquet\"")
    p_batch.add_argument("--out-dir", default=None,
                         help="필터링된 결과를 저장할 디렉터리 (생략하면 export 없이 요약만)")
    p_batch.add_argument("--manifest", default=None,
                         help="파일별 성공/실패·행수 요약을 쓸 JSON 경로")
    p_batch.set_defaults(func=cmd_batch)

    p_summary = sub.add_parser("summary", help="데이터셋 요약을 JSON/텍스트로 출력")
    p_summary.add_argument("file", help="입력 파일")
    p_summary.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                           help="명시적 데이터셋 타입 힌트")
    p_summary.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_summary.set_defaults(func=cmd_summary)

    p_query = sub.add_parser("query", help="컬럼/행 범위를 잘라 표로 출력")
    p_query.add_argument("file", help="입력 파일")
    p_query.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                         help="명시적 데이터셋 타입 힌트")
    p_query.add_argument("--columns", nargs="+", default=None,
                         help="출력할 컬럼 목록 (기본: 전체)")
    p_query.add_argument("--limit", type=int, default=None, help="최대 행 수")
    p_query.add_argument("--offset", type=int, default=0, help="시작 행 (0-based)")
    p_query.add_argument("--out", default=None,
                         help="결과를 저장할 파일 (.csv/.tsv/.xlsx/.parquet)")
    p_query.set_defaults(func=cmd_query)

    p_plot = sub.add_parser("plot", help="등록된 plot_type으로 headless 이미지 생성")
    p_plot.add_argument("file", help="입력 파일")
    p_plot.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                        help="명시적 데이터셋 타입 힌트")
    p_plot.add_argument("--plot-type", required=True,
                        help="예: volcano, heatmap, ma, pca, go_dot")
    p_plot.add_argument("--params-json", default="{}",
                        help="plot_params JSON (기본: {})")
    p_plot.add_argument("--out", required=True,
                        help="출력 이미지 (.png/.pdf/.svg)")
    p_plot.add_argument("--dpi", type=int, default=300, help="raster DPI (기본: 300)")
    p_plot.add_argument("--figsize", default="10x7",
                        help="그림 크기 WIDTHxHEIGHT (기본: 10x7)")
    p_plot.set_defaults(func=cmd_plot)

    p_export = sub.add_parser("export", help="로드한 데이터셋을 파일로 export")
    p_export.add_argument("file", help="입력 파일")
    p_export.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                          help="명시적 데이터셋 타입 힌트")
    p_export.add_argument("--out", required=True,
                          help="출력 파일 (.csv/.tsv/.xlsx/.parquet)")
    p_export.add_argument("--format", choices=["csv", "tsv", "xlsx", "parquet"],
                          default=None, help="출력 포맷 (기본: --out 확장자)")
    p_export.set_defaults(func=cmd_export)

    p_schema = sub.add_parser("schema", help="plot type과 help section 목록")
    p_schema.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_schema.set_defaults(func=cmd_schema)

    p_help = sub.add_parser("help", help="F1 도움말 section 목록/검색/출력")
    p_help.add_argument("query", nargs="?", default=None,
                        help="검색어 (생략하면 전체 목록)")
    p_help.add_argument("--section", default=None,
                        help="section slug를 Markdown으로 출력")
    p_help.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_help.set_defaults(func=cmd_help)

    p_datasets = sub.add_parser("datasets", help="pre-loaded 데이터베이스 목록/상세")
    dsub = p_datasets.add_subparsers(dest="datasets_command", required=True)
    p_ds_list = dsub.add_parser("list", help="데이터베이스 데이터셋 목록")
    p_ds_list.add_argument("--database-dir", default=None,
                           help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ds_list.add_argument("--query", default="",
                           help="alias/notes/tag/researcher 검색")
    p_ds_list.add_argument("--type", default="", help="dataset_type 필터")
    p_ds_list.add_argument("--organism", default="", help="organism 필터")
    p_ds_list.add_argument("--cell-type", default="", help="cell_type 필터")
    p_ds_list.add_argument("--researcher", default="", help="researcher 필터")
    p_ds_list.add_argument("--tag", action="append", default=None,
                           help="tag 필터 (여러 번 지정 가능)")
    p_ds_list.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_ds_list.set_defaults(func=cmd_datasets_list)

    p_ds_describe = dsub.add_parser("describe", help="데이터셋 메타데이터/스키마")
    p_ds_describe.add_argument("dataset_id", help="데이터셋 ID")
    p_ds_describe.add_argument("--database-dir", default=None,
                               help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ds_describe.add_argument("--no-schema", action="store_true",
                               help="parquet을 로드하지 않고 메타데이터만 출력")
    p_ds_describe.add_argument("--json", action="store_true",
                               help="JSON으로 출력")
    p_ds_describe.set_defaults(func=cmd_datasets_describe)

    p_ds_load = dsub.add_parser(
        "load", help="데이터베이스 엔트리를 파일로 export (filter/plot/enrichment 등에 연계)")
    p_ds_load.add_argument("dataset_id", help="데이터셋 ID")
    p_ds_load.add_argument("--database-dir", default=None,
                           help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ds_load.add_argument("--out", required=True,
                           help="출력 파일 (.csv/.tsv/.xlsx/.parquet)")
    p_ds_load.add_argument("--format", choices=["csv", "tsv", "xlsx", "parquet"],
                           default=None, help="출력 포맷 (기본: --out 확장자)")
    p_ds_load.set_defaults(func=cmd_datasets_load)

    p_ds_annotate = dsub.add_parser(
        "annotate",
        help="실험 묶음(project/experiment_id/contrast/timepoint) 제안, --apply로 저장")
    p_ds_annotate.add_argument("dataset_id", nargs="*",
                               help="대상 데이터셋 ID (생략 시 DE/GO/ATAC/multi-group 전체)")
    p_ds_annotate.add_argument("--database-dir", default=None,
                               help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ds_annotate.add_argument("--project", default="",
                               help="대상 데이터셋의 project를 이 값으로 (experiment_id 기본값도 이 값)")
    p_ds_annotate.add_argument("--experiment-id", default="",
                               help="대상 데이터셋의 experiment_id를 이 값으로")
    p_ds_annotate.add_argument("--apply", action="store_true",
                               help="제안을 저장 (없으면 출력만). 빈 값은 기존 값을 덮어쓰지 않음")
    p_ds_annotate.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_ds_annotate.set_defaults(func=cmd_datasets_annotate)

    p_ds_edit = dsub.add_parser(
        "edit", help="메타데이터 수정 (GUI Edit Metadata / Bulk Edit): 미리보기, --apply로 저장")
    p_ds_edit.add_argument("dataset_id", nargs="+", help="대상 데이터셋 ID")
    p_ds_edit.add_argument("--database-dir", default=None,
                           help="database 디렉터리 (기본: 앱 데이터 경로)")
    for option, field_name, text in (
            ("--alias", "alias", "이름 (데이터셋 하나일 때만)"),
            ("--condition", "experiment_condition", "실험 조건"),
            ("--cell-type", "cell_type", "세포 타입"),
            ("--organism", "organism", "유전자 ID 기준 종 (예: mouse)"),
            ("--tissue", "tissue", "조직"),
            ("--timepoint", "timepoint", "시간점"),
            ("--contrast-case", "contrast_case", "비교의 case 라벨"),
            ("--contrast-control", "contrast_control", "비교의 control 라벨"),
            ("--project", "project_name", "프로젝트 (experiment ID는 바꾸지 않음)"),
            ("--experiment-id", "experiment_id", "실험 묶음 ID"),
            ("--genome-build", "genome_build", "참조 게놈 (예: mm10)"),
            ("--n-case", "n_case", "case 표본 수 (meta 분석의 표본 수 가중)"),
            ("--n-control", "n_control", "control 표본 수"),
            ("--notes", "notes", "메모"),
            ("--researcher", "researcher", "담당자, 쉼표로 구분"),
            ("--tags", "tags", "태그, 쉼표로 구분")):
        p_ds_edit.add_argument(option, dest=field_name, default=None, help=text)
    p_ds_edit.add_argument("--add", action="store_true",
                           help="--researcher/--tags를 바꾸지 않고 기존 값에 추가")
    p_ds_edit.add_argument("--clear", action="append", default=None, metavar="FIELD",
                           choices=["condition", "cell-type", "organism", "tissue", "timepoint",
                                    "contrast-case", "contrast-control", "project",
                                    "experiment-id", "genome-build", "n-case", "n-control",
                                    "notes", "researcher", "tags"],
                           help="필드 비우기 (여러 번 지정 가능). 빈 값은 기존 값을 덮어쓰지 않음")
    p_ds_edit.add_argument("--apply", action="store_true", help="저장 (없으면 미리보기만)")
    p_ds_edit.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_ds_edit.set_defaults(func=cmd_datasets_edit)

    p_ds_sync = dsub.add_parser(
        "sync-collection",
        help="컬렉션 사본(폴더 또는 zip)과 DB 맞추기: 미리보기, --apply로 반영")
    p_ds_sync.add_argument("copy", nargs="+",
                           help="컬렉션 사본: 폴더 하나, 또는 zip 파일(나뉜 zip은 모두)")
    p_ds_sync.add_argument("--database-dir", default=None,
                           help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ds_sync.add_argument("--apply", action="store_true",
                           help="미리보기의 기본 선택('*')을 반영 (없으면 출력만)")
    p_ds_sync.add_argument("--mapping", default=None,
                           help="예전 ID ↔ 컬렉션 ID 매핑 CSV (열: dataset_id, collection_dataset_id)")
    p_ds_sync.add_argument("--allow-older", action="store_true",
                           help="이미 맞춘 릴리스보다 오래된 사본도 반영")
    p_ds_sync.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_ds_sync.set_defaults(func=cmd_datasets_sync_collection)

    p_integrate = sub.add_parser(
        "integrate", help="RNA-seq DE와 ATAC-seq DA를 유전자로 통합 (GUI Integrate RNA + ATAC)")
    for key, label in (("rna", "RNA-seq DE"), ("atac", "ATAC-seq DA")):
        source = p_integrate.add_mutually_exclusive_group(required=True)
        source.add_argument(f"--{key}", default=None, metavar="FILE", help=f"{label} 파일")
        source.add_argument(f"--{key}-db-id", default=None, metavar="ID",
                            help=f"{label} 데이터베이스 dataset_id")
    p_integrate.add_argument("--database-dir", default=None,
                             help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_integrate.add_argument("--method", choices=["nearest-gene", "promoter-only"],
                             default="nearest-gene", help="peak-유전자 연결 방식")
    p_integrate.add_argument("--tss-window", type=int, default=2000,
                             help="promoter-only의 TSS 거리 상한, bp (default: 2000)")
    for key in ("rna", "atac"):
        p_integrate.add_argument(f"--{key}-padj-max", type=float, default=0.05,
                                 help=f"{key.upper()} adj p-value 상한 (default: 0.05)")
        p_integrate.add_argument(f"--{key}-log2fc-min", type=float, default=1.0,
                                 help=f"{key.upper()} |log2FC| 하한 (default: 1.0)")
    p_integrate.add_argument("--out", default=None,
                             help="통합 표 저장 (.csv/.tsv/.parquet, .xlsx는 범주별 시트)")
    p_integrate.add_argument("--association", action="store_true",
                             help="DA–DEG 연관 검정도 계산 (GUI DA–DEG Association)")
    p_integrate.add_argument("--association-out", default=None, metavar="FILE",
                             help="연관 검정 표 저장 (.xlsx/.csv/.tsv)")
    p_integrate.add_argument("--association-plot", default=None, metavar="FILE",
                             help="연관 검정 그림 저장 (.png/.svg/.pdf)")
    p_integrate.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_integrate.set_defaults(func=cmd_integrate)

    p_tf = sub.add_parser(
        "tf", help="TF 활성(chromVAR, motif, footprint, 표적 유전자)과 TF 발현을 한 표로")
    for option, text in (
            ("--rna", "RNA-seq DE"), ("--chromvar", "chromVAR diff TF"),
            ("--motif-up", "열린 peak의 motif enrichment (HOMER/AME)"),
            ("--motif-down", "닫힌 peak의 motif enrichment"),
            ("--footprint", "TOBIAS BINDetect"), ("--atac", "ATAC-seq DA (--sites와 함께)")):
        p_tf.add_argument(option, required=option == "--rna", default=None, metavar="FILE|ID",
                          help=f"{text}: 파일 또는 데이터베이스 dataset_id")
    p_tf.add_argument("--sites", default=None, metavar="FILE",
                      help="peak별 motif 표 (peak_id, motif_id, 선택: tf, score) — 표적 유전자 검정")
    p_tf.add_argument("--database-dir", default=None, help="database 디렉터리 (기본: 앱 데이터 경로)")
    for option, value, text in (
            ("--rna-padj-max", 0.05, "TF 발현 변화의 adj p-value 상한"),
            ("--rna-log2fc-min", 0.5, "TF 발현 변화의 |log2FC| 하한"),
            ("--min-base-mean", 10.0, "발현된 것으로 볼 평균 발현량 하한"),
            ("--activity-padj-max", 0.05, "TF 활성 변화의 adj p-value 상한"),
            ("--activity-top-percent", 10.0, "chromVAR 유의성을 쓸 수 없을 때 변화로 볼 상위 비율(%%)"),
            ("--atac-padj-max", 0.05, "표적 검정에 쓸 DA peak의 adj p-value 상한"),
            ("--atac-log2fc-min", 1.0, "표적 검정에 쓸 DA peak의 |log2FC| 하한"),
            ("--site-top-percent", 10.0, "motif마다 점수가 높은 자리만 쓰는 비율(%%), 100이면 전부")):
        p_tf.add_argument(option, type=float, default=value, help=f"{text} (default: {value:g})")
    p_tf.add_argument("--top-n", type=int, default=20, help="출력할 TF 수 (default: 20)")
    p_tf.add_argument("--out", default=None, help="결과 저장 (.xlsx/.csv/.tsv/.parquet)")
    p_tf.add_argument("--plot", default=None, metavar="FILE", help="산점도 저장 (.png/.svg/.pdf)")
    p_tf.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_tf.set_defaults(func=cmd_tf)

    p_compare = sub.add_parser(
        "compare", help="DE 데이터셋 2개 이상의 유전자 overlap 비교")
    p_compare.add_argument("files", nargs="+",
                           help="비교할 DE 입력 파일 2개 이상")
    p_compare.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                           help="모든 입력에 적용할 명시적 타입 힌트")
    p_compare.add_argument("--gene-list", default=None,
                           help="비교할 유전자 목록 텍스트 파일 (한 줄에 하나)")
    p_compare.add_argument("--adj-pvalue-max", type=float, default=0.05,
                           help="유의 유전자 adj p-value 상한 (default: 0.05)")
    p_compare.add_argument("--log2fc-min", type=float, default=1.0,
                           help="유의 유전자 |log2FC| 하한 (default: 1.0)")
    p_compare.add_argument("--out", default=None,
                           help="비교 테이블 저장 (.csv/.tsv/.xlsx/.parquet)")
    p_compare.add_argument("--include-table", action="store_true",
                           help="JSON/text에 비교 테이블 포함")
    p_compare.add_argument("--table-limit", type=int, default=50,
                           help="JSON 테이블 최대 행 (default: 50)")
    p_compare.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_compare.set_defaults(func=cmd_compare)

    p_caps = sub.add_parser(
        "capabilities",
        help="데이터셋으로 가능한 분석과, 안 되는 분석에 빠진 데이터 (GUI Help → Available Analyses와 동일)")
    p_caps.add_argument("files", nargs="*", help="입력 파일 (--db-id와 함께 쓸 수 있음)")
    p_caps.add_argument("--db-id", action="append", default=None,
                        help="데이터베이스 dataset_id (여러 번 지정 가능)")
    p_caps.add_argument("--database-dir", default=None,
                        help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_caps.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                        help="파일 입력에 적용할 명시적 타입 힌트")
    p_caps.add_argument("--all", action="store_true",
                        help="가능하지 않은 분석도 이유와 함께 표시 (--json은 항상 전부)")
    p_caps.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_caps.set_defaults(func=cmd_capabilities)

    p_meta = sub.add_parser(
        "meta", help="데이터셋 간 meta 분석 (genes: DE, terms: GO/KEGG)")
    msub = p_meta.add_subparsers(dest="meta_command", required=True)

    def _meta_common(p):
        p.add_argument("files", nargs="*", help="입력 파일 (--db-id와 합쳐 2개 이상)")
        p.add_argument("--db-id", action="append", default=None,
                       help="데이터베이스 dataset_id (여러 번 지정 가능)")
        p.add_argument("--database-dir", default=None,
                       help="database 디렉터리 (기본: 앱 데이터 경로)")
        p.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                       help="파일 입력에 적용할 명시적 타입 힌트")
        p.add_argument("--fdr-max", type=float, default=0.05,
                       help="요약에서 유의로 셀 meta FDR 상한 (default: 0.05)")
        p.add_argument("--top-n", type=int, default=20,
                       help="범주별 상위 이름 수 (default: 20)")
        p.add_argument("--out", default=None,
                       help="결과 테이블 저장 (.csv/.tsv/.xlsx/.parquet)")
        p.add_argument("--include-table", action="store_true",
                       help="JSON에 결과 테이블 앞부분 포함")
        p.add_argument("--table-limit", type=int, default=50,
                       help="JSON 테이블 최대 행 (default: 50)")
        p.add_argument("--json", action="store_true", help="JSON으로 출력")
        p.add_argument("--representative", action="append", default=None,
                       help="같은 experiment_id 데이터셋 중 결합에 쓸 비교 (이름/파일/--db-id, "
                            "반복 가능; 기본: 처음 입력한 것)")
        p.add_argument("--weight-by-n", action="store_true",
                       help="Stouffer를 표본 수로 가중 (표본 수는 database 메타정보 또는 --n)")
        p.add_argument("--n", action="append", default=None, metavar="NAME=CASE,CONTROL",
                       help="입력의 표본 수 (예: study1=4,4; 반복 가능, --weight-by-n 포함)")
        p.add_argument("--save-db", default=None, metavar="ALIAS",
                       help="결과를 recipe와 함께 database에 저장 (이 이름으로; "
                            "--db-id 입력만 나중에 meta recompute 가능)")

    p_mg = msub.add_parser("genes", help="유전자 수준 meta (GUI Analysis → Meta-analysis, Genes와 동일)")
    _meta_common(p_mg)
    p_mg.add_argument("--log2fc-min", type=float, default=0.0,
                      help="표에 나열할 유전자의 |log2FC| 하한 (default: 0 = 모든 유전자). "
                           "meta 통계와 FDR은 항상 측정된 모든 유전자로 계산")
    p_mg.add_argument("--adj-pvalue-max", type=float, default=1.0,
                      help="표에 나열할 유전자의 adj p-value 상한 (default: 1)")
    p_mg.add_argument("--common-only", action="store_true",
                      help="모든 데이터셋에서 통과한 유전자만")
    p_mg.add_argument("--no-unique", action="store_true",
                      help="일부 데이터셋에만 있는 유전자 제외")
    p_mg.add_argument("--cross-species", action="store_true",
                      help="비인간 데이터셋을 human ortholog로 통일")
    p_mg.add_argument("--random-effects", choices=["dl", "reml"], default="dl",
                      help="연구 간 분산(τ²) 추정: DerSimonian-Laird(기본) 또는 REML")
    p_mg.add_argument("--ci", choices=["wald", "hksj", "hksj-mod"], default="wald",
                      help="random-effects 신뢰구간·p: 정규분포(기본), Hartung-Knapp, "
                           "수정 Hartung-Knapp (연구가 2~5개면 hksj-mod 권장)")
    p_mg.add_argument("--prediction-interval", action="store_true",
                      help="95%% 예측구간 열 추가 (연구 3개 이상)")
    p_mg.set_defaults(func=cmd_meta_genes)

    p_mt = msub.add_parser("terms", help="GO/KEGG term 수준 meta (GUI Analysis → Meta-analysis, GO/KEGG terms와 동일)")
    _meta_common(p_mt)
    p_mt.add_argument("--term-ids", nargs="+", default=None,
                      help="비교할 term ID (예: GO:0006955 hsa04110)")
    p_mt.add_argument("--term-ids-file", default=None,
                      help="term ID 텍스트 파일 (한 줄에 하나)")
    p_mt.add_argument("--term-fdr-max", type=float, default=0.05,
                      help="term ID 미지정 시: 어느 데이터셋에서든 FDR <= 값인 term 사용")
    p_mt.add_argument("--include-truncated", action="store_true",
                      help="유의 term만 남긴 GO 목록도 결합에 포함 (편향; 기본은 제외)")
    p_mt.add_argument("--max-terms", type=int, default=500,
                      help="자동 선택 term 최대 수 (default: 500)")
    p_mt.set_defaults(func=cmd_meta_terms)

    p_mr = msub.add_parser(
        "recompute", help="database에 저장된 meta 결과를 recipe로 다시 계산해 저장된 표와 비교 "
                          "(GUI Database Browser → Recompute from Recipe와 동일; "
                          "exit 0 같음, 1 다름, 2 계산 불가)")
    p_mr.add_argument("dataset_id", help="저장된 meta 결과의 dataset_id")
    p_mr.add_argument("--database-dir", default=None,
                      help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_mr.add_argument("--out", default=None, help="다시 계산한 표 저장")
    p_mr.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_mr.set_defaults(func=cmd_meta_recompute)

    p_ml = msub.add_parser(
        "link", help="결과 연결: meta 결과 × Multi-Group(LRT/time-series/module) × DE "
                     "(GUI Analysis → Link Results와 동일)")
    p_ml.add_argument("files", nargs="*",
                      help="입력 파일, 'label=path' 형식 가능 (예: meta=meta.csv mod=modules.csv)")
    p_ml.add_argument("--db-id", action="append", default=None,
                      help="데이터베이스 dataset_id, 'label=id' 형식 가능 (반복)")
    p_ml.add_argument("--database-dir", default=None,
                      help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_ml.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                      help="파일 입력에 적용할 명시적 타입 힌트")
    p_ml.add_argument("--where", default=None,
                      help='조건식 (예: \'meta.dir == "down" and meta.fdr < 0.05 and mod.module == "3"\')')
    p_ml.add_argument("--common-only", action="store_true",
                      help="모든 결과에 있는 유전자만")
    p_ml.add_argument("--genes", nargs="+", default=None, help="이 유전자만 (symbol 또는 gene_id)")
    p_ml.add_argument("--gene-list", default=None, help="유전자 목록 파일 (한 줄에 하나)")
    p_ml.add_argument("--top-n", type=int, default=20,
                      help="출력할 유전자 이름 수 (default: 20)")
    p_ml.add_argument("--out", default=None,
                      help="연결 표 저장 (.csv/.tsv/.xlsx/.parquet)")
    p_ml.add_argument("--include-table", action="store_true",
                      help="JSON에 표 앞부분 포함")
    p_ml.add_argument("--table-limit", type=int, default=50,
                      help="JSON 테이블 최대 행 (default: 50)")
    p_ml.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_ml.set_defaults(func=cmd_meta_link)

    p_enrich = sub.add_parser(
        "enrichment", help="GO/KEGG enrichment (dataset/paste/meta/modules/significant source)")
    p_enrich.add_argument("file", nargs="?", default=None,
                          help="DE 또는 meta-signature 입력 파일 (--mode paste에서는 생략)")
    p_enrich.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                          help="명시적 데이터셋 타입 힌트")
    p_enrich.add_argument("--mode", choices=["dataset", "paste", "meta", "modules", "significant"],
                          default="dataset",
                          help="enrichment source (default: dataset). modules = Multi-Group 결과의 "
                               "module마다 한 번씩, significant = padj 통과 유전자 (배경 기본: "
                               "그 데이터셋 전체 유전자)")
    p_enrich.add_argument("--db-id", default=None,
                          help="modules/significant 모드: 입력 대신 database dataset_id")
    p_enrich.add_argument("--database-dir", default=None,
                          help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_enrich.add_argument("--modules", nargs="+", default=None,
                          help="modules 모드: 분석할 module (기본: 전체, 미할당 grey/0 제외)")
    p_enrich.add_argument("--module-column", default=None,
                          help="modules 모드: module 컬럼 (기본: 자동 — cluster_id, module …)")
    p_enrich.add_argument("--sig-max", type=float, default=0.05,
                          help="significant 모드: padj(없으면 p-value) 상한 (default: 0.05)")
    p_enrich.add_argument("--engine-background", action="store_true",
                          help="modules/significant 모드: 배경을 데이터셋 유전자 대신 엔진 기본으로")
    p_enrich.add_argument("--direction", choices=["UP", "DOWN", "TOTAL"], default="TOTAL",
                          help="dataset / meta 모드: 방향 — UP, DOWN 또는 둘 다(TOTAL). "
                               "meta 모드는 meta 효과(meta_log2fc_mean)의 부호 (default: TOTAL)")
    p_enrich.add_argument("--fc-min", type=float, default=1.0,
                          help="dataset 모드: |log2FC| 하한 (default: 1.0)")
    p_enrich.add_argument("--fdr-max", type=float, default=0.05,
                          help="dataset 모드: adjusted p-value 상한 (default: 0.05)")
    p_enrich.add_argument("--organism", choices=["human", "mouse"], default="human",
                          help="종 (default: human)")
    p_enrich.add_argument("--libraries", nargs="+", default=None,
                          choices=["BP", "CC", "MF", "KEGG"],
                          help="ontology 목록 (기본: BP CC MF KEGG 전체)")
    p_enrich.add_argument("--engine", choices=["auto", "online", "local", "offline"],
                          default="auto", help="enrichment 엔진 (default: auto)")
    p_enrich.add_argument("--background-file", default=None,
                          help="custom background 유전자 목록 파일 (한 줄에 하나)")
    p_enrich.add_argument("--one-sided", action="store_true",
                          help="Fisher one-sided 테스트 적용")
    p_enrich.add_argument("--gene-list-file", default=None,
                          help="paste 모드: 유전자 목록 파일 (한 줄에 하나)")
    p_enrich.add_argument("--meta-cutoff", type=float, default=0.05,
                          help="meta 모드: meta_fdr_stouffer 상한 (예전 표는 meta_fdr_fisher; "
                               "default: 0.05)")
    p_enrich.add_argument("--meta-direction-required", action="store_true",
                          help="meta 모드: meta_direction과 부호 불일치 행 제거")
    p_enrich.add_argument("--prerank", action="store_true",
                          help="meta 모드: ORA 대신 GSEA prerank 실행")
    p_enrich.add_argument("--out", default=None,
                          help="결과 테이블 저장 경로 (.csv/.tsv/.xlsx/.parquet)")
    p_enrich.add_argument("--include-table", action="store_true",
                          help="JSON/텍스트에 결과 테이블 포함")
    p_enrich.add_argument("--table-limit", type=int, default=50,
                          help="JSON/텍스트 테이블 최대 행 (default: 50)")
    p_enrich.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_enrich.set_defaults(func=cmd_enrichment)

    p_mod = sub.add_parser(
        "modules", help="Multi-Group 결과의 module 목록 (크기, 대표 패턴, 대표 유전자)")
    p_mod.add_argument("file", nargs="?", default=None, help="Multi-Group 입력 파일")
    p_mod.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                       help="명시적 데이터셋 타입 힌트 (기본: multi_group)")
    p_mod.add_argument("--db-id", default=None, help="입력 대신 database dataset_id")
    p_mod.add_argument("--database-dir", default=None,
                       help="database 디렉터리 (기본: 앱 데이터 경로)")
    p_mod.add_argument("--module-column", default=None,
                       help="module 컬럼 (기본: 자동 — cluster_id, module …)")
    p_mod.add_argument("--out", default=None, help="module 목록 저장")
    p_mod.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_mod.set_defaults(func=cmd_modules)

    p_expr = sub.add_parser(
        "expression", help="Expression Summary(gene x cell-type) 검색/조회")
    esub = p_expr.add_subparsers(dest="expression_command", required=True)

    p_expr_search = esub.add_parser(
        "search-genes", help="gene_id/gene_name 부분문자열 검색")
    p_expr_search.add_argument("file", help="expression_summary 입력 파일")
    p_expr_search.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                               help="명시적 데이터셋 타입 힌트")
    p_expr_search.add_argument("--query", required=True, help="검색어 (부분문자열)")
    p_expr_search.add_argument("--limit", type=int, default=20,
                               help="최대 결과 수 (default: 20)")
    p_expr_search.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_expr_search.set_defaults(func=cmd_expression_search_genes)

    p_expr_lookup = esub.add_parser(
        "lookup", help="gene x cell-type 값 조회 (top-N cell type 랭킹)")
    p_expr_lookup.add_argument("file", help="expression_summary 입력 파일")
    p_expr_lookup.add_argument("--type", choices=_TYPE_CHOICES, default=None,
                               help="명시적 데이터셋 타입 힌트")
    p_expr_lookup.add_argument("--genes", nargs="+", required=True,
                               help="조회할 gene_id/gene_name 목록")
    p_expr_lookup.add_argument("--top-n-cell-types", type=int, default=10,
                               help="평균 발현 기준 상위 N개 cell type (0=전체, default: 10)")
    p_expr_lookup.add_argument("--min-pct-expressing", type=float, default=0.0,
                               help="pct_expressing 하한 (default: 0.0)")
    p_expr_lookup.add_argument("--min-n-cells", type=float, default=0.0,
                               help="n_cells 하한 (default: 0.0)")
    p_expr_lookup.add_argument("--out", default=None,
                               help="결과 저장 경로 (.csv/.tsv/.xlsx/.parquet)")
    p_expr_lookup.add_argument("--table-limit", type=int, default=50,
                               help="JSON/텍스트 출력 최대 행 (default: 50)")
    p_expr_lookup.add_argument("--json", action="store_true", help="JSON으로 출력")
    p_expr_lookup.set_defaults(func=cmd_expression_lookup)

    return parser


def _escape_unencodable(error):
    """Codec error handler: characters the encoding lacks become \\uXXXX (valid in JSON too)."""
    if not isinstance(error, UnicodeEncodeError):
        raise error
    units = error.object[error.start:error.end].encode("utf-16-be", "surrogatepass")
    return "".join(f"\\u{units[i]:02x}{units[i + 1]:02x}" for i in range(0, len(units), 2)), error.end


def _make_output_safe() -> None:
    """Redirected output on Windows uses the legacy code page (cp1252, cp949), which lacks
    characters such as an arrow or a dash; printing one must not end the command."""
    codecs.register_error("cmg_escape", _escape_unencodable)
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="cmg_escape")


def main(argv: Optional[list[str]] = None) -> int:
    _make_output_safe()
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 — CLI 경계: 메시지 출력 후 non-zero 종료
        print(f"Error: {exc}", file=sys.stderr)
        if args.verbose:
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
