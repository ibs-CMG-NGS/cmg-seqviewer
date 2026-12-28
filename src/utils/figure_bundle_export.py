"""Export a reproducible figure bundle for downstream figure-atlas workflows."""
from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd

import logging

logger = logging.getLogger(__name__)


def _save_figure_formats(fig, stem: Path) -> list[str]:
    """PNG(필수) + PDF/SVG(best-effort)로 저장. 저장된 확장자 목록 반환.

    frozen(PyInstaller) 빌드에 특정 matplotlib 백엔드가 누락돼도 번들 export 전체가
    실패하지 않도록 포맷별로 개별 저장한다. PNG 실패는 치명적이라 예외를 그대로 올린다.
    """
    stem = Path(stem)
    fig.savefig(stem.with_suffix(".png"), dpi=300, bbox_inches="tight")  # 필수
    saved = ["png"]
    for ext in ("pdf", "svg"):
        try:
            fig.savefig(stem.with_suffix(f".{ext}"), bbox_inches="tight")
            saved.append(ext)
        except Exception as e:  # noqa: BLE001 — 백엔드 누락 등은 건너뛴다
            logger.warning("Bundle: could not write %s (%s); skipping that format.",
                           ext, e)
    return saved


def export_figure_bundle(
    context: Mapping[str, Any],
    output_dir: str | Path,
    figure_slug: str,
    figure_title: str,
    plot_type: str,
) -> Path:
    """Create a single-figure export bundle from a plotting context.

    The bundle contains:
    - scripts/figure.py
    - inputs/data.csv
    - outputs/figure.png/pdf/svg
    - metadata/metadata.yaml
    - manifest.json
    """
    bundle_dir = Path(output_dir)
    if bundle_dir.exists() and not bundle_dir.is_dir():
        raise ValueError(f"Output path is not a directory: {bundle_dir}")

    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "inputs").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "outputs").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "metadata").mkdir(parents=True, exist_ok=True)

    fig = context.get("figure")
    if fig is None:
        raise ValueError("Bundle context must include a matplotlib Figure instance")

    dataframe = context.get("dataframe")
    if dataframe is None:
        dataframe = pd.DataFrame({"value": [0]})
    elif not isinstance(dataframe, pd.DataFrame):
        dataframe = pd.DataFrame(dataframe)

    plot_params = context.get("plot_params") or {}
    dataset_name = context.get("dataset_name") or "unknown"
    source_stem = context.get("source_stem") or figure_slug or "figure"
    notes = context.get("notes") or ""

    data_path = bundle_dir / "inputs" / "data.csv"
    dataframe.to_csv(data_path, index=False)

    optional_stats = context.get("statistics")
    if optional_stats is not None:
        if isinstance(optional_stats, pd.DataFrame):
            optional_stats.to_csv(bundle_dir / "inputs" / "statistics.csv", index=False)
        else:
            pd.DataFrame(optional_stats).to_csv(bundle_dir / "inputs" / "statistics.csv", index=False)

    output_stem = bundle_dir / "outputs" / "figure"
    _save_figure_formats(fig, output_stem)
    if source_stem != "figure":
        _save_figure_formats(fig, bundle_dir / "outputs" / source_stem)

    script_path = bundle_dir / "scripts" / "figure.py"
    script_path.write_text(_build_regeneration_script(source_stem, plot_type, plot_params), encoding="utf-8")

    stats_path = bundle_dir / "inputs" / "statistics.csv"
    has_statistics = stats_path.exists()
    saved_outputs = []
    for stem in dict.fromkeys(("figure", source_stem)):
        for ext in ("png", "pdf", "svg"):
            path = bundle_dir / "outputs" / f"{stem}.{ext}"
            if path.exists():
                saved_outputs.append(path.relative_to(bundle_dir).as_posix())
    output_formats = [
        ext for ext in ("png", "pdf", "svg")
        if (bundle_dir / "outputs" / f"{source_stem}.{ext}").exists()
    ]

    metadata_path = bundle_dir / "metadata" / "metadata.yaml"
    metadata_path.write_text(
        _build_metadata_yaml(
            figure_slug=figure_slug,
            figure_number=context.get("figure_number") or "",
            figure_title=figure_title,
            plot_type=plot_type,
            source_stem=source_stem,
            dataset_name=dataset_name,
            plot_params=plot_params,
            notes=notes,
            panel_notes=context.get("panel_notes") or notes,
            output_files=saved_outputs,
            output_formats=output_formats,
            has_statistics=has_statistics,
        ),
        encoding="utf-8",
    )

    manifest = {
        "status": "ok",
        "figure_slug": figure_slug,
        "figure_title": figure_title,
        "plot_type": plot_type,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": [
            data_path.relative_to(bundle_dir).as_posix(),
            *([stats_path.relative_to(bundle_dir).as_posix()] if has_statistics else []),
            script_path.relative_to(bundle_dir).as_posix(),
            metadata_path.relative_to(bundle_dir).as_posix(),
            *saved_outputs,
        ],
    }
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return bundle_dir


def _app_version() -> str:
    try:
        from importlib.metadata import version
        return version("rna-seq-data-analyzer")
    except Exception:
        pass
    try:
        version_file = Path(__file__).resolve().parents[1] / "version.py"
        for line in version_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return "unknown"


FIG_ATLAS_PLOT_TYPES = {
    "padj_histogram": "histogram",
    "tss_distance": "histogram",
    "motif_enrichment": "motif_dotplot",
    "tf_footprint": "threshold_scatter",
    "comparison_dot": "cross_condition_dotplot",
    "chromvar": "volcano",
    "expression_distribution": "violin",
    "go_dot": "go_dot",
    "volcano": "volcano",
    "heatmap": "heatmap",
    "ma": "ma_plot",
    "pca": "pca",
    "go_bar": "go_bar",
    "go_cluster_dot": "go_cluster_dot",
    "count_summary": "count_summary",
    "venn": "venn",
    "multi_group_heatmap": "multi_group_heatmap",
    "meta_volcano": "volcano",
    "gene_expression_bar": "bar_scatter",
    "concordance_summary": "bar_scatter",
    "composition": "stacked_bar",
    "annotation_comparison": "cross_condition_dotplot",
    "expression_dot": "dot_matrix",
    "genomic_distribution": "bar_scatter",
    "concordance_heatmap": "heatmap",
    "quadrant": "group_scatter",
    "integrated_volcano": "threshold_scatter",
    "upset": "upset",
    "go_comparison_dot": "dot_matrix",
}


