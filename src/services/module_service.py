"""Module-level features of Multi-Group results (roadmap P5b).

A Multi-Group dataset from a co-expression / clustering / time-series pipeline
can carry a module label per gene (``cluster_id`` / ``module`` …). This service:

- finds that column (:func:`module_column`, shared with Link Results),
- lists the modules with their size and representative expression pattern
  (:func:`module_summary`),
- gives each module's gene set (:func:`module_gene_sets`) and the genes passing
  a padj cutoff (:func:`significant_genes`, time-series / LRT results),
- runs GO/KEGG enrichment per gene set with the existing engine
  (:func:`run_set_enrichment`). The background defaults to all genes of the
  dataset, so a module is tested against the other genes of the same analysis.

Qt-free: used by the GUI (GO/KEGG Enrichment → Multi-Group tab), the CLI
(``enrichment --mode modules``) and tests.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from models.data_models import Dataset, DatasetType
from services.link_service import (_PADJ_COLUMNS, _PVALUE_COLUMNS, _SYMBOL_COLUMNS, _first,
                                   _module_label, module_column)

#: WGCNA leaves unassigned genes in module "grey" (numeric label 0)
UNASSIGNED_MODULES = ("grey", "gray", "0", "unassigned", "na", "none")
#: a gene set needs this many genes before enrichment is run for it
MIN_SET_SIZE = 5
_ENSEMBL = re.compile(r"^ENS[A-Z]*G\d{6,}", re.IGNORECASE)

__all__ = ["module_column", "gene_label_column", "module_gene_sets", "module_summary",
           "significance_column", "significant_genes", "dataset_genes",
           "run_set_enrichment", "SetEnrichmentError", "UNASSIGNED_MODULES", "is_unassigned"]


class SetEnrichmentError(Exception):
    """No gene set could be analysed (all too small / no symbols)."""


# ----------------------------------------------------------------- columns

def gene_label_column(df: pd.DataFrame) -> Optional[str]:
    """Column holding gene symbols (enrichment maps symbols). A ``gene_id``
    column of symbols (not Ensembl IDs) is accepted as a fallback."""
    col = _first(list(df.columns), _SYMBOL_COLUMNS)
    if col is not None and df[col].notna().any():
        return col
    if "gene_id" in df.columns:
        ids = df["gene_id"].dropna().astype(str).head(200)
        if len(ids) and not ids.str.match(_ENSEMBL).mean() > 0.5:
            return "gene_id"
    return None


def _labels(df: pd.DataFrame, col: str) -> pd.Series:
    out = df[col].astype(str).str.strip()
    return out.where(~out.isin(["", "nan", "None", "NA", "<NA>"]))


def dataset_genes(dataset: Dataset) -> List[str]:
    """All gene symbols of the dataset (the default enrichment background)."""
    df = dataset.dataframe
    col = gene_label_column(df) if df is not None else None
    if col is None:
        return []
    return list(dict.fromkeys(_labels(df, col).dropna()))


def _module_sort_key(label: str):
    try:
        return (0, float(label), "")
    except ValueError:
        return (1, 0.0, label.lower())


def module_gene_sets(dataset: Dataset, column: Optional[str] = None) -> Dict[str, List[str]]:
    """``{module: [symbols]}`` in natural order (1, 2, 10; then names)."""
    df = dataset.dataframe
    column = column or module_column(df)
    gcol = gene_label_column(df) if df is not None else None
    if df is None or column is None or gcol is None:
        return {}
    labels = df[column].map(_module_label)
    genes = _labels(df, gcol)
    sets: Dict[str, List[str]] = {}
    for mod, gene in zip(labels, genes):
        if not isinstance(mod, str) or not isinstance(gene, str):
            continue
        sets.setdefault(mod, []).append(gene)
    return {m: list(dict.fromkeys(sets[m])) for m in sorted(sets, key=_module_sort_key)}


def is_unassigned(module: str) -> bool:
    return str(module).strip().lower() in UNASSIGNED_MODULES


# ----------------------------------------------------------------- summary

def _sample_groups(dataset: Dataset) -> Dict[str, List[str]]:
    md = dataset.metadata or {}
    groups = dict(md.get("sample_groups") or {})
    df = dataset.dataframe
    if not groups and df is not None and dataset.dataset_type == DatasetType.MULTI_GROUP:
        from utils.multi_group_loader import MultiGroupLoader
        loader = MultiGroupLoader()
        groups = loader._parse_groups(loader._detect_sample_columns(df))
    cols = set(df.columns) if df is not None else set()
    return {g: [c for c in members if c in cols] for g, members in groups.items()
            if any(c in cols for c in members)}


def _already_log(dataset: Dataset, values: np.ndarray) -> bool:
    norm = (dataset.metadata or {}).get("normalization_type")
    if str(getattr(norm, "value", norm) or "").lower() == "vst":
        return True
    finite = values[np.isfinite(values)]
    # counts are non-negative and reach the hundreds; log-scale values rarely pass 30
    return finite.size > 0 and (finite.min() < 0 or np.nanpercentile(finite, 99) < 30)


def group_zscores(dataset: Dataset) -> Optional[pd.DataFrame]:
    """Per gene: mean z-score (across samples, log2(x+1) unless already log) in
    each sample group. Rows align with ``dataset.dataframe``; ``None`` when the
    dataset has no sample columns."""
    groups = _sample_groups(dataset)
    if not groups:
        return None
    df = dataset.dataframe
    samples = [c for members in groups.values() for c in members]
    values = df[samples].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    if not _already_log(dataset, values):
        values = np.log2(np.clip(values, 0, None) + 1.0)
    mean = np.nanmean(values, axis=1, keepdims=True)
    sd = np.nanstd(values, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = np.where(sd > 0, (values - mean) / sd, np.nan)
    zdf = pd.DataFrame(z, columns=samples, index=df.index)
    return pd.DataFrame({g: zdf[members].mean(axis=1) for g, members in groups.items()})


def module_summary(dataset: Dataset, column: Optional[str] = None,
                   n_top_genes: int = 3) -> pd.DataFrame:
    """One row per module: ``module``, ``n_genes``, ``unassigned``, ``high_in`` /
    ``low_in`` (sample group where the module's mean z-score is highest /
    lowest), ``pattern``, ``top_genes`` (genes whose profile follows the module
    mean most closely), ``median_padj`` when the dataset has one, and the mean
    profile as ``z_<group>`` columns."""
    df = dataset.dataframe
    column = column or module_column(df)
    if df is None or column is None:
        return pd.DataFrame(columns=["module", "n_genes"])
    labels = df[column].map(_module_label)
    gcol = gene_label_column(df) or ("gene_id" if "gene_id" in df.columns else None)
    genes = _labels(df, gcol) if gcol else pd.Series(index=df.index, dtype=object)
    padj_col = _first(list(df.columns), _PADJ_COLUMNS)
    zg = group_zscores(dataset)
    rows = []
    for mod in sorted({m for m in labels if isinstance(m, str)}, key=_module_sort_key):
        idx = labels.index[labels == mod]
        row: Dict[str, Any] = {"module": mod, "n_genes": int(len(idx)),
                               "unassigned": is_unassigned(mod)}
        if zg is not None and len(zg.columns):
            sub = zg.loc[idx]
            profile = sub.mean(axis=0)
            if profile.notna().any():
                row["high_in"] = str(profile.idxmax())
                row["low_in"] = str(profile.idxmin())
                row["pattern"] = f"high in {row['high_in']}, low in {row['low_in']}"
                # genes that follow the module's mean profile most closely
                centered = sub.sub(sub.mean(axis=1), axis=0)
                p = profile - profile.mean()
                denom = np.sqrt((centered ** 2).sum(axis=1) * float((p ** 2).sum()))
                with np.errstate(invalid="ignore", divide="ignore"):
                    r = centered.mul(p, axis=1).sum(axis=1) / denom
                top = r.dropna().sort_values(ascending=False).index[:n_top_genes]
                row["top_genes"] = ", ".join(str(genes.get(i)) for i in top
                                             if isinstance(genes.get(i), str))
            for g, v in profile.items():
                row[f"z_{g}"] = round(float(v), 3) if pd.notna(v) else np.nan
        if padj_col:
            row["median_padj"] = float(pd.to_numeric(df.loc[idx, padj_col],
                                                     errors="coerce").median())
        rows.append(row)
    out = pd.DataFrame(rows)
    lead = ["module", "n_genes", "unassigned", "pattern", "high_in", "low_in", "top_genes",
            "median_padj"]
    return out[[c for c in lead if c in out.columns]
               + [c for c in out.columns if c not in lead]]


# -------------------------------------------------------------- significant

def significance_column(df: Optional[pd.DataFrame]) -> Optional[str]:
    """padj column (LRT / time-series), else a raw p-value column."""
    if df is None:
        return None
    return _first(list(df.columns), _PADJ_COLUMNS) or _first(list(df.columns), _PVALUE_COLUMNS)


def significant_genes(dataset: Dataset, cutoff: float = 0.05,
                      column: Optional[str] = None) -> List[str]:
    """Symbols of genes with ``column`` (default: padj) ≤ ``cutoff``."""
    df = dataset.dataframe
    column = column or significance_column(df)
    gcol = gene_label_column(df) if df is not None else None
    if df is None or column is None or gcol is None:
        return []
    keep = pd.to_numeric(df[column], errors="coerce") <= cutoff
    return list(dict.fromkeys(_labels(df.loc[keep], gcol).dropna()))


# ---------------------------------------------------------------- enrichment

@dataclass
class SetRun:
    name: str
    n_genes: int
    n_terms: int = 0
    n_significant: int = 0
    n_depleted_dropped: int = 0
    skipped: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class _Progress:
    callback: Optional[Callable[[int], None]] = None
    cancelled: Optional[Callable[[], bool]] = None
    runs: List[SetRun] = field(default_factory=list)


def _fold(df: pd.DataFrame) -> pd.Series:
    if "fold_enrichment" in df.columns:
        return pd.to_numeric(df["fold_enrichment"], errors="coerce")

    def ratio(v):
        try:
            a, b = str(v).split("/")
            return float(a) / float(b)
        except Exception:
            return np.nan
    return df["gene_ratio"].map(ratio) / df["bg_ratio"].map(ratio)


def run_set_enrichment(gene_sets: Dict[str, List[str]], *, dataset_name: str,
                       organism: str = "human", libraries: Optional[Sequence[str]] = None,
                       engine: str = "auto", background: Optional[List[str]] = None,
                       one_sided: bool = True, label: str = "Module",
                       min_size: int = MIN_SET_SIZE, fdr_max: float = 0.05,
                       service=None, progress: Optional[Callable[[int], None]] = None,
                       cancelled: Optional[Callable[[], bool]] = None,
                       extra_metadata: Optional[Dict[str, Any]] = None):
    """Enrichment of each gene set, merged into one GO table.

    Each set's rows get ``module`` = set name and ``gene_set`` = ``"{label} {name}"``
    (the Filter panel's Gene Set list then picks one module). Terms with fold
    enrichment ≤ 1 (depleted — GOATOOLS tests two-sided) are dropped: a module is
    characterised by what it is enriched for. ``background`` = gene symbols to
    test against (forces the local GO engine; KEGG is online only), ``None`` =
    the engine's default universe.

    Returns an :class:`EnrichmentResult` (``metadata["set_enrichment"]`` lists
    each set's counts). Raises :class:`SetEnrichmentError` when no set could be
    analysed, :class:`EnrichmentError` for engine/network failures.
    """
    from models.enrichment_models import EnrichmentRequest, EnrichmentResult, ErrorKind
    from utils.enrichment_analyzer import EnrichmentError
    if service is None:
        from services.enrichment_service import EnrichmentService
        service = EnrichmentService()
    libs = list(libraries or ["BP", "CC", "MF", "KEGG"])
    runs: List[SetRun] = []
    frames: List[pd.DataFrame] = []
    warnings: List[str] = []
    first = None
    todo = [(name, genes) for name, genes in gene_sets.items()]
    for i, (name, genes) in enumerate(todo):
        if cancelled is not None and cancelled():
            return None
        run = SetRun(name=str(name), n_genes=len(genes))
        runs.append(run)
        if len(genes) < min_size:
            run.skipped = f"fewer than {min_size} genes"
            continue
        request = EnrichmentRequest(source="paste", gene_list=list(genes), direction="TOTAL",
                                    organism=organism, libraries=libs, engine=engine,
                                    background=list(background) if background else None,
                                    extra={"one_sided": bool(one_sided)})
        try:
            result = service.run_paste(request)
        except EnrichmentError as exc:
            if exc.kind in (ErrorKind.NO_INPUT_GENES, ErrorKind.MAPPING, ErrorKind.EMPTY_RESULT):
                run.skipped = exc.message
                continue
            raise
        first = first or result
        warnings += [w for w in result.warnings if w not in warnings]
        df = result.dataframe.copy()
        if not df.empty:
            enriched = _fold(df) > 1
            run.n_depleted_dropped = int((~enriched).sum())
            df = df[enriched.to_numpy()]
        df.insert(0, "module", str(name))
        df["gene_set"] = f"{label} {name}"
        run.n_terms = int(len(df))
        if "fdr" in df.columns:
            run.n_significant = int((pd.to_numeric(df["fdr"], errors="coerce") <= fdr_max).sum())
        frames.append(df)
        if progress is not None:
            progress(int(100 * (i + 1) / max(1, len(todo))))
    analysed = [r for r in runs if not r.skipped]
    if not analysed:
        reasons = "; ".join(f"{r.name}: {r.skipped}" for r in runs[:6])
        raise SetEnrichmentError(f"No gene set could be analysed ({reasons}).")
    merged = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    metadata = dict(first.metadata or {})
    metadata["set_enrichment"] = {
        "dataset": dataset_name, "label": label, "sets": [r.as_dict() for r in runs],
        "background": "custom" if background else "engine default",
        "n_background": len(background) if background else None,
        "depleted_terms_dropped": True, "fdr_max": fdr_max,
        **(extra_metadata or {}),
    }
    import dataclasses
    request = dataclasses.replace(first.request, gene_list=[],
                                  extra={**first.request.extra, "per_set": label})
    return EnrichmentResult(
        dataframe=merged, request=request, metadata=metadata, warnings=warnings,
        engine_used=first.engine_used,
        dataset_name=f"{label} Enrichment: {dataset_name}",
    )
