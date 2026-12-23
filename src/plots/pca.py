"""PCA plot — pure renderer (dialog + bundle 공유).

render_pca(fig, df, params) 는 PCADialog._do_plot 과 재현 번들 스크립트가 공유한다.
PCA는 numpy SVD로 계산(sklearn 불필요). Qt/StandardColumns 비의존 — 샘플 컬럼 감지는
함수 내부에 자기완결로 포함한다.
"""
import numpy as np
import pandas as pd


def render_pca(fig, df, params):
    """PCA plot을 fig에 그린다. (scores_df, explained_ratio) 반환. 샘플 없으면 None.

    params: n_genes, transform('log2'|'log1p'|'none'; 생략하면 log2, 값이 이미 log
            척도(VST 등)면 none), scaling('standard'|'none'),
            x_pc(1-base), y_pc(1-base), point_size, show_labels(bool), title,
            sample_columns(list, 명시 시 자동감지 대신 사용 — Multi-Group 등),
            sample_groups(dict {group: [cols]}, 주면 점을 그룹별 색으로 칠하고 범례 추가)
    """
    exclude = {
        'basemean', 'base_mean', 'log2fold', 'log2fc', 'logfc', 'foldchange',
        'lfcse', 'stat', 'statistic', 'pval', 'padj', 'fdr', 'qvalue', 'adj_p',
        'gene_id', 'gene', 'symbol', 'dataset', 'description', 'name',
        'pvalue', 'p_value',
    }
    ax = fig.add_subplot(111)
    df = df.copy() if df is not None else pd.DataFrame()

    # 샘플 컬럼: 명시(metadata sample_columns) 우선, 없으면 자동 감지
    explicit = params.get('sample_columns')
    if explicit:
        sample_cols = [c for c in explicit
                       if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    else:
        sample_cols = [c for c in df.columns
                       if not any(p in c.lower() for p in exclude)
                       and pd.api.types.is_numeric_dtype(df[c])]
    if not sample_cols:
        ax.text(0.5, 0.5, 'No sample expression columns found.\n'
                'PCA requires per-sample count data.',
                ha='center', va='center', transform=ax.transAxes, fontsize=12)
        return None

    # 상위 N 유전자 (분산) → transform → 전치 → scaling → SVD
    expr = df[sample_cols].fillna(0)
    transform = params.get('transform')
    if not transform:       # utils.expression_scale.looks_log_scaled 와 같은 규칙 (번들에 inline 되므로 복사)
        raw = df[sample_cols].to_numpy(dtype=float)
        raw = raw[np.isfinite(raw)]
        is_log = raw.size > 0 and (raw.min() < 0 or np.percentile(raw, 99) < 30)
        transform = 'none' if is_log else 'log2'
    n = min(int(params.get('n_genes', 500)), len(expr))
    expr = expr.loc[expr.var(axis=1).nlargest(n).index]
    mat = expr.values.astype(float)
    if transform == 'log2':
        mat = np.log2(mat + 1.0)
    elif transform == 'log1p':
        mat = np.log1p(mat)

    X = mat.T
    if params.get('scaling', 'standard') == 'standard':
        mean = X.mean(axis=0)
        std = X.std(axis=0, ddof=0)
        std[std == 0] = 1.0
        X = (X - mean) / std

    Xc = X - X.mean(axis=0)
    U, s, Vt = np.linalg.svd(Xc, full_matrices=False)
    ev = (s ** 2) / (Xc.shape[0] - 1)
    explained = (ev / ev.sum()).tolist()
    n_comp = min(len(sample_cols), Xc.shape[1], 10)
    scores = U[:, :n_comp] * s[:n_comp]
    scores_df = pd.DataFrame(scores, index=sample_cols,
                             columns=[f"PC{i+1}" for i in range(scores.shape[1])])
    explained = explained[:n_comp]

    xi = int(params.get('x_pc', 1)) - 1
    yi = int(params.get('y_pc', 2)) - 1
    if xi >= scores.shape[1] or yi >= scores.shape[1]:
        ax.text(0.5, 0.5, f"Only {scores.shape[1]} PCs available.\nReduce X/Y axis PC numbers.",
                ha='center', va='center', transform=ax.transAxes, fontsize=12)
        return scores_df, explained

    import matplotlib
    xs, ys = scores[:, xi], scores[:, yi]
    tab10 = matplotlib.colormaps.get_cmap('tab10')

    # 그룹 색상: sample_groups 가 주어지면 그룹별 색 + 범례, 아니면 샘플별 색
    groups = params.get('sample_groups') or {}
    col_to_group = {c: g for g, cols in groups.items() for c in cols}
    by_group = bool(col_to_group) and any(c in col_to_group for c in sample_cols)
    if by_group:
        uniq_groups = list(dict.fromkeys(col_to_group.get(c, 'Other') for c in sample_cols))
        group_color = {g: tab10(i % 10) for i, g in enumerate(uniq_groups)}
        colors = [group_color[col_to_group.get(c, 'Other')] for c in sample_cols]
    else:
        colors = [tab10(i % 10) for i in range(len(sample_cols))]

    ax.scatter(xs, ys, s=int(params.get('point_size', 80)), c=colors, alpha=0.85,
               edgecolors='white', linewidths=0.8, zorder=3)
    if by_group:
        from matplotlib.lines import Line2D
        handles = [Line2D([0], [0], marker='o', color='none', markerfacecolor=group_color[g],
                          markeredgecolor='white', markersize=8, label=str(g))
                   for g in uniq_groups]
        ax.legend(handles=handles, title='Group', fontsize=8, loc='best', framealpha=0.9)
    if params.get('show_labels', True):
        # 샘플이 모이면 라벨이 겹치므로 adjustText로 자동 배치 + 리더선
        texts = [ax.text(x, y, lbl, fontsize=8, color='#222', ha='center', va='center',
                         bbox=dict(boxstyle='round,pad=0.2', fc='white', alpha=0.75, ec='none'),
                         zorder=5)
                 for x, y, lbl in zip(xs, ys, sample_cols)]
        if texts:
            try:
                from adjustText import adjust_text
                adjust_text(texts, ax=ax,
                            arrowprops=dict(arrowstyle='-', color='grey', lw=0.5),
                            expand=(1.2, 1.4), force_text=(0.5, 0.7),
                            only_move={'text': 'xy'})
            except ImportError:
                pass

    pct_x = explained[xi] * 100 if xi < len(explained) else 0
    pct_y = explained[yi] * 100 if yi < len(explained) else 0
    ax.set_xlabel(f"PC{xi+1}  ({pct_x:.1f}% variance)", fontsize=12)
    ax.set_ylabel(f"PC{yi+1}  ({pct_y:.1f}% variance)", fontsize=12)
    ax.set_title(params.get('title') or 'PCA — Sample Expression', fontsize=13, fontweight='bold')
    ax.axhline(0, color='#bbb', linewidth=0.8, linestyle='--', zorder=1)
    ax.axvline(0, color='#bbb', linewidth=0.8, linestyle='--', zorder=1)
    ax.grid(True, alpha=0.3, zorder=0)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)

    scree = "Explained variance:\n" + "  ".join(
        f"PC{i+1}: {v*100:.1f}%" for i, v in enumerate(explained[:5]))
    ax.text(0.99, 0.01, scree, transform=ax.transAxes, fontsize=7.5,
            ha='right', va='bottom', color='#666',
            bbox=dict(boxstyle='round', fc='white', alpha=0.7, ec='#ccc'))
    return scores_df, explained