def _rename_cols(df: pd.DataFrame, mapping: dict) -> pd.DataFrame:
    return df.rename(columns={k: v for k, v in mapping.items() if k in df.columns})


def _gene_bar_long(df: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    gene_col = params.get("gene_col") or next(
        (c for c in ("symbol", "gene_id") if c in df.columns), df.columns[0])
    groups = params.get("sample_groups") or {}
    if groups:
        parts = []
        for group, cols in groups.items():
            value_cols = [c for c in cols if c in df.columns]
            if not value_cols:
                continue
            melted = df.melt(id_vars=[gene_col], value_vars=value_cols,
                              var_name="_col", value_name="value")
            melted["group"] = group
            parts.append(melted[[gene_col, "group", "value"]])
        out = (pd.concat(parts, ignore_index=True) if parts
               else pd.DataFrame(columns=[gene_col, "group", "value"]))
    else:
        value_cols = [c for c in df.columns
                      if c != gene_col and pd.api.types.is_numeric_dtype(df[c])]
        out = df.melt(id_vars=[gene_col], value_vars=value_cols,
                      var_name="group", value_name="value")
    return out.rename(columns={gene_col: "symbol"})


def _composition_long(df: pd.DataFrame) -> pd.DataFrame:
    if "cell_type" not in df.columns:
        return df
    mean_cols = [c for c in df.columns if str(c).startswith("PropMean.")]
    if mean_cols:
        # "part" 라벨(PropMean. 접두사 제거)은 컬럼명 하나당 한 번만 정해지면 되므로,
        # melt 전에 컬럼명 자체를 바꿔둔다 — 행마다 같은 split을 반복하지 않는다.
        rename_map = {c: str(c).split("PropMean.", 1)[1] for c in mean_cols}
        out = df.rename(columns=rename_map).melt(
            id_vars=["cell_type"], value_vars=list(rename_map.values()),
            var_name="part", value_name="count")
    elif "prop_ratio" in df.columns:
        out = (df[["cell_type", "prop_ratio"]]
               .rename(columns={"prop_ratio": "count"})
               .assign(part="PropRatio"))
    else:
        return pd.DataFrame(columns=["category", "part", "count"])
    return out.rename(columns={"cell_type": "category"})[["category", "part", "count"]]


def _annotation_long(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["GO Term"] = out.get("annotation", "")
    out["Condition"] = out.get("dataset", "")
    lfc = pd.to_numeric(out.get("log2fc"), errors="coerce")
    padj = pd.to_numeric(out.get("adj_pvalue"), errors="coerce").clip(lower=1e-300)
    value = np.sign(lfc) * -np.log10(padj)
    out["Signed -log10(FDR)"] = value
    out["Gene Ratio"] = value.abs().clip(upper=10.0) / 10.0
    out["GO ID"] = ""
    out["Direction"] = np.where(lfc >= 0, "UP", "DOWN")
    out["Adjusted P-value"] = padj
    return out


def _go_comparison_long(df: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    names = list(params.get("dataset_names") or [])
    safes = list(params.get("safe_names") or [])
    displays = list(params.get("display_names") or names)
    if not safes:
        safes = [n for n in names]
    if not names:
        safes = sorted({c[:-len("_fe")] for c in df.columns if c.endswith("_fe")})
        names = list(safes)
        displays = list(safes)
    rows = []
    for _, row in df.iterrows():
        for name, safe, display in zip(names, safes, displays):
            fe_col, fdr_col, gc_col = f"{safe}_fe", f"{safe}_fdr", f"{safe}_gene_count"
            if fe_col not in df.columns or fdr_col not in df.columns:
                continue
            rows.append({
                "description": row.get("description", ""),
                "dataset": display,
                "fe": row.get(fe_col),
                "fdr": row.get(fdr_col),
                "gene_count": row.get(gc_col, 0),
            })
    return pd.DataFrame(rows)


def _fig_atlas_payload(context: Mapping[str, Any]):
    """Return (dataframe, fig-atlas plot_type, plot_params) for a bundle context."""
    internal = str(context.get("plot_type") or "").lower()
    df = context.get("dataframe")
    if not isinstance(df, pd.DataFrame):
        df = pd.DataFrame(df)
    params = dict(context.get("plot_params") or {})

    if internal == "padj_histogram":
        x_col = "padj" if "padj" in df.columns else "pvalue"
        return df, "histogram", {
            "x_col": x_col,
            "bins": int(params.get("bin_count") or 50),
        }

    if internal == "tss_distance":
        dist_range = float(params.get("dist_range") or 50_000)
        out = {"x_col": "distance_to_tss", "bin_min": -dist_range, "bin_max": dist_range}
        if params.get("bins"):
            out["bins"] = int(params["bins"])
        return df, "histogram", out

    if internal == "volcano":
        return df, "volcano", {
            "log2fc_threshold": float(params.get("log2fc_threshold") or 1.0),
            "padj_threshold": float(params.get("padj_threshold") or 0.05),
        }

    if internal == "heatmap":
        out = df.copy()
        if "symbol" not in out.columns:
            for candidate in ("gene_name", "gene_id"):
                if candidate in out.columns:
                    out["symbol"] = out[candidate]
                    break
        return out, "heatmap", {"label_col": "symbol"}

    if internal == "ma":
        out = _rename_cols(df, {
            "base_mean": "baseMean", "log2fc": "log2FoldChange",
            "adj_pvalue": "padj",
        })
        return out, "ma_plot", {
            "x_col": "baseMean", "y_col": "log2FoldChange", "sig_col": "padj",
        }

    if internal == "pca":
        p = {}
        for key in ("n_genes", "transform", "scaling", "x_pc", "y_pc",
                    "point_size", "show_labels", "sample_columns",
                    "sample_groups", "group_colors"):
            if key in params:
                p[key] = params[key]
        return df, "pca", p

    if internal in ("go_bar", "go_cluster_dot", "count_summary", "venn",
                    "multi_group_heatmap", "upset"):
        target = FIG_ATLAS_PLOT_TYPES[internal]
        return df, target, {}

    if internal == "meta_volcano":
        x_col = params.get("x_col") or next(
            (c for c in ("meta_effect_log2fc", "meta_log2fc_mean", "meta_log2fe_mean")
             if c in df.columns), "meta_log2fc_mean")
        p_col = params.get("p_col") or next(
            (c for c in ("meta_fdr_stouffer", "meta_pvalue_fisher", "meta_fdr_fisher",
                         "meta_pvalue_stouffer", "meta_pvalue_re")
             if c in df.columns), "meta_pvalue_fisher")
        out = _rename_cols(df, {x_col: "log2FC", p_col: "padj"})
        return out, "volcano", {
            "log2fc_threshold": float(params.get("lfc_threshold") or 1.0),
            "padj_threshold": float(params.get("p_threshold") or 0.05),
        }

    if internal == "gene_expression_bar":
        return _gene_bar_long(df, params), "bar_scatter", {
            "category_col": "symbol", "group_col": "group", "value_col": "value",
        }

    if internal == "concordance_summary":
        if "concordance" not in df.columns:
            return df, "bar_scatter", {}
        counts = df["concordance"].value_counts()
        out = pd.DataFrame({"symbol": counts.index, "value": counts.values})
        out["group"] = "count"
        return out, "bar_scatter", {
            "category_col": "symbol", "group_col": "group", "value_col": "value",
        }

    if internal == "composition":
        return _composition_long(df), "stacked_bar", {
            "x_col": "category", "stack_col": "part", "value_col": "count",
            "percent": True,
        }

    if internal == "annotation_comparison":
        return _annotation_long(df), "cross_condition_dotplot", {
            "term_col": "GO Term", "condition_col": "Condition",
            "value_col": "Signed -log10(FDR)", "size_col": "Gene Ratio",
        }

    if internal == "expression_dot":
        return df, "dot_matrix", {
            "row_col": "gene_name", "col_col": "cell_type",
            "size_col": "pct_expressing", "color_col": "mean_expression",
            "colorbar_label": "mean expression",
        }

    if internal == "genomic_distribution":
        if "annotation" not in df.columns:
            return df, "bar_scatter", {}
        counts = df["annotation"].value_counts()
        out = pd.DataFrame({"category": "all", "part": counts.index,
                            "count": counts.values})
        return out, "stacked_bar", {
            "x_col": "category", "stack_col": "part", "value_col": "count",
            "percent": True,
        }

    if internal == "concordance_heatmap":
        return df, "heatmap", {
            "label_col": "symbol",
            "sample_columns": ["rna_log2fc", "atac_log2fc_mean"],
            "normalization": "none", "colormap": "RdBu_r",
        }

    if internal == "quadrant":
        p = {
            "x_col": "atac_log2fc_mean", "y_col": "rna_log2fc",
            "group_col": "concordance", "fit": False,
        }
        for key in ("x_cutoffs", "y_cutoffs", "group_colors", "group_labels"):
            if key in params:
                p[key] = params[key]
        if "rna_lfc_cutoff" in params or "atac_lfc_cutoff" in params:
            p["y_cutoffs"] = [-abs(float(params.get("rna_lfc_cutoff") or 1.0)),
                              abs(float(params.get("rna_lfc_cutoff") or 1.0))]
            p["x_cutoffs"] = [-abs(float(params.get("atac_lfc_cutoff") or 1.0)),
                              abs(float(params.get("atac_lfc_cutoff") or 1.0))]
        return df, "group_scatter", p

    if internal == "integrated_volcano":
        return df, "threshold_scatter", {
            "x_col": "rna_log2fc", "y_col": "rna_padj", "y_transform": "neg_log10",
            "effect_col": "rna_log2fc", "sig_col": "rna_padj",
            "color_col": "concordance", "size_col": "peak_count",
            "log2fc_threshold": float(params.get("log2fc_threshold") or 1.0),
            "padj_threshold": float(params.get("padj_threshold") or 0.05),
        }

    if internal == "go_comparison_dot":
        out = _go_comparison_long(df, params)
        return out, "dot_matrix", {
            "row_col": "description", "col_col": "dataset",
            "size_col": "gene_count", "color_col": "fe",
            "colorbar_label": "fold enrichment",
        }

    if internal == "go_dot":
        return df, "go_dot", {
            "x_axis": "Gene Ratio",
            "size_mode": "Gene Count",
            "top_n": int(params.get("top_n") or 20),
        }

    if internal == "motif_enrichment":
        out = df.copy()
        if "direction" not in out.columns:
            out["direction"] = "Motifs"
        if "log_pvalue" not in out.columns:
            pv = pd.to_numeric(out.get("motif_pvalue"), errors="coerce").clip(lower=1e-300)
            out["log_pvalue"] = -np.log10(pv)
        qv = pd.to_numeric(out.get("motif_qvalue"), errors="coerce").clip(lower=1e-300)
        out["neg_log10_p"] = -np.log10(qv)
        if "motif_name" not in out.columns:
            out["motif_name"] = out.get("motif_id", "unknown")
        lp = pd.to_numeric(out["log_pvalue"], errors="coerce")
        fc_max = float(lp.max()) if lp.notna().any() else 8.0
        return out, "motif_dotplot", {
            "term_col": "motif_name",
            "class_col": "direction",
            "value_col": "log_pvalue",
            "p_col": "neg_log10_p",
            "fc_min": 0.0,
            "fc_max": fc_max,
            "colorbar_label": "-log10(p)",
        }

    if internal == "tf_footprint":
        return df, "threshold_scatter", {
            "x_col": "cond1_score",
            "y_col": "cond2_score",
            "effect_col": "footprint_change",
            "sig_col": "footprint_pvalue",
            "effect_threshold": float(params.get("min_change") or 0.0),
            "sig_threshold": float(params.get("pval_cutoff") or 0.05),
            "show_identity_line": True,
        }

    if internal == "comparison_dot":
        names = list(params.get("dataset_names") or [])
        if not names:
            names = sorted({c[:-len("_log2FC")] for c in df.columns if c.endswith("_log2FC")} |
                           {c[:-len("_log2fc")] for c in df.columns if c.endswith("_log2fc")})
        rows = []
        for _, row in df.iterrows():
            term = row.get("symbol", row.get("gene_id", "unknown"))
            for name in names:
                log = row.get(f"{name}_log2FC", row.get(f"{name}_log2fc", np.nan))
                padj = row.get(f"{name}_padj", row.get(f"{name}_Padj", np.nan))
                if pd.isna(log) or pd.isna(padj):
                    continue
                value = float(np.sign(log) * -np.log10(max(float(padj), 1e-300)))
                ratio = min(1.0, abs(value) / 10.0)
                rows.append({
                    "GO ID": "",
                    "GO Term": term,
                    "Condition": name,
                    "Direction": "UP" if log >= 0 else "DOWN",
                    "Gene Ratio": ratio,
                    "Adjusted P-value": float(padj),
                    "Signed -log10(FDR)": value,
                })
        out = pd.DataFrame(rows)
        order = list(dict.fromkeys(out["Condition"])) if not out.empty else []
        return out, "cross_condition_dotplot", {
            "term_col": "GO Term",
            "condition_col": "Condition",
            "value_col": "Signed -log10(FDR)",
            "size_col": "Gene Ratio",
            "condition_order": order,
        }

    if internal == "chromvar":
        out = df.rename(columns={
            "chromvar_delta": "log2FC",
            "chromvar_padj": "padj",
        })
        if "gene_id" not in out.columns:
            out["gene_id"] = out.get("chromvar_motif_id", out.get("chromvar_tf_name", "unknown"))
        if "symbol" not in out.columns:
            out["symbol"] = out.get("chromvar_tf_name", out["gene_id"])
        if "base_mean" not in out.columns:
            out["base_mean"] = out.get("chromvar_mean_base", 0.0)
        if "pvalue" not in out.columns:
            out["pvalue"] = out.get("chromvar_pvalue", out["padj"])
        return out, "volcano", {
            "log2fc_threshold": float(params.get("delta_cutoff") or 0.5),
            "padj_threshold": float(params.get("padj_cutoff") or 0.05),
        }

    if internal == "expression_distribution":
        out = df.copy()
        cell_order = list(dict.fromkeys(out["cell_type"].astype(str)))
        params_out = {
            "x_col": "cell_type",
            "y_col": "mean_expression",
            "x_order": cell_order,
        }
        if "condition" in out.columns:
            params_out["hue_col"] = "condition"
            params_out["hue_order"] = list(dict.fromkeys(out["condition"].astype(str)))
        return out, "violin", params_out

    raise ValueError(
        f"No fig-atlas contract mapping for plot_type {internal!r}. "
        "Add a mapping before exporting this figure."
    )


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_yaml_scalar(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_yaml_scalar(v)}" for k, v in value.items()) + "}"
    return _yaml_quote(str(value))


def export_fig_atlas_bundle(
    context: Mapping[str, Any],
    output_dir: str | Path,
    figure_slug: str | None = None,
    figure_title: str | None = None,
) -> Path:
    """Export the fig-atlas handoff shape: inputs/data.csv + metadata/metadata.yaml.

    fig-atlas reads only these two files and draws the panel itself. A
    reference PNG/PDF/SVG set is written under outputs/<source_stem>.* for
    human inspection; scripts/ and duplicate figure.* outputs are omitted.
    """
    bundle_dir = Path(output_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "inputs").mkdir(exist_ok=True)
    (bundle_dir / "outputs").mkdir(exist_ok=True)
    (bundle_dir / "metadata").mkdir(exist_ok=True)

    df, plot_type, plot_params = _fig_atlas_payload(context)
    slug = figure_slug or context.get("figure_slug") or "figure"
    title = figure_title or context.get("figure_title") or slug
    source_stem = context.get("source_stem") or slug
    dataset_name = context.get("dataset_name") or "unknown"
    panel_notes = context.get("panel_notes") or context.get("notes") or ""
    claim_boundary = context.get("claim_boundary") or (
        "Panel generated by cmg-seqviewer from the loaded data. "
        "It describes the plotted measurements and does not establish causality "
        "or statistical significance unless a test table is supplied."
    )

    data_path = bundle_dir / "inputs" / "data.csv"
    df.to_csv(data_path, index=False)

    stats_path = bundle_dir / "inputs" / "statistics.csv"
    has_statistics = False
    if context.get("statistics") is not None:
        stats = context["statistics"]
        if not isinstance(stats, pd.DataFrame):
            stats = pd.DataFrame(stats)
        stats.to_csv(stats_path, index=False)
        has_statistics = True

    fig = context.get("figure")
    saved_formats = []
    if fig is not None:
        saved_formats = _save_figure_formats(fig, bundle_dir / "outputs" / source_stem)

    metadata_path = bundle_dir / "metadata" / "metadata.yaml"
    lines = [
        "figure_id: " + _yaml_quote(slug),
        "figure_number: \"\"",
        "figure_title: " + _yaml_quote(title),
        "figure_slug: " + _yaml_quote(slug),
        "plot_type: " + _yaml_quote(plot_type),
        "plot_params:",
    ]
    for key, value in plot_params.items():
        lines.append(f"  {key}: {_yaml_scalar(value)}")
    lines += [
        "panel_notes: " + _yaml_quote(panel_notes),
        "claim_boundary: " + _yaml_quote(claim_boundary),
        "source_stem: " + _yaml_quote(source_stem),
        "dataset_name: " + _yaml_quote(dataset_name),
        "created_at: " + _yaml_quote(datetime.now(timezone.utc).isoformat()),
        "app_version: " + _yaml_quote(_app_version()),
        "environment:",
        "  python: " + _yaml_quote(platform.python_version()),
        "  matplotlib: " + _yaml_quote(matplotlib.__version__),
        "  platform: " + _yaml_quote(platform.platform()),
        "input_files:",
        "  - inputs/data.csv",
    ]
    if has_statistics:
        lines.append("  - inputs/statistics.csv")
    lines.append("output_files:")
    for fmt in saved_formats:
        lines.append(f"  - outputs/{source_stem}.{fmt}")
    lines.append("output_formats: " + _yaml_scalar(saved_formats))
    lines.append("statistics_tables:" + ("" if has_statistics else " []"))
    if has_statistics:
        lines.append("  - inputs/statistics.csv")
    metadata_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    manifest = {
        "status": "ok",
        "figure_slug": slug,
        "figure_title": title,
        "plot_type": plot_type,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": [
            data_path.relative_to(bundle_dir).as_posix(),
            *([stats_path.relative_to(bundle_dir).as_posix()] if has_statistics else []),
            metadata_path.relative_to(bundle_dir).as_posix(),
            *[f"outputs/{source_stem}.{fmt}" for fmt in saved_formats],
        ],
    }
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return bundle_dir


def _build_metadata_yaml(
    *,
    figure_slug: str,
    figure_number: str,
    figure_title: str,
    plot_type: str,
    source_stem: str,
    dataset_name: str,
    plot_params: Mapping[str, Any],
    notes: str,
    panel_notes: str,
    output_files: list[str],
    output_formats: list[str],
    has_statistics: bool,
) -> str:
    now = datetime.now(timezone.utc).isoformat()
    app_version = _app_version()
    lines = [
        "figure_id: " + figure_slug,
        "figure_number: " + _yaml_quote(figure_number or ""),
        "figure_title: " + _yaml_quote(figure_title),
        "figure_slug: " + _yaml_quote(figure_slug),
        "plot_type: " + _yaml_quote(plot_type),
        "source_stem: " + _yaml_quote(source_stem),
        "dataset_name: " + _yaml_quote(dataset_name),
        "claim_boundary: " + _yaml_quote(notes or "No claim boundary provided"),
        "panel_notes: " + _yaml_quote(panel_notes or notes or ""),
        "created_at: " + _yaml_quote(now),
        "app_version: " + _yaml_quote(app_version),
        "environment:",
        "  python: " + _yaml_quote(platform.python_version()),
        "  platform: " + _yaml_quote(platform.platform()),
    ]
    if output_formats:
        lines.append("output_formats:")
        for fmt in output_formats:
            lines.append("  - " + _yaml_quote(fmt))
    else:
        lines.append("output_formats: []")
    lines += [
        "input_files:",
        "  - inputs/data.csv",
    ]
    if has_statistics:
        lines.append("  - inputs/statistics.csv")
    lines.append("output_files:")
    for path in output_files:
        lines.append("  - " + _yaml_quote(path))
    if has_statistics:
        lines.append("statistics_tables:")
        lines.append("  - inputs/statistics.csv")
    else:
        lines.append("statistics_tables: []")
    lines.append("plot_params:")
    for key, value in plot_params.items():
        lines.append(f"  {key}: {_yaml_quote(str(value))}")
    return "\n".join(lines) + "\n"


def _build_regeneration_script(source_stem: str, plot_type: str, plot_params: Mapping[str, Any]) -> str:
    params_repr = repr(dict(plot_params))
    
    if plot_type.lower() == "volcano":
        return _build_volcano_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "padj_histogram":
        return _build_padj_histogram_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "heatmap":
        return _build_heatmap_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "go_dot":
        return _build_go_dot_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "motif_enrichment":
        return _build_motif_enrichment_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "go_bar":
        return _build_go_bar_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "ma":
        return _build_ma_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "tf_footprint":
        return _build_tf_footprint_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "chromvar":
        return _build_chromvar_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "pca":
        return _build_pca_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "genomic_distribution":
        return _build_genomic_distribution_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "tss_distance":
        return _build_tss_distance_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "gene_expression_bar":
        return _build_gene_expression_bar_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "composition":
        return _build_composition_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "expression_dot":
        return _build_expression_dot_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "comparison_dot":
        return _build_comparison_dot_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "expression_distribution":
        return _build_expression_distribution_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "go_comparison_dot":
        return _build_go_comparison_dot_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "quadrant":
        return _build_quadrant_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "concordance_heatmap":
        return _build_concordance_heatmap_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "concordance_summary":
        return _build_concordance_summary_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "integrated_volcano":
        return _build_integrated_volcano_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "meta_volcano":
        return _build_meta_volcano_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "meta_forest":
        return _build_meta_forest_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "da_deg_association":
        return _build_da_deg_association_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "tf_activity":
        return _build_tf_activity_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "count_summary":
        return _build_count_summary_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "annotation_comparison":
        return _build_annotation_comparison_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "venn":
        return _build_venn_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "upset":
        return _build_upset_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "go_cluster_dot":
        return _build_go_cluster_dot_plot_script(source_stem, params_repr)
    elif plot_type.lower() == "multi_group_heatmap":
        return _build_multi_group_heatmap_plot_script(source_stem, params_repr)
    else:
        # Generic fallback for other plot types
        return _build_generic_plot_script(source_stem, plot_type, params_repr)


def _render_source(module_name: str, *func_names: str) -> str | None:
    """src/plots/{module}.py 의 렌더 함수 소스를 번들 스크립트에 inline 하기 위해 추출.

    dev/소스 실행에선 inspect.getsource, 실패(frozen 등) 시 모듈 파일을 직접 읽어 반환.
    둘 다 실패하면 None (호출부가 generic 스크립트로 폴백).
    """
    import importlib
    import inspect
    try:
        mod = importlib.import_module(f"plots.{module_name}")
    except Exception:
        return None
    try:
        return "\n\n".join(inspect.getsource(getattr(mod, n)) for n in func_names)
    except (OSError, TypeError):
        # frozen(PyInstaller)에선 inspect가 소스를 못 읽는다 → 번들에 포함된 실제 .py 파일을
        # 찾아 통째로 읽는다(그 안에 대상 함수가 들어 있음).
        return _read_plots_module_source(module_name, mod)


def _read_plots_module_source(module_name: str, mod) -> str | None:
    """plots/{module}.py 소스 텍스트를 dev/frozen 여러 위치에서 찾아 반환."""
    import sys
    candidates = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        # rna-seq-viewer.spec / macOS spec 은 datas 에 ('src','src') 를 포함한다
        candidates.append(Path(base) / "src" / "plots" / f"{module_name}.py")
        candidates.append(Path(base) / "plots" / f"{module_name}.py")
    f = getattr(mod, "__file__", None)
    if f:
        p = Path(f)
        candidates.append(p if p.suffix == ".py" else p.with_suffix(".py"))
    for c in candidates:
        try:
            if c.exists():
                return c.read_text(encoding="utf-8")
        except Exception:
            continue
    return None


def _build_volcano_plot_script(source_stem: str, params_repr: str) -> str:
    # 화면 다이얼로그와 동일한 render_volcano 를 그대로 inline (단일 진실 공급원)
    render_src = _render_source("volcano", "_draw_volcano_labels", "render_volcano")
    if render_src is None:
        # 소스 추출 불가(frozen 등) → 이미지/데이터는 이미 저장됨, 스크립트는 generic 폴백
        return _build_generic_plot_script(source_stem, "volcano", params_repr)

    return f'''"""Recreate the volcano plot from this bundle.

이 스크립트의 render_volcano 는 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다
(단일 진실 공급원). 외부에서 cmg-seqviewer 없이 독립 재현 가능.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/volcano.py ──────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(12, 8))
ax = fig.add_subplot(111)
render_volcano(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_padj_histogram_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("padj_histogram", "render_padj_histogram")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "padj_histogram", params_repr)

    return f'''"""Recreate the P-value histogram from this bundle.

render_padj_histogram 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 padj 또는 pvalue 컬럼을 포함한다.
"""
from pathlib import Path
from typing import Any, Mapping
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure

# ── inlined from src/plots/padj_histogram.py ───────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 6))
ax = fig.add_subplot(111)
render_padj_histogram(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_heatmap_plot_script(source_stem: str, params_repr: str) -> str:
    # 화면 다이얼로그와 동일한 render_heatmap 을 그대로 inline (단일 진실 공급원)
    render_src = _render_source("heatmap", "render_heatmap")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "heatmap", params_repr)

    return f'''"""Recreate the expression heatmap from this bundle.

render_heatmap 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
정렬을 'clustering'으로 저장한 경우 scipy가 필요하다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/heatmap.py ──────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(float(plot_params.get("fig_width", 10)), float(plot_params.get("fig_height", 8))))
render_heatmap(fig, df, plot_params)
# 덴드로그램은 gridspec 레이아웃이라 tight_layout과 호환되지 않는다
if not (plot_params.get("show_dendrogram") and not plot_params.get("transpose")):
    fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_go_dot_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("go_dot", "_gene_ratio", "render_go_dot")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "go_dot", params_repr)

    return f'''"""Recreate the GO/KEGG dot plot from this bundle.

render_go_dot 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/go_dot.py ───────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(float(plot_params.get("fig_width", 12)), float(plot_params.get("fig_height", 8))))
render_go_dot(fig, df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_motif_enrichment_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source(
        "motif_enrichment", "prepare_motif_df", "_plot_single",
        "render_motif_enrichment")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "motif_enrichment", params_repr)

    return f'''"""Recreate the TF motif enrichment plot from this bundle.

render_motif_enrichment 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 motif_name/log_pvalue/motif_qvalue 컬럼을 포함하며,
comparison 모드에서는 direction(UP/DOWN) 컬럼을 사용한다.
"""
from pathlib import Path
from typing import Any, Mapping, Optional
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure

_MOTIF_QVALUE = "motif_qvalue"
_MOTIF_LOG_PVALUE = "log_pvalue"
_MOTIF_PVALUE = "motif_pvalue"
_MOTIF_NAME = "motif_name"
_MOTIF_ID = "motif_id"
_TARGET_PCT = "target_pct"

# ── inlined from src/plots/motif_enrichment.py ─────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 7))
render_motif_enrichment(fig, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_chromvar_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source(
        "chromvar", "prepare_chromvar_df", "_name_col", "_label_top",
        "_plot_volcano", "_plot_scatter", "_plot_heatmap", "render_chromvar")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "chromvar", params_repr)

    return f'''"""Recreate the chromVAR TF activity plot from this bundle.

render_chromvar 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 chromvar_delta/chromvar_padj 등 컬럼을 포함하며,
heatmap 모드에서는 dataset 컬럼으로 조건을 구분한다.
"""
from pathlib import Path
from typing import Any, Mapping
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure

_DELTA = "chromvar_delta"
_PADJ = "chromvar_padj"
_PVALUE = "chromvar_pvalue"
_MEAN_BASE = "chromvar_mean_base"
_MEAN_COMPARE = "chromvar_mean_compare"
_TF_NAME = "chromvar_tf_name"
_MOTIF_ID = "chromvar_motif_id"

# ── inlined from src/plots/chromvar.py ─────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(9, 7))
render_chromvar(fig, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_go_bar_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("go_bar", "render_go_bar")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "go_bar", params_repr)

    return f'''"""Recreate the GO/KEGG bar chart from this bundle.

render_go_bar 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/go_bar.py ───────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 8))
ax = fig.add_subplot(111)
render_go_bar(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_ma_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("ma", "render_ma")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "ma", params_repr)

    return f'''"""Recreate the MA plot from this bundle.

render_ma 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/ma.py ───────────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 8))
ax = fig.add_subplot(111)
render_ma(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_tf_footprint_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("tf_footprint", "render_tf_footprint")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "tf_footprint", params_repr)

    return f'''"""Recreate the TF footprint activity scatter from this bundle.

render_tf_footprint 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 cond1_score/cond2_score/footprint_change/footprint_pvalue 컬럼을 포함한다.
"""
from pathlib import Path
from typing import Any, Mapping
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure

