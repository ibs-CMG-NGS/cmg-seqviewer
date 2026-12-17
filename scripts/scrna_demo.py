"""Synthetic scRNA-seq tables for the Help screenshots of sections 20-22.

The tables have the shapes the single-cell pipelines deliver, made up for a mouse
cortex experiment with four control and four LPS samples:

- ``composition()`` — one row per cell type: ``PropMean.<condition>``,
  ``PropRatio`` (LPS minus Control), ``P.Value`` and ``FDR`` (a t-test on the
  arcsine-square-root proportions of the samples, as propeller does).
- ``pseudobulk()`` — one row per gene x cell type x sample (Help 21).
- ``summary(pseudobulk)`` — one row per gene x cell type, the mean over samples
  (Help 22, long layout).

Nothing here comes from real data. The numbers are drawn from a fixed seed, so
every run gives the same tables.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CONDITIONS = ("Control", "LPS")
N_SAMPLES = 4                       # per condition
CELLS_PER_SAMPLE = 6000

# cell type: (share of cells in Control, fold change of that share under LPS)
CELL_TYPES = {
    "Exc L2/3 IT": (0.22, 0.92),
    "Exc L5 ET": (0.08, 0.90),
    "Exc L6 CT": (0.14, 0.95),
    "Inh Pvalb": (0.06, 0.97),
    "Inh Sst": (0.05, 1.00),
    "Astrocyte": (0.14, 1.25),
    "Microglia": (0.07, 1.85),
    "Macrophage": (0.012, 4.5),
    "Oligodendrocyte": (0.13, 0.98),
    "OPC": (0.045, 1.00),
    "Endothelial": (0.053, 1.10),
}

# gene: {cell type: mean expression in Control}; other cell types get a low level
MARKERS = {
    "Slc17a7": {"Exc L2/3 IT": 2.6, "Exc L5 ET": 2.4, "Exc L6 CT": 2.5},
    "Cux2": {"Exc L2/3 IT": 2.2},
    "Fezf2": {"Exc L5 ET": 2.1, "Exc L6 CT": 0.9},
    "Foxp2": {"Exc L6 CT": 2.0},
    "Gad1": {"Inh Pvalb": 2.7, "Inh Sst": 2.6},
    "Pvalb": {"Inh Pvalb": 3.0},
    "Sst": {"Inh Sst": 3.1},
    "Gfap": {"Astrocyte": 1.6},
    "Aqp4": {"Astrocyte": 2.4},
    "Cx3cr1": {"Microglia": 2.5, "Macrophage": 1.2},
    "P2ry12": {"Microglia": 2.6},
    "Tmem119": {"Microglia": 2.1},
    "Ms4a7": {"Macrophage": 2.3},
    "Mbp": {"Oligodendrocyte": 3.2, "OPC": 0.6},
    "Plp1": {"Oligodendrocyte": 3.4, "OPC": 0.8},
    "Pdgfra": {"OPC": 2.2},
    "Cldn5": {"Endothelial": 2.8},
    "Actb": {ct: 2.2 for ct in CELL_TYPES},
}

# gene: {cell type: log2 fold change under LPS}; the gene starts at its marker level
# (or a low one) and rises by this much in these cell types
LPS_RESPONSE = {
    "Il1b": {"Microglia": 3.0, "Macrophage": 3.4},
    "Tnf": {"Microglia": 2.2, "Macrophage": 2.6},
    "Ccl2": {"Astrocyte": 2.4, "Endothelial": 1.8, "Macrophage": 1.5},
    "Cxcl10": {"Microglia": 2.6, "Astrocyte": 2.0, "Endothelial": 2.2},
    "Lcn2": {"Astrocyte": 3.2, "Endothelial": 2.6},
    "Gfap": {"Astrocyte": 1.2},
    "Cd68": {"Microglia": 1.4, "Macrophage": 1.0},
    "P2ry12": {"Microglia": -1.3},
}
LOW = 0.03


def _bh(p):
    p = np.asarray(p, float)
    order = np.argsort(p)
    ranked = p[order] * len(p) / (np.arange(len(p)) + 1)
    q = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty_like(q)
    out[order] = np.minimum(q, 1.0)
    return out


def _samples():
    return [(f"{cond}_{i}", cond) for cond in CONDITIONS for i in range(1, N_SAMPLES + 1)]


def _cell_counts(rng) -> pd.DataFrame:
    """Cells per sample and cell type."""
    names = list(CELL_TYPES)
    rows = []
    for sample, cond in _samples():
        share = np.array([CELL_TYPES[c][0] * (CELL_TYPES[c][1] if cond == "LPS" else 1.0)
                          for c in names])
        share = rng.dirichlet(share / share.sum() * 2000)        # sample-to-sample spread
        counts = rng.multinomial(CELLS_PER_SAMPLE, share)
        rows += [{"sample": sample, "condition": cond, "cell_type": c, "n_cells": int(n)}
                 for c, n in zip(names, counts)]
    return pd.DataFrame(rows)


def composition(seed: int = 20) -> pd.DataFrame:
    from scipy import stats
    counts = _cell_counts(np.random.default_rng(seed))
    counts["prop"] = counts["n_cells"] / counts.groupby("sample")["n_cells"].transform("sum")
    rows = []
    for ct, g in counts.groupby("cell_type", sort=False):
        ctrl = g.loc[g["condition"] == "Control", "prop"].to_numpy()
        lps = g.loc[g["condition"] == "LPS", "prop"].to_numpy()
        t = stats.ttest_ind(np.arcsin(np.sqrt(lps)), np.arcsin(np.sqrt(ctrl)))
        rows.append({"cell_type": ct, "PropMean.Control": round(ctrl.mean(), 4),
                     "PropMean.LPS": round(lps.mean(), 4),
                     "PropRatio": round(lps.mean() - ctrl.mean(), 4),
                     "P.Value": float(f"{t.pvalue:.3g}")})
    df = pd.DataFrame(rows)
    df["FDR"] = [float(f"{q:.3g}") for q in _bh(df["P.Value"])]
    return df


def pseudobulk(seed: int = 21) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    counts = _cell_counts(np.random.default_rng(20))      # the same cells as composition()
    genes = list(dict.fromkeys(list(MARKERS) + list(LPS_RESPONSE)))
    gene_effect = {g: rng.normal(0, 0.15) for g in genes}
    rows = []
    for rec in counts.itertuples(index=False):
        for gene in genes:
            base = MARKERS.get(gene, {}).get(rec.cell_type, LOW)
            lfc = LPS_RESPONSE.get(gene, {}).get(rec.cell_type, 0.0)
            if lfc > 0 and base == LOW:
                base = 0.25                       # induced genes start just above zero
            level = base * (2 ** lfc if rec.condition == "LPS" else 1.0)
            if lfc > 0 and rec.condition == "LPS":
                level = min(level, 3.8)
            mean = max(level * np.exp(rng.normal(gene_effect[gene], 0.18)), 0.0)
            pct = 100 / (1 + np.exp(-(mean - 0.5) * 5))
            n_expr = int(round(rec.n_cells * pct / 100))
            rows.append({
                "gene_id": gene, "gene_name": gene, "cell_type": rec.cell_type,
                "sample": rec.sample, "dataset": "Cortex LPS", "condition": rec.condition,
                "n_cells": rec.n_cells, "n_expressing": n_expr,
                "pct_expressing": round(100 * n_expr / max(rec.n_cells, 1), 2),
                "mean_expression": round(mean, 4),
                "mean_counts": round(np.expm1(mean) * 1.6, 4),
            })
    return pd.DataFrame(rows)


def summary(pb: pd.DataFrame) -> pd.DataFrame:
    """Mean over every sample, one row per gene and cell type (pct and n_cells too)."""
    g = pb.groupby(["gene_id", "gene_name", "cell_type"], sort=False)
    out = g.agg(mean_expression=("mean_expression", "mean"),
                n_cells=("n_cells", "sum"), n_expressing=("n_expressing", "sum")).reset_index()
    out["pct_expressing"] = (100 * out["n_expressing"] / out["n_cells"]).round(2)
    out["mean_expression"] = out["mean_expression"].round(4)
    return out.drop(columns="n_expressing")
