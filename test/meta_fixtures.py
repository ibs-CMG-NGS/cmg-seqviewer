"""Deterministic synthetic inputs for the cross-dataset meta-analysis baseline.

Shared by ``test_meta_baseline.py`` (golden outputs) and later phases of
``docs/planning/META_ANALYSIS_ROADMAP.md``. Everything is generated from a fixed
seed plus the bundled ortholog table, so no data files need to be committed
besides the golden outputs.
"""
from __future__ import annotations

import io
import os
from pathlib import Path

import numpy as np
import pandas as pd

from models.data_models import Dataset, DatasetType

ROOT = Path(__file__).resolve().parents[1]
ORTHOLOG_MAP = ROOT / "data" / "orthologs" / "ortholog_map.csv.gz"
GOLDEN_DIR = Path(__file__).parent / "fixtures" / "meta_golden"
REGEN = os.environ.get("CMG_REGEN_META_GOLDEN") == "1"


def gene_pool(n: int = 150) -> pd.DataFrame:
    """First *n* mouse→human ortholog pairs with unique IDs on both sides."""
    t = pd.read_csv(ORTHOLOG_MAP)
    t = t[t["species"] == "mouse"].dropna(
        subset=["source_ensembl", "source_symbol", "human_ensembl", "human_symbol"])
    for col in ("source_ensembl", "source_symbol", "human_ensembl", "human_symbol"):
        t = t.drop_duplicates(col)
    t = t[~t["human_symbol"].str.contains(r"[^A-Za-z0-9\-]", regex=True)]
    t = t.sort_values("human_symbol").head(n).reset_index(drop=True)
    assert len(t) == n, "ortholog table too small for the baseline fixtures"
    return t


def _bh(p: np.ndarray) -> np.ndarray:
    n = len(p)
    order = np.argsort(p)
    ranked = p[order] * n / np.arange(1, n + 1)
    adj = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.clip(adj, 0, 1)
    return out


def _de_frame(pool: pd.DataFrame, rows: slice, rng: np.random.Generator, *,
              signal: dict, species: str = "human",
              with_se: bool = True, with_pvalue: bool = True) -> pd.DataFrame:
    sub = pool.iloc[rows].reset_index(drop=True)
    n = len(sub)
    lfc = rng.normal(0, 0.3, n)
    for idx, effect in signal.items():
        pos = idx - rows.start
        if 0 <= pos < n:
            lfc[pos] = effect + rng.normal(0, 0.2)
    se = rng.uniform(0.15, 0.4, n)
    from scipy import stats as st
    p = 2 * st.norm.sf(np.abs(lfc / se))
    df = pd.DataFrame({
        "gene_id": sub["human_ensembl" if species == "human" else "source_ensembl"],
        "symbol": sub["human_symbol" if species == "human" else "source_symbol"],
        "log2fc": lfc,
        "adj_pvalue": _bh(p),
        "base_mean": rng.uniform(10, 1000, n),
    })
    if with_pvalue:
        df["pvalue"] = p
    if with_se:
        df["lfcse"] = se
    return df


def de_datasets() -> dict:
    """Four DE datasets: human A/B/C (C has no SE and no raw p) and mouse M."""
    pool = gene_pool()
    rng = np.random.default_rng(20261209)
    # genes 0-14 up everywhere, 15-24 down everywhere, 25-29 discordant (up in A, down in B)
    signal_common = {i: 2.0 for i in range(15)} | {i: -2.0 for i in range(15, 25)}
    sig_a = signal_common | {i: 1.8 for i in range(25, 30)}
    sig_b = signal_common | {i: -1.8 for i in range(25, 30)}
    frames = {
        "DE_A": _de_frame(pool, slice(0, 120), rng, signal=sig_a),
        "DE_B": _de_frame(pool, slice(10, 140), rng, signal=sig_b),
        "DE_C": _de_frame(pool, slice(5, 130), rng, signal=signal_common,
                          with_se=False, with_pvalue=False),
        "DE_M": _de_frame(pool, slice(0, 100), rng, signal=signal_common, species="mouse"),
    }
    meta = {"DE_M": {"organism": "mouse"}}
    return {
        name: Dataset(name=name, dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION,
                      dataframe=df, metadata=dict(meta.get(name, {"organism": "human"})))
        for name, df in frames.items()
    }


GO_TERMS = [f"GO:{i:07d}" for i in range(1, 41)]


def go_datasets() -> dict:
    """Three GO results over 40 terms; each misses a few terms; G3 is significant-only."""
    rng = np.random.default_rng(7)
    out = {}
    specs = {
        "GO_1": (slice(0, 36), False),
        "GO_2": (slice(4, 40), False),
        "GO_3": (slice(0, 40), True),
    }
    for name, (rows, truncated) in specs.items():
        terms = GO_TERMS[rows]
        n = len(terms)
        fe = rng.uniform(0.5, 4.0, n)
        p = rng.uniform(1e-6, 1.0, n)
        p[:8] = rng.uniform(1e-8, 1e-4, min(8, n))        # shared strong terms
        df = pd.DataFrame({
            "term_id": terms,
            "description": [f"term {t[-2:]}" for t in terms],
            "ontology": ["BP" if i % 3 else "MF" for i in range(n)],
            "fold_enrichment": fe,
            "pvalue": p,
            "fdr": _bh(p),
            "gene_count": rng.integers(3, 60, n),
        })
        if truncated:
            df = df[df["fdr"] <= 0.05].reset_index(drop=True)
        out[name] = Dataset(name=name, dataset_type=DatasetType.GO_ANALYSIS, dataframe=df,
                            metadata={"organism": "human"})
    return out


def check_golden(name: str, df: pd.DataFrame, drop_meta: bool = False):
    """Compare ``df`` with a golden CSV.

    ``drop_meta``: the Compare (merge-only) table, golden ``<name>_compare.csv``.
    It is not the meta table minus its ``meta_*`` columns: when experiments are
    combined, the meta table shows every dataset's own values for each listed
    gene (and its lfcSE), Compare only the values that passed the cutoffs.
    """
    path = GOLDEN_DIR / f"{name}{'_compare' if drop_meta else ''}.csv"
    if REGEN:
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False, float_format="%.17g")
        return
    assert path.exists(), f"golden missing: {path} (run with CMG_REGEN_META_GOLDEN=1)"
    expected = pd.read_csv(path, keep_default_na=True)
    actual = pd.read_csv(io.StringIO(df.to_csv(index=False, float_format="%.17g")))
    if not drop_meta:
        # P4 added columns; every pre-P4 column must keep its position order and values
        from services.meta_analysis_service import P4_META_COLUMNS
        extra = [c for c in actual.columns if c not in expected.columns]
        assert set(extra) <= P4_META_COLUMNS, extra
        actual = actual[[c for c in actual.columns if c in expected.columns]]
    assert list(actual.columns) == list(expected.columns)
    assert len(actual) == len(expected)
    for col in expected.columns:
        a, e = actual[col], expected[col]
        if pd.api.types.is_numeric_dtype(e) and pd.api.types.is_numeric_dtype(a):
            np.testing.assert_allclose(a.to_numpy(float), e.to_numpy(float),
                                       rtol=1e-12, atol=0, equal_nan=True, err_msg=col)
        else:
            assert a.fillna("").astype(str).tolist() == e.fillna("").astype(str).tolist(), col
