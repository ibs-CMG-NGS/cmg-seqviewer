"""Readiness audit of the local database for cross-dataset meta-analysis.

Qt-free helpers used by ``scripts/audit_metadata.py`` (roadmap P0) and, later,
by the meta-analysis service (roadmap P4: GO selection-bias guard).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import pandas as pd

# Metadata fields that meta-analysis selection/grouping relies on (roadmap §2, P3).
META_FIELDS = [
    "organism", "experiment_condition", "tags", "tissue", "cell_type",
    "timepoint", "project_name", "experiment_id", "contrast_case", "contrast_control",
    "sample_count", "researcher", "analysis_date",
]

# Columns a DE dataset needs for each meta method.
DE_COLUMNS = {
    "log2fc": "effect size (all methods)",
    "pvalue": "raw p (Fisher/Stouffer)",
    "adj_pvalue": "fallback p / filtering",
    "lfcse": "standard error (random-effects)",
    "stat": "Wald statistic",
    "base_mean": "expression level",
}

_VS_RE = re.compile(r"(.+?)[\s_\-]+vs\.?[\s_\-]+(.+)", re.IGNORECASE)
_TRAILING_NOISE = re.compile(
    r"[\s_\-]*(de|deg|go|kegg|go\+kegg|go_kegg|results?|parquet|csv|xlsx)$", re.IGNORECASE)


def _filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip() != ""


def parse_contrast(text: str) -> Optional[Tuple[str, str]]:
    """'Chronic_24h vs Control DE' -> ('Chronic_24h', 'Control'). None if no 'vs'."""
    if not text:
        return None
    stem = re.sub(r"\.(parquet|csv|tsv|xlsx?)$", "", str(text).strip(), flags=re.IGNORECASE)
    m = _VS_RE.match(stem)
    if not m:
        return None
    case = m.group(1).strip(" _-")
    control = m.group(2).strip(" _-")
    prev = None
    while prev != control:
        prev = control
        control = _TRAILING_NOISE.sub("", control).strip(" _-")
    if not case or not control:
        return None
    return case, control


def go_list_completeness(df: Optional[pd.DataFrame]) -> str:
    """Classify a GO/KEGG result table.

    ``full``             — non-significant terms are present (max raw p >= 0.5)
    ``significant_only`` — every stored term is significant (max FDR <= 0.05 or max p < 0.05)
    ``partial``          — some cutoff was applied, but not a significance-only one
    ``unknown``          — no p-value/FDR column
    """
    if df is None or df.empty:
        return "unknown"
    p_col = next((c for c in ("pvalue", "p_value", "pval") if c in df.columns), None)
    f_col = next((c for c in ("fdr", "adj_pvalue", "p.adjust", "qvalue") if c in df.columns), None)
    p = pd.to_numeric(df[p_col], errors="coerce").max() if p_col else None
    f = pd.to_numeric(df[f_col], errors="coerce").max() if f_col else None
    if p is None and f is None:
        return "unknown"
    if p is not None and p >= 0.5:
        return "full"
    if (f is not None and f <= 0.05) or (p is not None and p < 0.05):
        return "significant_only"
    return "partial"


def audit(records: Iterable[Dict[str, Any]],
          load_df: Callable[[str], Optional[pd.DataFrame]]) -> Dict[str, Any]:
    """Aggregate audit. ``records`` are DatabaseService.list() dicts."""
    records = list(records)
    by_type = Counter(r.get("dataset_type", "") for r in records)
    fill = {f: sum(1 for r in records if _filled(r.get(f))) for f in META_FIELDS}

    de = [r for r in records if r.get("dataset_type") == "differential_expression"]
    go = [r for r in records if r.get("dataset_type") == "go_analysis"]

    de_cols = Counter()
    de_rows = 0
    de_loaded = 0
    for r in de:
        df = load_df(r["dataset_id"])
        if df is None:
            continue
        de_loaded += 1
        de_rows += len(df)
        for col in DE_COLUMNS:
            if col in df.columns:
                de_cols[col] += 1

    go_completeness = Counter()
    for r in go:
        go_completeness[go_list_completeness(load_df(r["dataset_id"]))] += 1

    contrasts: List[Dict[str, Any]] = []
    unparsed = 0
    for r in de:
        parsed = None
        for key in ("experiment_condition", "alias", "original_filename"):
            parsed = parse_contrast(r.get(key) or "")
            if parsed:
                break
        if parsed is None:
            unparsed += 1
            continue
        contrasts.append({"dataset_id": r["dataset_id"], "alias": r.get("alias", ""),
                          "organism": r.get("organism") or "?",
                          "case": parsed[0], "control": parsed[1]})
    groups = defaultdict(list)
    for c in contrasts:
        groups[(c["organism"], c["control"].upper())].append(c)
    shared = {k: v for k, v in groups.items() if len(v) > 1}

    return {
        "n_datasets": len(records),
        "by_type": dict(by_type),
        "field_fill": fill,
        "de": {
            "n": len(de), "loaded": de_loaded, "rows": de_rows,
            "columns": {c: de_cols.get(c, 0) for c in DE_COLUMNS},
            "organism": dict(Counter((r.get("organism") or "?") for r in de)),
            "contrast_parsed": len(contrasts), "contrast_unparsed": unparsed,
            "shared_control_groups": len(shared),
            "datasets_in_shared_groups": sum(len(v) for v in shared.values()),
        },
        "go": {"n": len(go), "completeness": dict(go_completeness)},
        "_contrasts": contrasts,
        "_shared_groups": {f"{k[0]} / {k[1]}": [c["alias"] for c in v] for k, v in shared.items()},
    }


def render_markdown(summary: Dict[str, Any], *, details: bool = False, date: str = "") -> str:
    """Markdown report. ``details`` adds per-dataset names (keep out of public docs)."""
    n = summary["n_datasets"]
    de, go = summary["de"], summary["go"]
    lines = [f"# Meta-analysis readiness audit{(' — ' + date) if date else ''}", "",
             f"Datasets: **{n}**", "", "## Datasets by type", "",
             "| Type | Count |", "|---|---|"]
    for t, c in sorted(summary["by_type"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {t} | {c} |")
    lines += ["", "## Metadata field fill rate (all datasets)", "",
              "| Field | Filled | Rate |", "|---|---|---|"]
    for f, c in summary["field_fill"].items():
        lines.append(f"| {f} | {c} / {n} | {100 * c / n:.0f}% |" if n else f"| {f} | 0 | - |")
    lines += ["", "## DE datasets", "",
              f"- Count: {de['n']} (loaded {de['loaded']}), total rows {de['rows']:,}",
              "- Organism: " + ", ".join(f"{k} {v}" for k, v in sorted(de["organism"].items())),
              f"- Contrast parsed from name/condition: {de['contrast_parsed']} / {de['n']}",
              f"- Candidate shared-control groups (same organism + control label): "
              f"{de['shared_control_groups']} groups covering {de['datasets_in_shared_groups']} datasets",
              "", "| Column | Purpose | Present |", "|---|---|---|"]
    for col, purpose in DE_COLUMNS.items():
        lines.append(f"| `{col}` | {purpose} | {de['columns'].get(col, 0)} / {de['loaded']} |")
    lines += ["", "## GO/KEGG result tables", "",
              f"- Count: {go['n']}", "", "| Stored terms | Count |", "|---|---|"]
    for k in ("full", "partial", "significant_only", "unknown"):
        lines.append(f"| {k} | {go['completeness'].get(k, 0)} |")
    lines += ["", "`significant_only` tables bias term-level meta-analysis "
              "(roadmap P4 #3): absent terms look untested rather than non-significant."]
    if details:
        lines += ["", "## Details (per dataset)", "", "### Parsed contrasts", "",
                  "| Alias | Organism | Case | Control |", "|---|---|---|---|"]
        for c in summary["_contrasts"]:
            lines.append(f"| {c['alias']} | {c['organism']} | {c['case']} | {c['control']} |")
        lines += ["", "### Candidate shared-control groups", ""]
        for k, v in summary["_shared_groups"].items():
            lines.append(f"- **{k}**: " + ", ".join(v))
    return "\n".join(lines) + "\n"
