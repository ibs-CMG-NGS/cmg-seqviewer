"""RNA-seq + ATAC-seq integration without Qt: shared by the GUI, the CLI and scripts.

The join and the concordance categories are ``utils.multi_omics_integrator``'s. This
service checks the inputs first and reports what the join would otherwise do silently:
a promoter window that could not be applied, or two tables with no gene in common.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from models.data_models import Dataset, DatasetType
from models.multi_omics_dataset import (ConcordanceCategory, IntegratedColumns,
                                        MultiOmicsDataset)
from models.standard_columns import StandardColumns

NEAREST_GENE, PROMOTER_ONLY = "nearest_gene", "promoter_only"
METHODS = (NEAREST_GENE, PROMOTER_ONLY)


@dataclass
class IntegrationResult:
    dataset: Dataset                       # MULTI_OMICS, one row per gene
    method_used: str                       # nearest_gene when the window was not applied
    shared_genes: int                      # genes present in both tables
    counts: Dict[str, int] = field(default_factory=dict)
    notices: List[str] = field(default_factory=list)

    @property
    def table(self) -> pd.DataFrame:
        return self.dataset.dataframe


class IntegrationService:
    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or logging.getLogger(__name__)

    def integrate(self, rna: Dataset, atac: Dataset, method: str = NEAREST_GENE,
                  tss_window: int = 2000, rna_padj: float = 0.05, rna_lfc: float = 1.0,
                  atac_padj: float = 0.05, atac_lfc: float = 1.0,
                  name: Optional[str] = None) -> IntegrationResult:
        if method not in METHODS:
            raise ValueError(f"method must be one of {METHODS}, got {method!r}")
        peaks = atac.dataframe
        gene_col, dist_col = StandardColumns.NEAREST_GENE, StandardColumns.DISTANCE_TO_TSS
        if gene_col not in peaks.columns or not peaks[gene_col].replace("", pd.NA).notna().any():
            raise ValueError(f"{atac.name}: no nearest_gene values, so peaks cannot be "
                             "linked to genes")
        notices: List[str] = []
        method_used = method
        if method == PROMOTER_ONLY:
            why = None
            if dist_col not in peaks.columns:
                why = "the ATAC-seq result has no distance_to_tss column"
            elif not (peaks[dist_col].abs() <= tss_window).any():
                why = f"no peak lies within {tss_window} bp of a TSS"
            if why:                         # the integrator falls back the same way
                method_used = NEAREST_GENE
                notices.append(f"Promoter window not applied: {why}. "
                               "All peaks were linked by nearest gene instead.")

        mo = MultiOmicsDataset(
            name=name or f"{rna.name} + {atac.name}", rna_dataset=rna, atac_dataset=atac,
            integration_method=method, tss_window=tss_window,
            rna_padj_cutoff=rna_padj, rna_lfc_cutoff=rna_lfc,
            atac_padj_cutoff=atac_padj, atac_lfc_cutoff=atac_lfc)
        table = mo.integrate()

        in_atac = table[IntegratedColumns.PEAK_COUNT].notna()
        in_rna = table[IntegratedColumns.RNA_LOG2FC].notna()
        shared = int((in_atac & in_rna).sum())
        if shared == 0:
            symbols = table[IntegratedColumns.GENE_SYMBOL].astype(str).str.upper()
            hint = ("They match when upper and lower case are ignored, so the two results "
                    "may be from different species."
                    if set(symbols[in_atac]) & set(symbols[in_rna]) else
                    "Check that both use gene symbols (not gene IDs in one of them).")
            notices.append(f"The two results have no gene in common. {hint}")
        for text in notices:
            self.logger.warning(text)

        dataset = mo.to_dataset()
        dataset.metadata["integration_method_used"] = method_used
        dataset.metadata["integration_notices"] = list(notices)
        found = mo.get_category_counts()
        return IntegrationResult(
            dataset, method_used, shared,
            {c: int(found.get(c, 0)) for c in ConcordanceCategory.ALL}, notices)


def write_excel(table: pd.DataFrame, path: str | Path) -> Path:
    """All genes plus one sheet per category (File → Export Multi-Omics Results)."""
    cat = table[IntegratedColumns.CONCORDANCE]
    c = ConcordanceCategory
    sheets = {
        "Integrated_Summary": table,
        "Concordant_UP": table[cat == c.CONCORDANT_BOTH_UP],
        "Concordant_DOWN": table[cat == c.CONCORDANT_BOTH_DOWN],
        "Discordant": table[cat.isin([c.DISCORDANT_RNA_UP, c.DISCORDANT_RNA_DOWN])],
        "RNA_only": table[cat == c.RNA_ONLY],
        "ATAC_only": table[cat == c.ATAC_ONLY],
    }
    path = Path(path)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for sheet, df in sheets.items():
            df.to_excel(writer, sheet_name=sheet, index=False)
    return path
