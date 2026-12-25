"""Headless cross-dataset meta-analysis (roadmap P1).

Moved out of ``MainWindow._compare_statistics`` / ``_compare_go_terms`` so the
GUI, CLI and MCP share one implementation. Behaviour is pinned by
``test/test_meta_baseline.py``: change the output only on purpose, with the
goldens regenerated and the change documented.

The service never shows UI. Problems that stop the analysis raise
``MetaAnalysisError``; things the user should be told but that do not stop it
are returned as ``MetaResult.notices``.
"""
from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from models.data_models import Dataset, DatasetType
from models.standard_columns import StandardColumns
from utils.meta_stats import (CI_METHODS, TAU2_METHODS, benjamini_hochberg, combine_pvalues_matrix,
                              leave_one_out_matrix, random_effects_matrix)

_LFC_COLS = ("log2FC", "log2fc", "log2FoldChange", "Log2FoldChange")
_RAW_P_FIRST = ("pvalue", "p_value", "pval", "PValue", "P.Value", "padj", "adj_pvalue", "Padj")
_SE_COLS = ("lfcse", "lfcSE", "lfc_se", "stderr", "se", "SE")
_STAT_COLS = ("stat", "t", "t_statistic", "statistic")
_TERM_ID_PATTERN = re.compile(r"^GO:\d+$|^R-[A-Z]+-\d+$|^[a-z]{3}\d+$|^path:[a-z]{3}\d+$",
                              re.IGNORECASE)


@dataclass
class Notice:
    level: str      # "information" | "warning"
    title: str
    text: str


class MetaAnalysisError(Exception):
    """The analysis cannot proceed. ``level`` mirrors the GUI dialog severity."""

    def __init__(self, title: str, text: str, level: str = "warning"):
        super().__init__(text)
        self.title = title
        self.text = text
        self.level = level


@dataclass
class MetaResult:
    table: pd.DataFrame
    title: str
    kind: str                                   # "gene" | "term"
    dataset_names: List[str]
    notices: List[Notice] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    recipe: Dict[str, Any] = field(default_factory=dict)

    def to_dataset(self) -> Dataset:
        if self.kind == "term":
            return Dataset(
                name=self.title,
                dataset_type=DatasetType.GO_ANALYSIS,
                dataframe=self.table,
                original_columns={},
                metadata={
                    "is_go_comparison": True,
                    "dataset_names": list(self.dataset_names),
                    "safe_names": list(self.summary.get("safe_names", [])),
                    "n_terms_total": len(self.table),
                },
            )
        return Dataset(
            name=self.title,
            dataset_type=DatasetType.UNKNOWN,
            dataframe=self.table,
            metadata={"meta_recipe": dict(self.recipe),
                      "dataset_names": list(self.dataset_names)},
        )


def implied_se(df: pd.DataFrame) -> Optional[np.ndarray]:
    """log2FC / test statistic, for a table without a standard error (limma's moderated t).

    Only when the statistic is a signed Wald / t statistic: its sign must follow the
    log2FC. An F or likelihood-ratio statistic (always positive) gives None.
    """
    lfc_col = next((c for c in _LFC_COLS if c in df.columns), None)
    stat_col = next((c for c in _STAT_COLS if c in df.columns), None)
    if lfc_col is None or stat_col is None:
        return None
    lfc = pd.to_numeric(df[lfc_col], errors="coerce").to_numpy(dtype=float)
    stat = pd.to_numeric(df[stat_col], errors="coerce").to_numpy(dtype=float)
    use = np.isfinite(lfc) & np.isfinite(stat) & (lfc != 0) & (stat != 0)
    if not use.any() or not (lfc[use] < 0).any() or (
            np.mean(np.sign(lfc[use]) == np.sign(stat[use])) < 0.99):
        return None
    out = np.full(len(df), np.nan)
    out[use] = lfc[use] / stat[use]
    return np.where(out > 0, out, np.nan)


#: how the random-effects interval is named in the table, the dialog and the forest plot
CI_NAMES = {"wald": "normal CI", "hksj": "Hartung–Knapp CI",
            "hksj_mod": "modified Hartung–Knapp CI"}
WEIGHTS = ("equal", "sample_size")


@dataclass(frozen=True)
class MetaOptions:
    """Statistical choices; the defaults are the methods used since v1.6."""
    tau2_method: str = "DL"                       # utils.meta_stats.TAU2_METHODS
    ci_method: str = "wald"                       # utils.meta_stats.CI_METHODS
    stouffer_weights: str = "equal"               # WEIGHTS
    prediction_interval: bool = False

    def __post_init__(self):
        for value, allowed in ((self.tau2_method, TAU2_METHODS), (self.ci_method, CI_METHODS),
                               (self.stouffer_weights, WEIGHTS)):
            if value not in allowed:
                raise ValueError(f"{value!r}: choose one of {', '.join(allowed)}")


def effective_sample_size(counts: Optional[Sequence[int]]) -> Optional[float]:
    """4 / (1/case + 1/control): the size of the balanced study with the same power
    (= case + control when the groups are equal). None when a count is missing."""
    if not counts or len(counts) != 2 or min(counts) < 1:
        return None
    return 4.0 / (1.0 / counts[0] + 1.0 / counts[1])


