"""Result linking (roadmap P5): within-experiment and across-experiment results
on one gene axis.

Layers are the results to line up, one row per gene:

* ``meta``   — a gene-level meta-analysis table (Meta-analysis: Genes sheet,
  ``meta genes`` output). Fields: ``fdr`` (Stouffer FDR, Fisher for older
  tables), ``effect`` (pooled log2FC, else mean), ``dir`` (up/down),
  ``concordant`` (True/False), ``k`` (experiments).
* ``within`` — a Multi-Group result of one experiment (LRT, time-series or
  co-expression module). Fields: ``padj`` (changes somewhere in the experiment),
  ``pvalue`` / ``r2`` (maSigPro-style results without padj), ``module``
  (cluster / module label), ``found`` (True for every gene the result lists —
  time-series / module results usually list only the selected genes).
* ``de``     — a DE result. Fields: ``log2fc``, ``padj``, ``dir``.

Columns are named ``<label>.<field>``. A condition such as
``meta.dir == "down" and meta.fdr < 0.05 and ts.module == "3"`` selects genes
(:func:`evaluate_condition`; ``AND``/``OR``/``NOT`` also accepted).

Genes are matched by gene_id (Ensembl, version suffix ignored) when the layers
share IDs, otherwise by symbol (case-insensitive). When layers come from
different species, non-human layers are mapped to human orthologs first (as
meta-analysis does).

Qt-free: shared by the GUI, CLI and MCP.
"""
from __future__ import annotations

import ast
import dataclasses
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from models.data_models import Dataset, DatasetType

LAYER_FIELDS = {
    "meta": ("fdr", "effect", "dir", "concordant", "k"),
    "within": ("padj", "pvalue", "r2", "module", "found"),
    "de": ("log2fc", "padj", "dir"),
}
MODULE_COLUMNS = ("cluster_id", "cluster", "module", "module_id", "modulecolor",
                  "module_color", "modulelabel")
_PADJ_COLUMNS = ("padj", "adj_pvalue", "p_adj", "fdr", "qvalue", "q_value")
_PVALUE_COLUMNS = ("pvalue", "p_value", "p.value", "pval")
_R2_COLUMNS = ("r_squared", "rsquared", "r.squared")
_ENSEMBL_GENE = r"^ENS[A-Z]*G\d{6,}"
_SYMBOL_COLUMNS = ("symbol", "gene_symbol", "gene_name", "Symbol", "gene")
_LABEL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class LinkError(Exception):
    """Inputs that cannot be linked (message is shown to the user)."""


@dataclass
class Layer:
    label: str
    kind: str                      # meta | within | de
    source: str                    # dataset / sheet name
    table: pd.DataFrame            # key, symbol, gene_id, <fields>
    organism: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def fields(self) -> List[str]:
        return [f for f in LAYER_FIELDS[self.kind] if f in self.table.columns]


@dataclass
class LinkResult:
    table: pd.DataFrame            # symbol, gene_id, <label>.<field> ...
    layers: List[Dict[str, Any]]
    n_universe: int
    where: Optional[str]
    notices: List[str]
    recipe: Dict[str, Any]

    @property
    def n_selected(self) -> int:
        return int(len(self.table))

    def to_dataset(self, name: Optional[str] = None) -> Dataset:
        return Dataset(
            name=name or default_title(self),
            dataset_type=DatasetType.UNKNOWN,
            dataframe=self.table,
            metadata={"link_recipe": dict(self.recipe), "linked_layers": list(self.layers)},
        )


def default_title(result: LinkResult) -> str:
    labels = ", ".join(layer["label"] for layer in result.layers)
    return f"Linked: {labels} ({result.n_selected} genes)"


# ─────────────────────────────────────────────────────────────── layers

def safe_label(text: str, taken: Sequence[str] = ()) -> str:
    """A label usable in conditions: letters, digits, underscore."""
    base = re.sub(r"[^A-Za-z0-9_]+", "_", str(text or "")).strip("_") or "layer"
    if base[0].isdigit():
        base = f"L{base}"
    base = base[:24]
    label, i = base, 2
    while label in taken:
        label, i = f"{base}_{i}", i + 1
    return label


def _first(columns, candidates) -> Optional[str]:
    lower = {str(c).lower(): c for c in columns}
    for c in candidates:
        if c in columns:
            return c
        if c.lower() in lower:
            return lower[c.lower()]
    return None