_COND1_SCORE = "cond1_score"
_COND2_SCORE = "cond2_score"
_FOOTPRINT_CHANGE = "footprint_change"
_FOOTPRINT_PVALUE = "footprint_pvalue"
_FOOTPRINT_MOTIF_NAME = "fp_motif_name"

# ── inlined from src/plots/tf_footprint.py ─────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(8, 7))
ax = fig.add_subplot(111)
render_tf_footprint(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_pca_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("pca", "render_pca")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "pca", params_repr)

    return f'''"""Recreate the PCA plot from this bundle.

render_pca 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다 (numpy SVD).
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/pca.py ──────────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(8, 7))
render_pca(fig, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_genomic_distribution_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("genomic_distribution", "render_genomic_distribution")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "genomic_distribution", params_repr)

    return f'''"""Recreate the Genomic Distribution pie chart from this bundle.

render_genomic_distribution 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/genomic_distribution.py ─────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(7, 5))
render_genomic_distribution(fig, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_tss_distance_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("tss_distance", "render_tss_distance")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "tss_distance", params_repr)

    return f'''"""Recreate the TSS-distance histogram from this bundle.

render_tss_distance 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 distance_to_tss 컬럼을 포함한다.
"""
from pathlib import Path
from typing import Any, Mapping
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

# ── inlined from src/plots/tss_distance.py ─────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(7.5, 4.8))
ax = fig.add_subplot(111)
render_tss_distance(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_gene_expression_bar_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("gene_expression_bar", "render_gene_expression_bar")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "gene_expression_bar", params_repr)

    return f'''"""Recreate the Gene Expression Bar chart from this bundle.