class MetaAnalysisService:
    def __init__(self, logger: Optional[logging.Logger] = None, ortholog_mapper=None):
        self.logger = logger or logging.getLogger(__name__)
        self._ortholog_mapper = ortholog_mapper

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def full_gene_stats(df: Optional[pd.DataFrame]) -> Dict[str, Tuple[float, float, float]]:
        """Identifier -> (log2fc, p, lfcSE) over the unfiltered table.

        Meta statistics combine every dataset in which the gene was tested, not
        only those where it passed the filter, so the full table is used. Raw p
        is preferred (Fisher/Stouffer assume per-study raw p); padj is the
        fallback. SE feeds random-effects; NaN excludes that study; a table without
        an SE column gives it as log2fc / stat (:func:`implied_se`). Both symbol
        and gene_id are registered as keys (first occurrence wins).
        """
        if df is None or df.empty:
            return {}
        lfc_col = next((c for c in _LFC_COLS if c in df.columns), None)
        p_col = next((c for c in _RAW_P_FIRST if c in df.columns), None)
        if lfc_col is None or p_col is None:
            return {}
        se_col = next((c for c in _SE_COLS if c in df.columns), None)
        implied = implied_se(df) if se_col is None else None
        lfc = pd.to_numeric(df[lfc_col], errors="coerce").to_numpy()
        pv = pd.to_numeric(df[p_col], errors="coerce").to_numpy()
        n = len(df)
        se = (pd.to_numeric(df[se_col], errors="coerce").to_numpy()
              if se_col else implied if implied is not None else np.full(n, np.nan))
        sym = df["symbol"].astype(str).to_numpy() if "symbol" in df.columns else np.full(n, "")
        gid = df["gene_id"].astype(str).to_numpy() if "gene_id" in df.columns else np.full(n, "")
        out = {}
        for s, g, a, b, c in zip(sym, gid, lfc, pv, se):
            for key in (s, g):
                if key and key != "nan" and key not in out:
                    out[key] = (a, b, c)
        return out

    def _mapper(self):
        if self._ortholog_mapper is None:
            from utils.ortholog_mapper import OrthologMapper
            self._ortholog_mapper = OrthologMapper()
        return self._ortholog_mapper

    def harmonize_cross_species(self, datasets: Sequence[Dataset]) -> Tuple[List[Dataset], List[Notice]]:
        """Remap non-human datasets to human ortholog symbols (M2)."""
        from utils.ortholog_mapper import OrthologMapper

        mapper = self._mapper()
        if not mapper.available():
            raise MetaAnalysisError(
                "Ortholog Map Missing",
                "Cross-species 통일에 필요한 ortholog 테이블이 없습니다:\n"
                f"{mapper._path}\n\n"
                "scripts/build_ortholog_table.py 로 생성하거나 이 옵션을 끄세요.")

        eff, lines, any_mapped = [], [], False
        for ds in datasets:
            org = OrthologMapper.detect_organism(ds.dataframe, ds.metadata)
            if org and org != "human":
                try:
                    mdf, stat = mapper.map_to_human(ds.dataframe, org)
                except Exception as e:
                    self.logger.error(f"Ortholog mapping failed for {ds.name}: {e}")
                    raise MetaAnalysisError("Ortholog Mapping Error",
                                            f"{ds.name}: ortholog mapping failed:\n{e}", level="critical") from e
                eff.append(dataclasses.replace(ds, dataframe=mdf, metadata=dict(ds.metadata)))
                lines.append(f"• {ds.name}: {org} → human  "
                             f"{stat['mapped']:,}/{stat['n_in']:,} mapped "
                             f"({stat['unmapped']:,} dropped)")
                any_mapped = True
            else:
                eff.append(ds)
                lines.append(f"• {ds.name}: {org or 'unknown'} (no remap)")

        self.logger.info("Cross-species harmonization:\n  " + "\n  ".join(lines))
        if any_mapped:
            notice = Notice("information", "Cross-species Harmonization",
                            "Non-human datasets were mapped to their human orthologs:\n\n" + "\n".join(lines))
        else:
            notice = Notice("warning", "Cross-species Harmonization",
                            "No non-human dataset was detected, so no gene was remapped.\n"
                            "(Check the datasets' organism, or that gene_id holds Ensembl "
                            "IDs such as ENSMUSG…)\n\n" + "\n".join(lines))
        return eff, [notice]

    @staticmethod
    def resolve_term_ids(term_id_list: Optional[Sequence[str]],
                         gene_list: Optional[Sequence[str]] = None) -> Optional[List[str]]:
        """Term IDs from the GO Term ID list, else GO/KEGG-looking entries of a gene list."""
        if term_id_list:
            ids = [t.strip().upper() for t in term_id_list if t.strip()]
            return ids or None
        if gene_list:
            ids = [g.strip().upper() for g in gene_list if _TERM_ID_PATTERN.match(g.strip())]
            return ids or None
        return None

    @staticmethod
    def all_term_ids(datasets: Sequence[Dataset]) -> List[str]:
        """Every term ID of the datasets (union, first-seen order)."""
        seen: Dict[str, None] = {}
        for ds in datasets:
            df = ds.dataframe
            if df is None or StandardColumns.TERM_ID not in df.columns:
                continue
            for t in df[StandardColumns.TERM_ID].astype(str).str.strip().str.upper():
                if t and t != "NAN":
                    seen.setdefault(t, None)
        return list(seen)

    # --------------------------------------------------------------- gene level

    def gene_meta(self, datasets: Sequence[Dataset], *, log2fc_min: float = 1.0,
                  adj_pvalue_max: float = 0.05, common_only: bool = False,
                  include_unique: bool = True, cross_species: bool = False,
                  meta_stats: bool = True,
                  representatives: Optional[Sequence[str]] = None,
                  tau2_method: str = "DL", ci_method: str = "wald",
                  stouffer_weights: str = "equal", prediction_interval: bool = False,
                  sample_sizes: Optional[Dict[str, Sequence[int]]] = None) -> MetaResult:
        """Gene-level table across datasets.

        ``tau2_method`` / ``ci_method`` / ``prediction_interval`` choose the
        random-effects method, ``stouffer_weights="sample_size"`` weights each study
        by √(effective sample size). ``sample_sizes`` ({dataset name: (case,
        control)}) overrides the counts in the datasets' metadata. If a study has no
        count, all get equal weight and a notice says so.

        ``meta_stats=True`` (meta-analysis, across experiments) adds the combined
        meta columns. ``False`` (Compare → Statistics) gives the plain merged
        table: per-dataset log2FC/padj, Status, Found_in. The caller chooses;
        nothing here switches it from a guess.

        Meta statistics combine **experiments** (P4): datasets sharing a recorded
        ``experiment_id`` contribute one representative comparison — the first
        of them listed in ``representatives``, else the first selected. The
        other comparisons stay in the table but are not combined.

        With meta statistics the cutoffs only choose the rows: the statistics and
        their FDR are computed over every gene the datasets measured (an FDR over
        the listed genes only would be too small, and genes that change
        moderately in every dataset would never be tested), and the per-dataset
        columns show each dataset's own values for every listed gene, plus its
        lfcSE when the dataset has one.
        """
        self.logger.info(f"Statistics comparison: log2FC >= {log2fc_min}, padj <= {adj_pvalue_max}")
        options = MetaOptions(tau2_method, ci_method, stouffer_weights, bool(prediction_interval))
        datasets = list(datasets)
        notices: List[Notice] = []
        meta_stats = bool(meta_stats)
        shared = shared_control_notice(datasets, recorded=False) if meta_stats else None
        if shared:
            notices.append(shared)
        units = experiment_units(datasets, representatives) if meta_stats else []
        combining = meta_stats and len(units) >= 2
        weights, counts = (self._study_weights(datasets, units, options, sample_sizes, notices)
                           if combining else (None, {}))
        if combining:
            implied = [d.name for d in datasets if d.name in {u.used for u in units}
                       and not any(c in d.dataframe.columns for c in _SE_COLS)
                       and implied_se(d.dataframe) is not None]
            if implied:
                notices.append(Notice(
                    "information", "Standard Error From the Test Statistic",
                    "These datasets have no standard error column, so it was calculated as "
                    "log2FC / statistic for the random-effects result:\n"
                    + "\n".join(f"  • {n}" for n in implied)))
        if cross_species:
            datasets, harm_notices = self.harmonize_cross_species(datasets)
            notices.extend(harm_notices)

        full_lookup = {ds.name: self.full_gene_stats(ds.dataframe) for ds in datasets}

        dataset_dfs: Dict[str, pd.DataFrame] = {}
        dataset_genes: Dict[str, set] = {}
        for dataset in datasets:
            df = dataset.dataframe.copy()
            for c in _LFC_COLS:
                if c in df.columns:
                    df = df[abs(df[c]) >= log2fc_min]
                    break
            for c in ("padj", "adj_pvalue", "Padj"):
                if c in df.columns:
                    df = df[df[c] <= adj_pvalue_max]
                    break
            if df.empty:
                self.logger.warning(f"No genes passed statistical criteria in dataset: {dataset.name}")
                continue
            self.logger.info(f"Found {len(df)} DEGs in dataset: {dataset.name}")

            for src in ("log2fc", "log2FoldChange", "Log2FoldChange"):
                if src in df.columns and "log2FC" not in df.columns:
                    df = df.rename(columns={src: "log2FC"})
            for src in ("adj_pvalue", "Padj"):
                if src in df.columns and "padj" not in df.columns:
                    df = df.rename(columns={src: "padj"})

            result_df = pd.DataFrame()
            if "gene_id" in df.columns and "symbol" in df.columns:
                result_df["gene_id"] = df["gene_id"]
                result_df["symbol"] = df["symbol"]
                dataset_genes[dataset.name] = set(df["symbol"].dropna().unique())
            elif "symbol" in df.columns:
                first_value = str(df["symbol"].iloc[0]) if not df.empty else ""
                if first_value.startswith("ENSMUSG") or first_value.startswith("ENSG"):
                    result_df["gene_id"] = df["symbol"]
                    result_df["symbol"] = ""
                else:
                    result_df["gene_id"] = ""
                    result_df["symbol"] = df["symbol"]
                dataset_genes[dataset.name] = set(df["symbol"].dropna().unique())
            elif "gene_id" in df.columns:
                result_df["gene_id"] = df["gene_id"]
                result_df["symbol"] = ""
                dataset_genes[dataset.name] = set(df["gene_id"].dropna().unique())
            else:
                self.logger.warning(f"No gene identifier found in dataset: {dataset.name}")
                continue
            self.logger.info(f"Extracted {len(dataset_genes[dataset.name])} unique genes from {dataset.name}")

            for c in _LFC_COLS:
                if c in df.columns:
                    result_df["log2FC"] = df[c]
                    break
            for c in ("padj", "adj_pvalue", "Padj"):
                if c in df.columns:
                    result_df["padj"] = df[c]
                    break
            if "regulation" in df.columns:
                result_df["regulation"] = df["regulation"]
            dataset_dfs[dataset.name] = result_df

        if not dataset_dfs:
            raise MetaAnalysisError("No Results", "No data matched the statistical criteria.")

        all_genes = set()
        for genes in dataset_genes.values():
            all_genes.update(genes)
        common_genes = (set.intersection(*dataset_genes.values())
                        if len(dataset_genes) > 1 else all_genes)
        if common_only or not include_unique:
            genes_to_show = common_genes
        else:
            genes_to_show = all_genes

        combined = pd.concat([df[["gene_id", "symbol"]] for df in dataset_dfs.values()],
                             ignore_index=True)
        has_symbol = combined["symbol"].astype(bool)
        combined = combined.assign(
            identifier=combined["symbol"].where(has_symbol, combined["gene_id"]))
        combined = combined[combined["identifier"].astype(bool)]
        combined = combined.drop_duplicates(subset="identifier", keep="first")
        gene_mapping = (combined.set_index("identifier")[["gene_id", "symbol"]]
                        .fillna("").to_dict("index"))

        # first row per identifier of each dataset's filtered table
        first_rows: Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]] = {}
        for dataset_name, df in dataset_dfs.items():
            cols = [c for c in ("log2FC", "padj", "regulation") if c in df.columns]
            by_symbol: Dict[Any, Dict[str, Any]] = {}
            by_gid: Dict[Any, Dict[str, Any]] = {}
            for rec in df[["gene_id", "symbol"] + cols].to_dict("records"):
                by_symbol.setdefault(rec["symbol"], rec)
                by_gid.setdefault(rec["gene_id"], rec)
            first_rows[dataset_name] = (by_symbol, by_gid)

        identifiers = [i for i in sorted(gene_mapping.keys(), key=str) if i in genes_to_show]
        # combining 2+ experiments: every dataset's own values for each listed gene
        # (not only where it passed). One experiment gives the plain Compare table.
        value_names = [ds.name for ds in datasets] if combining else list(dataset_dfs)
        full_rows = ({ds.name: self._full_rows(ds.dataframe) for ds in datasets}
                     if combining else {})
        result_rows = []
        for identifier in identifiers:
            gm = gene_mapping[identifier]
            row = {"gene_id": gm["gene_id"], "symbol": gm["symbol"]}
            datasets_with_gene = [name for name, genes in dataset_genes.items() if identifier in genes]
            row["Status"] = ("Common" if identifier in common_genes
                             else f"Unique ({', '.join(datasets_with_gene)})")
            row["Found_in"] = f"{len(datasets_with_gene)}/{len(datasets)}"
            for dataset_name in value_names:
                rec = None
                if combining:
                    lookup = full_rows[dataset_name]
                    rec = lookup.get(gm["symbol"]) if gm["symbol"] else lookup.get(gm["gene_id"])
                else:
                    by_symbol, by_gid = first_rows[dataset_name]
                    if gm["symbol"]:
                        rec = by_symbol.get(gm["symbol"])
                    elif gm["gene_id"]:
                        rec = by_gid.get(gm["gene_id"])
                if rec is not None:
                    for key in ("log2FC", "padj", "lfcSE", "regulation"):
                        if key in rec:
                            row[f"{dataset_name}_{key}"] = rec[key]
                else:
                    row[f"{dataset_name}_log2FC"] = None
                    row[f"{dataset_name}_padj"] = None
            result_rows.append(row)

        result_df = pd.DataFrame(result_rows)
        n_tested = n_hidden = 0
        if meta_stats:
            # matrices over the representative comparison of each experiment, for
            # every measured gene: the listed genes first, then all the others
            used = [u.used for u in units]
            stat_mapping = dict(gene_mapping)
            stat_ids = list(identifiers) + self._other_measured_genes(datasets, stat_mapping)
            P = np.full((len(stat_ids), len(used)), np.nan)
            L = np.full_like(P, np.nan)
            S = np.full_like(P, np.nan)
            for j, name in enumerate(used):
                stats = full_lookup.get(name, {})
                for i, identifier in enumerate(stat_ids):
                    gm = stat_mapping[identifier]
                    v = stats.get(gm["symbol"]) or stats.get(gm["gene_id"])
                    if v is not None:
                        L[i, j], P[i, j], S[i, j] = v
            meta_cols, n_fallback = self._gene_meta_columns(
                P, L, S, used, len(units), options, weights)
            if n_fallback:
                notices.append(Notice(
                    "information", "REML Did Not Converge",
                    f"For {n_fallback:,} of {len(stat_ids):,} genes the REML estimate did not "
                    "converge; the DerSimonian–Laird estimate was used for them."))
            n_shown = len(identifiers)
            for col, values in meta_cols.items():
                result_df[col] = list(values[:n_shown])
            if "meta_pvalue_stouffer" in meta_cols:
                n_tested = int(np.isfinite(np.asarray(meta_cols["meta_pvalue_stouffer"],
                                                      dtype=float)).sum())
                hidden_fdr = np.asarray(meta_cols["meta_fdr_stouffer"][n_shown:], dtype=float)
                n_hidden = int((hidden_fdr <= HIDDEN_FDR).sum())
            notices.extend(experiment_notices(units, kind="gene"))
            if n_hidden:
                notices.append(hidden_hits_notice(n_hidden, "gene", log2fc_min, adj_pvalue_max))

        ordered = ["gene_id", "symbol", "Status", "Found_in"] + GENE_META_COLUMNS
        for dataset_name in value_names:
            ordered += [f"{dataset_name}_log2FC", f"{dataset_name}_padj"]
            for extra in ("lfcSE", "regulation"):
                if f"{dataset_name}_{extra}" in result_df.columns:
                    ordered.append(f"{dataset_name}_{extra}")
        result_df = result_df[[c for c in ordered if c in result_df.columns]]

        unique_counts = {}
        for name, genes in dataset_genes.items():
            others = [g for n, g in dataset_genes.items() if n != name]
            unique_counts[name] = len(genes - set.union(*others)) if others else len(genes)
        self.logger.info("Statistics comparison completed:")
        self.logger.info(f"  - Total unique genes: {len(all_genes)}")
        self.logger.info(f"  - Common genes (in all datasets): {len(common_genes)}")
        for name, n_unique in unique_counts.items():
            self.logger.info(f"  - Unique to {name}: {n_unique}")

        return MetaResult(
            table=result_df,
            title=_result_title("Meta-analysis: Genes", "Comparison: Statistics",
                                len(datasets), meta_stats, units),
            kind="gene",
            dataset_names=[ds.name for ds in datasets],
            notices=notices,
            summary={"total_genes": len(all_genes), "common_genes": len(common_genes),
                     "unique_per_dataset": unique_counts,
                     "datasets_with_hits": list(dataset_dfs),
                     "meta_stats": meta_stats,
                     "n_tested": n_tested,
                     "hidden_significant": n_hidden,
                     "experiments": [u.as_dict() for u in units],
                     "n_experiments": len(units)},
            recipe={"kind": "gene", **dataclasses.asdict(options), "sample_sizes": counts,
                    "log2fc_min": log2fc_min, "adj_pvalue_max": adj_pvalue_max,
                    "common_only": common_only, "include_unique": include_unique,
                    "cross_species": cross_species, "meta_stats": meta_stats,
                    "representatives": [u.used for u in units if len(u.members) > 1]},
        )

    @staticmethod
    def _gene_keys(df: Optional[pd.DataFrame]) -> List[Tuple[str, str]]:
        """(gene_id, symbol) per row, as the gene table reads them: an Ensembl ID
        in a symbol-only table is the gene_id."""
        if df is None or df.empty:
            return []
        def col(name):
            return df[name].fillna("").astype(str).str.strip().replace("nan", "").tolist()
        if "symbol" in df.columns:
            sym = col("symbol")
            if "gene_id" in df.columns:
                return list(zip(col("gene_id"), sym))
            if sym and sym[0].startswith(("ENSMUSG", "ENSG")):
                return [(s, "") for s in sym]
            return [("", s) for s in sym]
        if "gene_id" in df.columns:
            return [(g, "") for g in col("gene_id")]
        return []

    @classmethod
    def _other_measured_genes(cls, datasets: Sequence[Dataset],
                              mapping: Dict[str, Dict[str, str]]) -> List[str]:
        """Genes measured in ``datasets`` that ``mapping`` does not list yet; adds
        them to ``mapping`` (identifier = symbol, else gene_id) and returns their
        identifiers in a stable order."""
        known = {v for gm in mapping.values() for v in (gm.get("symbol"), gm.get("gene_id")) if v}
        added: List[str] = []
        for ds in datasets:
            for gid, sym in cls._gene_keys(ds.dataframe):
                identifier = sym or gid
                if not identifier or identifier in mapping or sym in known or gid in known:
                    continue
                mapping[identifier] = {"gene_id": gid, "symbol": sym}
                known.update(v for v in (gid, sym) if v)
                added.append(identifier)
        return sorted(added, key=str)

    @staticmethod
    def _full_rows(df: Optional[pd.DataFrame]) -> Dict[str, Dict[str, Any]]:
        """symbol / gene_id -> the dataset's own log2FC, padj, lfcSE and regulation
        (whole table; first occurrence wins)."""
        if df is None or df.empty:
            return {}
        cols = {}
        for key, candidates in (("log2FC", _LFC_COLS), ("padj", ("padj", "adj_pvalue", "Padj")),
                                ("lfcSE", _SE_COLS), ("regulation", ("regulation",))):
            found = next((c for c in candidates if c in df.columns), None)
            if found:
                cols[key] = found
        if not cols:
            return {}
        values = {k: df[c].to_numpy() for k, c in cols.items()}
        if "lfcSE" not in cols:
            implied = implied_se(df)
            if implied is not None:
                values["lfcSE"] = implied
        records = pd.DataFrame(values).to_dict("records")
        out: Dict[str, Dict[str, Any]] = {}
        for (gid, sym), rec in zip(MetaAnalysisService._gene_keys(df), records):
            for key in (sym, gid):
                if key:
                    out.setdefault(key, rec)
        return out

    @staticmethod
    def _gene_meta_columns(P: np.ndarray, L: np.ndarray, S: np.ndarray,
                           used: Sequence[str], n_units: int, options: "MetaOptions",
                           weights: Optional[Sequence[float]] = None) -> Tuple[Dict[str, Any], int]:
        """Meta columns for genes × representative comparisons, and the number of
        genes whose REML estimate did not converge.

        One experiment only → no combined p (descriptive direction / found-in only).
        Columns where no gene has a value are omitted (as before P4).
        """
        n = P.shape[0]
        cols: Dict[str, Any] = {}
        if n_units < 2:
            return cols, 0
        comb = combine_pvalues_matrix(P, L, weights)
        ok = comb["ok"]
        if ok.any():
            cols["meta_pvalue_fisher"] = comb["fisher"]
            cols["meta_fdr_fisher"] = benjamini_hochberg(comb["fisher"])
            cols["meta_pvalue_stouffer"] = comb["stouffer"]
            cols["meta_fdr_stouffer"] = benjamini_hochberg(comb["stouffer"])
            cols["meta_log2fc_mean"] = comb["lfc_mean"]
            cols["meta_direction"] = np.where(
                ok, np.where(comb["concordant"], "concordant", "discordant"), None)
            cols["meta_found_in"] = np.array(
                [f"{k}/{n_units}" if o else None for k, o in zip(comb["k"], ok)], dtype=object)
            cols["meta_n_experiments"] = np.where(ok, comb["k"], np.nan)
        re = random_effects_matrix(L, S, options.tau2_method, options.ci_method)
        if re["ok"].any():
            cols["meta_effect_log2fc"] = re["effect"]
            cols["meta_effect_se"] = re["se"]
            cols["meta_ci_low"] = re["ci_low"]
            cols["meta_ci_high"] = re["ci_high"]
            cols["meta_pvalue_re"] = re["p"]
            cols["meta_fdr_re"] = benjamini_hochberg(re["p"])
            cols["meta_i2"] = re["i2"]
            if options.prediction_interval and np.isfinite(re["pi_low"]).any():
                cols["meta_pi_low"], cols["meta_pi_high"] = re["pi_low"], re["pi_high"]
            if n_units >= 3:
                delta, best = leave_one_out_matrix(L, S, options.tau2_method)
                if np.isfinite(delta).any():
                    cols["meta_loo_max_delta"] = delta
                    cols["meta_loo_dataset"] = np.array(
                        [used[b] if b >= 0 else None for b in best], dtype=object)
        method = _method_text(options, weights is not None)
        if method and cols:
            cols["meta_method"] = np.array([method] * n, dtype=object)
        return cols, int(re["fallback"].sum())

    @staticmethod
    def _study_weights(datasets, units, options: "MetaOptions", sample_sizes, notices):
        """(√effective n per unit or None, {name: [case, control]} used)."""
        if options.stouffer_weights != "sample_size":
            return None, {}
        by_name = {d.name: d for d in datasets}
        counts: Dict[str, List[int]] = {}
        for u in units:
            given = (sample_sizes or {}).get(u.used)
            if given is None:
                md = by_name[u.used].metadata or {}
                given = (md.get("n_case") or 0, md.get("n_control") or 0)
            counts[u.used] = [int(x) for x in given]
        sizes = [effective_sample_size(counts[u.used]) for u in units]
        missing = [u.used for u, n in zip(units, sizes) if n is None]
        if missing:
            notices.append(Notice(
                "warning", "Sample Sizes Missing",
                "Weighting by sample size needs the number of case and control samples of "
                "every study. All studies were given the same weight, because these have none:\n"
                + "\n".join(f"  • {n}" for n in missing)
                + "\n\nEnter them in the Meta-analysis dialog, or in Edit Metadata."))
            return None, counts
        return [float(np.sqrt(n)) for n in sizes], counts

    # --------------------------------------------------------------- term level

    @staticmethod
    def _safe_names(names: Sequence[str]) -> List[str]:
        seen: Dict[str, int] = {}
        result = []
        for name in names:
            safe = name.replace(" ", "_").replace("-", "_")
            if safe in seen:
                seen[safe] += 1
                safe = f"{safe}_{seen[safe]}"
            else:
                seen[safe] = 0
            result.append(safe)
        return result

    def term_meta(self, datasets: Sequence[Dataset],
                  term_ids: Optional[Sequence[str]],
                  meta_stats: bool = True,
                  representatives: Optional[Sequence[str]] = None,
                  include_truncated: bool = False,
                  stouffer_weights: str = "equal",
                  sample_sizes: Optional[Dict[str, Sequence[int]]] = None) -> MetaResult:
        """GO/KEGG term table across datasets (union).

        ``meta_stats`` / ``representatives`` work as in :meth:`gene_meta`.
        GO lists that keep only significant terms (``go_list_completeness``) bias
        a term meta-analysis (a missing term is "not significant", not "not
        tested"), so they are left out of the combination unless
        ``include_truncated``; their columns stay in the table.

        A term is matched within its gene set: a GO dataset with UP / DOWN / TOTAL
        rows (pipeline ``UP_BP`` …, in-app ``UP`` …) gives one row per term and
        gene set, and only the same gene set is combined across datasets. A
        dataset without gene sets counts as TOTAL (one list of every DEG).

        ``stouffer_weights`` / ``sample_sizes`` work as in :meth:`gene_meta`.
        """
        options = MetaOptions(stouffer_weights=stouffer_weights)
        datasets = list(datasets)
        non_go = [d.name for d in datasets if d.dataset_type != DatasetType.GO_ANALYSIS]
        if non_go:
            raise MetaAnalysisError(
                "Invalid Dataset Type",
                "GO Term Comparison requires all selected datasets to be GO/KEGG type.\n\n"
                "Non-GO datasets selected:\n" + "\n".join(f"  • {n}" for n in non_go))
        requested_ids = [t.strip().upper() for t in (term_ids or []) if t and t.strip()]
        if not requested_ids:
            raise MetaAnalysisError(
                "GO Term ID List Required",
                "Please enter GO/KEGG Term IDs in the Gene List tab (GO Term ID mode) "
                "before running GO Term Comparison.\n\n"
                "Example IDs: GO:0006955, hsa04110, R-HSA-168928",
                level="information")

        notices: List[Notice] = []
        meta_stats = bool(meta_stats)
        shared = shared_control_notice(datasets, recorded=False) if meta_stats else None
        if shared:
            notices.append(shared)
        units: List[ExperimentUnit] = []
        if meta_stats:
            from utils.meta_audit import go_list_completeness
            truncated = [d.name for d in datasets
                         if go_list_completeness(d.dataframe) in ("significant_only", "partial")]
            usable = datasets if include_truncated else [
                d for d in datasets if d.name not in truncated]
            units = experiment_units(usable, representatives)
            if truncated:
                notices.append(truncated_go_notice(truncated, include_truncated))

        tid_col = StandardColumns.TERM_ID
        desc_col = StandardColumns.DESCRIPTION
        fe_col = StandardColumns.FOLD_ENRICHMENT
        fdr_col = StandardColumns.FDR
        gc_col = StandardColumns.GENE_COUNT
        ont_col = StandardColumns.ONTOLOGY
        pval_col = StandardColumns.PVALUE

        dataset_names = [d.name for d in datasets]
        safe_names = self._safe_names(dataset_names)

        # key = (term_id, gene set): UP terms are combined with UP terms only
        has_sets = any(d.dataframe is not None and StandardColumns.GENE_SET in d.dataframe.columns
                       for d in datasets)

        def _keys(df) -> List[Tuple[str, str]]:
            tids = df[tid_col].astype(str).str.strip()
            if StandardColumns.GENE_SET in df.columns:
                sets = [_gene_set_key(v) for v in df[StandardColumns.GENE_SET]]
            else:
                sets = ["TOTAL"] * len(df)
            return list(zip(tids, sets))

        term_meta: Dict[Tuple[str, str], Dict[str, str]] = {}
        for ds in datasets:
            df = ds.dataframe
            if df is None or tid_col not in df.columns:
                continue
            for key, row in zip(_keys(df), df.to_dict("records")):
                tid = key[0]
                if not tid or tid == "nan" or tid.upper() not in requested_ids:
                    continue
                if key not in term_meta:
                    term_meta[key] = {
                        "description": str(row.get(desc_col)) if desc_col in df.columns else tid,
                        "ontology": str(row.get(ont_col)) if ont_col in df.columns else "",
                    }
        if has_sets:      # a term's gene sets together, UP / DOWN / TOTAL first
            first_seen: Dict[str, int] = {}
            for k in term_meta:
                first_seen.setdefault(k[0], len(first_seen))
            term_meta = dict(sorted(term_meta.items(), key=lambda kv: (
                first_seen[kv[0][0]], _GENE_SET_ORDER.get(kv[0][1], 9), kv[0][1])))

        if not term_meta:
            found_any = False
            for ds in datasets:
                df = ds.dataframe
                if df is not None and tid_col in df.columns:
                    tids_in_ds = set(df[tid_col].astype(str).str.strip().str.upper())
                    if any(r in tids_in_ds for r in requested_ids):
                        found_any = True
                        break
            if not found_any:
                raise MetaAnalysisError(
                    "No Matching Terms",
                    f"None of the {len(requested_ids)} requested term IDs were found "
                    "in any of the selected datasets.\n\n"
                    "Check that the term IDs match the format in your datasets.")
            raise MetaAnalysisError("No Terms", "No GO/KEGG terms found in selected datasets.")

        # the row of each (term, gene set) in each dataset
        first: Dict[str, Dict[Tuple[str, str], Dict[str, Any]]] = {}
        for ds in datasets:
            df = ds.dataframe
            lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
            if df is not None and tid_col in df.columns:
                for key, rec in zip(_keys(df), df.to_dict("records")):
                    lookup.setdefault(key, rec)
            first[ds.name] = lookup

        rows = []
        for key, meta in term_meta.items():
            tid = key[0]
            row = {"term_id": tid, "description": meta["description"], "ontology": meta["ontology"]}
            if has_sets:
                row["gene_set"] = key[1]
            for ds, safe in zip(datasets, safe_names):
                rec = first[ds.name].get(key)
                if rec is None:
                    row[f"{safe}_fe"] = None
                    row[f"{safe}_fdr"] = None
                    row[f"{safe}_gene_count"] = None
                else:
                    row[f"{safe}_fe"] = rec.get(fe_col)
                    row[f"{safe}_fdr"] = rec.get(fdr_col)
                    row[f"{safe}_gene_count"] = rec.get(gc_col)
            rows.append(row)
        result_df = pd.DataFrame(rows)

        n_tested = n_hidden = 0
        counts: Dict[str, List[int]] = {}
        if meta_stats and len(units) >= 2:
            weights, counts = self._study_weights(datasets, units, options, sample_sizes, notices)
            # every term of the combined lists (the listed ones first): an FDR over
            # the listed terms only would be too small
            shown = set(term_meta)
            tids = list(term_meta) + sorted(
                {t for u in units for t in first[u.used]
                 if t[0] and t[0] != "nan" and t not in shown},
                key=str)
            P = np.full((len(tids), len(units)), np.nan)
            L = np.full_like(P, np.nan)
            for j, unit in enumerate(units):
                lookup = first[unit.used]
                for i, tid in enumerate(tids):
                    rec = lookup.get(tid)
                    if rec is None or pval_col not in rec:
                        continue
                    p_v = pd.to_numeric(rec.get(pval_col), errors="coerce")
                    fe_num = pd.to_numeric(rec.get(fe_col), errors="coerce")
                    P[i, j] = p_v
                    L[i, j] = (float(np.log2(fe_num))
                               if (fe_num is not None and np.isfinite(fe_num) and fe_num > 0)
                               else np.nan)
            comb = combine_pvalues_matrix(P, L, weights)
            ok = comb["ok"]
            n = len(term_meta)
            if ok.any():
                fdr_stouffer = benjamini_hochberg(comb["stouffer"])
                result_df["meta_pvalue_fisher"] = comb["fisher"][:n]
                result_df["meta_fdr_fisher"] = benjamini_hochberg(comb["fisher"])[:n]
                result_df["meta_pvalue_stouffer"] = comb["stouffer"][:n]
                result_df["meta_fdr_stouffer"] = fdr_stouffer[:n]
                result_df["meta_log2fe_mean"] = comb["lfc_mean"][:n]
                result_df["meta_direction"] = np.where(
                    ok, np.where(comb["concordant"], "concordant", "discordant"), None)[:n]
                result_df["meta_found_in"] = [f"{k}/{len(units)}" if o else None
                                              for k, o in zip(comb["k"][:n], ok[:n])]
                result_df["meta_n_experiments"] = np.where(ok, comb["k"], np.nan)[:n]
                if weights is not None:
                    result_df["meta_method"] = _method_text(options, True)
                n_tested = int(ok.sum())
                n_hidden = int((fdr_stouffer[n:] <= HIDDEN_FDR).sum())
        if meta_stats:
            notices.extend(experiment_notices(units, kind="term"))
        if n_hidden:
            notices.append(hidden_hits_notice(n_hidden, "term"))

        base_cols = ["term_id", "gene_set", "description", "ontology"]
        ds_cols = []
        for safe in safe_names:
            ds_cols += [f"{safe}_fe", f"{safe}_fdr", f"{safe}_gene_count"]
        result_df = result_df[[c for c in base_cols + TERM_META_COLUMNS + ds_cols
                               if c in result_df.columns]]

        self.logger.info(f"GO term comparison: {len(result_df)} terms across {len(datasets)} datasets")
        return MetaResult(
            table=result_df,
            title=_result_title("Meta-analysis: GO Terms", "Comparison: GO Terms",
                                len(datasets), meta_stats, units),
            kind="term",
            dataset_names=dataset_names,
            notices=notices,
            summary={"safe_names": safe_names, "n_terms": len(result_df),
                     "gene_sets": sorted({k[1] for k in term_meta}) if has_sets else [],
                     "n_requested": len(requested_ids),
                     "n_tested": n_tested, "hidden_significant": n_hidden,
                     "meta_stats": meta_stats,
                     "experiments": [u.as_dict() for u in units],
                     "n_experiments": len(units)},
            recipe={"kind": "term", "term_ids": list(requested_ids), "meta_stats": meta_stats,
                    "representatives": [u.used for u in units if len(u.members) > 1],
                    "include_truncated": bool(include_truncated),
                    "stouffer_weights": options.stouffer_weights, "sample_sizes": counts},
        )