def module_column(df: Optional[pd.DataFrame]) -> Optional[str]:
    """The module / cluster label column of a Multi-Group result, if any."""
    if df is None:
        return None
    return _first(list(df.columns), MODULE_COLUMNS)


def layer_kind(dataset: Dataset) -> Optional[str]:
    df = dataset.dataframe
    if df is None:
        return None
    from utils.dataset_detection import is_meta_table
    if is_meta_table(df.columns) and "symbol" in df.columns:
        return "meta"
    if dataset.dataset_type == DatasetType.MULTI_GROUP:
        return "within"
    if dataset.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
        return "de"
    return None


def available_fields(dataset: Dataset) -> List[str]:
    """Fields the layer will have (for building conditions before linking)."""
    kind = layer_kind(dataset)
    if kind is None:
        return []
    cols = list(dataset.dataframe.columns)
    if kind == "within":
        padj = _first(cols, _PADJ_COLUMNS)
        return ((["padj"] if padj else [])
                + (["pvalue"] if not padj and _first(cols, _PVALUE_COLUMNS) else [])
                + (["r2"] if _first(cols, _R2_COLUMNS) else [])
                + (["module"] if module_column(dataset.dataframe) else [])
                + ["found"])
    if kind == "meta":
        out = ["fdr", "effect", "dir"]
        if "meta_direction" in cols:
            out.append("concordant")
        if "meta_n_experiments" in cols or "meta_found_in" in cols:
            out.append("k")
        return out
    return list(LAYER_FIELDS["de"])


def is_time_series(dataset: Dataset) -> bool:
    """maSigPro-style result (an R² column) — its clusters are temporal patterns."""
    return _first(list(dataset.dataframe.columns), _R2_COLUMNS) is not None


def default_label(dataset: Dataset, taken: Sequence[str] = ()) -> str:
    """Short editable default: meta / ts / mod / within / de (+ _2, _3 ...)."""
    kind = layer_kind(dataset)
    base = {"meta": "meta", "de": "de"}.get(kind or "", "within")
    if kind == "within" and is_time_series(dataset):
        base = "ts"
    elif kind == "within" and module_column(dataset.dataframe):
        base = "mod"
    return safe_label(base, taken)


def _organism(dataset: Dataset, kind: str) -> Optional[str]:
    from utils.ortholog_mapper import OrthologMapper
    meta = dataset.metadata or {}
    if kind == "meta":
        recipe = meta.get("meta_recipe") or {}
        if recipe.get("cross_species"):
            return "human"
    return OrthologMapper.detect_organism(dataset.dataframe, meta)