render_gene_expression_bar 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
유의성 별표는 scipy가 있으면 계산, 없으면 생략된다 (함수 내부 try/except).
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/gene_expression_bar.py ──────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 8))
ax = fig.add_subplot(111)
render_gene_expression_bar(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_go_comparison_dot_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("go_comparison_dot", "_build_long_df", "render_go_comparison_dot")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "go_comparison_dot", params_repr)

    return f'''"""Recreate the GO/KEGG Comparison Dot plot from this bundle.

render_go_comparison_dot 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
입력 data.csv 는 wide-format 비교 표이며, 함수 내부에서 long-format으로 재구성한다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/go_comparison_dot.py ────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(12, 9))
render_go_comparison_dot(fig, df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_quadrant_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("quadrant", "render_quadrant")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "quadrant", params_repr)

    return f'''"""Recreate the Quadrant (RNA vs ATAC log2FC) plot from this bundle.

render_quadrant 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/quadrant.py ─────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(7, 6))
ax = fig.add_subplot(111)
render_quadrant(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_concordance_heatmap_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("concordance_heatmap", "render_concordance_heatmap")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "concordance_heatmap", params_repr)

    return f'''"""Recreate the Concordance Heatmap (RNA vs ATAC log2FC) plot from this bundle.

render_concordance_heatmap 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/concordance_heatmap.py ──────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(7, 8))
render_concordance_heatmap(fig, df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_concordance_summary_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("concordance_summary", "render_concordance_summary")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "concordance_summary", params_repr)

    return f'''"""Recreate the Concordance Summary bar chart from this bundle.

render_concordance_summary 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/concordance_summary.py ──────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(5, 5))
ax = fig.add_subplot(111)
render_concordance_summary(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_integrated_volcano_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("integrated_volcano", "render_integrated_volcano")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "integrated_volcano", params_repr)

    return f'''"""Recreate the Integrated Volcano plot from this bundle.

render_integrated_volcano 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/integrated_volcano.py ───────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(7, 6))
ax = fig.add_subplot(111)
render_integrated_volcano(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_meta_volcano_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("meta_volcano", "_found_in_num", "render_meta_volcano")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "meta_volcano", params_repr)

    return f'''"""Recreate the Meta Volcano plot from this bundle.