def _method_text(options: "MetaOptions", weighted: bool) -> str:
    """What differs from the default methods, for the table's meta_method column."""
    parts = []
    if options.tau2_method != "DL" or options.ci_method != "wald":
        parts.append(f"{options.tau2_method} random effects, {CI_NAMES[options.ci_method]}")
    if weighted:
        parts.append("Stouffer weighted by sample size")
    return "; ".join(parts)


_GENE_SET_ORDER = {"UP": 0, "DOWN": 1, "TOTAL": 2}


def _gene_set_key(value) -> str:
    """A GO row's gene set, for matching across datasets: UP / DOWN / TOTAL from
    pipeline (UP_BP, DOWN_KEGG …) and in-app (UP, DOWN, TOTAL) labels; an empty
    value counts as TOTAL; any other label (Module 3 …) is kept as it is."""
    text = "" if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)
    text = text.strip()
    head = text.upper().split("_", 1)[0]
    if head in _GENE_SET_ORDER:
        return head
    return text or "TOTAL"


# ---------------------------------------------------------------- shared control
# Roadmap §2.5: the unit of meta-analysis is the experiment. Comparisons that
# share control samples are one experiment; combining them as independent
# understates p. Until datasets carry an ``experiment_id`` (P3), guess from the
# contrast label: same organism + same control label = possibly one experiment.

