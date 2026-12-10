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
from utils.meta_stats import benjamini_hochberg, combine_pvalues, random_effects

_LFC_COLS = ("log2FC", "log2fc", "log2FoldChange", "Log2FoldChange")
_RAW_P_FIRST = ("pvalue", "p_value", "pval", "PValue", "P.Value", "padj", "adj_pvalue", "Padj")
_SE_COLS = ("lfcse", "lfcSE", "lfc_se", "stderr", "se", "SE")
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
        fallback. SE feeds random-effects; NaN excludes that study. Both symbol
        and gene_id are registered as keys (first occurrence wins).
        """
        if df is None or df.empty:
            return {}
        lfc_col = next((c for c in _LFC_COLS if c in df.columns), None)
        p_col = next((c for c in _RAW_P_FIRST if c in df.columns), None)
        if lfc_col is None or p_col is None:
            return {}
        se_col = next((c for c in _SE_COLS if c in df.columns), None)
        lfc = pd.to_numeric(df[lfc_col], errors="coerce").to_numpy()
        pv = pd.to_numeric(df[p_col], errors="coerce").to_numpy()
        n = len(df)
        se = (pd.to_numeric(df[se_col], errors="coerce").to_numpy()
              if se_col else np.full(n, np.nan))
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
                                            f"{ds.name} 매핑 실패:\n{e}", level="critical") from e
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
                            "비인간 데이터셋을 human ortholog로 통일했습니다:\n\n" + "\n".join(lines))
        else:
            notice = Notice("warning", "Cross-species Harmonization",
                            "human 이외의 종이 감지되지 않아 remap이 일어나지 않았습니다.\n"
                            "(gene_id가 Ensembl ID(ENSMUSG 등)인지 확인)\n\n" + "\n".join(lines))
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

    # --------------------------------------------------------------- gene level

    def gene_meta(self, datasets: Sequence[Dataset], *, log2fc_min: float = 1.0,
                  adj_pvalue_max: float = 0.05, common_only: bool = False,
                  include_unique: bool = True, cross_species: bool = False,
                  meta_stats: bool = True) -> MetaResult:
        """Gene-level table across datasets.

        ``meta_stats=True`` (meta-analysis, across experiments) adds the combined
        meta columns. ``False`` (Compare → Statistics) gives the plain merged
        table: per-dataset log2FC/padj, Status, Found_in. The caller chooses;
        nothing here switches it from a guess.
        """
        self.logger.info(f"Statistics comparison: log2FC >= {log2fc_min}, padj <= {adj_pvalue_max}")
        datasets = list(datasets)
        notices: List[Notice] = []
        meta_stats = bool(meta_stats)
        shared = shared_control_notice(datasets) if meta_stats else None
        if shared:
            notices.append(shared)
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

        result_rows = []
        for identifier in sorted(gene_mapping.keys(), key=str):
            if identifier not in genes_to_show:
                continue
            gm = gene_mapping[identifier]
            row = {"gene_id": gm["gene_id"], "symbol": gm["symbol"]}
            datasets_with_gene = [name for name, genes in dataset_genes.items() if identifier in genes]
            row["Status"] = ("Common" if identifier in common_genes
                             else f"Unique ({', '.join(datasets_with_gene)})")
            row["Found_in"] = f"{len(datasets_with_gene)}/{len(datasets)}"

            for dataset_name, df in dataset_dfs.items():
                gene_data = pd.DataFrame()
                if gm["symbol"]:
                    gene_data = df[df["symbol"] == gm["symbol"]]
                elif gm["gene_id"]:
                    gene_data = df[df["gene_id"] == gm["gene_id"]]
                if not gene_data.empty:
                    if "log2FC" in gene_data.columns:
                        row[f"{dataset_name}_log2FC"] = gene_data["log2FC"].iloc[0]
                    if "padj" in gene_data.columns:
                        row[f"{dataset_name}_padj"] = gene_data["padj"].iloc[0]
                    if "regulation" in gene_data.columns:
                        row[f"{dataset_name}_regulation"] = gene_data["regulation"].iloc[0]
                else:
                    row[f"{dataset_name}_log2FC"] = None
                    row[f"{dataset_name}_padj"] = None

            if not meta_stats:
                result_rows.append(row)
                continue
            m_pvals, m_lfcs, m_ses = [], [], []
            for ds in datasets:
                stats = full_lookup.get(ds.name, {})
                v = stats.get(gm["symbol"]) or stats.get(gm["gene_id"])
                if v is not None:
                    lfc_v, p_v, se_v = v
                    m_pvals.append(p_v)
                    m_lfcs.append(lfc_v)
                    m_ses.append(se_v)
            meta = combine_pvalues(m_pvals, m_lfcs)
            if meta:
                row["meta_pvalue_fisher"] = meta["meta_pvalue_fisher"]
                row["meta_pvalue_stouffer"] = meta["meta_pvalue_stouffer"]
                row["meta_log2fc_mean"] = meta["meta_log2fc_mean"]
                row["meta_direction"] = meta["meta_direction"]
                row["meta_found_in"] = f"{meta['meta_found_in']}/{len(datasets)}"
            re_res = random_effects(m_lfcs, m_ses)
            if re_res:
                row["meta_effect_log2fc"] = re_res["meta_effect_log2fc"]
                row["meta_effect_se"] = re_res["meta_effect_se"]
                row["meta_ci_low"] = re_res["meta_ci_low"]
                row["meta_ci_high"] = re_res["meta_ci_high"]
                row["meta_pvalue_re"] = re_res["meta_pvalue_re"]
                row["meta_i2"] = re_res["meta_i2"]
            result_rows.append(row)

        result_df = pd.DataFrame(result_rows)
        if "meta_pvalue_fisher" in result_df.columns:
            result_df["meta_fdr_fisher"] = benjamini_hochberg(
                pd.to_numeric(result_df["meta_pvalue_fisher"], errors="coerce").to_numpy())

        ordered = ["gene_id", "symbol", "Status", "Found_in",
                   "meta_pvalue_fisher", "meta_fdr_fisher", "meta_pvalue_stouffer",
                   "meta_log2fc_mean", "meta_direction", "meta_found_in",
                   "meta_effect_log2fc", "meta_effect_se", "meta_ci_low", "meta_ci_high",
                   "meta_pvalue_re", "meta_i2"]
        for dataset_name in dataset_dfs:
            ordered += [f"{dataset_name}_log2FC", f"{dataset_name}_padj"]
            if f"{dataset_name}_regulation" in result_df.columns:
                ordered.append(f"{dataset_name}_regulation")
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
            title=(f"Meta-analysis: Genes ({len(datasets)} datasets)" if meta_stats
                   else f"Comparison: Statistics ({len(datasets)} datasets)"),
            kind="gene",
            dataset_names=[ds.name for ds in datasets],
            notices=notices,
            summary={"total_genes": len(all_genes), "common_genes": len(common_genes),
                     "unique_per_dataset": unique_counts,
                     "datasets_with_hits": list(dataset_dfs),
                     "meta_stats": meta_stats},
            recipe={"kind": "gene", "log2fc_min": log2fc_min, "adj_pvalue_max": adj_pvalue_max,
                    "common_only": common_only, "include_unique": include_unique,
                    "cross_species": cross_species, "meta_stats": meta_stats},
        )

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
                  meta_stats: bool = True) -> MetaResult:
        """GO/KEGG term table across datasets (union).

        ``meta_stats`` works as in :meth:`gene_meta`.
        """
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
        shared = shared_control_notice(datasets) if meta_stats else None
        if shared:
            notices.append(shared)

        tid_col = StandardColumns.TERM_ID
        desc_col = StandardColumns.DESCRIPTION
        fe_col = StandardColumns.FOLD_ENRICHMENT
        fdr_col = StandardColumns.FDR
        gc_col = StandardColumns.GENE_COUNT
        ont_col = StandardColumns.ONTOLOGY
        pval_col = StandardColumns.PVALUE

        dataset_names = [d.name for d in datasets]
        safe_names = self._safe_names(dataset_names)

        term_meta: Dict[str, Dict[str, str]] = {}
        for ds in datasets:
            df = ds.dataframe
            if df is None or tid_col not in df.columns:
                continue
            for _, row in df.iterrows():
                tid = str(row[tid_col]).strip()
                if not tid or tid == "nan":
                    continue
                if tid.upper() not in requested_ids:
                    continue
                if tid not in term_meta:
                    term_meta[tid] = {
                        "description": str(row[desc_col]) if desc_col in df.columns else tid,
                        "ontology": str(row[ont_col]) if ont_col in df.columns else "",
                    }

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

        rows = []
        for tid, meta in term_meta.items():
            row = {"term_id": tid, "description": meta["description"], "ontology": meta["ontology"]}
            m_pvals, m_effects = [], []
            for ds, safe in zip(datasets, safe_names):
                df = ds.dataframe
                if df is None or tid_col not in df.columns:
                    row[f"{safe}_fe"] = None
                    row[f"{safe}_fdr"] = None
                    row[f"{safe}_gene_count"] = None
                    continue
                match = df[df[tid_col].astype(str).str.strip() == tid]
                if match.empty:
                    row[f"{safe}_fe"] = None
                    row[f"{safe}_fdr"] = None
                    row[f"{safe}_gene_count"] = None
                else:
                    first = match.iloc[0]
                    fe_v = first[fe_col] if fe_col in df.columns else None
                    row[f"{safe}_fe"] = fe_v
                    row[f"{safe}_fdr"] = first[fdr_col] if fdr_col in df.columns else None
                    row[f"{safe}_gene_count"] = first[gc_col] if gc_col in df.columns else None
                    if meta_stats and pval_col in df.columns:
                        p_v = pd.to_numeric(first[pval_col], errors="coerce")
                        fe_num = pd.to_numeric(fe_v, errors="coerce")
                        eff = (float(np.log2(fe_num))
                               if (np.isfinite(fe_num) and fe_num > 0) else np.nan)
                        m_pvals.append(p_v)
                        m_effects.append(eff)
            meta_res = combine_pvalues(m_pvals, m_effects) if meta_stats else None
            if meta_res:
                row["meta_pvalue_fisher"] = meta_res["meta_pvalue_fisher"]
                row["meta_pvalue_stouffer"] = meta_res["meta_pvalue_stouffer"]
                row["meta_log2fe_mean"] = meta_res["meta_log2fc_mean"]
                row["meta_direction"] = meta_res["meta_direction"]
                row["meta_found_in"] = f"{meta_res['meta_found_in']}/{len(datasets)}"
            rows.append(row)

        result_df = pd.DataFrame(rows)
        if "meta_pvalue_fisher" in result_df.columns:
            result_df["meta_fdr_fisher"] = benjamini_hochberg(
                pd.to_numeric(result_df["meta_pvalue_fisher"], errors="coerce").to_numpy())

        base_cols = ["term_id", "description", "ontology"]
        meta_cols = ["meta_pvalue_fisher", "meta_fdr_fisher", "meta_pvalue_stouffer",
                     "meta_log2fe_mean", "meta_direction", "meta_found_in"]
        ds_cols = []
        for safe in safe_names:
            ds_cols += [f"{safe}_fe", f"{safe}_fdr", f"{safe}_gene_count"]
        result_df = result_df[[c for c in base_cols + meta_cols + ds_cols if c in result_df.columns]]

        self.logger.info(f"GO term comparison: {len(result_df)} terms across {len(datasets)} datasets")
        return MetaResult(
            table=result_df,
            title=(f"Meta-analysis: GO Terms ({len(datasets)} datasets)" if meta_stats
                   else f"Comparison: GO Terms ({len(datasets)} datasets)"),
            kind="term",
            dataset_names=dataset_names,
            notices=notices,
            summary={"safe_names": safe_names, "n_terms": len(result_df),
                     "n_requested": len(requested_ids),
                     "meta_stats": meta_stats},
            recipe={"kind": "term", "term_ids": list(requested_ids), "meta_stats": meta_stats},
        )


# ---------------------------------------------------------------- shared control
# Roadmap §2.5: the unit of meta-analysis is the experiment. Comparisons that
# share control samples are one experiment; combining them as independent
# understates p. Until datasets carry an ``experiment_id`` (P3), guess from the
# contrast label: same organism + same control label = possibly one experiment.

SHARED_CONTROL_TITLE = "Possible Shared Control"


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


def shared_control_notice(datasets: Sequence[Dataset]) -> Optional[Notice]:
    groups = shared_control_groups(datasets)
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
    "meta_pvalue_fisher / meta_fdr_fisher ignore direction: a gene up in one dataset "
    "and down in another can be significant. Check meta_direction (concordant/"
    "discordant) or use meta_pvalue_re (random-effects, signed effect).",
    "Datasets are treated as independent. Comparisons that share a control group "
    "(one experiment) make combined p-values too small; combine different experiments.",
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

    fdr = _num(df, "meta_fdr_fisher")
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
        "with_meta_stats": int(fdr.notna().sum()),
        "significant_fisher": int(sig.sum()),
    }
    meta_counts.update({k: int(v.sum()) for k, v in cats.items()})
    if "meta_pvalue_re" in df.columns:
        re_fdr = pd.Series(benjamini_hochberg(_num(df, "meta_pvalue_re").to_numpy()),
                           index=df.index)
        meta_counts["significant_re"] = int((re_fdr <= fdr_max).sum())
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