render_meta_volcano 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
상위 N개 라벨은 adjustText가 있으면 자동 배치, 없으면 점 위에 표시된다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/meta_volcano.py ─────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(8, 7))
ax = fig.add_subplot(111)
render_meta_volcano(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_meta_forest_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("meta_forest", "render_meta_forest")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "meta_forest", params_repr)

    return f'''"""Recreate the Meta-analysis forest plot from this bundle.

render_meta_forest 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
plot_params["gene"] 를 바꾸면 다른 유전자를 그린다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/meta_forest.py ──────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(8, 5.5))
ax = fig.add_subplot(111)
render_meta_forest(ax, df, plot_params)
fig.tight_layout(rect=(0, 0, 0.80, 1))

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_da_deg_association_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("da_deg_association", "render_da_deg_association")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "da_deg_association", params_repr)

    return f'''"""Recreate the DA-DEG association plot from this bundle.

render_da_deg_association 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/da_deg_association.py ───────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(9, 6.5))
ax = fig.add_subplot(111)
render_da_deg_association(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_tf_activity_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("tf_activity", "render_tf_activity")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "tf_activity", params_repr)

    return f'''"""Recreate the TF activity plot from this bundle.

render_tf_activity 는 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/tf_activity.py ──────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv", keep_default_na=True)
fig = Figure(figsize=(9, 7))
ax = fig.add_subplot(111)
render_tf_activity(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_count_summary_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("count_summary", "render_count_summary")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "count_summary", params_repr)

    return f'''"""Recreate the DE/DA Count Summary chart from this bundle.

render_count_summary 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 long-format(dataset/log2fc/adj_pvalue)이며, 데이터셋별 유의 up/down
개수를 함수 내부에서 재집계한다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/count_summary.py ────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(9, 6))
ax = fig.add_subplot(111)
render_count_summary(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_annotation_comparison_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("annotation_comparison", "render_annotation_comparison")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "annotation_comparison", params_repr)

    return f'''"""Recreate the Genomic Annotation Comparison chart from this bundle.

render_annotation_comparison 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 long-format(dataset/annotation/log2fc/adj_pvalue)이며, annotation 정규화·
집계·enrichment 계산을 함수 내부에서 수행한다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/annotation_comparison.py ────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(9, 6))
ax = fig.add_subplot(111)
render_annotation_comparison(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_venn_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("venn", "render_venn")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "venn", params_repr)

    return f'''"""Recreate the Venn diagram from this bundle.

