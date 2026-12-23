"""Do genes near changed chromatin change in expression more often than chance?

The unit is the gene. The background is every RNA-tested gene linked to at least one
tested peak ("tested" = has an adjusted p-value: a row without one can never be
significant, so counting it would only make the background look less changed).

* association — genes with a DA peak vs DEGs: Fisher's exact test, for any change and
  separately for opened peaks / UP genes and closed peaks / DOWN genes. Genes with many
  peaks have more chances to hold a DA peak, so each odds ratio is also given adjusted
  for the number of peaks (Cochran-Mantel-Haenszel over peak-count strata).
* direction — among genes significant in both, does the chromatin direction agree with
  the expression direction?
* distance — the association again, using only the peaks in one TSS-distance band.

Peaks and genes are linked as in Integrate RNA + ATAC. Qt-free: GUI, CLI and MCP.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats

from models.data_models import Dataset
from models.multi_omics_dataset import IntegratedColumns as IC
from models.standard_columns import StandardColumns as SC
from utils.meta_stats import benjamini_hochberg
from utils.multi_omics_integrator import MultiOmicsIntegrator, link_peaks_to_rna_genes

#: upper edges (bp) of the TSS-distance bands
DISTANCE_BANDS = ((1_000, "0–1 kb"), (5_000, "1–5 kb"), (20_000, "5–20 kb"),
                  (100_000, "20–100 kb"), (np.inf, ">100 kb"))
#: upper edges of the peak-count strata: single counts, then steps of about 1.4x
PEAK_STRATA = (1, 2, 3, 4, 5, 7, 10, 15, 22, 32, 45, 64, np.inf)
#: a table whose largest adjusted p-value is below this holds only significant rows
_ONLY_SIGNIFICANT = 0.1
_FEW = 10

TABLE_COLUMNS = [
    "section", "test", "genes", "deg_with_da_peak", "deg_without_da_peak",
    "other_with_da_peak", "other_without_da_peak", "pct_deg_with_da_peak",
    "pct_other_with_da_peak", "odds_ratio", "ci_low", "ci_high", "pvalue",
    "adjusted_odds_ratio", "adjusted_ci_low", "adjusted_ci_high", "adjusted_pvalue",
    "adjusted_fdr", "both_significant", "agreement_pct", "expected_agreement_pct"]


class Estimate(NamedTuple):
    odds_ratio: float
    ci_low: float
    ci_high: float
    pvalue: float


_NONE = Estimate(np.nan, np.nan, np.nan, np.nan)


def fisher(table) -> Estimate:
    """Two-sided Fisher's exact test of a 2x2 table: conditional odds ratio and exact 95% CI
    (the values of R's ``fisher.test``). NaN when a row or column is empty."""
    t = np.asarray(table, dtype=int)
    if not (t.sum(axis=0).all() and t.sum(axis=1).all()):
        return _NONE
    result = stats.contingency.odds_ratio(t, kind="conditional")
    ci = result.confidence_interval(0.95)
    return Estimate(float(result.statistic), float(ci.low), float(ci.high),
                    float(stats.fisher_exact(t).pvalue))


def mantel_haenszel(tables: Sequence) -> Estimate:
    """Common odds ratio of several 2x2 tables (Mantel-Haenszel), its 95% CI
    (Robins-Breslow-Greenland) and the continuity-corrected CMH test, as R's
    ``mantelhaen.test``. NaN when no stratum carries information."""
    t = np.asarray(tables, dtype=float).reshape(-1, 2, 2)
    n = t.sum(axis=(1, 2))
    t, n = t[n > 1], n[n > 1]
    a, b, c, d = t[:, 0, 0], t[:, 0, 1], t[:, 1, 0], t[:, 1, 1]
    variance = ((a + b) * (c + d) * (a + c) * (b + d) / (n ** 2 * (n - 1))).sum()
    if not variance > 0:
        return _NONE
    delta = abs((a - (a + b) * (a + c) / n).sum())
    delta -= 0.5 if delta >= 0.5 else 0.0
    pvalue = float(stats.chi2.sf(delta ** 2 / variance, 1))
    r, s, p, q = a * d / n, b * c / n, (a + d) / n, (b + c) / n
    R, S = r.sum(), s.sum()
    if R == 0 or S == 0:
        return Estimate(0.0 if R == 0 else np.inf, np.nan, np.nan, pvalue)
    log_or = np.log(R / S)
    se = np.sqrt((p * r).sum() / (2 * R ** 2) + (p * s + q * r).sum() / (2 * R * S)
                 + (q * s).sum() / (2 * S ** 2))
    z = stats.norm.ppf(0.975)
    return Estimate(float(np.exp(log_or)), float(np.exp(log_or - z * se)),
                    float(np.exp(log_or + z * se)), pvalue)


@dataclass
class AssociationResult:
    table: pd.DataFrame                    # TABLE_COLUMNS; sections "association", "distance"
    direction: Dict[str, Any]              # genes significant in both, by direction
    settings: Dict[str, Any]
    notices: List[str] = field(default_factory=list)

    def section(self, name: str) -> pd.DataFrame:
        return self.table[self.table["section"] == name].reset_index(drop=True)

    def to_dict(self) -> Dict[str, Any]:
        def clean(v):
            if isinstance(v, dict):
                return {k: clean(x) for k, x in v.items()}
            if isinstance(v, (float, np.floating)):
                return float(v) if np.isfinite(v) else None
            return v.item() if isinstance(v, np.generic) else v
        return {"tests": [clean(r) for r in self.table.to_dict("records")],
                "direction": clean(self.direction), "settings": clean(self.settings),
                "notices": list(self.notices)}

    def write(self, path: str | Path) -> Path:
        """``.xlsx``: one sheet per section and the settings; otherwise the tests as one table."""
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix == ".xlsx":
            pairs = [("Association", self.section("association")),
                     ("Direction", _as_rows(self.direction)),
                     ("Distance", self.section("distance")),
                     ("Settings", _as_rows({**self.settings,
                                            **{f"note {i}": t for i, t in
                                               enumerate(self.notices, 1)}}))]
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                for sheet, df in pairs:
                    df.to_excel(writer, sheet_name=sheet, index=False)
        elif suffix in (".csv", ".tsv"):
            self.table.to_csv(path, sep="," if suffix == ".csv" else "\t", index=False)
        else:
            raise ValueError(f"Unsupported output format {suffix!r} (use .xlsx, .csv or .tsv)")
        return path


def _as_rows(values: Dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame({"item": list(values), "value": list(values.values())})


def _numbers(df: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(df[column], errors="coerce")


def _row(section: str, test: str, deg: pd.Series, da: pd.Series, peaks: pd.Series) -> dict:
    """``deg``, ``da`` (bool) and ``peaks`` (count) share one index of background genes."""
    deg, da = deg.to_numpy(bool), da.to_numpy(bool)
    both, deg_only = int((deg & da).sum()), int((deg & ~da).sum())
    da_only, neither = int((~deg & da).sum()), int((~deg & ~da).sum())
    raw = fisher([[both, deg_only], [da_only, neither]])
    stratum = np.searchsorted(np.asarray(PEAK_STRATA, dtype=float), peaks.to_numpy(float))
    cells = np.zeros((len(PEAK_STRATA), 2, 2))
    np.add.at(cells, (stratum, (~deg).astype(int), (~da).astype(int)), 1)
    adjusted = mantel_haenszel(cells)

    def pct(part, rest):
        return 100.0 * part / (part + rest) if part + rest else np.nan
    return dict(zip(TABLE_COLUMNS, (
        section, test, len(deg), both, deg_only, da_only, neither, pct(both, deg_only),
        pct(da_only, neither), *raw, *adjusted, np.nan, both, np.nan, np.nan)))


def _with_agreement(row: dict, u: pd.DataFrame, peaks: pd.DataFrame) -> dict:
    d = _direction(u, peaks)
    return {**row, "agreement_pct": d["agreement_pct"],
            "expected_agreement_pct": d["expected_agreement_pct"]}


def associate(rna: Dataset, atac: Dataset, method: str = "nearest_gene",
              tss_window: int = 2000, rna_padj: float = 0.05, rna_lfc: float = 1.0,
              atac_padj: float = 0.05, atac_lfc: float = 1.0) -> AssociationResult:
    """Test the association between DA peaks and DEGs. The arguments are those of
    ``IntegrationService.integrate``; with ``promoter_only`` the association and direction
    tests use the peaks within ``tss_window``, the distance bands always use all peaks."""
    for ds in (rna, atac):
        missing = [c for c in (SC.LOG2FC, SC.ADJ_PVALUE) if c not in ds.dataframe.columns]
        if missing:
            raise ValueError(f"{ds.name}: no {' or '.join(missing)} column, so significant "
                             "rows cannot be told apart")
    if SC.NEAREST_GENE not in atac.dataframe.columns:
        raise ValueError(f"{atac.name}: no nearest_gene column, so peaks cannot be linked "
                         "to genes")
    notices: List[str] = []

    genes = MultiOmicsIntegrator()._extract_rna_columns(rna.dataframe)
    genes = pd.DataFrame({"gene": genes[IC.GENE_SYMBOL].to_numpy(),
                          "lfc": _numbers(genes, IC.RNA_LOG2FC).to_numpy(),
                          "padj": _numbers(genes, IC.RNA_PADJ).to_numpy()})
    genes = genes.dropna().drop_duplicates("gene").set_index("gene")

    linked = link_peaks_to_rna_genes(rna.dataframe, atac.dataframe)
    peaks = pd.DataFrame({"gene": linked[SC.NEAREST_GENE].to_numpy(),
                          "lfc": _numbers(linked, SC.LOG2FC).to_numpy(),
                          "padj": _numbers(linked, SC.ADJ_PVALUE).to_numpy()})
    has_distance = SC.DISTANCE_TO_TSS in linked.columns
    peaks["distance"] = (_numbers(linked, SC.DISTANCE_TO_TSS).abs().to_numpy()
                         if has_distance else np.nan)
    has_distance = has_distance and bool(peaks["distance"].notna().any())
    n_peaks = len(peaks)
    peaks = peaks[peaks["lfc"].notna() & peaks["padj"].notna()]
    n_tested = len(peaks)
    if n_peaks and n_tested < n_peaks / 2:
        notices.append(
            f"{n_peaks - n_tested:,} of {n_peaks:,} peaks have no adjusted p-value and are "
            "left out. The tests describe the remaining peaks only.")
    for what, padj in (("ATAC-seq", peaks["padj"]), ("RNA-seq", genes["padj"])):
        if len(padj) and padj.max() < _ONLY_SIGNIFICANT:
            row = "peaks" if what == "ATAC-seq" else "genes"
            notices.append(
                f"The {what} table seems to hold only significant {row} (largest adjusted "
                f"p-value {padj.max():.2g}). Without the others there is no proper background, "
                f"so these numbers are not a test against chance. Use the table of all "
                f"tested {row}.")
    peaks = peaks[peaks["gene"].isin(genes.index)]
    if peaks.empty:
        raise ValueError("No tested gene has a tested peak: the two results have no gene in "
                         "common")
    peaks["da"] = (peaks["padj"] <= atac_padj) & (peaks["lfc"].abs() >= atac_lfc)
    peaks["opened"] = peaks["da"] & (peaks["lfc"] > 0)
    peaks["closed"] = peaks["da"] & (peaks["lfc"] < 0)
    genes["deg"] = (genes["padj"] <= rna_padj) & (genes["lfc"].abs() >= rna_lfc)
    genes["up"] = genes["deg"] & (genes["lfc"] > 0)
    genes["down"] = genes["deg"] & (genes["lfc"] < 0)

    method_used, main = "nearest_gene", peaks
    if method == "promoter_only":
        near = peaks[peaks["distance"] <= tss_window]
        if near.empty:
            notices.append("Promoter window not applied: no peak distance is within "
                           f"{tss_window} bp. All peaks were used.")
        else:
            method_used, main = "promoter_only", near

    def by_gene(subset: pd.DataFrame) -> pd.DataFrame:
        g = subset.groupby("gene")
        return genes.join(pd.DataFrame({
            "peaks": g.size(), "da": g["da"].any(), "opened": g["opened"].any(),
            "closed": g["closed"].any()}), how="inner")

    u = by_gene(main)
    rows = [_with_agreement(_row("association", "Any change", u["deg"], u["da"], u["peaks"]),
                            u, main),
            _row("association", "Opened peak – UP gene", u["up"], u["opened"], u["peaks"]),
            _row("association", "Closed peak – DOWN gene", u["down"], u["closed"], u["peaks"])]
    lower = -1.0
    for upper, label in DISTANCE_BANDS if has_distance else ():
        in_band = peaks[(peaks["distance"] > lower) & (peaks["distance"] <= upper)]
        band, lower = by_gene(in_band), upper
        if len(band):
            rows.append(_with_agreement(
                _row("distance", label, band["deg"], band["da"], band["peaks"]), band, in_band))
    table = pd.DataFrame(rows, columns=TABLE_COLUMNS)
    is_band = (table["section"] == "distance") & table["adjusted_pvalue"].notna()
    if is_band.any():
        table.loc[is_band, "adjusted_fdr"] = benjamini_hochberg(
            table.loc[is_band, "adjusted_pvalue"].to_numpy())
    if not has_distance:
        notices.append("No distance_to_tss values: the association by distance was not "
                       "computed.")

    n_deg, n_da = int(u["deg"].sum()), int(u["da"].sum())
    if n_deg < _FEW or n_da < _FEW:
        notices.append(f"Few significant genes ({n_deg} DEGs, {n_da} genes with a DA peak "
                       "among the background genes): the estimates are uncertain.")
    direction = _direction(u, main)
    if direction["odds_ratio"] < 1 and direction["pvalue"] < 0.05:
        notices.append(
            f"Chromatin and expression change in opposite directions more often than chance "
            f"({direction['agreement_pct']:.0f}% agree, {direction['expected_agreement_pct']:.0f}% "
            "expected). Check that both comparisons are the same way round (case vs control) "
            "and that no sample labels are swapped. If they are right, it can be real: "
            "expression and chromatin may change at different times.")
    settings = {
        "rna": rna.name, "atac": atac.name, "method_used": method_used,
        "tss_window": tss_window if method_used == "promoter_only" else None,
        "rna_padj_max": rna_padj, "rna_log2fc_min": rna_lfc,
        "atac_padj_max": atac_padj, "atac_log2fc_min": atac_lfc,
        "background_genes": len(u), "degs": n_deg, "genes_with_da_peak": n_da,
        "tested_peaks": n_tested, "da_peaks_linked": int(main["da"].sum())}
    return AssociationResult(table, direction, settings, notices)


def integration_sources(dataset, loaded: Sequence) -> Optional[tuple]:
    """The (RNA, ATAC) datasets an integration sheet was made from, if both are loaded."""
    meta = getattr(dataset, "metadata", None) or {}
    recipe = meta.get("integration_recipe") or {}
    by_name = {getattr(d, "name", None): d for d in loaded}
    found = tuple(by_name.get(recipe.get(f"{k}_name") or meta.get(f"{k}_dataset"))
                  for k in ("rna", "atac"))
    return None if None in found else found


def _direction(u: pd.DataFrame, peaks: pd.DataFrame) -> Dict[str, Any]:
    """Genes significant in both, by the sign of the mean log2FC of their DA peaks."""
    mean = peaks[peaks["da"]].groupby("gene")["lfc"].mean()
    both = u[u["deg"] & u["da"]].join(mean.rename("atac"))
    up, opened = both["up"], both["atac"] > 0
    cells = [[int((up & opened).sum()), int((up & ~opened).sum())],
             [int((~up & opened).sum()), int((~up & ~opened).sum())]]
    n = len(both)
    agree = cells[0][0] + cells[1][1]
    # agreement expected if the directions were independent, given how many go each way
    expected = (float(up.mean() * opened.mean() + (~up).mean() * (~opened).mean())
                if n else np.nan)
    f = fisher(cells)
    return {"genes": n, "up_opened": cells[0][0], "up_closed": cells[0][1],
            "down_opened": cells[1][0], "down_closed": cells[1][1],
            "mixed_peak_directions": int((both["opened"] & both["closed"]).sum()),
            "agreement_pct": 100.0 * agree / n if n else np.nan,
            "expected_agreement_pct": 100.0 * expected,
            "odds_ratio": f.odds_ratio, "ci_low": f.ci_low, "ci_high": f.ci_high,
            "pvalue": f.pvalue,
            "binomial_pvalue": float(stats.binomtest(agree, n, 0.5).pvalue) if n else np.nan}
