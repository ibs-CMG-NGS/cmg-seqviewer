"""Cell-type composition plot — pure renderer (dialog + bundle 공유).

`render_composition(ax, df, params)`는 CompositionDialog._do_plot과 재현 번들
스크립트가 공유한다. 두 가지 보기:

- `ratio`  : 세포 타입별 PropRatio를 발산형 막대로. FDR에 따라 색/별표.
  propeller(speckle)의 PropRatio는 두 조건 평균 비율의 **비**(A/B, 1 근처)이고,
  다른 파이프라인은 **차이**(A−B, 0 근처)를 쓰기도 한다. `prop_ratio_scale`이
  PropMean 열과 맞춰 보고 어느 쪽인지 정한다. 비는 log2로 그린다.
- `means`  : 세포 타입별 조건 평균 비율(`PropMean.*`)을 그룹 막대로.

Qt/StandardColumns에 의존하지 않도록 표준 컬럼명을 문자열 리터럴로 쓴다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

_GROUP_COLORS = [
    '#4C72B0', '#DD8452', '#55A868', '#C44E52', '#8172B3',
    '#937860', '#DA8BC3', '#8C8C8C', '#CCB974', '#64B5CD',
]

_RATIO_COLORS = {
    'up': '#D62728',
    'down': '#1F77B4',
    'ns': '#BDBDBD',
}


def fdr_stars(value) -> str:
    """FDR → 별표 (0.001/0.01/0.05)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ''
    if np.isnan(v):
        return ''
    if v <= 0.001:
        return '***'
    if v <= 0.01:
        return '**'
    if v <= 0.05:
        return '*'
    return 'ns'


def prop_ratio_scale(df: pd.DataFrame, mean_columns=()) -> tuple:
    """How the PropRatio column was computed: ``(scale, reverse)``.

    ``scale`` is ``'ratio'`` (A / B, as propeller reports it) or ``'difference'``
    (A − B). ``reverse`` is True when it is B over/minus A, A and B being the
    first two ``PropMean.*`` columns. With two mean columns the values are
    matched against all four ways of computing them; without them a column
    with no negative value is a ratio (differences of proportions add up to 0,
    so some are negative).
    """
    if df is None or 'prop_ratio' not in df.columns:
        return ('difference', False)
    r = pd.to_numeric(df['prop_ratio'], errors='coerce')
    means = [c for c in (mean_columns or ()) if c in df.columns]
    if len(means) >= 2:
        a = pd.to_numeric(df[means[0]], errors='coerce')
        b = pd.to_numeric(df[means[1]], errors='coerce')
        with np.errstate(divide='ignore', invalid='ignore'):
            ways = {('ratio', False): a / b, ('ratio', True): b / a,
                    ('difference', False): a - b, ('difference', True): b - a}
        scale = float(r.abs().median()) if r.notna().any() else 0.0
        best, best_err = None, np.inf
        for key, values in ways.items():
            err = (r - values).abs().replace([np.inf, -np.inf], np.nan).median()
            if pd.notna(err) and err < best_err:
                best, best_err = key, float(err)
        if best is not None and best_err <= 0.05 * max(scale, 1e-12):
            return best
    values = r.dropna()
    if len(values) and bool((values > 0).all()):
        return ('ratio', False)
    return ('difference', False)


def prop_ratio_effect(values, scale: str) -> pd.Series:
    """The value a bar shows: log2 of a ratio, a difference as it is."""
    v = pd.to_numeric(pd.Series(values), errors='coerce')
    if scale != 'ratio':
        return v
    with np.errstate(divide='ignore', invalid='ignore'):
        out = np.log2(v.where(v > 0))
    return out.replace([np.inf, -np.inf], np.nan)