render_venn 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 long-format 멤버십 테이블(dataset/item)이며, matplotlib_venn 이 필요하다
(없으면 안내 메시지가 그려진다):  pip install matplotlib-venn
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/venn.py ─────────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 8))
ax = fig.add_subplot(111)
render_venn(ax, df, plot_params)
fig.tight_layout()

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_upset_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source(
        "upset", "_patched_plot_matrix", "_patched_label_sizes",
        "_apply_upset_patches", "render_upset")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "upset", params_repr)

    return f'''"""Recreate the UpSet plot from this bundle.

render_upset 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다. inputs/data.csv 는
long-format 멤버십 테이블(dataset/item)이며, upsetplot 이 필요하다 (없으면 안내 메시지):
    pip install upsetplot
pandas>=3.0 / numpy>=2.0 호환 패치도 함께 inline 되어 render 시점에 적용된다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/upset.py ────────────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(11, 7))
render_upset(fig, df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_go_cluster_dot_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("go_cluster_dot", "render_go_cluster_dot")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "go_cluster_dot", params_repr)

    return f'''"""Recreate the GO Cluster Summary Dot plot from this bundle.

render_go_cluster_dot 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 클러스터 대표 term 표(rep_df)이며, 정렬·top N·인코딩을 함수 내부에서 수행한다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/go_cluster_dot.py ───────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(9, max(5.0, min(len(df), int(plot_params.get("top_n", 20))) * 0.38 + 1.5)))
render_go_cluster_dot(fig, df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_multi_group_heatmap_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("multi_group_heatmap", "render_multi_group_heatmap")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "multi_group_heatmap", params_repr)

    return f'''"""Recreate the Multi-Group Heatmap from this bundle.

