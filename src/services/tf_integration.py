"""Which transcription factors drive the change? TF activity from ATAC-seq next to RNA.

One row per TF gene, from up to four kinds of evidence:

* chromVAR     — does the accessibility of all peaks with the TF's motif change?
* motif        — is the motif enriched in the opened / closed peaks (HOMER, AME)?
* footprint    — does the TF's footprint change (TOBIAS BINDetect)?
* target genes — do genes near changed peaks *with* the motif change more than genes near
  changed peaks *without* it (needs the ATAC-seq result and the motif sites per peak)?

and the expression change of the TF itself. Qt-free: GUI, CLI and MCP.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats

from models.data_models import Dataset
from models.multi_omics_dataset import IntegratedColumns as IC
from models.standard_columns import StandardColumns as SC
from utils.meta_stats import benjamini_hochberg
from utils.multi_omics_integrator import MultiOmicsIntegrator, link_peaks_to_rna_genes
from utils.tf_symbols import TFResolver, tf_family

#: tf_call values
AGREE, OPPOSITE, ACTIVITY_ONLY = "Activity and expression agree", "Opposite directions", "Activity only"
EXPRESSION_ONLY, NOT_EXPRESSED, NO_CHANGE = "Expression only", "Not expressed", "No change"
CALLS = (AGREE, ACTIVITY_ONLY, OPPOSITE, NOT_EXPRESSED, EXPRESSION_ONLY, NO_CHANGE)

COLUMNS = ["tf", "family", "tf_call", "n_evidence", "activity", "rna_log2fc", "rna_padj",
           "rna_base_mean", "motif", "chromvar_delta", "chromvar_padj", "motif_up_q",
           "motif_down_q", "footprint_change", "footprint_pvalue", "opened_targets",
           "opened_target_effect", "opened_target_fdr", "closed_targets",
           "closed_target_effect", "closed_target_fdr", "expressed_family"]
#: columns of a peak–motif table (one row per peak and motif found in it)
SITE_COLUMNS = ("peak_id", "motif_id")
MIN_TARGETS = 10


@dataclass
class TFResult:
    table: pd.DataFrame                    # COLUMNS that apply, best supported TF first
    targets: Optional[pd.DataFrame]        # one row per motif and direction, or None
    settings: Dict[str, Any]
    notices: List[str] = field(default_factory=list)

    def counts(self) -> Dict[str, int]:
        found = self.table["tf_call"].value_counts()
        return {c: int(found.get(c, 0)) for c in CALLS}

    def to_dict(self, top_n: int = 20) -> Dict[str, Any]:
        rows = self.table.head(max(0, top_n)).astype(object)
        return {"tfs": len(self.table), "calls": self.counts(), "settings": self.settings,
                "notices": list(self.notices),
                "top": [{k: _plain(v) for k, v in r.items()} for r in rows.to_dict("records")]}

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix == ".xlsx":
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                self.table.to_excel(writer, sheet_name="TFs", index=False)
                if self.targets is not None:
                    self.targets.to_excel(writer, sheet_name="Target genes", index=False)
                info = {**self.settings, **{f"note {i}": t for i, t in enumerate(self.notices, 1)}}
                pd.DataFrame({"item": list(info), "value": [str(v) for v in info.values()]}).to_excel(
                    writer, sheet_name="Settings", index=False)
        elif suffix in (".csv", ".tsv"):
            self.table.to_csv(path, sep="," if suffix == ".csv" else "\t", index=False)
        elif suffix == ".parquet":
            self.table.to_parquet(path, index=False)
        else:
            raise ValueError(f"Unsupported output format {suffix!r} (use .xlsx, .csv, .tsv or .parquet)")
        return path


def _plain(v):
    if isinstance(v, (float, np.floating)):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, np.generic):
        return v.item()
    return None if v is None or v is pd.NA else v


# ── target genes ─────────────────────────────────────────────────────────────
def read_sites(path: str | Path) -> pd.DataFrame:
    """A peak–motif table: ``peak_id``, ``motif_id``; optional ``tf`` (name) and ``score``."""
    path = Path(path)
    wanted = [*SITE_COLUMNS, "tf", "score"]
    if path.suffix.lower() == ".parquet":
        import pyarrow.parquet as pq
        have = pq.ParquetFile(path).schema_arrow.names
        df = pd.read_parquet(path, columns=[c for c in wanted if c in have])
    else:
        df = pd.read_csv(path, sep="\t" if path.suffix.lower() in (".tsv", ".txt") else ",",
                         usecols=lambda c: c in wanted)
    missing = [c for c in SITE_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name}: no {' or '.join(missing)} column; a motif site table has "
                         "one row per peak and motif")
    return df


def motif_targets(rna: Dataset, atac: Dataset, sites: pd.DataFrame, atac_padj: float = 0.05,
                  atac_lfc: float = 1.0, top_percent: float = 10.0) -> pd.DataFrame:
    """Per motif: do genes near changed peaks with the motif change more than genes near
    changed peaks without it?

    Opened and closed peaks are tested apart. The comparison group is the genes that also
    have such a peak, so a general "genes near opened peaks go up" does not count for every
    motif. Test: Wilcoxon rank-sum on the RNA log2FC, stratified by the number of changed
    peaks per gene (van Elteren). ``effect`` is the mean log2FC difference within strata.

    ``top_percent``: of the sites of each motif only the best-scoring share is used, because
    scores of different motifs are not comparable; 100, or no ``score``, uses all.
    """
    genes = MultiOmicsIntegrator()._extract_rna_columns(rna.dataframe)
    lfc = pd.Series(pd.to_numeric(genes[IC.RNA_LOG2FC], errors="coerce").to_numpy(),
                    index=genes[IC.GENE_SYMBOL].to_numpy())
    padj = pd.to_numeric(genes[IC.RNA_PADJ], errors="coerce").to_numpy()
    lfc = lfc[np.isfinite(padj) & lfc.notna().to_numpy()]
    lfc = lfc[~lfc.index.duplicated()]
    linked = link_peaks_to_rna_genes(rna.dataframe, atac.dataframe)
    changed = linked[(pd.to_numeric(linked[SC.ADJ_PVALUE], errors="coerce") <= atac_padj)
                     & (pd.to_numeric(linked[SC.LOG2FC], errors="coerce").abs() >= atac_lfc)
                     & linked[SC.NEAREST_GENE].isin(lfc.index)]
    if "score" in sites.columns and top_percent < 100 and sites["score"].notna().any():
        cut = sites.groupby("motif_id", observed=True)["score"].transform(
            lambda s: s.quantile(1 - top_percent / 100))
        sites = sites[sites["score"] >= cut]
    sites = sites[sites["peak_id"].isin(set(changed[SC.PEAK_ID]))]
    rows = []
    for direction, up in (("opened", True), ("closed", False)):
        peaks = changed[(pd.to_numeric(changed[SC.LOG2FC]) > 0) == up]
        per_gene = peaks.groupby(SC.NEAREST_GENE).size()
        if len(per_gene) < 2 * MIN_TARGETS:
            continue
        stratum = np.searchsorted([1, 2, 3, 5, 8, 13], per_gene.to_numpy())
        values = lfc.loc[per_gene.index].to_numpy()
        gene_no = pd.Series(np.arange(len(per_gene)), index=per_gene.index)
        hits = sites.merge(peaks[[SC.PEAK_ID, SC.NEAREST_GENE]], left_on="peak_id",
                           right_on=SC.PEAK_ID)[["motif_id", SC.NEAREST_GENE]].drop_duplicates()
        motifs, motif_no = np.unique(hits["motif_id"].astype(str), return_inverse=True)
        member = np.zeros((len(motifs), len(per_gene)), dtype=bool)
        member[motif_no, gene_no.loc[hits[SC.NEAREST_GENE]].to_numpy()] = True
        z, effect = _van_elteren(member, values, stratum)
        n = member.sum(axis=1)
        for i, motif in enumerate(motifs):
            ok = n[i] >= MIN_TARGETS and len(per_gene) - n[i] >= MIN_TARGETS and np.isfinite(z[i])
            rows.append((motif, direction, int(n[i]), len(per_gene), effect[i] if ok else np.nan,
                         z[i] if ok else np.nan, 2 * stats.norm.sf(abs(z[i])) if ok else np.nan))
    out = pd.DataFrame(rows, columns=["motif_id", "direction", "targets", "genes", "effect", "z",
                                      "pvalue"])
    out["fdr"] = np.nan
    for direction in out["direction"].unique():
        at = out["direction"] == direction
        out.loc[at, "fdr"] = benjamini_hochberg(out.loc[at, "pvalue"].to_numpy())
    return out


def _van_elteren(member: np.ndarray, values: np.ndarray, stratum: np.ndarray):
    """(z, stratified mean difference) per row of ``member`` (motifs × genes)."""
    top = bottom = shift = weight = 0.0
    for s in np.unique(stratum):
        at = stratum == s
        n = int(at.sum())
        if n < 2:
            continue
        m, v = member[:, at].astype(float), values[at]
        ranks = stats.rankdata(v)
        n1 = m.sum(axis=1)
        n0 = n - n1
        w = 1.0 / (n + 1)
        top = top + w * (m @ ranks - n1 * (n + 1) / 2)
        bottom = bottom + w ** 2 * n1 * n0 * ranks.var() / (n - 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            diff = np.where((n1 > 0) & (n0 > 0), m @ v / n1 - (v.sum() - m @ v) / n0, 0.0)
        k = n1 * n0 / n
        shift, weight = shift + k * diff, weight + k
    with np.errstate(divide="ignore", invalid="ignore"):
        return top / np.sqrt(bottom), shift / weight


# ── integration ──────────────────────────────────────────────────────────────
def integrate_tfs(rna: Dataset, chromvar: Optional[Dataset] = None,
                  motif_up: Optional[Dataset] = None, motif_down: Optional[Dataset] = None,
                  footprint: Optional[Dataset] = None, atac: Optional[Dataset] = None,
                  sites: Optional[pd.DataFrame] = None, rna_padj: float = 0.05,
                  rna_lfc: float = 0.5, min_base_mean: float = 10.0, activity_padj: float = 0.05,
                  activity_top_percent: float = 10.0, atac_padj: float = 0.05,
                  atac_lfc: float = 1.0, site_top_percent: float = 10.0) -> TFResult:
    """Join the TF results with the RNA result by TF gene. At least one TF result is needed.

    A chromVAR table that cannot reach ``activity_padj`` (few samples and a rank test) is
    judged by rank instead: the ``activity_top_percent`` of motifs with the largest change.
    ``rna_lfc`` is lower than usual for DEGs because TFs act at small expression changes.
    """
    if not (chromvar or motif_up or motif_down or footprint or (atac and sites is not None)):
        raise ValueError("At least one TF result is needed: chromVAR, motif enrichment, "
                         "footprints, or motif sites with the ATAC-seq result")
    if sites is not None and atac is None:
        raise ValueError("Motif sites need the ATAC-seq result they belong to")
    notices: List[str] = []
    df = rna.dataframe
    genes = MultiOmicsIntegrator()._extract_rna_columns(df)
    genes = pd.DataFrame({
        "gene": genes[IC.GENE_SYMBOL].to_numpy(),
        "rna_log2fc": pd.to_numeric(genes[IC.RNA_LOG2FC], errors="coerce").to_numpy(),
        "rna_padj": pd.to_numeric(genes[IC.RNA_PADJ], errors="coerce").to_numpy(),
        "rna_base_mean": (pd.to_numeric(genes[IC.RNA_BASE_MEAN], errors="coerce").to_numpy()
                          if IC.RNA_BASE_MEAN in genes else np.nan)})
    genes = genes.dropna(subset=["gene"]).drop_duplicates("gene").set_index("gene")
    has_level = bool(genes["rna_base_mean"].notna().any())
    if not has_level:
        notices.append("The RNA-seq result has no mean expression (base_mean): a TF counts as "
                       "expressed if it is in the table.")
    resolver = TFResolver(genes.index)

    evidence: List[pd.DataFrame] = []
    names: Dict[str, str] = {}                       # motif id → name, for the site table
    if chromvar is not None:
        cv = chromvar.dataframe
        t = pd.DataFrame({"motif": _names(cv, SC.CHROMVAR_TF_NAME, SC.CHROMVAR_MOTIF_ID),
                          "chromvar_delta": pd.to_numeric(cv[SC.CHROMVAR_DELTA], errors="coerce"),
                          "chromvar_padj": pd.to_numeric(cv[SC.CHROMVAR_PADJ], errors="coerce")})
        names.update(zip(cv[SC.CHROMVAR_MOTIF_ID].astype(str), t["motif"]))
        smallest = t["chromvar_padj"].min()
        significant = t["chromvar_padj"] <= activity_padj
        if SC.CHROMVAR_PVALUE in cv.columns and not significant.any():
            p = pd.to_numeric(cv[SC.CHROMVAR_PVALUE], errors="coerce").dropna()
            if len(p) >= 50 and (np.isclose(p, p.min())).sum() >= max(5, 0.02 * len(p)):
                cut = t["chromvar_delta"].abs().quantile(1 - activity_top_percent / 100)
                significant = t["chromvar_delta"].abs() >= cut
                notices.append(
                    f"No TF can be significant in this chromVAR result: {int(np.isclose(p, p.min()).sum())} "
                    f"motifs share the smallest possible p-value ({p.min():.2g}), which happens when "
                    f"a rank test compares very few samples. The {activity_top_percent:g}% of motifs "
                    f"with the largest change (|delta| ≥ {cut:.1f}) are treated as changed instead. "
                    "This is a ranking, not a test.")
        if not significant.any() and np.isfinite(smallest):
            notices.append(f"No motif passes the chromVAR cutoff (smallest adjusted p {smallest:.2g}).")
        t["sign"] = np.where(significant, np.sign(t["chromvar_delta"]), 0)
        t["strength"] = t["chromvar_delta"].abs()
        evidence.append(_per_gene(t, resolver, "chromvar"))
    for ds, column, sign in ((motif_up, "motif_up_q", 1), (motif_down, "motif_down_q", -1)):
        if ds is None:
            continue
        m = ds.dataframe
        q = m[SC.MOTIF_QVALUE] if SC.MOTIF_QVALUE in m.columns and m[SC.MOTIF_QVALUE].notna().any() \
            else benjamini_hochberg(pd.to_numeric(m[SC.MOTIF_PVALUE], errors="coerce").to_numpy())
        motif = _names(m, SC.MOTIF_NAME, SC.MOTIF_ID)
        if "motif_family" in m.columns:                      # HOMER
            motif = [f"{n}({f})" if isinstance(f, str) and "(" not in n else n
                     for n, f in zip(motif, m["motif_family"])]
        t = pd.DataFrame({"motif": np.asarray(motif, dtype=object),
                          column: pd.to_numeric(pd.Series(np.asarray(q)), errors="coerce").to_numpy()})
        t["sign"] = np.where(t[column] <= activity_padj, sign, 0)
        t["strength"] = -t[column].fillna(1.0)
        evidence.append(_per_gene(t, resolver, column))
    if footprint is not None:
        fp = footprint.dataframe
        t = pd.DataFrame({"motif": _names(fp, SC.FOOTPRINT_MOTIF_NAME, SC.FOOTPRINT_MOTIF_ID),
                          "footprint_change": pd.to_numeric(fp[SC.FOOTPRINT_CHANGE], errors="coerce"),
                          "footprint_pvalue": pd.to_numeric(fp[SC.FOOTPRINT_PVALUE], errors="coerce")})
        # BINDetect p-values are tiny for most motifs: its volcano marks the outermost 5% on both axes
        extreme = t["footprint_change"].abs() >= t["footprint_change"].abs().quantile(0.95)
        t["sign"] = np.where(extreme & (t["footprint_pvalue"] <= activity_padj),
                             np.sign(t["footprint_change"]), 0)
        t["strength"] = t["footprint_change"].abs()
        evidence.append(_per_gene(t, resolver, "footprint"))
    targets = None
    if sites is not None:
        targets = motif_targets(rna, atac, sites, atac_padj, atac_lfc, site_top_percent)
        if "tf" in sites.columns:
            names = {**dict(sites.drop_duplicates("motif_id")[["motif_id", "tf"]].astype(str)
                            .itertuples(index=False, name=None)), **names}
        targets.insert(1, "motif", [names.get(m, m) for m in targets["motif_id"]])
        if not targets["pvalue"].notna().any():
            notices.append("Target genes: too few genes near changed peaks to test any motif.")
        for direction in ("opened", "closed"):
            t = targets[(targets["direction"] == direction) & targets["pvalue"].notna()]
            t = pd.DataFrame({"motif": t["motif"], f"{direction}_targets": t["targets"],
                              f"{direction}_target_effect": t["effect"],
                              f"{direction}_target_fdr": t["fdr"], "sign": 0,
                              "strength": t["z"].abs()})
            evidence.append(_per_gene(t, resolver, direction))

    unnamed = {m for e in evidence for m in e.attrs["unnamed"]}
    table = _join(evidence, genes)
    if table.empty:
        raise ValueError("No motif name could be matched to a TF gene. chromVAR results with only "
                         "motif IDs (MA0002.2) need tf_variability.csv next to the file")
    if unnamed:
        notices.append(f"{len(unnamed)} motifs name no gene and are left out "
                       f"(for example {', '.join(sorted(unnamed)[:3])}).")

    level = table["rna_base_mean"]
    table["_expressed"] = table["_in_rna"] & ((level >= min_base_mean) if has_level else True)
    rna_sign = np.where((table["rna_padj"] <= rna_padj) & (table["rna_log2fc"].abs() >= rna_lfc),
                        np.sign(table["rna_log2fc"]), 0)
    signs = table[[c for c in table.columns if c.startswith("_sign_")]].fillna(0).to_numpy()
    total = signs.sum(axis=1)
    activity = np.where(total > 0, 1, np.where(total < 0, -1, 0))
    table["activity"] = np.select([activity > 0, activity < 0, (signs != 0).any(axis=1)],
                                  ["up", "down", "mixed"], "")
    table["tf_call"] = np.select(
        [(activity != 0) & ~table["_expressed"], (activity != 0) & (rna_sign == activity),
         (activity != 0) & (rna_sign == -activity), activity != 0,
         table["_expressed"] & (rna_sign != 0)],
        [NOT_EXPRESSED, AGREE, OPPOSITE, ACTIVITY_ONLY, EXPRESSION_ONLY], NO_CHANGE)
    # kinds of evidence that point the way of the activity; target genes count when they move
    # with the TF's activity, i.e. genes near its opened (closed) sites go up (down)
    support = (signs == activity[:, None]).sum(axis=1) * (activity != 0)
    support = support + ((rna_sign == activity) & (activity != 0))
    for direction, way in (("opened", 1), ("closed", -1)):
        if f"{direction}_target_fdr" in table:
            moves = ((table[f"{direction}_target_fdr"] <= 0.05)
                     & (np.sign(table[f"{direction}_target_effect"]) == way))
            support = support + (moves & (activity == way))
    table["n_evidence"] = support.astype(int)
    table["family"] = [tf_family(t) for t in table["tf"]]
    table["expressed_family"] = _expressed_family(table)

    order = {c: i for i, c in enumerate((AGREE, ACTIVITY_ONLY, OPPOSITE, NOT_EXPRESSED,
                                         EXPRESSION_ONLY, NO_CHANGE))}
    table = (table.assign(_order=table["tf_call"].map(order), _s=-table["_strength"].fillna(0))
             .sort_values(["n_evidence", "_order", "_s", "tf"], ascending=[False, True, True, True],
                          kind="stable"))
    table = table[[c for c in COLUMNS if c in table.columns]].reset_index(drop=True)
    settings = {"rna": rna.name, "chromvar": getattr(chromvar, "name", None),
                "motif_up": getattr(motif_up, "name", None),
                "motif_down": getattr(motif_down, "name", None),
                "footprint": getattr(footprint, "name", None),
                "atac": atac.name if sites is not None else None,
                "motif_sites": None if sites is None else int(len(sites)),
                "rna_padj_max": rna_padj, "rna_log2fc_min": rna_lfc,
                "min_base_mean": min_base_mean, "activity_padj_max": activity_padj,
                "activity_top_percent": activity_top_percent}
    if sites is not None:
        settings.update(atac_padj_max=atac_padj, atac_log2fc_min=atac_lfc,
                        site_top_percent=site_top_percent)
    return TFResult(table, targets, settings, notices)


def _names(df: pd.DataFrame, name: str, motif_id: str) -> pd.Series:
    """Motif name, else its ID."""
    ids = df[motif_id].astype(str) if motif_id in df.columns else pd.Series("", index=df.index)
    return df[name].astype(object).where(df[name].notna(), ids).astype(str) if name in df.columns else ids


def _per_gene(t: pd.DataFrame, resolver: TFResolver, kind: str) -> pd.DataFrame:
    """One row per TF gene: its motif with the strongest value. A dimer counts for both."""
    rows, unnamed = [], []
    for i, motif in enumerate(t["motif"]):
        found = resolver.genes(motif)
        if not found:
            unnamed.append(motif)
        rows += [(i, gene or tf, gene is not None) for tf, gene in found]
    out = pd.DataFrame(rows, columns=["_i", "tf", "_in_rna"])
    out["_key"] = out["tf"].str.upper()
    out = out.join(t.reset_index(drop=True), on="_i").sort_values(
        "strength", ascending=False, kind="stable").drop_duplicates("_key")
    out = out.rename(columns={"motif": f"_motif_{kind}", "sign": f"_sign_{kind}",
                              "strength": f"_strength_{kind}"}).drop(columns="_i").set_index("_key")
    out.attrs["unnamed"] = unnamed
    return out


def _join(evidence: Sequence[pd.DataFrame], genes: pd.DataFrame) -> pd.DataFrame:
    keys = list(dict.fromkeys(k for e in evidence for k in e.index))
    table = pd.DataFrame(index=keys)
    for column in ("tf", "_in_rna"):
        table[column] = None
        for e in evidence:
            table[column] = table[column].where(table[column].notna(), e[column].reindex(keys))
    table["_in_rna"] = table["_in_rna"].astype(bool)
    for e in evidence:
        table = table.join(e.drop(columns=["tf", "_in_rna"]))
    motif, strength = [c for c in table if c.startswith("_motif_")], [
        c for c in table if c.startswith("_strength_")]
    table["motif"] = table[motif].bfill(axis=1).iloc[:, 0] if motif else None
    table["_strength"] = table[strength[0]] if strength else np.nan
    return table.join(genes, on="tf").reset_index(drop=True)


def _expressed_family(table: pd.DataFrame) -> List[str]:
    """The expressed members of each TF's family, highest expression first: a motif cannot
    tell them apart."""
    members: Dict[str, str] = {}
    shown = table[table["_expressed"] & (table["family"] != "")]
    for name, group in shown.sort_values("rna_base_mean", ascending=False).groupby("family"):
        members[name] = ", ".join(group["tf"].head(8)) + (" …" if len(group) > 8 else "")
    return [members.get(f, "") for f in table["family"]]
