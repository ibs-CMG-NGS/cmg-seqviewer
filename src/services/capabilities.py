"""Which analyses the loaded data allows: one place for the menus, the CLI and the help.

Every analysis has a state:

- ``ready``       — the data it needs is there;
- ``limited``     — it runs, but part of the result is missing or weaker (``reasons``
                    says what and why);
- ``unavailable`` — the data it needs is not there (``reasons`` says what is missing).

``capabilities(context)`` judges every analysis of ``ANALYSES``. A *tab* analysis
works on the open tab (its dataset type or columns); a *loaded* analysis works on
the loaded datasets together. The menus are enabled and their tooltips written from
this result; ``cmg-seqviewer-cli capabilities`` prints it; Help section 2a lists the
same analyses (``test_capabilities.py`` keeps them in step).

No Qt here: the CLI and MCP use this module too.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from models.data_models import DatasetType

READY = "ready"
LIMITED = "limited"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Context:
    """What the judgement looks at.

    ``current`` is the open tab's dataset, ``current_columns`` the columns of the
    table shown there (a comparison or meta sheet has no dataset of its own), and
    ``tab_title`` its title. ``loaded`` are every loaded dataset.
    """
    current: object = None
    current_columns: Tuple[str, ...] = ()
    tab_title: str = ""
    loaded: Tuple[object, ...] = ()


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    menu: str
    scope: str                       # "tab" or "loaded"
    needs: str                       # what it needs, in words (help, tooltips)
    state: str
    reasons: Tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.state != UNAVAILABLE

    def as_dict(self) -> dict:
        return {"key": self.key, "title": self.title, "menu": self.menu,
                "scope": self.scope, "needs": self.needs, "state": self.state,
                "reasons": list(self.reasons)}


Verdict = Tuple[str, Tuple[str, ...]]


@dataclass(frozen=True)
class _Spec:
    key: str
    title: str
    menu: str
    scope: str
    needs: str
    check: Callable[[Context], Verdict] = field(compare=False)


# ── helpers ──────────────────────────────────────────────────────────────────
def _type(ds) -> Optional[DatasetType]:
    return getattr(ds, "dataset_type", None)


def _columns(ds) -> set:
    df = getattr(ds, "dataframe", None)
    return set(df.columns) if df is not None else set()


def _has_values(ds, column: str) -> bool:
    df = getattr(ds, "dataframe", None)
    return df is not None and column in df.columns and bool(df[column].notna().any())


def _of_type(ctx: Context, *types: DatasetType) -> list:
    return [d for d in ctx.loaded if _type(d) in types]


def _ok() -> Verdict:
    return READY, ()


def _no(reason: str) -> Verdict:
    return UNAVAILABLE, (reason,)


_TYPE_WORDS = {
    DatasetType.DIFFERENTIAL_EXPRESSION: "a DE result",
    DatasetType.MULTI_GROUP: "a Multi-Group table",
    DatasetType.GO_ANALYSIS: "a GO/KEGG result",
    DatasetType.ATAC_SEQ: "an ATAC-seq DA result",
    DatasetType.MULTI_OMICS: "an RNA + ATAC integration sheet",
    DatasetType.MOTIF_ENRICHMENT: "TF motif enrichment results",
    DatasetType.TF_FOOTPRINT: "TF footprint results",
    DatasetType.CHROMVAR_DIFF_TF: "chromVAR results",
    DatasetType.COMPOSITION: "a cell-type composition table",
    DatasetType.EXPRESSION_SUMMARY: "an expression summary (gene × cell type)",
    DatasetType.EXPRESSION_DISTRIBUTION: "an expression distribution (pseudobulk)",
}


def _tab_is(*types: DatasetType) -> Callable[[Context], Verdict]:
    words = " or ".join(_TYPE_WORDS.get(t, t.value) for t in types)

    def check(ctx: Context) -> Verdict:
        if ctx.current is None:
            return _no(f"Open a tab with {words}.")
        if _type(ctx.current) not in types:
            return _no(f"The open tab is not {words}.")
        return _ok()
    return check


def _tab_is_with(types: Sequence[DatasetType], column: str, missing: str):
    base = _tab_is(*types)

    def check(ctx: Context) -> Verdict:
        verdict = base(ctx)
        if verdict[0] != READY:
            return verdict
        if not _has_values(ctx.current, column):
            return _no(missing)
        return _ok()
    return check


# ── checks that look at more than the tab type ───────────────────────────────
def _tab_columns(*wanted: Tuple[str, Tuple[str, ...]]) -> Callable[[Context], Verdict]:
    """Any dataset type will do as long as it has the columns: (shown name, aliases)."""
    def check(ctx: Context) -> Verdict:
        if ctx.current is None:
            return _no("Open the tab of one dataset (not a comparison sheet).")
        have = set(ctx.current_columns) | _columns(ctx.current)
        missing = [name for name, aliases in wanted if not have & set(aliases)]
        if missing:
            return _no(f"The open tab has no {' and no '.join(missing)} column.")
        return _ok()
    return check


_LOG2FC = ("log2FC", ("log2fc", "log2FC"))
_PADJ = ("adjusted p-value", ("adj_pvalue", "padj"))

# as in the heatmap and the PCA plot: numeric columns whose name has none of these
_NOT_SAMPLE = ("basemean", "base_mean", "log2fold", "log2fc", "logfc", "foldchange", "lfcse",
               "stat", "pval", "p_value", "padj", "fdr", "qvalue", "adj_p", "gene", "symbol",
               "dataset", "description", "name")
_NOT_SAMPLE_COLUMNS = {"peak_start", "peak_end", "peak_width", "distance_to_tss",
                       "cluster_id", "start", "end", "width"}


def _sample_columns(ds) -> list:
    import pandas as pd
    df = getattr(ds, "dataframe", None)
    if df is None:
        return []
    explicit = (getattr(ds, "metadata", None) or {}).get("sample_columns") or []
    found = [c for c in explicit if c in df.columns]
    return found or [c for c in df.columns
                     if not any(p in str(c).lower() for p in _NOT_SAMPLE)
                     and str(c).lower() not in _NOT_SAMPLE_COLUMNS
                     and not str(c).startswith("_")
                     and pd.api.types.is_numeric_dtype(df[c])]


def _tab_with_samples(*types: DatasetType) -> Callable[[Context], Verdict]:
    base = _tab_is(*types)

    def check(ctx: Context) -> Verdict:
        verdict = base(ctx)
        if verdict[0] != READY:
            return verdict
        if len(_sample_columns(ctx.current)) < 2:
            return _no("The open tab has no per-sample columns (at least 2 needed).")
        return _ok()
    return check


def _cluster_go(ctx: Context) -> Verdict:
    verdict = _tab_is(DatasetType.GO_ANALYSIS)(ctx)
    if verdict[0] != READY:
        return verdict
    if not ctx.tab_title.startswith("Filtered:"):
        return _no("Filter the GO/KEGG results first and open the 'Filtered:' sheet.")
    return _ok()


def _go_cluster_dot(ctx: Context) -> Verdict:
    verdict = _tab_is(DatasetType.GO_ANALYSIS)(ctx)
    if verdict[0] != READY:
        return verdict
    if (ctx.tab_title.startswith("Clustered:") or "cluster_id" in ctx.current_columns
            or "cluster_id" in _columns(ctx.current)):
        return _ok()
    return _no("Cluster the GO terms first (Analysis → Cluster GO Terms), or open a "
               "GO file with a cluster_id column.")


def _comparison_dot(ctx: Context) -> Verdict:
    if ctx.tab_title.startswith(("Comparison: Statistics", "Comparison: Gene List",
                                 "Meta-analysis: Genes")):
        return _ok()
    return _no("Open a Comparison sheet (Statistics or Gene List) or a "
               "Meta-analysis: Genes sheet.")


def _meta_sheet(ctx: Context) -> Verdict:
    if "meta_pvalue_fisher" in ctx.current_columns:
        return _ok()
    return _no("Open a Meta-analysis sheet.")


def _meta_forest(ctx: Context) -> Verdict:
    verdict = _meta_sheet(ctx)
    if verdict[0] != READY:
        return verdict
    if not any(str(c).endswith("_log2FC") for c in ctx.current_columns):
        return _no("The Meta-analysis sheet has no per-dataset log2FC columns.")
    return _ok()


def _enrichment(ctx: Context) -> Verdict:
    if _of_type(ctx, DatasetType.DIFFERENTIAL_EXPRESSION):
        return _ok()
    return _no("Load a DE result.")


def _compare(ctx: Context) -> Verdict:
    if len(ctx.loaded) >= 2:
        return _ok()
    return _no("Load at least 2 datasets.")


def _venn(ctx: Context) -> Verdict:
    if ctx.tab_title.startswith(("Comparison: Statistics", "Meta-analysis: Genes")):
        return _ok()
    return _compare(ctx)


_SE_COLUMNS = ("lfcse", "lfcSE", "lfc_se", "stderr", "se", "SE")


def _meta(ctx: Context) -> Verdict:
    de = _of_type(ctx, DatasetType.DIFFERENTIAL_EXPRESSION)
    go = _of_type(ctx, DatasetType.GO_ANALYSIS)
    if len(de) < 2 and len(go) < 2:
        return _no("Load at least 2 DE results (genes) or 2 GO/KEGG results (terms).")
    if len(de) >= 2:
        from services.meta_analysis_service import implied_se
        without_se = [d for d in de if not any(c in _columns(d) for c in _SE_COLUMNS)
                      and implied_se(d.dataframe) is None]
        if without_se:
            return LIMITED, (
                f"{len(without_se)} of {len(de)} DE results have no lfcSE column "
                "(and no t or Wald statistic to calculate it from): "
                "random-effects estimates and the forest plot leave them out.",)
    return _ok()


def _integrate(ctx: Context) -> Verdict:
    de = _of_type(ctx, DatasetType.DIFFERENTIAL_EXPRESSION)
    atac = _of_type(ctx, DatasetType.ATAC_SEQ)
    missing = []
    if not de:
        missing.append("Load a DE result.")
    if not atac:
        missing.append("Load an ATAC-seq DA result.")
    if missing:
        return UNAVAILABLE, tuple(missing)
    if not any(_has_values(d, "nearest_gene") for d in atac):
        return _no("No ATAC-seq result has a nearest_gene column (needed to link "
                   "peaks to genes).")
    reasons = []
    if not any(_has_values(d, "distance_to_tss") for d in atac):
        reasons.append("No distance_to_tss column: only nearest-gene linking, "
                       "not the promoter window.")
    return (LIMITED, tuple(reasons)) if reasons else _ok()


_TF_TYPES = (DatasetType.CHROMVAR_DIFF_TF, DatasetType.MOTIF_ENRICHMENT, DatasetType.TF_FOOTPRINT)


def _tf_integration(ctx: Context) -> Verdict:
    missing = []
    if not _of_type(ctx, DatasetType.DIFFERENTIAL_EXPRESSION):
        missing.append("Load a DE result.")
    if not _of_type(ctx, *_TF_TYPES) and not _of_type(ctx, DatasetType.ATAC_SEQ):
        missing.append("Load a TF result (chromVAR, motif enrichment or footprints), or an "
                       "ATAC-seq DA result for use with a motif site table.")
    if missing:
        return UNAVAILABLE, tuple(missing)
    if not _of_type(ctx, *_TF_TYPES):
        return LIMITED, ("No chromVAR, motif or footprint result: a motif site table is needed "
                         "for the target genes.",)
    return _ok()


def _tf_sheet(ctx: Context) -> Verdict:
    if {"tf", "tf_call"} <= set(ctx.current_columns):
        return _ok()
    return _no("Open a TF sheet (Analysis → TF Activity × Expression).")


def _association(ctx: Context) -> Verdict:
    state, reasons = _tab_is(DatasetType.MULTI_OMICS)(ctx)
    if state == UNAVAILABLE:
        return state, reasons
    from services.da_deg_association import integration_sources
    sources = integration_sources(ctx.current, ctx.loaded)
    if sources is None:
        return _no("The DE and ATAC-seq results this sheet was made from are not loaded. "
                   "Load them and run Integrate RNA + ATAC again.")
    if not _has_values(sources[1], "distance_to_tss"):
        return LIMITED, ("No distance_to_tss column: no association by distance.",)
    return _ok()


def _two_atac(ctx: Context) -> Verdict:
    if len(_of_type(ctx, DatasetType.ATAC_SEQ)) >= 2:
        return _ok()
    return _no("Load at least 2 ATAC-seq DA results.")


def _count_summary(ctx: Context) -> Verdict:
    ok = [d for d in _of_type(ctx, DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.ATAC_SEQ)
          if {"log2fc", "adj_pvalue"} <= _columns(d)]
    if len(ok) >= 2:
        return _ok()
    return _no("Load at least 2 DE or ATAC-seq results with log2FC and adjusted p-value.")


def _annotation_compare(ctx: Context) -> Verdict:
    ok = [d for d in _of_type(ctx, DatasetType.ATAC_SEQ) if "annotation" in _columns(d)]
    if len(ok) >= 2:
        return _ok()
    return _no("Load at least 2 ATAC-seq results with an annotation column.")


_DE_TABS = (DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.MULTI_GROUP)
_SAMPLE_TABS = _DE_TABS + (DatasetType.ATAC_SEQ,)
_A = "Analysis"
_V = "Visualization"

ANALYSES: Tuple[_Spec, ...] = (
    # Analysis menu
    _Spec("enrichment", "GO/KEGG Enrichment Analysis", f"{_A} → GO/KEGG Enrichment Analysis",
          "loaded", "a DE result", _enrichment),
    _Spec("compare", "Compare Datasets", f"{_A} → Compare Datasets",
          "loaded", "2 or more datasets", _compare),
    _Spec("meta_analysis", "Meta-analysis", f"{_A} → Meta-analysis",
          "loaded", "2 or more DE results, or 2 or more GO/KEGG results; lfcSE for "
          "random effects", _meta),
    _Spec("cluster_go", "Cluster GO Terms", f"{_A} → Cluster GO Terms",
          "tab", "a filtered GO/KEGG sheet", _cluster_go),
    _Spec("filter_go", "Filter GO/KEGG Results", f"{_A} → Filter GO/KEGG Results",
          "tab", "a GO/KEGG result", _tab_is(DatasetType.GO_ANALYSIS)),
    _Spec("integrate", "Integrate RNA + ATAC", f"{_A} → Integrate RNA + ATAC",
          "loaded", "a DE result and an ATAC-seq DA result with nearest_gene "
          "(distance_to_tss for the promoter window)", _integrate),
    _Spec("tf_integration", "TF Activity × Expression", f"{_A} → TF Activity × Expression",
          "loaded", "a DE result and a chromVAR, motif enrichment or footprint result (or an "
          "ATAC-seq DA result with a motif site table)", _tf_integration),
    # Visualization: expression
    _Spec("volcano", "Volcano Plot", f"{_V} → Volcano Plot", "tab",
          "a DE or ATAC-seq DA result (log2FC and adjusted p-value)",
          _tab_columns(_LOG2FC, _PADJ)),
    _Spec("histogram", "P-adj Histogram", f"{_V} → P-adj Histogram", "tab",
          "a result with adjusted p-values (DE, ATAC-seq DA, Multi-Group)",
          _tab_columns(_PADJ)),
    _Spec("heatmap", "Heatmap", f"{_V} → Heatmap", "tab",
          "a DE, ATAC-seq DA or Multi-Group table with per-sample columns",
          _tab_with_samples(*_SAMPLE_TABS)),
    _Spec("pca", "PCA Plot", f"{_V} → PCA Plot", "tab",
          "a DE or Multi-Group table with per-sample columns", _tab_with_samples(*_DE_TABS)),
    _Spec("multi_group_heatmap", "Multi-Group Heatmap", f"{_V} → Multi-Group Heatmap",
          "tab", "a Multi-Group table", _tab_is(DatasetType.MULTI_GROUP)),
    # Visualization: single cell
    _Spec("composition", "Cell-Type Composition",
          f"{_V} → Single-cell RNA-seq → Cell-Type Composition", "tab",
          "a cell-type composition table", _tab_is(DatasetType.COMPOSITION)),
    _Spec("expression_summary", "Gene × Cell-Type Expression",
          f"{_V} → Single-cell RNA-seq → Gene × Cell-Type Expression", "tab",
          "an expression summary", _tab_is(DatasetType.EXPRESSION_SUMMARY)),
    _Spec("expression_distribution", "Gene Expression Distribution",
          f"{_V} → Single-cell RNA-seq → Gene Expression Distribution", "tab",
          "an expression distribution (pseudobulk)",
          _tab_is(DatasetType.EXPRESSION_DISTRIBUTION)),
    # Visualization: GO/KEGG
    _Spec("go_dotplot", "GO/KEGG Dot Plot", f"{_V} → GO/KEGG Enrichment → Dot Plot", "tab",
          "a GO/KEGG result", _tab_is(DatasetType.GO_ANALYSIS)),
    _Spec("go_barplot", "GO/KEGG Bar Chart", f"{_V} → GO/KEGG Enrichment → Bar Chart",
          "tab", "a GO/KEGG result", _tab_is(DatasetType.GO_ANALYSIS)),
    _Spec("go_cluster_dot", "GO Cluster Dot Plot",
          f"{_V} → GO/KEGG Enrichment → Cluster Dot Plot", "tab",
          "a clustered GO/KEGG sheet (cluster_id column)", _go_cluster_dot),
    # Visualization: ATAC-seq
    _Spec("genomic_distribution", "Genomic Distribution Plot",
          f"{_V} → ATAC-seq → Genomic Distribution Plot", "tab",
          "an ATAC-seq DA result", _tab_is(DatasetType.ATAC_SEQ)),
    _Spec("tss_distance", "TSS Distance Plot", f"{_V} → ATAC-seq → TSS Distance Plot",
          "tab", "an ATAC-seq DA result with distance_to_tss",
          _tab_is_with([DatasetType.ATAC_SEQ], "distance_to_tss",
                       "The ATAC-seq result has no distance_to_tss values.")),
    _Spec("ma_plot", "MA Plot", f"{_V} → ATAC-seq → MA Plot", "tab",
          "an ATAC-seq DA result with base_mean",
          _tab_is_with([DatasetType.ATAC_SEQ], "base_mean",
                       "The ATAC-seq result has no base_mean (mean accessibility) column.")),
    _Spec("motif_plot", "TF Motif Enrichment Plot",
          f"{_V} → ATAC-seq → TF Motif Enrichment Plot", "tab",
          "TF motif enrichment results (HOMER, AME)", _tab_is(DatasetType.MOTIF_ENRICHMENT)),
    _Spec("footprint_plot", "TF Activity Plot (Footprint)",
          f"{_V} → ATAC-seq → TF Activity Plot (Footprint)", "tab",
          "TF footprint results (TOBIAS)", _tab_is(DatasetType.TF_FOOTPRINT)),
    _Spec("chromvar_plot", "chromVAR TF Activity Plot",
          f"{_V} → ATAC-seq → chromVAR TF Activity Plot", "tab",
          "chromVAR results", _tab_is(DatasetType.CHROMVAR_DIFF_TF)),
    # Visualization: cross-dataset
    _Spec("comparison_dot", "Dot Plot (Comparison sheet)",
          f"{_V} → Cross-Dataset Comparison → Dot Plot", "tab",
          "a Comparison or Meta-analysis: Genes sheet", _comparison_dot),
    _Spec("venn", "Venn Diagram", f"{_V} → Cross-Dataset Comparison → Venn Diagram",
          "loaded", "a Comparison sheet, or 2 or more datasets", _venn),
    _Spec("da_peak_overlap", "DA Peak Overlap",
          f"{_V} → Cross-Dataset Comparison → DA Peak Overlap", "loaded",
          "2 or more ATAC-seq DA results", _two_atac),
    _Spec("count_summary", "DE/DA Count Summary",
          f"{_V} → Cross-Dataset Comparison → DE/DA Count Summary", "loaded",
          "2 or more DE or ATAC-seq results", _count_summary),
    _Spec("annotation_compare", "Genomic Annotation Comparison",
          f"{_V} → Cross-Dataset Comparison → Genomic Annotation Comparison", "loaded",
          "2 or more ATAC-seq results with an annotation column", _annotation_compare),
    _Spec("meta_volcano", "Meta Volcano Plot",
          f"{_V} → Cross-Dataset Comparison → Meta Volcano Plot", "tab",
          "a Meta-analysis sheet", _meta_sheet),
    _Spec("meta_forest", "Forest Plot of a Gene",
          f"{_V} → Cross-Dataset Comparison → Forest Plot of a Gene", "tab",
          "a Meta-analysis: Genes sheet", _meta_forest),
    # Visualization: RNA-ATAC integration
    _Spec("quadrant_plot", "Quadrant Plot", f"{_V} → RNA-ATAC Integration → Quadrant Plot",
          "tab", "an RNA + ATAC integration sheet", _tab_is(DatasetType.MULTI_OMICS)),
    _Spec("concordance_heatmap", "Concordance Heatmap",
          f"{_V} → RNA-ATAC Integration → Concordance Heatmap", "tab",
          "an RNA + ATAC integration sheet", _tab_is(DatasetType.MULTI_OMICS)),
    _Spec("concordance_summary", "Concordance Bar Chart",
          f"{_V} → RNA-ATAC Integration → Concordance Bar Chart", "tab",
          "an RNA + ATAC integration sheet", _tab_is(DatasetType.MULTI_OMICS)),
    _Spec("integrated_volcano", "Integrated Volcano Plot",
          f"{_V} → RNA-ATAC Integration → Integrated Volcano Plot", "tab",
          "an RNA + ATAC integration sheet", _tab_is(DatasetType.MULTI_OMICS)),
    _Spec("da_deg_association", "DA–DEG Association",
          f"{_V} → RNA-ATAC Integration → DA–DEG Association", "tab",
          "an RNA + ATAC integration sheet, with its DE and ATAC-seq results loaded "
          "(all tested genes and peaks, not only significant ones)", _association),
    _Spec("tf_plot", "TF Activity Plot", f"{_V} → RNA-ATAC Integration → TF Activity Plot", "tab",
          "a TF sheet (from TF Activity × Expression)", _tf_sheet),
)

SPECS: Dict[str, _Spec] = {s.key: s for s in ANALYSES}


def judge(spec: _Spec, ctx: Context) -> Capability:
    try:
        state, reasons = spec.check(ctx)
    except Exception as exc:  # noqa: BLE001 — a broken check must not hide the menu
        state, reasons = READY, (f"(could not check: {exc})",)
    return Capability(spec.key, spec.title, spec.menu, spec.scope, spec.needs,
                      state, tuple(reasons))


def capabilities(ctx: Context) -> List[Capability]:
    """Every analysis of ``ANALYSES``, judged on ``ctx``."""
    return [judge(spec, ctx) for spec in ANALYSES]


def for_datasets(datasets: Sequence[object]) -> dict:
    """The CLI's view: the tab analyses of each dataset, as if it were the open tab,
    and the loaded analyses of all of them together."""
    loaded = tuple(datasets)
    per_dataset = []
    for ds in loaded:
        df = getattr(ds, "dataframe", None)
        ctx = Context(current=ds, current_columns=tuple(df.columns) if df is not None else (),
                      tab_title=str(getattr(ds, "name", "")), loaded=loaded)
        per_dataset.append({
            "name": getattr(ds, "name", ""),
            "dataset_type": getattr(_type(ds), "value", None),
            "analyses": [judge(s, ctx).as_dict() for s in ANALYSES if s.scope == "tab"],
        })
    ctx = Context(loaded=loaded)
    together = [judge(s, ctx).as_dict() for s in ANALYSES if s.scope == "loaded"]
    return {"datasets": per_dataset, "across_datasets": together}