render_multi_group_heatmap 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 gene_label + 샘플 열로 이루어진 표이며, 행별 Z-score 후 seaborn.clustermap
으로 그린다. seaborn 과 scipy 가 필요하다:  pip install seaborn scipy
clustermap 이 자체 Figure 를 만들므로 render 함수는 (fig, info) 를 반환한다.
"""
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd

# ── inlined from src/plots/multi_group_heatmap.py ──────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig, _info = render_multi_group_heatmap(df, plot_params)

fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_composition_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("composition", "render_composition",
                                "select_composition_rows", "fdr_stars",
                                "prop_ratio_scale", "prop_ratio_effect",
                                "prop_ratio_label", "_ratio_scale_of")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "composition", params_repr)
    # the functions use the module's colour tables: inline them too
    from plots import composition as _comp
    render_src = (f"_GROUP_COLORS = {_comp._GROUP_COLORS!r}\n"
                  f"_RATIO_COLORS = {_comp._RATIO_COLORS!r}\n\n\n" + render_src)

    return f'''"""Recreate the Cell-Type Composition plot from this bundle.

render_composition 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 cell_type + PropMean.* + prop_ratio + pvalue + fdr 표다.
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/composition.py ──────────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(10, 7))
ax = fig.add_subplot(111)
render_composition(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_expression_dot_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("expression_dot", "render_expression_dot", "_truncate")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "expression_dot", params_repr)

    return f'''"""Recreate the Gene × Cell-Type expression dot plot from this bundle.

render_expression_dot 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 long-format 표다:
  gene_id, gene_name, cell_type, mean_expression, pct_expressing, n_cells, pct_display, dimmed
"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# ── inlined from src/plots/expression_dot.py ───────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(12, 7))
ax = fig.add_subplot(111)
render_expression_dot(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_comparison_dot_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source("comparison_dot", "render_comparison_dot")
    if render_src is None:
        return _build_generic_plot_script(source_stem, "comparison_dot", params_repr)

    return f'''"""Recreate the comparison dot plot from this bundle.

render_comparison_dot 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 gene/symbol + <dataset>_log2FC + <dataset>_padj 컬럼을 포함한다.
Gene clustering을 켠 경우 scipy가 필요하다.
"""
from pathlib import Path
from typing import Any, Mapping
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure

