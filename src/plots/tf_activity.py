"""TF activity against TF expression — pure renderer.

render_tf_activity(ax, df, params) is shared by TFActivityDialog, the CLI and the figure
bundle script. ``df`` is the table of services.tf_integration (one row per TF).
"""
import numpy as np
import pandas as pd


def render_tf_activity(ax, df, params):
    """x: activity change of the TF's motif, y: log2FC of the TF's own gene, colour: tf_call.

    params: x_col (default: the first that has values), top_n (labels), label_size, title,
    show_not_expressed. Returns (plotted DataFrame with _x and _y, x column).
    """
    axes = {"chromvar_delta": "chromVAR activity change (Δ deviation z-score)",
            "_motif": "Motif enrichment (−log10 q; opened peaks right, closed left)",
            "footprint_change": "Footprint score change",
            "opened_target_effect": "Target genes near opened peaks (Δ log2FC)",
            "closed_target_effect": "Target genes near closed peaks (Δ log2FC)"}
    colors = {"Activity and expression agree": "#C0392B", "Activity only": "#E08A1E",
              "Opposite directions": "#7D3C98", "Not expressed": "#7F8C8D",
              "Expression only": "#2C6FBB", "No change": "#D5D8DC"}
    size = int(params.get("label_size", 9))
    if df is None or len(df) == 0 or "tf_call" not in df.columns:
        ax.text(0.5, 0.5, "No TF table", ha="center", va="center", transform=ax.transAxes)
        return None, None
    d = df.copy()
    if "motif_up_q" in d.columns or "motif_down_q" in d.columns:
        def score(col):
            if col not in d.columns:
                return pd.Series(0.0, index=d.index)
            return -np.log10(pd.to_numeric(d[col], errors="coerce").clip(lower=1e-50)).fillna(0.0)
        up, down = score("motif_up_q"), score("motif_down_q")
        d["_motif"] = np.where(up >= down, up, -down)
        d.loc[(up == 0) & (down == 0), "_motif"] = np.nan
    x_col = params.get("x_col")
    if x_col not in axes or x_col not in d.columns:
        x_col = next((c for c in axes if c in d.columns
                      and pd.to_numeric(d[c], errors="coerce").notna().any()), None)
    if x_col is None:
        ax.text(0.5, 0.5, "No activity values", ha="center", va="center", transform=ax.transAxes)
        return None, None
    d["_x"] = pd.to_numeric(d[x_col], errors="coerce")
    d["_y"] = pd.to_numeric(d["rna_log2fc"], errors="coerce")
    d.loc[d["_y"].isna() & (d["tf_call"] == "Not expressed"), "_y"] = 0.0
    if not params.get("show_not_expressed", True):
        d = d[d["tf_call"] != "Not expressed"]
    d = d[d["_x"].notna() & d["_y"].notna()]

    for call in reversed(list(colors)):                 # the calls that matter on top
        part = d[d["tf_call"] == call]
        if len(part):
            ax.scatter(part["_x"], part["_y"], s=18 + 22 * part["n_evidence"].clip(upper=5),
                       color=colors[call], label=f"{call} ({len(part)})", linewidths=0.4,
                       edgecolors="white", alpha=0.55 if call == "No change" else 0.9,
                       marker="x" if call == "Not expressed" else "o", zorder=3)
    ax.axhline(0, color="#888888", lw=0.8, ls="--", zorder=1)
    ax.axvline(0, color="#888888", lw=0.8, ls="--", zorder=1)
    # label the best supported TFs; the table is sorted by evidence
    shown = d[~d["tf_call"].isin(["No change", "Expression only"])].head(int(params.get("top_n", 15)))
    texts = [ax.text(r["_x"], r["_y"], str(r["tf"]), fontsize=size, zorder=4)
             for _, r in shown.iterrows()]
    if texts:
        try:
            from adjustText import adjust_text
            adjust_text(texts, ax=ax, arrowprops=dict(arrowstyle="-", color="#999999", lw=0.5))
        except Exception:
            pass
    ax.set_xlabel(axes[x_col], fontsize=size + 1)
    ax.set_ylabel("Expression of the TF gene (log2FC)", fontsize=size + 1)
    ax.set_title(params.get("title") or "TF activity and expression", fontsize=size + 3,
                 fontweight="bold")
    ax.legend(fontsize=size - 1, frameon=False, loc="best")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    return d, x_col