SHARED_CONTROL_TITLE = "Possible Shared Control"
ONE_PER_EXPERIMENT_TITLE = "One Comparison per Experiment"
SINGLE_EXPERIMENT_TITLE = "Only One Experiment"
FEW_EXPERIMENTS_TITLE = "Few Experiments"
TRUNCATED_GO_TITLE = "Significant-only GO Lists"
HIDDEN_HITS_TITLE = "Significant Genes Not Listed"
HIDDEN_FDR = 0.05

GENE_META_COLUMNS = [
    "meta_pvalue_fisher", "meta_fdr_fisher", "meta_pvalue_stouffer", "meta_fdr_stouffer",
    "meta_log2fc_mean", "meta_direction", "meta_found_in", "meta_n_experiments",
    "meta_effect_log2fc", "meta_effect_se", "meta_ci_low", "meta_ci_high",
    "meta_pvalue_re", "meta_fdr_re", "meta_i2", "meta_pi_low", "meta_pi_high",
    "meta_loo_max_delta", "meta_loo_dataset", "meta_method",
]
TERM_META_COLUMNS = [
    "meta_pvalue_fisher", "meta_fdr_fisher", "meta_pvalue_stouffer", "meta_fdr_stouffer",
    "meta_log2fe_mean", "meta_direction", "meta_found_in", "meta_n_experiments", "meta_method",
]
# P4 additions (pre-P4 columns keep their values; see test/meta_fixtures.check_golden)
P4_META_COLUMNS = {"meta_fdr_stouffer", "meta_n_experiments", "meta_fdr_re",
                   "meta_loo_max_delta", "meta_loo_dataset"}

