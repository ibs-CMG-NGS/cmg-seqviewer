"""Stored meta-analysis results: recipe, recompute and compare (roadmap P5b).

A meta-analysis result saved to the database (``DatasetType.META_ANALYSIS``)
carries an ``analysis_recipe``: the parameters, the input datasets (database
IDs, names, the ``experiment_id`` each had at the time and, when the inputs come
from the database, their file's row count and SHA-256), the representative
comparisons and the app version. :func:`recompute` loads the inputs by ID and
reruns :class:`MetaAnalysisService`; :func:`compare_tables` checks the rerun
against the stored table and :func:`input_changes` tells whether a difference
comes from changed input files or from the calculation itself.

Qt-free: used by the GUI (database browser), the CLI (``meta recompute``) and
tests.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from models.data_models import Dataset, DatasetType, META_RECIPE_KIND

#: 2: the meta FDR is computed over every measured gene / term (v1: over the
#: listed rows only) and the per-dataset columns show every dataset's own values
#: 3: GO terms are matched within their gene set (UP / DOWN / TOTAL), one row
#: per term and gene set (v2: the first row of each term ID, whatever its set)
#: 4: statistical options (random-effects method, Stouffer weights); a recipe without
#: them is recomputed with the defaults, which are the methods it was made with. A
#: missing standard error is taken from the test statistic
RECIPE_VERSION = 4
IMPLIED_SE_SINCE = 4
FDR_OVER_ALL_SINCE = 2
TERMS_BY_GENE_SET_SINCE = 3

#: gene_meta / term_meta keyword arguments kept in ``recipe["params"]``
GENE_PARAMS = ("log2fc_min", "adj_pvalue_max", "common_only", "include_unique",
               "cross_species", "meta_stats", "tau2_method", "ci_method",
               "stouffer_weights", "prediction_interval", "sample_sizes")
TERM_PARAMS = ("term_ids", "meta_stats", "include_truncated", "stouffer_weights",
               "sample_sizes")

#: ``fingerprint(dataset_id)`` → ``{"n_rows", "file_sha256"}`` or None
#: (``DatabaseManager.input_fingerprint``)
Fingerprint = Callable[[str], Optional[Dict[str, Any]]]


class MetaRecipeError(Exception):
    """The recipe cannot be recomputed (missing inputs, unknown version…)."""


def is_meta_recipe(recipe: Optional[Dict[str, Any]]) -> bool:
    return bool(recipe) and recipe.get("kind") == META_RECIPE_KIND


def _fingerprint_of(fingerprint: Optional[Fingerprint], dataset_id: str) -> Optional[Dict[str, Any]]:
    if fingerprint is None or not dataset_id:
        return None
    try:
        return fingerprint(dataset_id) or None
    except Exception:  # noqa: BLE001 — an unreadable file is reported as "missing"
        return None


def build_recipe(result, datasets: Sequence[Dataset],
                 fingerprint: Optional[Fingerprint] = None) -> Dict[str, Any]:
    """Recipe for ``result`` (a :class:`MetaResult`) computed from ``datasets``.

    ``datasets`` must be the inputs in the order they were passed to the
    service — column order and the default representative depend on it.
    ``fingerprint`` (``DatabaseManager.input_fingerprint``) records each
    database input's file (row count, SHA-256) for :func:`input_changes`.
    """
    src = dict(result.recipe or {})
    keys = TERM_PARAMS if result.kind == "term" else GENE_PARAMS
    params = {k: src[k] for k in keys if k in src}
    if "term_ids" in params:
        params["term_ids"] = list(params["term_ids"])
    inputs = []
    for ds in datasets:
        md = ds.metadata or {}
        entry = {
            "name": ds.name,
            "dataset_id": str(md.get("dataset_id") or ""),
            "experiment_id": str(md.get("experiment_id") or ""),
            "dataset_type": ds.dataset_type.value,
        }
        fp = _fingerprint_of(fingerprint, entry["dataset_id"])
        if fp and fp.get("file_sha256"):
            entry["n_rows"] = fp.get("n_rows")
            entry["file_sha256"] = str(fp["file_sha256"])
        inputs.append(entry)
    try:
        from version import __version__ as app_version
    except Exception:  # pragma: no cover - version module always present in the app
        app_version = ""
    return {
        "kind": META_RECIPE_KIND,
        "recipe_version": RECIPE_VERSION,
        "level": result.kind,
        "title": result.title,
        "params": params,
        "representatives": list(src.get("representatives") or []),
        "inputs": inputs,
        "experiments": list((result.summary or {}).get("experiments") or []),
        "safe_names": list((result.summary or {}).get("safe_names") or []),
        "app_version": app_version,
        "created": datetime.now().isoformat(timespec="seconds"),
    }


def inputs_not_in_database(recipe: Dict[str, Any]) -> List[str]:
    """Names of inputs without a database ID (loaded from a file) — such a
    result can be stored but not recomputed."""
    return [str(i.get("name", "")) for i in recipe.get("inputs") or []
            if not str(i.get("dataset_id") or "").strip()]


def meta_dataset(result, datasets: Sequence[Dataset] = (), name: Optional[str] = None,
                 recipe: Optional[Dict[str, Any]] = None,
                 fingerprint: Optional[Fingerprint] = None) -> Dataset:
    """A :class:`MetaResult` as a ``META_ANALYSIS`` dataset ready for
    ``DatabaseManager.import_dataset`` (the recipe rides in
    ``metadata["analysis_recipe"]``). Pass ``recipe`` when it was built
    earlier (at compute time), else it is built from ``datasets``."""
    recipe = dict(recipe) if recipe else build_recipe(result, datasets, fingerprint)
    organisms = {str((ds.metadata or {}).get("organism") or "").strip() for ds in datasets}
    metadata: Dict[str, Any] = {
        "analysis_recipe": recipe,
        "dataset_names": list(result.dataset_names),
        "meta_level": result.kind,
    }
    if result.kind == "gene":
        metadata["meta_recipe"] = dict(result.recipe or {})   # link_service reads this
        if (result.recipe or {}).get("cross_species"):
            metadata["organism"] = "Homo sapiens"
    if "organism" not in metadata and len(organisms) == 1 and "" not in organisms:
        metadata["organism"] = organisms.pop()
    if result.kind != "gene":
        metadata["safe_names"] = list((result.summary or {}).get("safe_names") or [])
    return Dataset(name=name or result.title, dataset_type=DatasetType.META_ANALYSIS,
                   dataframe=result.table.copy(), metadata=metadata)


def stored_view(dataset: Dataset) -> Dataset:
    """How a stored meta result opens in the app.

    A term-level result is a GO term comparison table: it opens as
    ``GO_ANALYSIS`` with ``is_go_comparison`` so the GO comparison plots work,
    as the sheet did when it was computed. A gene-level result stays
    ``META_ANALYSIS`` (Link Results and the meta enrichment source detect it by
    its columns)."""
    md = dict(dataset.metadata or {})
    recipe = md.get("analysis_recipe") or {}
    if not is_meta_recipe(recipe):
        return dataset
    md.setdefault("dataset_names", [i.get("name", "") for i in recipe.get("inputs") or []])
    if recipe.get("level") == "term":
        md["is_go_comparison"] = True
        md.setdefault("safe_names", list(recipe.get("safe_names") or [])
                      or _term_safe_names(dataset.dataframe))
        md.setdefault("n_terms_total", len(dataset.dataframe) if dataset.dataframe is not None else 0)
        return dataclasses.replace(dataset, dataset_type=DatasetType.GO_ANALYSIS, metadata=md)
    md.setdefault("meta_recipe", {"kind": "gene", **(recipe.get("params") or {}),
                                  "representatives": recipe.get("representatives") or []})
    return dataclasses.replace(dataset, metadata=md)


def _term_safe_names(df: Optional[pd.DataFrame]) -> List[str]:
    """Per-dataset column prefixes of a term table (``{safe}_fe``)."""
    if df is None:
        return []
    return [c[:-3] for c in df.columns if str(c).endswith("_fe")]


# ------------------------------------------------------------------ recompute

def recompute(recipe: Dict[str, Any], load: Callable[[str], Optional[Dataset]],
              service=None) -> Tuple[Any, List[str]]:
    """Rerun the meta-analysis described by ``recipe``.

    ``load(dataset_id)`` returns the input dataset (``DatabaseManager.load_dataset``).
    Each input gets its recorded name and ``experiment_id`` back so the table's
    column names and experiment grouping match the stored result; a changed
    ``experiment_id`` in the database is reported in the returned notes.

    Returns ``(MetaResult, notes)``. Raises :class:`MetaRecipeError`.
    """
    if not is_meta_recipe(recipe):
        raise MetaRecipeError("Not a meta-analysis recipe.")
    version = int(recipe.get("recipe_version") or 0)
    if version > RECIPE_VERSION:
        raise MetaRecipeError(
            f"This recipe was written by a newer version (recipe v{version}); "
            f"update the app to recompute it.")
    level = recipe.get("level")
    if level not in ("gene", "term"):
        raise MetaRecipeError(f"Unknown meta-analysis level: {level!r}")
    inputs = list(recipe.get("inputs") or [])
    if not inputs:
        raise MetaRecipeError("The recipe lists no input datasets.")
    no_id = inputs_not_in_database(recipe)
    if no_id:
        raise MetaRecipeError(
            "These inputs were not loaded from the database, so they cannot be reloaded:\n  "
            + "\n  ".join(no_id))

    notes: List[str] = []
    datasets: List[Dataset] = []
    missing: List[str] = []
    for inp in inputs:
        ds = load(str(inp["dataset_id"]))
        if ds is None or ds.dataframe is None:
            missing.append(f"{inp.get('name', '')} (id {inp['dataset_id']})")
            continue
        md = dict(ds.metadata or {})
        recorded = str(inp.get("experiment_id") or "")
        current = str(md.get("experiment_id") or "")
        if current.strip().lower() != recorded.strip().lower():
            notes.append(f"{inp.get('name', '')}: experiment_id is now "
                         f"{current or '(none)'}; recomputed with the recorded "
                         f"{recorded or '(none)'}.")
        md["experiment_id"] = recorded
        datasets.append(dataclasses.replace(ds, name=str(inp.get("name") or ds.name),
                                            metadata=md))
    if missing:
        raise MetaRecipeError("Input datasets not found in the database:\n  "
                              + "\n  ".join(missing))

    if version < TERMS_BY_GENE_SET_SINCE and level != "gene":
        notes.append(
            "Saved by an earlier version, which matched GO terms by their ID only: for a "
            "GO dataset with UP / DOWN / TOTAL rows it used the first row of each term, "
            "whichever gene set that was. Terms are now matched within their gene set "
            "(one row per term and gene set), so a dataset with gene sets gives more "
            "rows and different values.")
    if version < FDR_OVER_ALL_SINCE and (recipe.get("params") or {}).get("meta_stats", True):
        notes.append(
            "Saved by an earlier version, which computed the meta FDR over the listed "
            "rows only and left a dataset's columns blank where the gene did not pass "
            "the cutoffs. The FDR is now computed over every measured "
            + ("gene" if level == "gene" else "term")
            + " and those columns are filled in, so these columns differ from the "
            "saved table; the p-values and effects do not.")
    if service is None:
        from services.meta_analysis_service import MetaAnalysisService
        service = MetaAnalysisService()
    params = dict(recipe.get("params") or {})
    reps = list(recipe.get("representatives") or [])
    if level == "gene":
        kwargs = {k: params[k] for k in GENE_PARAMS if k in params}
        result = service.gene_meta(datasets, representatives=reps, **kwargs)
    else:
        result = service.term_meta(datasets, params.get("term_ids") or [],
                                   meta_stats=params.get("meta_stats", True),
                                   representatives=reps,
                                   include_truncated=params.get("include_truncated", False),
                                   stouffer_weights=params.get("stouffer_weights", "equal"),
                                   sample_sizes=params.get("sample_sizes"))
    if version < IMPLIED_SE_SINCE:
        notes += [f"New since this result was saved: {n.text}" for n in result.notices
                  if n.title == "Standard Error From the Test Statistic"]
    return result, notes


# ------------------------------------------------------------- input check

def input_changes(recipe: Dict[str, Any], fingerprint: Fingerprint) -> List[Dict[str, Any]]:
    """Each input's database file now against the record in the recipe.

    ``status``: ``"same"`` (same file), ``"changed"`` (the file under that ID is
    different), ``"missing"`` (no longer in the database), ``"unrecorded"``
    (the recipe has no file record: saved from a file input or before this
    check existed). Rows are ``rows_then`` / ``rows_now`` (None if unknown).
    """
    out: List[Dict[str, Any]] = []
    for inp in recipe.get("inputs") or []:
        dataset_id = str(inp.get("dataset_id") or "")
        now = _fingerprint_of(fingerprint, dataset_id)
        recorded = str(inp.get("file_sha256") or "")
        if not recorded:
            status = "unrecorded"
        elif now is None:
            status = "missing"
        elif str(now.get("file_sha256") or "") == recorded:
            status = "same"
        else:
            status = "changed"
        out.append({"name": str(inp.get("name") or ""), "dataset_id": dataset_id,
                    "status": status, "rows_then": inp.get("n_rows"),
                    "rows_now": (now or {}).get("n_rows")})
    return out


def difference_cause(report: Dict[str, Any], changes: Sequence[Dict[str, Any]]) -> Optional[str]:
    """Why a recomputation differs: ``"inputs"`` (an input file changed),
    ``"calculation"`` (every input file is the same: the app or a library gave
    different numbers, or the stored table was edited), ``"unknown"`` (some inputs have no file record);
    None when the tables are identical."""
    if report.get("identical"):
        return None
    statuses = {c.get("status") for c in changes}
    if statuses & {"changed", "missing"}:
        return "inputs"
    if changes and statuses == {"same"}:
        return "calculation"
    return "unknown"


def _current_app_version() -> str:
    try:
        from version import __version__
        return str(__version__)
    except Exception:  # pragma: no cover - version module always present in the app
        return ""


def _rows_text(change: Dict[str, Any]) -> str:
    then, now = change.get("rows_then"), change.get("rows_now")
    if then is None or now is None or then == now:
        return ""
    return f" (rows {then} → {now})"


def _explain(report: Dict[str, Any], changes: Sequence[Dict[str, Any]],
             recipe: Optional[Dict[str, Any]]) -> str:
    changed = [c for c in changes if c.get("status") == "changed"]
    if report.get("identical"):
        if not changed:
            return ""
        return ("The files of " + ", ".join(c["name"] for c in changed)
                + " changed since the result was saved, but the result is the same.")
    cause = difference_cause(report, changes)
    if cause == "inputs":
        return ("Cause: input files changed since the result was saved: "
                + ", ".join(c["name"] + _rows_text(c) for c in changed)
                + ". The recomputation used the current files.")
    if cause == "calculation":
        then = str((recipe or {}).get("app_version") or "")
        now = _current_app_version()
        if then and now and then != now:
            where = (f"It was saved with app {then} and recomputed with {now}, so a "
                     "change in the calculation between versions is the likely cause.")
        else:
            where = (f"The app version is the same ({now or then}); an updated library "
                     "(such as SciPy or pandas) or an edited stored table can explain it.")
        return ("The input files are the same as when the result was saved, so the "
                "inputs did not cause the difference. " + where)
    return ("Some inputs have no file record in the recipe, so it cannot tell whether "
            "the inputs or the calculation changed.")


# -------------------------------------------------------------------- compare

def _is_numeric(s: pd.Series) -> bool:
    if pd.api.types.is_bool_dtype(s):
        return False
    if pd.api.types.is_numeric_dtype(s):
        return True
    conv = pd.to_numeric(s, errors="coerce")
    return bool(conv.notna().sum() == s.notna().sum() and s.notna().any())


def _as_text(s: pd.Series) -> pd.Series:
    return s.map(lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v))
                 or str(v) in ("nan", "None", "<NA>") else str(v))


def compare_tables(stored: pd.DataFrame, recomputed: pd.DataFrame,
                   rtol: float = 1e-9, atol: float = 0.0) -> Dict[str, Any]:
    """Cell-by-cell comparison (row order as computed; numbers within
    ``rtol``/``atol``, NaN = NaN; text with missing = "" because the database
    stores gene IDs as text). ``atol`` is 0 by default: p-values of 1e-30 must
    not compare equal to 1e-29.

    Returns ``{"identical", "rows", "missing_columns", "extra_columns",
    "mismatched_columns": {column: n_cells}, "max_abs_diff"}``.
    """
    a = stored.reset_index(drop=True)
    b = recomputed.reset_index(drop=True)
    report: Dict[str, Any] = {
        "rows": [int(len(a)), int(len(b))],
        "missing_columns": [c for c in a.columns if c not in b.columns],
        "extra_columns": [c for c in b.columns if c not in a.columns],
        "mismatched_columns": {},
        "max_abs_diff": 0.0,
    }
    if len(a) == len(b):
        for col in [c for c in a.columns if c in b.columns]:
            x, y = a[col], b[col]
            if _is_numeric(x) and _is_numeric(y):
                xv = pd.to_numeric(x, errors="coerce").to_numpy(dtype=float)
                yv = pd.to_numeric(y, errors="coerce").to_numpy(dtype=float)
                same = np.isclose(xv, yv, rtol=rtol, atol=atol, equal_nan=True)
                both = ~np.isnan(xv) & ~np.isnan(yv)
                if both.any():
                    report["max_abs_diff"] = max(report["max_abs_diff"],
                                                 float(np.max(np.abs(xv[both] - yv[both]))))
            else:
                same = (_as_text(x) == _as_text(y)).to_numpy()
            n_bad = int((~same).sum())
            if n_bad:
                report["mismatched_columns"][str(col)] = n_bad
    report["identical"] = bool(
        report["rows"][0] == report["rows"][1]
        and not report["missing_columns"] and not report["extra_columns"]
        and not report["mismatched_columns"])
    return report


#: column names listed in a "Different" message (the report keeps them all)
MAX_LISTED_COLUMNS = 8


def _listed(names: Sequence[str]) -> str:
    shown = ", ".join(names[:MAX_LISTED_COLUMNS])
    more = len(names) - MAX_LISTED_COLUMNS
    return shown + (f" and {more} more" if more > 0 else "")


def describe_comparison(report: Dict[str, Any],
                        changes: Optional[Sequence[Dict[str, Any]]] = None,
                        recipe: Optional[Dict[str, Any]] = None) -> str:
    """Readable text for a :func:`compare_tables` report; with ``changes``
    (:func:`input_changes`) it also says why a result differs — right after
    "Different.", before the details, so the cause is read first."""
    why = _explain(report, changes, recipe) if changes is not None else ""
    if report.get("identical"):
        return (f"Identical: {report['rows'][0]} rows; every cell matches "
                f"(largest numeric difference {report.get('max_abs_diff', 0.0):.3g})."
                + ("\n" + why if why else ""))
    lines = []
    a, b = report["rows"]
    if a != b:
        lines.append(f"Row count differs: stored {a}, recomputed {b}.")
    if report["missing_columns"]:
        lines.append("Columns only in the stored table: "
                     + _listed(list(report["missing_columns"])) + ".")
    if report["extra_columns"]:
        lines.append("Columns only in the recomputed table: "
                     + _listed(list(report["extra_columns"])) + ".")
    if report["mismatched_columns"]:
        lines.append("Cells that differ: " + _listed(
            [f"{c} ({n})" for c, n in report["mismatched_columns"].items()]) + ".")
    details = " ".join(lines)
    return f"Different. {why}\n{details}" if why else f"Different. {details}"


def describe_recipe(recipe: Dict[str, Any]) -> str:
    """Short readable summary of a stored recipe (GUI message, CLI text)."""
    if not is_meta_recipe(recipe):
        return "No meta-analysis recipe."
    level = "Genes" if recipe.get("level") == "gene" else "GO/KEGG terms"
    inputs = recipe.get("inputs") or []
    params = recipe.get("params") or {}
    lines = [f"Meta-analysis ({level}), {len(inputs)} input datasets"]
    if recipe.get("level") == "gene":
        lines.append(f"padj ≤ {params.get('adj_pvalue_max')}, |log2FC| ≥ {params.get('log2fc_min')}"
                     + (", cross-species" if params.get("cross_species") else "")
                     + (", common genes only" if params.get("common_only") else ""))
        if params.get("tau2_method", "DL") != "DL" or params.get("ci_method", "wald") != "wald":
            from services.meta_analysis_service import CI_NAMES
            lines.append(f"Random effects: {params.get('tau2_method', 'DL')}, "
                         f"{CI_NAMES.get(params.get('ci_method', 'wald'))}")
    else:
        lines.append(f"{len(params.get('term_ids') or [])} term IDs"
                     + (", significant-only GO lists included"
                        if params.get("include_truncated") else ""))
    if params.get("stouffer_weights", "equal") != "equal":
        lines.append("Stouffer weighted by sample size (case/control): " + ", ".join(
            f"{n} {c[0]}/{c[1]}" for n, c in (params.get("sample_sizes") or {}).items()))
    reps = recipe.get("representatives") or []
    if reps:
        lines.append("Representative comparisons: " + ", ".join(reps))
    made = " ".join(x for x in (recipe.get("created", ""),
                                f"(app {recipe['app_version']})" if recipe.get("app_version") else "")
                    if x)
    if made:
        lines.append(f"Computed: {made}")
    return "\n".join(lines)