def prop_ratio_label(scale: str, reverse: bool, conditions) -> str:
    """Axis label naming the direction, e.g. ``log2 PropRatio (LPS / Control)``."""
    conds = [str(c) for c in (conditions or [])]
    if scale == 'ratio':
        if len(conds) >= 2:
            a, b = (conds[1], conds[0]) if reverse else (conds[0], conds[1])
            return f'log2 PropRatio ({a} / {b})'
        return 'log2 PropRatio'
    if len(conds) >= 2:
        a, b = (conds[1], conds[0]) if reverse else (conds[0], conds[1])
        return f'PropRatio ({a} − {b}, difference in proportion)'
    return 'PropRatio (difference in proportion)'


def _ratio_scale_of(df, params) -> tuple:
    """``(scale, reverse, conditions)`` from the params, else from the table.

    The CLI and MCP plots pass no ``mean_columns``: the ``PropMean.*`` columns
    of the table are used then.
    """
    means = list(params.get('mean_columns') or [])
    conditions = list(params.get('conditions') or [])
    if not means and df is not None:
        means = [c for c in df.columns if str(c).startswith('PropMean.')]
        conditions = conditions or [str(c).split('PropMean.', 1)[1] for c in means]
    scale = params.get('ratio_scale')
    if scale in ('ratio', 'difference'):
        return scale, bool(params.get('ratio_reverse', False)), conditions
    scale, reverse = prop_ratio_scale(df, means)
    return scale, reverse, conditions