# Default significance column (P4: directional Stouffer instead of Fisher).
PRIMARY_FDR_COLUMNS = ("meta_fdr_stouffer", "meta_fdr_fisher")


def primary_fdr_column(columns) -> Optional[str]:
    """``meta_fdr_stouffer``, or ``meta_fdr_fisher`` for tables saved before P4."""
    cols = set(columns)
    return next((c for c in PRIMARY_FDR_COLUMNS if c in cols), None)


@dataclass
class ExperimentUnit:
    """One experiment in a meta-analysis: its selected comparisons and the one used."""
    members: List[str]
    used: str
    recorded: bool          # grouped by a recorded experiment_id

    def as_dict(self) -> Dict[str, Any]:
        return {"datasets": list(self.members), "used": self.used}


def experiment_units(datasets: Sequence[Dataset],
                     representatives: Optional[Sequence[str]] = None) -> List[ExperimentUnit]:
    """Group datasets by recorded ``experiment_id`` (a dataset without one is its
    own experiment). The representative is the first member named in
    ``representatives``, else the first selected. Name guesses never group here:
    they only warn (``shared_control_notice``)."""
    reps = list(representatives or [])
    order: List[str] = []
    groups: Dict[str, List[str]] = {}
    for ds in datasets:
        exp = str((ds.metadata or {}).get("experiment_id") or "").strip().lower()
        key = f"exp:{exp}" if exp else f"ds:{ds.name}"
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(ds.name)
    units = []
    for key in order:
        members = groups[key]
        used = next((r for r in reps if r in members), members[0])
        units.append(ExperimentUnit(members, used, key.startswith("exp:")))
    return units