# ── inlined from src/plots/comparison_dot.py ───────────────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(12, 10))
ax = fig.add_subplot(111)
render_comparison_dot(ax, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_expression_distribution_plot_script(source_stem: str, params_repr: str) -> str:
    render_src = _render_source(
        "expression_distribution", "_truncate", "_pct_factor", "_group_column",
        "_jitter", "_quantile_stats", "render_expression_distribution")
    if render_src is None:
        return _build_generic_plot_script(
            source_stem, "expression_distribution", params_repr)

    return f'''"""Recreate the Gene Expression Distribution plot from this bundle.

render_expression_distribution 은 cmg-seqviewer 화면 렌더링과 동일한 함수를 inline 한 것이다.
inputs/data.csv 는 gene_id/gene_name/cell_type/sample/condition/mean_expression 등의
long-format 표다.
"""
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Patch

_GROUP_COLORS = (
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
)

# ── inlined from src/plots/expression_distribution.py ──────────────────
{render_src}
# ───────────────────────────────────────────────────────────────────────

root = Path(__file__).resolve().parents[1]
plot_params = {params_repr}

df = pd.read_csv(root / "inputs" / "data.csv")
fig = Figure(figsize=(12, 7))
render_expression_distribution(fig, df, plot_params)
fig.tight_layout()
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _build_generic_plot_script(source_stem: str, plot_type: str, params_repr: str) -> str:
    return f'''"""Recreate the exported figure bundle from saved data."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

root = Path(__file__).resolve().parents[1]
data_path = root / "inputs" / "data.csv"
plot_params = {params_repr}

df = pd.read_csv(data_path)
fig = Figure(figsize=(4, 3))
ax = fig.add_subplot(111)
ax.plot(df.iloc[:, 0], df.iloc[:, 1])
ax.set_title("{plot_type}")
for key, value in plot_params.items():
    if key == "color":
        ax.plot(df.iloc[:, 0], df.iloc[:, 1], color=value)
fig.savefig(root / "outputs" / "{source_stem}.png", dpi=300, bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.pdf", bbox_inches="tight")
fig.savefig(root / "outputs" / "{source_stem}.svg", bbox_inches="tight")
'''


def _yaml_quote(value: Any) -> str:
    text = str(value)
    if text == "":
        return '""'
    if any(ch in text for ch in [":", "#", "[", "]", "{", "}", ",", "*"]):
        return '"' + text.replace('"', '\\"') + '"'
    return text


__all__ = ["export_figure_bundle"]
