"""Forest plot of one gene on a Meta-analysis: Genes sheet — pure renderer.

render_meta_forest(ax, df, params) is shared by MetaForestDialog and the figure
bundle script. One row per dataset: its log2FC with a 95% CI from lfcSE (a
square sized by its weight 1/SE²), then the pooled random-effects estimate as a
diamond. Datasets that share an experiment and were not the comparison
combined for it are drawn grey and marked "not combined".
"""
import numpy as np
import pandas as pd


def render_meta_forest(ax, df, params):
    """Draw the forest plot of params['gene'] on ax.

    params: gene (symbol or gene_id; default the row with the smallest
            meta_fdr_stouffer), not_combined (dataset names), label_size.
    Returns (rows, gene): rows = one dict per dataset (dataset, log2FC, lfcSE,
    ci_low, ci_high, padj, combined) plus the pooled row; (None, None) when
    there is nothing to draw.
    """
    z95 = 1.959963984540054
    if df is None or len(df) == 0:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
        return None, None
    names = [c[:-len("_log2FC")] for c in df.columns
             if str(c).endswith("_log2FC") and not str(c).startswith("meta_")]
    if not names:
        ax.text(0.5, 0.5, "No per-dataset log2FC columns\n(a Meta-analysis: Genes sheet "
                "is needed)", ha="center", va="center", transform=ax.transAxes)
        return None, None

    gene = str(params.get("gene") or "").strip()
    row = None
    if gene:
        for col in ("symbol", "gene_id"):
            if col in df.columns:
                hit = df[df[col].astype(str).str.upper() == gene.upper()]
                if len(hit):
                    row = hit.iloc[0]
                    break
    if row is None:
        if gene:
            ax.text(0.5, 0.5, f"'{gene}' is not in this sheet", ha="center", va="center",
                    transform=ax.transAxes)
            return None, None
        order = (df.sort_values("meta_fdr_stouffer", kind="stable")
                 if "meta_fdr_stouffer" in df.columns else df)
        row = order.iloc[0]
    label = str(row.get("symbol") if pd.notna(row.get("symbol", np.nan)) else row.get("gene_id"))

    def num(key):
        v = pd.to_numeric(pd.Series([row.get(key, np.nan)]), errors="coerce").iloc[0]
        return float(v) if pd.notna(v) else np.nan

    not_combined = {str(n) for n in (params.get("not_combined") or [])}
    rows = []
    for name in names:
        lfc, se, padj = num(f"{name}_log2FC"), num(f"{name}_lfcSE"), num(f"{name}_padj")
        has_ci = np.isfinite(lfc) and np.isfinite(se) and se > 0
        rows.append({
            "dataset": name, "log2FC": lfc, "lfcSE": se, "padj": padj,
            "ci_low": lfc - z95 * se if has_ci else np.nan,
            "ci_high": lfc + z95 * se if has_ci else np.nan,
            "combined": name not in not_combined,
        })
    effect = num("meta_effect_log2fc")
    pooled_is_re = np.isfinite(effect)
    if not pooled_is_re:
        effect = num("meta_log2fc_mean")
    pooled = {
        "dataset": "Pooled (random effects)" if pooled_is_re else "Mean log2FC",
        "log2FC": effect, "lfcSE": np.nan, "padj": num("meta_fdr_stouffer"),
        "ci_low": num("meta_ci_low") if pooled_is_re else np.nan,
        "ci_high": num("meta_ci_high") if pooled_is_re else np.nan,
        "combined": True,
    }

    lsize = int(params.get("label_size", 9))
    n = len(rows)
    ys = np.arange(n, 0, -1, dtype=float)        # first dataset on top, pooled at y=0
    weights = np.array([1.0 / r["lfcSE"] ** 2 if np.isfinite(r["lfcSE"]) and r["lfcSE"] > 0
                        else np.nan for r in rows])
    wmax = np.nanmax(weights) if np.isfinite(weights).any() else np.nan
    for y, r, w in zip(ys, rows, weights):
        if not np.isfinite(r["log2FC"]):
            continue
        colour = "#2b6cb0" if r["combined"] else "#a0a0a0"
        if np.isfinite(r["ci_low"]):
            ax.plot([r["ci_low"], r["ci_high"]], [y, y], color=colour, lw=1.4, zorder=2)
        size = 30 + 120 * np.sqrt(w / wmax) if np.isfinite(w) and np.isfinite(wmax) else 50
        ax.scatter([r["log2FC"]], [y], marker="s", s=size, color=colour, zorder=3,
                   edgecolors="black", linewidths=0.5)
    if np.isfinite(pooled["log2FC"]):
        lo, hi = pooled["ci_low"], pooled["ci_high"]
        if np.isfinite(lo) and np.isfinite(hi):
            ax.fill([lo, pooled["log2FC"], hi, pooled["log2FC"]], [0, 0.25, 0, -0.25],
                    color="#c53030", zorder=3)
        else:
            ax.scatter([pooled["log2FC"]], [0], marker="D", s=70, color="#c53030", zorder=3)
    pi_low, pi_high = num("meta_pi_low"), num("meta_pi_high")
    has_pi = np.isfinite(pi_low) and np.isfinite(pi_high)
    if has_pi:
        ax.plot([pi_low, pi_high], [-0.5, -0.5], color="#c53030", lw=2.2, alpha=0.55, zorder=2)
    ax.axvline(0, color="#555555", lw=0.8, ls="--", zorder=1)
    ax.axhline(0.6, color="#cccccc", lw=0.6, zorder=1)

    def tick(r):
        t = r["dataset"]
        if not r["combined"]:
            t += "  (not combined)"
        elif not np.isfinite(r["log2FC"]):
            t += "  (not measured)"
        return t
    ax.set_yticks(list(ys) + [0] + ([-0.5] if has_pi else []))
    ax.set_yticklabels([tick(r) for r in rows] + [pooled["dataset"]]
                       + (["95% prediction interval"] if has_pi else []), fontsize=lsize)
    ax.get_yticklabels()[len(rows)].set_fontweight("bold")
    ax.set_ylim(-0.8, n + 0.8)

    # value column on the right: log2FC [95% CI]
    from matplotlib.transforms import blended_transform_factory
    tr = blended_transform_factory(ax.transAxes, ax.transData)
    for y, r in list(zip(ys, rows)) + [(0.0, pooled)]:
        if not np.isfinite(r["log2FC"]):
            txt = "—"
        elif np.isfinite(r["ci_low"]):
            txt = f"{r['log2FC']:.2f} [{r['ci_low']:.2f}, {r['ci_high']:.2f}]"
        else:
            txt = f"{r['log2FC']:.2f}"
        ax.text(1.02, y, txt, transform=tr, va="center", ha="left", fontsize=lsize,
                fontweight="bold" if r is pooled else "normal")
    if has_pi:
        ax.text(1.02, -0.5, f"[{pi_low:.2f}, {pi_high:.2f}]", transform=tr, va="center",
                ha="left", fontsize=lsize)
    ax.text(1.02, n + 0.6, "log2FC [95% CI]", transform=tr, va="center", ha="left",
            fontsize=lsize, color="#555555")

    finite = [v for r in rows + [pooled] for v in (r["log2FC"], r["ci_low"], r["ci_high"])
              if np.isfinite(v)]
    if has_pi:
        finite += [pi_low, pi_high]
    if finite:
        lo, hi = min(finite + [0.0]), max(finite + [0.0])
        pad = 0.08 * (hi - lo or 1.0)
        ax.set_xlim(lo - pad, hi + pad)
    ax.set_xlabel("log2 fold change", fontsize=lsize + 1)

    bits = []
    fdr = num("meta_fdr_stouffer")
    if np.isfinite(fdr):
        bits.append(f"Stouffer FDR {fdr:.2g}")
    re_fdr = num("meta_fdr_re")
    if np.isfinite(re_fdr):
        bits.append(f"RE FDR {re_fdr:.2g}")
    i2 = num("meta_i2")
    if np.isfinite(i2):
        bits.append(f"I² {i2:.0f}%")
    if pd.notna(row.get("meta_found_in", np.nan)):
        bits.append(f"found in {row.get('meta_found_in')}")
    if pd.notna(row.get("meta_direction", np.nan)):
        bits.append(str(row.get("meta_direction")))
    if "meta_method" in df.columns and pd.notna(row.get("meta_method")):
        bits.append("\n" + str(row.get("meta_method")))
    ax.set_title(label + ("\n" + " · ".join(bits).replace(" · \n", "\n") if bits else ""), fontsize=lsize + 2)
    ax.grid(axis="x", alpha=0.3, ls=":")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    return rows + [pooled], label