def _result_title(meta_label: str, compare_label: str, n: int, meta_stats: bool,
                  units: Sequence[ExperimentUnit]) -> str:
    """Sheet title. A meta-analysis that could not combine anything (one experiment,
    or < 2 usable GO lists) produced a Compare-style merged table and is named like
    one, so tools that need meta columns (Meta Volcano) are not offered on it."""
    if not meta_stats:
        return f"{compare_label} ({n} datasets)"
    if len(units) >= 2:
        return f"{meta_label} ({n} datasets)"
    why = ("one experiment" if len(units) == 1 and len(units[0].members) > 1
           else "no combined statistics")
    return f"{compare_label} ({n} datasets, {why})"


def hidden_hits_notice(n: int, kind: str, log2fc_min: Optional[float] = None,
                       adj_pvalue_max: Optional[float] = None) -> Notice:
    """``n`` genes / terms with Stouffer FDR <= HIDDEN_FDR are not rows of the table."""
    if kind == "gene":
        why = (f"no dataset has them at |log2FC| ≥ {log2fc_min:g} and padj ≤ "
               f"{adj_pvalue_max:g} (or the intersection / unique options leave them out)")
        fix = "Set the cutoffs to 0 and 1 to list every gene."
        what = "genes"
    else:
        why = "they are not among the listed terms"
        fix = "Leave the term IDs empty and set the term FDR to 1 to list every term."
        what = "terms"
    return Notice(
        "information", HIDDEN_HITS_TITLE if kind == "gene" else "Significant Terms Not Listed",
        f"{n:,} {what} have a meta Stouffer FDR ≤ {HIDDEN_FDR:g} but are not in the table: "
        f"{why}.\n\nThe meta statistics and their FDR always use every {what[:-1]} the "
        f"datasets tested; the cutoffs only choose which rows are listed. {fix}")


