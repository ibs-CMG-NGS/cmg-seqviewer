"""Headless gene x cell-type expression lookup for Expression Summary datasets.

Extracted from gui.expression_summary_dialog's gene search / cell-type
ranking / long-table build so CLI/MCP can answer "which cell types express
gene X, and how strongly" without a GUI session. The pure renderer
(`plots.expression_dot.build_expression_long`) is shared with the GUI dialog
and the headless plot_type="expression_dot" path.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import pandas as pd

from models.data_models import Dataset, DatasetType
from plots.expression_dot import build_expression_long
from utils.expression_summary_loader import _NON_CELL_TYPE_COLUMNS


class ExpressionSummaryService:
    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or logging.getLogger(__name__)

    @staticmethod
    def _gene_cols(df: pd.DataFrame) -> tuple:
        gene_id_col = "gene_id" if "gene_id" in df.columns else df.columns[0]
        gene_name_col = "gene_name" if "gene_name" in df.columns else gene_id_col
        return gene_id_col, gene_name_col

    @staticmethod
    def _cell_types(df: pd.DataFrame, metadata: Dict[str, Any]) -> List[str]:
        cell_types = [c for c in (metadata.get("cell_types") or []) if c in df.columns]
        if cell_types:
            return cell_types
        return [
            c for c in df.columns
            if str(c).lower() not in _NON_CELL_TYPE_COLUMNS
            and pd.api.types.is_numeric_dtype(df[c])
        ]

    @staticmethod
    def _n_cells_map(summary_df) -> Dict[str, float]:
        if not isinstance(summary_df, pd.DataFrame) or summary_df.empty:
            return {}
        ct_col = "cell_type" if "cell_type" in summary_df.columns else None
        n_col = "n_cells" if "n_cells" in summary_df.columns else None
        if not ct_col or not n_col:
            return {}
        df = summary_df.dropna(subset=[ct_col, n_col]).copy()
        df[n_col] = pd.to_numeric(df[n_col], errors="coerce")
        df = df.dropna(subset=[n_col])
        out: Dict[str, float] = {}
        if "dataset" in df.columns and df["dataset"].notna().any():
            combined = df[ct_col].astype(str) + " || " + df["dataset"].astype(str)
            for key, val in df.assign(_label=combined).groupby("_label")[n_col].sum().items():
                out[str(key)] = float(val)
        for key, val in df.groupby(ct_col)[n_col].sum().items():
            out[str(key)] = float(val)
        return out

    def _require_wide(self, dataset: Dataset) -> pd.DataFrame:
        if dataset.dataset_type != DatasetType.EXPRESSION_SUMMARY:
            raise ValueError(
                "expression lookup requires an expression_summary dataset, "
                f"got {dataset.dataset_type.value!r}"
            )
        df = dataset.dataframe
        if df is None or df.empty:
            raise ValueError("Dataset has no dataframe")
        return df

    def search_genes(self, dataset: Dataset, query: str, limit: int = 20) -> List[Dict[str, str]]:
        """Case-insensitive substring search over gene_id/gene_name."""
        df = self._require_wide(dataset)
        q = (query or "").strip().lower()
        if not q:
            return []
        gene_id_col, gene_name_col = self._gene_cols(df)
        ids = df[gene_id_col].astype(str)
        names = df[gene_name_col].astype(str) if gene_name_col in df.columns else ids
        mask = ids.str.lower().str.contains(q, regex=False) | names.str.lower().str.contains(
            q, regex=False
        )
        hits = df.loc[mask, [gene_id_col]].copy()
        hits["gene_name"] = names[mask].to_numpy()
        hits = hits.rename(columns={gene_id_col: "gene_id"}).drop_duplicates()
        return hits.head(max(0, int(limit))).to_dict("records")

    def lookup(
        self,
        dataset: Dataset,
        genes: List[str],
        top_n_cell_types: int = 10,
        min_pct_expressing: float = 0.0,
        min_n_cells: float = 0.0,
    ) -> pd.DataFrame:
        """Long-format gene x cell-type slice, ranked to the top N cell types by mean."""
        df = self._require_wide(dataset)
        genes = [g for g in (genes or []) if str(g).strip()]
        if not genes:
            raise ValueError("genes must be a non-empty list")
        gene_id_col, gene_name_col = self._gene_cols(df)
        metadata = dataset.metadata or {}
        cell_types = self._cell_types(df, metadata)
        pct_df = metadata.get("pct_matrix")
        n_cells = self._n_cells_map(metadata.get("cell_type_summary"))
        pct_scale = metadata.get("pct_scale", "0-1")

        long = build_expression_long(
            df,
            pct_df=pct_df,
            genes=genes,
            gene_id_col=gene_id_col,
            gene_name_col=gene_name_col,
            cell_types=cell_types,
            n_cells=n_cells,
            pct_scale=pct_scale,
            min_pct=min_pct_expressing,
            min_n_cells=min_n_cells,
        )
        if long.empty:
            return long

        top_n_cell_types = int(top_n_cell_types or 0)
        if top_n_cell_types > 0:
            scores = long.groupby("cell_type")["mean_expression"].mean().sort_values(
                ascending=False
            )
            keep = set(scores.index[:top_n_cell_types])
            long = long[long["cell_type"].isin(keep)]

        return long.sort_values(
            ["gene_name", "mean_expression"], ascending=[True, False]
        ).reset_index(drop=True)