def _num(df: pd.DataFrame, col: Optional[str]) -> pd.Series:
    if not col or col not in df.columns:
        return pd.Series(np.nan, index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce")


def _sign(values: pd.Series) -> pd.Series:
    out = pd.Series(None, index=values.index, dtype=object)
    out[values > 0] = "up"
    out[values < 0] = "down"
    return out


def make_layer(dataset: Dataset, label: Optional[str] = None,
               taken: Sequence[str] = (), organism: Optional[str] = None) -> Layer:
    """Normalize one result into a layer (raises LinkError if it cannot be linked)."""
    kind = layer_kind(dataset)
    if kind is None:
        raise LinkError(
            f"'{dataset.name}' cannot be linked: use a Meta-analysis: Genes result, a "
            "Multi-Group (LRT / time-series / module) result, or a DE result.")
    label = label.strip() if label else default_label(dataset, taken)
    if not _LABEL_RE.match(label):
        raise LinkError(f"Layer label '{label}' must start with a letter and use only "
                        "letters, digits and underscores.")
    if label in taken:
        raise LinkError(f"Layer label '{label}' is used twice.")
    df = dataset.dataframe
    sym_col = _first(list(df.columns), _SYMBOL_COLUMNS)
    out = pd.DataFrame(index=df.index)
    out["symbol"] = _clean_text(df[sym_col]) if sym_col else ""
    out["gene_id"] = _clean_text(df["gene_id"]) if "gene_id" in df.columns else ""
    notes: List[str] = []
    if kind == "meta":
        from services.meta_analysis_service import primary_fdr_column
        fdr_col = primary_fdr_column(df.columns)
        out["fdr"] = _num(df, fdr_col)
        eff_col = next((c for c in ("meta_effect_log2fc", "meta_log2fc_mean") if c in df.columns), None)
        effect = _num(df, eff_col)
        # pooled RE estimate is missing where SE was missing: fall back to the mean
        if eff_col == "meta_effect_log2fc" and "meta_log2fc_mean" in df.columns:
            effect = effect.fillna(_num(df, "meta_log2fc_mean"))
        out["effect"] = effect
        out["dir"] = _sign(effect)
        if "meta_direction" in df.columns:
            d = df["meta_direction"].astype(str)
            out["concordant"] = d.map({"concordant": True, "discordant": False})
        if "meta_n_experiments" in df.columns:
            out["k"] = _num(df, "meta_n_experiments").round().astype("Int64")
        elif "meta_found_in" in df.columns:
            out["k"] = pd.to_numeric(df["meta_found_in"].astype(str).str.split("/").str[0],
                                     errors="coerce").round().astype("Int64")
        notes.append(f"fdr = {fdr_col}")
    elif kind == "within":
        cols = list(df.columns)
        padj_col = _first(cols, _PADJ_COLUMNS)
        p_col = None if padj_col else _first(cols, _PVALUE_COLUMNS)
        r2_col = _first(cols, _R2_COLUMNS)
        mod_col = module_column(df)
        if padj_col:
            out["padj"] = _num(df, padj_col)
        if p_col:
            out["pvalue"] = _num(df, p_col)
        if r2_col:
            out["r2"] = _num(df, r2_col)
        if mod_col:
            out["module"] = df[mod_col].map(_module_label)
        if not (padj_col or p_col or mod_col):
            raise LinkError(f"'{dataset.name}' has no padj / p-value or module column.")
        out["found"] = True
    else:
        lfc_col = _first(list(df.columns), ("log2fc", "log2FC", "log2FoldChange"))
        padj_col = _first(list(df.columns), _PADJ_COLUMNS)
        out["log2fc"] = _num(df, lfc_col)
        out["padj"] = _num(df, padj_col)
        out["dir"] = _sign(out["log2fc"])
    out = out[(out["symbol"].str.len() > 0) | (out["gene_id"].str.len() > 0)]
    return Layer(label=label, kind=kind, source=dataset.name, table=out.reset_index(drop=True),
                 organism=organism or _organism(dataset, kind), notes=notes)


def _clean_text(values: pd.Series) -> pd.Series:
    text = values.astype(str).str.strip()
    return text.mask(text.isin(("nan", "None", "<NA>", "NaN")), "")


def _id_key(gene_id: pd.Series) -> pd.Series:
    """Upper-case; Ensembl version suffix dropped (ENSG0001.12 -> ENSG0001)."""
    return gene_id.str.upper().str.replace(r"^(ENS[A-Z]*\d+)\.\d+$", r"\1", regex=True)


def choose_key(tables: Sequence[pd.DataFrame]) -> str:
    """'gene_id' when every layer has Ensembl gene IDs (or the same other IDs,
    overlapping), else 'symbol'. Selected-gene lists (time-series, modules) can
    share few genes with other results, so Ensembl IDs are trusted by type."""
    id_sets, ensembl = [], []
    for t in tables:
        ids = t["gene_id"][t["gene_id"].str.len() > 0]
        if len(t) == 0 or len(ids) < 0.9 * len(t):
            return "symbol"
        ensembl.append(ids.str.match(_ENSEMBL_GENE).mean() >= 0.9)
        id_sets.append(set(_id_key(ids)))
    if all(ensembl):
        return "gene_id"
    if any(ensembl):
        return "symbol"
    for other in id_sets[1:]:
        shared = len(id_sets[0] & other)
        if shared < 0.3 * min(len(id_sets[0]), len(other)):
            return "symbol"
    return "gene_id"


def _module_label(value) -> Optional[str]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


# ─────────────────────────────────────────────────────────────── linking

class LinkService:
    def __init__(self, logger: Optional[logging.Logger] = None, ortholog_mapper=None):
        self.logger = logger or logging.getLogger(__name__)
        self._mapper = ortholog_mapper

    def _ortholog(self):
        if self._mapper is None:
            from utils.ortholog_mapper import OrthologMapper
            self._mapper = OrthologMapper()
        return self._mapper

    def _harmonize(self, layers: List[Layer]) -> List[str]:
        """Map non-human layers to human when layers come from different species."""
        species = {lay.organism for lay in layers if lay.organism}
        if len(species) <= 1:
            unknown = [lay.label for lay in layers if not lay.organism]
            return ([f"Species unknown for {', '.join(unknown)}: matched by symbol as-is."]
                    if unknown and len(layers) > 1 else [])
        mapper = self._ortholog()
        if not mapper.available():
            raise LinkError("Layers come from different species, but the ortholog table "
                            "is missing (scripts/build_ortholog_table.py).")
        notes = []
        for lay in layers:
            if not lay.organism or lay.organism == "human":
                if not lay.organism:
                    notes.append(f"{lay.label}: species unknown, not remapped.")
                continue
            # rows that already carry human Ensembl IDs (e.g. a meta table of
            # human + mouse inputs) are kept as they are
            human = lay.table["gene_id"].str.match(r"^ENSG\d{6,}")
            mapped, stat = mapper.map_to_human(lay.table[~human], lay.organism)
            kept = f"; {int(human.sum()):,} human rows kept" if human.any() else ""
            notes.append(f"{lay.label}: {lay.organism} → human, {stat['mapped']:,}/"
                         f"{stat['n_in']:,} genes mapped ({stat['unmapped']:,} unmapped{kept}).")
            lay.table = pd.concat([lay.table[human], mapped], ignore_index=True)
            lay.organism = "human"
        return notes

    def link(self, layers: Sequence[Layer], where: Optional[str] = None,
             common_only: bool = False, genes: Optional[Sequence[str]] = None) -> LinkResult:
        layers = list(layers)
        if not layers:
            raise LinkError("Select at least one result to link.")
        labels = [lay.label for lay in layers]
        if len(set(labels)) != len(labels):
            raise LinkError("Layer labels must be unique.")
        notices = self._harmonize(layers)

        key = choose_key([lay.table for lay in layers])
        notices.append("Genes matched by gene_id." if key == "gene_id" else
                       "Genes matched by symbol (gene IDs differ between layers).")
        merged: Optional[pd.DataFrame] = None
        dup_notes = []
        for lay in layers:
            t = lay.table.copy()
            if key == "gene_id":
                t["key"] = _id_key(t["gene_id"])
            else:
                t["key"] = t["symbol"].where(t["symbol"].str.len() > 0, t["gene_id"]).str.upper()
            t = t[t["key"].str.len() > 0]
            n_before = len(t)
            t = t.drop_duplicates("key", keep="first")
            if len(t) < n_before:
                dup_notes.append(f"{lay.label}: {n_before - len(t):,} duplicate "
                                 f"{'IDs' if key == 'gene_id' else 'symbols'} (first row kept)")
            cols = {f: f"{lay.label}.{f}" for f in lay.fields()}
            part = t[["key", "symbol", "gene_id"] + list(cols)].rename(columns=cols)
            part = part.rename(columns={"symbol": f"_sym_{lay.label}",
                                        "gene_id": f"_gid_{lay.label}"})
            part[f"_in_{lay.label}"] = True
            if merged is None:
                merged = part
            else:
                merged = merged.merge(part, on="key", how="inner" if common_only else "outer")
        notices.extend(dup_notes)

        sym_cols = [f"_sym_{label}" for label in labels]
        gid_cols = [f"_gid_{label}" for label in labels]
        merged.insert(0, "symbol", _first_present(merged, sym_cols))
        merged.insert(1, "gene_id", _first_present(merged, gid_cols))
        merged["n_layers"] = merged[[f"_in_{label}" for label in labels]].notna().sum(axis=1)
        merged = merged.drop(columns=sym_cols + gid_cols + [f"_in_{label}" for label in labels])
        if genes:
            wanted = {str(g).strip().upper() for g in genes if str(g).strip()}
            merged = merged[merged["symbol"].fillna("").str.upper().isin(wanted)
                            | merged["gene_id"].fillna("").str.upper().isin(wanted)]
        order = merged["symbol"].str.upper().where(merged["symbol"].str.len() > 0, "~" + merged["key"])
        merged = (merged.assign(_order=order).sort_values(["_order", "key"], kind="mergesort")
                  .drop(columns=["_order", "key"]))
        merged = merged.reset_index(drop=True)
        n_universe = len(merged)

        if where and where.strip():
            mask = evaluate_condition(merged, where)
            merged = merged[mask].reset_index(drop=True)

        layer_info = [{"label": lay.label, "kind": lay.kind, "source": lay.source,
                       "organism": lay.organism, "genes": int(len(lay.table)),
                       "fields": lay.fields(), "notes": list(lay.notes)} for lay in layers]
        recipe = {"layers": [{"label": lay.label, "source": lay.source} for lay in layers],
                  "key": key, "where": where or "", "common_only": bool(common_only),
                  "genes": list(genes) if genes else None}
        return LinkResult(table=merged, layers=layer_info, n_universe=n_universe,
                          where=where or None, notices=notices, recipe=recipe)


def _first_present(df: pd.DataFrame, cols: Sequence[str]) -> pd.Series:
    out = df[cols[0]].replace("", np.nan)
    for c in cols[1:]:
        out = out.fillna(df[c].replace("", np.nan))
    return out.fillna("")


def link_datasets(datasets: Sequence[Dataset], labels: Optional[Sequence[Optional[str]]] = None,
                  where: Optional[str] = None, common_only: bool = False,
                  genes: Optional[Sequence[str]] = None,
                  logger: Optional[logging.Logger] = None) -> LinkResult:
    """Convenience: datasets → layers → link."""
    labels = list(labels or [None] * len(datasets))
    layers: List[Layer] = []
    for ds, label in zip(datasets, labels):
        layers.append(make_layer(ds, label, taken=[lay.label for lay in layers]))
    return LinkService(logger).link(layers, where=where, common_only=common_only, genes=genes)


# ─────────────────────────────────────────────────────────────── conditions

_KEYWORDS = {"AND": "and", "OR": "or", "NOT": "not", "TRUE": "True", "FALSE": "False",
             "IN": "in"}


def _normalize_keywords(expr: str) -> str:
    """AND/OR/NOT (any case) → Python keywords, outside quoted strings."""
    parts = re.split(r"""("[^"]*"|'[^']*')""", expr)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\b(and|or|not|true|false|in)\b",
                          lambda m: _KEYWORDS[m.group(1).upper()], parts[i], flags=re.I)
    return "".join(parts)