def experiment_notices(units: Sequence[ExperimentUnit], kind: str = "gene") -> List[Notice]:
    """Notices about how experiments were counted (IDs are never echoed)."""
    notices: List[Notice] = []
    multi = [u for u in units if len(u.members) > 1]
    if len(units) == 1 and multi:
        notices.append(Notice(
            "warning", SINGLE_EXPERIMENT_TITLE,
            "All selected datasets belong to one experiment (same experiment_id):\n  "
            + ", ".join(units[0].members) + "\n\n"
            "Meta-analysis combines different experiments, so no combined p-values were "
            "computed: the result is the merged table that Compare gives, opened as a "
            "'Comparison' sheet. Within one experiment, use its time-series or "
            "co-expression module result for statistics."))
        return notices
    if multi:
        lines = [f"  • used {u.used}; not combined: "
                 + ", ".join(m for m in u.members if m != u.used) for u in multi]
        notices.append(Notice(
            "information", ONE_PER_EXPERIMENT_TITLE,
            "Some selected comparisons share an experiment (same experiment_id). Each "
            "experiment contributes one comparison to the combined statistics:\n"
            + "\n".join(lines) + "\n\nThe other comparisons stay in the table "
            "for reference. Choose the representative in the Meta-analysis dialog."))
    if len(units) == 2:
        extra = (" Heterogeneity (I², random-effects τ²) cannot be estimated reliably "
                 "from 2 experiments." if kind == "gene" else "")
        notices.append(Notice(
            "information", FEW_EXPERIMENTS_TITLE,
            "Only 2 experiments are combined. Treat the result as preliminary; 3 or more "
            "experiments are recommended." + extra))
    return notices


def truncated_go_notice(names: Sequence[str], included: bool) -> Notice:
    what = ("were INCLUDED as you chose; their missing terms count as not tested, "
            "which favours terms that happen to be significant" if included else
            "were left out of the combined statistics (their columns stay in the table)")
    return Notice(
        "warning", TRUNCATED_GO_TITLE,
        "These GO/KEGG results keep only significant terms:\n  " + ", ".join(names) +
        f"\n\nThey {what}. A term missing from such a list may still have been "
        "tested. For a full list, re-run the enrichment on the source DE dataset "
        "(Analysis → GO/KEGG Enrichment).")


def _contrast_of(dataset: Dataset) -> Optional[Tuple[str, str]]:
    from utils.meta_audit import parse_contrast
    meta = dataset.metadata or {}
    texts = [meta.get("experiment_condition"), dataset.name,
             meta.get("original_filename")]
    if dataset.file_path:
        texts.append(str(dataset.file_path).replace("\\", "/").rsplit("/", 1)[-1])
    for text in texts:
        parsed = parse_contrast(str(text or ""))
        if parsed:
            return parsed
    return None


def shared_control_groups(datasets: Sequence[Dataset]) -> List[Dict[str, Any]]:
    """Groups of 2+ datasets that are, or look like, one experiment.

    A dataset with ``metadata["experiment_id"]`` (set in the database, P3) is
    grouped by that ID — ``basis="experiment_id"``. A dataset without one falls
    back to the name heuristic: same organism + same control label of its
    "X vs Control" contrast — ``basis="name"`` (a guess).

    Each group: ``{"basis", "experiment_id", "organism", "control", "datasets"}``.
    """
    groups: Dict[Tuple[str, ...], List[str]] = {}
    info: Dict[Tuple[str, ...], Dict[str, str]] = {}
    for ds in datasets:
        meta = ds.metadata or {}
        organism = str(meta.get("organism") or "").strip() or "?"
        experiment = str(meta.get("experiment_id") or "").strip()
        if experiment:
            key: Tuple[str, ...] = ("experiment_id", experiment.lower())
            info.setdefault(key, {"basis": "experiment_id", "experiment_id": experiment,
                                  "organism": organism, "control": ""})
        else:
            parsed = _contrast_of(ds)
            if not parsed:
                continue
            key = ("name", organism.lower(), parsed[1].upper())
            info.setdefault(key, {"basis": "name", "experiment_id": "",
                                  "organism": organism, "control": parsed[1]})
        groups.setdefault(key, []).append(ds.name)
    return [dict(info[k], datasets=names) for k, names in groups.items() if len(names) > 1]