def select_composition_rows(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """현재 보기에서 그려질(=export 될) 행만 골라 정렬/상위 N 적용."""
    df = df.copy() if df is not None else pd.DataFrame()
    if df.empty or 'cell_type' not in df.columns:
        return df

    mode = params.get('mode', 'ratio')
    fdr_col = params.get('fdr_col', 'fdr')
    pvalue_col = params.get('pvalue_col', 'pvalue')
    stat_col = fdr_col if fdr_col in df.columns else (
        pvalue_col if pvalue_col in df.columns else None)

    if params.get('significant_only') and stat_col:
        thr = float(params.get('fdr_threshold', 0.05))
        df = df[pd.to_numeric(df[stat_col], errors='coerce') <= thr]

    if mode == 'means':
        means = [c for c in params.get('mean_columns', []) if c in df.columns]
        if not means:
            return df.iloc[0:0]
        df = df.dropna(subset=['cell_type'])
        sort_by = params.get('sort_by', 'max mean')
        if sort_by == 'cell type':
            df = df.sort_values('cell_type', ascending=True)
        elif stat_col and sort_by == 'FDR':
            df = df.sort_values(stat_col, ascending=True)
        else:
            df = df.assign(_max_mean=df[means].max(axis=1)).sort_values(
                '_max_mean', ascending=False).drop(columns=['_max_mean'])
    else:
        ratio_col = params.get('ratio_col', 'prop_ratio')
        if ratio_col not in df.columns:
            return df.iloc[0:0]
        scale = _ratio_scale_of(df, params)[0]
        effect = prop_ratio_effect(df[ratio_col].to_numpy(), scale)
        effect.index = df.index
        df = df[df['cell_type'].notna() & effect.notna()]
        effect = effect.loc[df.index]
        sort_by = params.get('sort_by', 'ratio')
        if sort_by == 'cell type':
            df = df.sort_values('cell_type', ascending=True)
        elif stat_col and sort_by == 'FDR':
            df = df.sort_values(stat_col, ascending=True)
        else:
            df = df.assign(_abs=effect.abs())
            df = df.sort_values('_abs', ascending=False).drop(columns=['_abs'])

    top_n = int(params.get('top_n', 30) or 30)
    return df.head(top_n) if top_n > 0 else df


def render_composition(ax, df, params):
    """Composition plot을 ax에 그린다. 데이터가 없으면 안내 문구만 표시."""
    params = params or {}
    mode = params.get('mode', 'ratio')
    input_empty = df is None or len(df) == 0
    df = select_composition_rows(df, params)

    if df.empty:
        msg = ('No data to display\nAdjust filters' if input_empty
               else 'No valid data to display\n(check PropMean/PropRatio/FDR columns)')
        ax.text(0.5, 0.5, msg, ha='center', va='center', transform=ax.transAxes)
        return None

    fdr_col = params.get('fdr_col', 'fdr')
    fdr_threshold = float(params.get('fdr_threshold', 0.05))
    fdr_values = (pd.to_numeric(df[fdr_col], errors='coerce')
                  if fdr_col in df.columns else pd.Series(np.nan, index=df.index))

    if mode == 'means':
        means = [c for c in params.get('mean_columns', []) if c in df.columns]
        conditions = list(params.get('conditions', [])) or means
        if not means:
            ax.text(0.5, 0.5, 'No PropMean.<condition> columns found.',
                    ha='center', va='center', transform=ax.transAxes)
            return None

        n = len(df)
        x = np.arange(n)
        width = 0.8 / len(means)
        percent = bool(params.get('percent', True))
        for i, (col, label) in enumerate(zip(means, conditions)):
            vals = pd.to_numeric(df[col], errors='coerce').fillna(0.0).to_numpy(dtype=float)
            if percent:
                vals = vals * 100.0
            ax.bar(x + (i - (len(means) - 1) / 2) * width, vals, width,
                   label=str(label), color=_GROUP_COLORS[i % len(_GROUP_COLORS)],
                   edgecolor='white', linewidth=0.4)

        ax.set_xticks(x)
        labels = [str(v) for v in df['cell_type']]
        ax.set_xticklabels(labels, rotation=45, ha='right')
        ax.set_ylabel('Mean proportion (%)' if percent else 'Mean proportion')
        ax.set_xlabel(params.get('xlabel', 'Cell type'))
        if len(means) > 1:
            ax.legend(frameon=False, fontsize=8, title='Condition')
        if params.get('show_values', False):
            ax.margins(y=0.15)
        return None

    # ratio mode: a ratio is drawn as log2, so both directions are symmetric about 0
    scale, reverse, conditions = _ratio_scale_of(df, params)
    ratio = prop_ratio_effect(df[params.get('ratio_col', 'prop_ratio')].to_numpy(),
                              scale).fillna(0.0).to_numpy(dtype=float)
    n = len(df)
    y = np.arange(n)

    colors = []
    for val, fdr in zip(ratio, fdr_values.to_numpy()):
        if pd.isna(fdr) or fdr > fdr_threshold:
            colors.append(_RATIO_COLORS['ns'])
        elif val >= 0:
            colors.append(_RATIO_COLORS['up'])
        else:
            colors.append(_RATIO_COLORS['down'])

    ax.barh(y, ratio, color=colors, edgecolor='white', linewidth=0.4)
    ax.axvline(0, color='#555555', linewidth=0.8)

    ax.set_yticks(y)
    ax.set_yticklabels([str(v) for v in df['cell_type']])
    ax.set_xlabel(params.get('xlabel') or prop_ratio_label(
        scale, reverse, conditions))
    ax.set_ylabel('')
    ax.invert_yaxis()

    if params.get('show_values', True):
        span = max(np.nanmax(np.abs(ratio)) if n else 0.0, 1e-9)
        for yi, val, fdr in zip(y, ratio, fdr_values.to_numpy()):
            stars = fdr_stars(fdr)
            offset = span * 0.02 * (1 if val >= 0 else -1)
            ha = 'left' if val >= 0 else 'right'
            ax.text(val + offset, yi, stars, va='center', ha=ha, fontsize=8,
                    color='#333333')

    from matplotlib.patches import Patch
    ax.legend(handles=[
        Patch(color=_RATIO_COLORS['up'], label='Increased (FDR ≤ threshold)'),
        Patch(color=_RATIO_COLORS['down'], label='Decreased (FDR ≤ threshold)'),
        Patch(color=_RATIO_COLORS['ns'], label='Not significant'),
    ], frameon=False, fontsize=7, loc='lower right')
    ax.margins(x=0.12)
    return None