def condition_columns(df: pd.DataFrame) -> List[str]:
    return [c for c in df.columns if "." in str(c)]


def evaluate_condition(df: pd.DataFrame, expr: str) -> pd.Series:
    """Boolean mask for a condition over ``<label>.<field>`` columns.

    Supports ``and``/``or``/``not`` (also upper case), comparisons (``== != < <= > >=``,
    chained), ``in`` / ``not in`` with a list, string / number / True / False
    constants, ``is None`` / ``is not None`` (missing / present). A comparison
    with a missing value is False. Anything else (calls, arithmetic) is refused.
    """
    try:
        tree = ast.parse(_normalize_keywords(expr), mode="eval")
    except SyntaxError as exc:
        raise LinkError(f"Condition is not valid: {exc.msg} (near column {exc.offset}).") from None
    evaluator = _Evaluator(df)
    return evaluator._bool(evaluator.visit(tree.body))


class _Evaluator:
    def __init__(self, df: pd.DataFrame):
        self.df = df

    def visit(self, node) -> Any:
        method = getattr(self, f"visit_{type(node).__name__}", None)
        if method is None:
            raise LinkError(f"Not allowed in a condition: {type(node).__name__}.")
        return method(node)

    # operands
    def visit_Attribute(self, node):
        if not isinstance(node.value, ast.Name):
            raise LinkError("Use columns as label.field, e.g. meta.fdr.")
        col = f"{node.value.id}.{node.attr}"
        if col not in self.df.columns:
            avail = ", ".join(condition_columns(self.df)) or "(none)"
            raise LinkError(f"Unknown column '{col}'. Available: {avail}")
        return self.df[col]

    def visit_Name(self, node):
        if node.id in ("symbol", "gene_id", "n_layers"):
            return self.df[node.id]
        raise LinkError(f"Unknown name '{node.id}'. Use label.field (e.g. meta.fdr), "
                        "or symbol / gene_id / n_layers.")

    def visit_Constant(self, node):
        return node.value

    def visit_List(self, node):
        return [self.visit(e) for e in node.elts]

    visit_Tuple = visit_List

    def visit_UnaryOp(self, node):
        if isinstance(node.op, ast.Not):
            return ~self._bool(self.visit(node.operand))
        if isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
            return -node.operand.value
        raise LinkError("Only 'not' and negative numbers are allowed as unary operators.")

    def visit_BoolOp(self, node):
        values = [self._bool(self.visit(v)) for v in node.values]
        out = values[0]
        for v in values[1:]:
            out = (out & v) if isinstance(node.op, ast.And) else (out | v)
        return out

    def visit_Compare(self, node):
        left = self.visit(node.left)
        result = None
        for op, comp in zip(node.ops, node.comparators):
            right = self.visit(comp)
            part = self._compare(left, op, right)
            result = part if result is None else (result & part)
            left = right
        return result

    # helpers
    def _bool(self, value) -> pd.Series:
        """A True/False column (comparison result, or a flag such as meta.concordant)."""
        if isinstance(value, pd.Series):
            if pd.api.types.is_bool_dtype(value):
                return value.fillna(False).astype(bool)
            present = value.dropna()
            if pd.api.types.is_object_dtype(value) and all(
                    isinstance(v, (bool, np.bool_)) for v in present):
                return value.map(lambda v: bool(v) if isinstance(v, (bool, np.bool_)) else False)
        raise LinkError("Each part of the condition must compare a column, e.g. meta.fdr < 0.05 "
                        "(only True/False columns such as meta.concordant stand alone).")

    @staticmethod
    def _coerce(series: pd.Series, value):
        """Module / direction columns hold text: compare numbers as text there."""
        if (not pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
                and isinstance(value, (int, float)) and not isinstance(value, bool)):
            return str(int(value)) if float(value).is_integer() else str(value)
        return value

    def _compare(self, left, op, right) -> pd.Series:
        if isinstance(op, (ast.Is, ast.IsNot)):
            if right is not None or not isinstance(left, pd.Series):
                raise LinkError("Use 'is None' / 'is not None' to test for missing values.")
            return left.isna() if isinstance(op, ast.Is) else left.notna()
        if isinstance(op, (ast.In, ast.NotIn)):
            if not isinstance(left, pd.Series) or not isinstance(right, list):
                raise LinkError("Use 'label.field in [\"a\", \"b\"]'.")
            values = [self._coerce(left, v) for v in right]
            hit = left.isin(values) & left.notna()
            return hit if isinstance(op, ast.In) else (~left.isin(values) & left.notna())
        if not isinstance(left, pd.Series) and isinstance(right, pd.Series):
            flipped = {ast.Lt: ast.Gt, ast.LtE: ast.GtE, ast.Gt: ast.Lt, ast.GtE: ast.LtE,
                       ast.Eq: ast.Eq, ast.NotEq: ast.NotEq}
            return self._compare(right, flipped[type(op)](), left)
        if not isinstance(left, pd.Series):
            raise LinkError("Each comparison needs a column, e.g. meta.fdr < 0.05.")
        right = self._coerce(left, right) if not isinstance(right, pd.Series) else right
        present = left.notna() & (right.notna() if isinstance(right, pd.Series) else right is not None)
        if isinstance(op, ast.Eq):
            res = left == right
        elif isinstance(op, ast.NotEq):
            res = left != right
        else:
            if isinstance(right, str) or not pd.api.types.is_numeric_dtype(left):
                raise LinkError("<, <=, >, >= need numbers (e.g. meta.fdr < 0.05).")
            res = {ast.Lt: left < right, ast.LtE: left <= right,
                   ast.Gt: left > right, ast.GtE: left >= right}[type(op)]
        return (res & present).fillna(False).astype(bool)


def summary_payload(result: LinkResult, include_genes: bool = False,
                    include_table: bool = False, table_limit: int = 50,
                    top_n: int = 50) -> Dict[str, Any]:
    """JSON-safe summary for CLI / MCP: counts always, names / rows on request."""
    out: Dict[str, Any] = {
        "layers": result.layers,
        "n_universe": result.n_universe,
        "n_selected": result.n_selected,
        "where": result.where,
        "columns": [str(c) for c in result.table.columns],
        "notices": list(result.notices),
        "recipe": dict(result.recipe),
    }
    counts = {}
    for col in result.table.columns:
        if str(col).endswith(".module"):
            counts[col] = {str(k): int(v) for k, v in
                           result.table[col].value_counts().sort_index().items()}
    if counts:
        out["module_counts"] = counts
    if include_genes:
        out["genes"] = result.table["symbol"].astype(str).head(max(0, int(top_n))).tolist()
    if include_table:
        from services.meta_analysis_service import json_records
        out["table"] = json_records(result.table.head(max(0, int(table_limit))))
    return out