def shared_control_notice(datasets: Sequence[Dataset], recorded: bool = True) -> Optional[Notice]:
    """``recorded=False``: only name-guessed groups (recorded experiments are handled
    by :func:`experiment_units` and reported by :func:`experiment_notices`)."""
    groups = shared_control_groups(datasets)
    if not recorded:
        groups = [g for g in groups if g["basis"] != "experiment_id"]
    if not groups:
        return None
    # experiment IDs are often project names: not echoed here (this text also
    # reaches MCP responses, where project names are withheld under schema_only)
    lines = []
    for g in groups:
        label = ("same experiment_id" if g["basis"] == "experiment_id"
                 else f"{g['organism']} / {g['control']} (guessed from names)")
        lines.append(f"  • {label}: " + ", ".join(g["datasets"]))
    return Notice(
        "warning", SHARED_CONTROL_TITLE,
        "These datasets are recorded as one experiment (experiment_id), or look like "
        "comparisons against the same control group (same organism and control label):\n"
        + "\n".join(lines) + "\n\n"
        "Comparisons that share control samples are one experiment, not independent "
        "studies, so the combined meta p-values (Fisher/Stouffer/random-effects) "
        "are underestimated. Within one experiment, use its time-series or "
        "co-expression module result; use meta-analysis to combine different experiments.")


# ---------------------------------------------------------------- term selection

def select_term_ids(datasets: Sequence[Dataset], fdr_max: float = 0.05,
                    max_terms: int = 500) -> List[str]:
    """Term IDs significant (FDR <= fdr_max) in at least one dataset.

    Used by CLI/MCP when no term IDs are given. Ordered by best FDR across
    datasets, capped at ``max_terms``.
    """
    tid_col, fdr_col = StandardColumns.TERM_ID, StandardColumns.FDR
    best: Dict[str, float] = {}
    for ds in datasets:
        df = ds.dataframe
        if df is None or tid_col not in df.columns or fdr_col not in df.columns:
            continue
        fdr = pd.to_numeric(df[fdr_col], errors="coerce")
        hit = df.loc[fdr <= fdr_max, tid_col].astype(str).str.strip().str.upper()
        for tid, f in zip(hit, fdr[fdr <= fdr_max]):
            if tid and tid != "NAN" and (tid not in best or f < best[tid]):
                best[tid] = float(f)
    return [t for t, _ in sorted(best.items(), key=lambda kv: (kv[1], kv[0]))][:max_terms]


# ---------------------------------------------------------------- JSON payload

CAVEATS = [
    "Significance (meta_counts.significant) uses meta_fdr_stouffer: directional, so a "
    "gene up in one experiment and down in another is not significant. "
    "meta_fdr_fisher ignores direction (significant_fisher counts any-direction change).",
    "Experiments are counted from recorded experiment_id: comparisons sharing one count "
    "once (the representative). Datasets without an ID are treated as independent; if "
    "they share a control group, combined p-values are too small.",
    "With fewer than 3 experiments, heterogeneity (meta_i2, random-effects) is unreliable.",
]


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(np.nan, index=df.index)
    return pd.to_numeric(df[col], errors="coerce")


def result_payload(result: MetaResult, *, fdr_max: float = 0.05, top_n: int = 20,
                   include_names: bool = False, include_table: bool = False,
                   table_limit: int = 50) -> Dict[str, Any]:
    """JSON-safe summary shared by the CLI and MCP tools.

    Counts are always included. ``include_names`` adds the top gene/term names
    per category; ``include_table`` adds the first ``table_limit`` rows.
    """
    df = result.table
    payload: Dict[str, Any] = {
        "kind": result.kind,
        "title": result.title,
        "datasets": list(result.dataset_names),
        "n_datasets": len(result.dataset_names),
        "rows": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "recipe": dict(result.recipe),
        "notices": [dataclasses.asdict(n) for n in result.notices],
        "shared_control_warning": any(n.title == SHARED_CONTROL_TITLE
                                      for n in result.notices),
        "meta_stats": bool(result.summary.get("meta_stats", True)),
    }
    summary = {k: v for k, v in result.summary.items()
               if k not in ("safe_names", "meta_stats")}
    payload["summary"] = summary
    if not payload["meta_stats"]:
        # Within-experiment comparison table: no combined statistics to count.
        if include_table:
            payload["table"] = json_records(df.head(max(0, int(table_limit))))
        return payload
    payload["caveats"] = list(CAVEATS)

    fdr_col = primary_fdr_column(df.columns) or "meta_fdr_stouffer"
    fdr = _num(df, fdr_col)
    sig = fdr <= fdr_max
    direction = (df["meta_direction"].astype(str) if "meta_direction" in df.columns
                 else pd.Series("", index=df.index))
    effect_col = "meta_log2fc_mean" if result.kind == "gene" else "meta_log2fe_mean"
    effect = _num(df, effect_col)
    concordant = direction.eq("concordant")
    cats = {
        "concordant_up": sig & concordant & (effect > 0),
        "concordant_down": sig & concordant & (effect < 0),
        "discordant": sig & ~concordant,
    }
    meta_counts: Dict[str, Any] = {
        "fdr_max": fdr_max,
        "fdr_column": fdr_col,
        "with_meta_stats": int(fdr.notna().sum()),
        "significant": int(sig.sum()),
        "significant_fisher": int((_num(df, "meta_fdr_fisher") <= fdr_max).sum()),
    }
    meta_counts.update({k: int(v.sum()) for k, v in cats.items()})
    if "meta_pvalue_re" in df.columns:
        re_fdr = (_num(df, "meta_fdr_re") if "meta_fdr_re" in df.columns else
                  pd.Series(benjamini_hochberg(_num(df, "meta_pvalue_re").to_numpy()),
                            index=df.index))
        meta_counts["significant_re"] = int((re_fdr <= fdr_max).sum())
    payload["n_experiments"] = int(result.summary.get("n_experiments") or len(result.dataset_names))
    payload["meta_counts"] = meta_counts

    if include_names:
        if result.kind == "gene":
            names = df["symbol"].astype(str).where(df["symbol"].astype(bool), df["gene_id"].astype(str)) \
                if "symbol" in df.columns else df.get("gene_id", pd.Series("", index=df.index)).astype(str)
        else:
            names = df["term_id"].astype(str) + " " + df.get(
                "description", pd.Series("", index=df.index)).astype(str)
        order = fdr.fillna(np.inf).sort_values(kind="mergesort").index
        payload["top"] = {k: [names[i] for i in order if mask[i]][:max(0, int(top_n))]
                          for k, mask in cats.items()}
    if include_table:
        head = df.head(max(0, int(table_limit)))
        payload["table"] = json_records(head)
    return payload


def json_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    import json
    return json.loads(df.to_json(orient="records"))
