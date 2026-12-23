"""DA-DEG association: odds ratios with 95% CI on a log axis — pure renderer.

render_da_deg_association(ax, df, params) is shared by DaDegAssociationDialog, the CLI
and the figure bundle script. ``df`` is ``AssociationResult.table``.
"""
import numpy as np
import pandas as pd


def render_da_deg_association(ax, df, params):
    """One row per test: the odds ratio adjusted for peaks per gene (filled) and the
    unadjusted one (hollow).

    params: title, show_raw (bool), label_size. Returns the number of rows with an estimate.
    """
    size = int(params.get("label_size", 9))
    show_raw = bool(params.get("show_raw", True))
    colors = {"association": "#1F4E79", "distance": "#B35806"}
    rows = [] if df is None else df.to_dict("records")
    if not rows:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes)
        return 0

    def ok(v):
        return v is not None and np.isfinite(v) and v > 0

    # the axis covers the estimates and their CIs, but one huge CI does not set the scale
    est = [r[c] for r in rows for c in ("adjusted_odds_ratio", "odds_ratio") if ok(r[c])]
    ends = [r[c] for r in rows for c in ("adjusted_ci_low", "adjusted_ci_high") if ok(r[c])]
    lo = max(min(est + ends + [0.5]), 0.05, min(est + [1.0]) / 8) / 1.25
    hi = min(max(est + ends + [2.0]), max(est + [1.0]) * 8, 200.0) * 1.25

    y, previous, labels, drawn = 0.0, None, [], 0
    for r in rows:
        if previous is not None and r["section"] != previous:
            y += 0.8
            if r["section"] == "distance":
                ax.text(-0.02, y - 0.75, "By distance of the peak to the TSS", ha="right",
                        va="center", transform=ax.get_yaxis_transform(), fontsize=size,
                        fontstyle="italic", color=colors["distance"])
        previous = r["section"]
        color = colors.get(r["section"], "#444444")
        for prefix, offset, fill in (("", 0.17, "white"), ("adjusted_", -0.17, color)):
            if not prefix and not show_raw:
                continue
            value = r[prefix + "odds_ratio"]
            if not ok(value):
                continue
            low, high = r[prefix + "ci_low"], r[prefix + "ci_high"]
            pos = y + (offset if show_raw else 0.0)
            if ok(high) and low is not None and np.isfinite(low):
                ax.plot([min(max(low, lo), hi), min(high, hi)], [pos, pos], color=color,
                        lw=1.6 if prefix else 1.0, alpha=1.0 if prefix else 0.6, zorder=2)
            ax.plot([min(max(value, lo), hi)], [pos], "o", ms=7 if prefix else 5.5, mfc=fill,
                    mec=color, zorder=3)
            drawn += bool(prefix)
        p = r["adjusted_pvalue"]
        fdr = r.get("adjusted_fdr")
        shown, name = (fdr, "FDR") if fdr is not None and pd.notna(fdr) else (p, "p")
        note = f"{name} = {shown:.2g}" if shown is not None and pd.notna(shown) else "not computed"
        agree = r.get("agreement_pct")
        if agree is not None and pd.notna(agree) and r["both_significant"] >= 10:
            note += f"\n{agree:.0f}% same direction"
        ax.text(1.02, y, note, transform=ax.get_yaxis_transform(), va="center", fontsize=size - 1)
        n_deg = r["deg_with_da_peak"] + r["deg_without_da_peak"]
        labels.append((y, f"{r['test']}\n{r['deg_with_da_peak']:,} of {n_deg:,} DEGs"))
        y += 1.0

    ax.axvline(1.0, color="#888888", lw=1, ls="--", zorder=1)
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    ticks = [t for t in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200) if lo <= t <= hi]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{t:g}" for t in ticks], fontsize=size)
    ax.set_xticks([], minor=True)
    ax.set_yticks([p for p, _ in labels])
    ax.set_yticklabels([t for _, t in labels], fontsize=size)
    ax.set_ylim(y - 0.4, -0.6)
    ax.set_xlabel("Odds ratio (95% CI): are genes with a DA peak more often DEGs?", fontsize=size + 1)
    ax.set_title(params.get("title") or "DA–DEG association", fontsize=size + 3, fontweight="bold")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if show_raw:
        ax.plot([], [], "o", mfc="#444444", mec="#444444", label="Adjusted for peaks per gene")
        ax.plot([], [], "o", mfc="white", mec="#444444", label="Not adjusted")
        ax.legend(fontsize=size - 1, frameon=False, loc="upper center",
                  bbox_to_anchor=(0.5, -0.13), ncol=2)
    return drawn
