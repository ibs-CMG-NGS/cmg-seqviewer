"""
Late-integration meta-analysis statistics.

여러 독립 데이터셋(코호트)에서 나온 유전자별 p-value / log2FC 를 결합해
메타 시그널을 산출한다. 원시 count 재처리 없이 이미 계산된 DE 통계만 사용한다.

- Fisher's method: p-value 유의성 크기를 결합
- Stouffer's method: 발현 변화 방향성(부호)까지 반영한 z-score 결합
- Random-effects (DerSimonian-Laird): log2FC + SE로 통합 효과크기·이질성(I²) 추정
"""
from typing import Optional, Sequence, Dict

import numpy as np
from scipy import stats as st


def random_effects(effects: Sequence[float],
                   ses: Sequence[float]) -> Optional[Dict[str, float]]:
    """DerSimonian-Laird random-effects 메타 분석 (효과크기 결합).

    각 연구의 효과크기(log2FC)와 표준오차(SE)를 역분산 가중으로 통합하고,
    연구 간 이질성(τ²)을 추가해 random-effects 통합 추정치를 낸다.

    Args:
        effects: 데이터셋별 log2FC. 검정 안 된 데이터셋은 NaN → 자동 제외.
        ses:     effects와 정렬된 데이터셋별 표준오차(lfcSE). ≤0/NaN도 제외.

    Returns:
        dict 또는 유효 데이터셋 2개 미만이면 None.
        키: meta_effect_log2fc, meta_effect_se, meta_ci_low, meta_ci_high,
            meta_pvalue_re, meta_i2, meta_effect_k
    """
    y = np.asarray(effects, dtype=float)
    s = np.asarray(ses, dtype=float)
    mask = np.isfinite(y) & np.isfinite(s) & (s > 0)
    y, s = y[mask], s[mask]
    k = int(y.size)
    if k < 2:
        return None

    v = s ** 2                      # 분산
    w = 1.0 / v                     # fixed-effect 가중
    sw = float(np.sum(w))
    y_fixed = float(np.sum(w * y) / sw)
    Q = float(np.sum(w * (y - y_fixed) ** 2))

    # DerSimonian-Laird τ²
    c = sw - float(np.sum(w ** 2)) / sw
    tau2 = max(0.0, (Q - (k - 1)) / c) if c > 0 else 0.0
    i2 = max(0.0, (Q - (k - 1)) / Q) * 100.0 if Q > 0 else 0.0

    # random-effects 가중
    w_re = 1.0 / (v + tau2)
    sw_re = float(np.sum(w_re))
    effect = float(np.sum(w_re * y) / sw_re)
    se = float(np.sqrt(1.0 / sw_re))
    z = effect / se if se > 0 else 0.0
    p_re = float(2.0 * st.norm.sf(abs(z)))

    return {
        'meta_effect_log2fc': effect,
        'meta_effect_se':     se,
        'meta_ci_low':        effect - 1.96 * se,
        'meta_ci_high':       effect + 1.96 * se,
        'meta_pvalue_re':     p_re,
        'meta_i2':            i2,
        'meta_effect_k':      k,
    }


def benjamini_hochberg(pvals: Sequence[float]) -> np.ndarray:
    """Benjamini-Hochberg FDR 보정. NaN은 그대로 통과.

    메타 p-value(예: Fisher 결합값)를 유전자 전체에 대해 다중검정 보정해
    메타 FDR을 산출할 때 사용한다.
    """
    p = np.asarray(pvals, dtype=float)
    out = np.full(p.shape, np.nan)
    finite = np.isfinite(p)
    q = p[finite]
    n = q.size
    if n == 0:
        return out
    order = np.argsort(q)
    ranked = q[order] * n / (np.arange(n) + 1)
    # 뒤에서부터 누적 최소로 단조성 보장
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adj = np.empty(n)
    adj[order] = np.clip(ranked, 0.0, 1.0)
    out[finite] = adj
    return out


def combine_pvalues(pvals: Sequence[float],
                    lfcs: Sequence[float]) -> Optional[Dict[str, float]]:
    """데이터셋 간 p-value / log2FC 를 메타 결합.

    Args:
        pvals: 데이터셋별 raw p-value (권장). 유전자가 검정되지 않은 데이터셋은
               NaN 으로 두면 자동 제외된다. 결합 후 메타 FDR은 호출부에서
               benjamini_hochberg() 로 별도 산출한다.
        lfcs:  pvals 와 정렬된 데이터셋별 log2 fold change.

    Returns:
        메타 통계 dict, 유효 데이터셋이 2개 미만이면 None.
        키: meta_pvalue_fisher, meta_pvalue_stouffer, meta_z,
            meta_log2fc_mean, meta_direction, meta_found_in
    """
    p = np.asarray(pvals, dtype=float)
    l = np.asarray(lfcs, dtype=float)
    mask = np.isfinite(p) & np.isfinite(l)
    p, l = p[mask], l[mask]
    k = int(p.size)
    if k < 2:
        return None

    # log(0)/무한대 방지
    p = np.clip(p, 1e-300, 1.0)

    # Fisher: X = -2 Σ ln(p) ~ chi2(2k)
    chi2 = -2.0 * float(np.sum(np.log(p)))
    fisher = float(st.chi2.sf(chi2, df=2 * k))

    # Stouffer (방향성 반영): 양측 p → |z|, 부호는 log2FC 에서
    #   z_i = Φ^-1(1 - p_i/2) * sign(lfc_i),  meta_z = Σ z_i / sqrt(k)
    z = st.norm.isf(p / 2.0) * np.sign(l)
    meta_z = float(np.sum(z) / np.sqrt(k))
    stouffer = float(2.0 * st.norm.sf(abs(meta_z)))

    signs = np.sign(l)
    concordant = bool(np.all(signs == signs[0]) and signs[0] != 0)

    return {
        'meta_pvalue_fisher': fisher,
        'meta_pvalue_stouffer': stouffer,
        'meta_z': meta_z,
        'meta_log2fc_mean': float(np.mean(l)),
        'meta_direction': 'concordant' if concordant else 'discordant',
        'meta_found_in': k,
    }


# ───────────────────────────────────────────── vectorized (genes × studies)
# Same formulas as combine_pvalues() / random_effects() above, applied to whole
# matrices at once (rows = genes/terms, columns = studies, NaN = not tested).
# The scalar versions stay as the readable reference; tests pin both to equal.

#: random-effects options: between-study variance and confidence interval
TAU2_METHODS = ("DL", "REML")
CI_METHODS = ("wald", "hksj", "hksj_mod")


def combine_pvalues_matrix(P: np.ndarray, L: np.ndarray,
                           weights: Optional[Sequence[float]] = None) -> Dict[str, np.ndarray]:
    """Row-wise Fisher / directional Stouffer. Rows with < 2 usable studies → NaN.

    ``weights``: one Stouffer weight per study (e.g. √n), Σ w·z / √Σ w² over the
    studies that measured the gene; None = equal weights. Fisher has no weights.

    Returns arrays: fisher, stouffer, z, lfc_mean, concordant (bool), k (int).
    """
    P = np.asarray(P, dtype=float)
    L = np.asarray(L, dtype=float)
    mask = np.isfinite(P) & np.isfinite(L)
    k = mask.sum(axis=1)
    ok = k >= 2
    p = np.where(mask, np.clip(np.where(mask, P, 1.0), 1e-300, 1.0), 1.0)
    l = np.where(mask, L, 0.0)
    kk = np.where(ok, k, 2)

    chi2 = -2.0 * np.sum(np.where(mask, np.log(p), 0.0), axis=1)
    fisher = st.chi2.sf(chi2, df=2 * kk)
    z_i = np.where(mask, st.norm.isf(p / 2.0) * np.sign(l), 0.0)
    if weights is None:
        z = np.sum(z_i, axis=1) / np.sqrt(kk)
    else:
        w = np.asarray(weights, dtype=float)
        if w.shape != (P.shape[1],) or not (np.isfinite(w) & (w > 0)).all():
            raise ValueError("weights: one positive number per study")
        norm = np.sqrt((mask * w ** 2).sum(axis=1))
        z = (z_i * w).sum(axis=1) / np.where(norm > 0, norm, 1.0)
    stouffer = 2.0 * st.norm.sf(np.abs(z))
    lfc_mean = np.sum(l, axis=1) / np.where(k > 0, k, 1)

    signs = np.where(mask, np.sign(l), np.nan)
    pos = np.sum(signs > 0, axis=1)
    neg = np.sum(signs < 0, axis=1)
    concordant = ((pos == k) | (neg == k)) & (k > 0)

    nan = np.full(P.shape[0], np.nan)
    return {
        "fisher": np.where(ok, fisher, nan),
        "stouffer": np.where(ok, stouffer, nan),
        "z": np.where(ok, z, nan),
        "lfc_mean": np.where(ok, lfc_mean, nan),
        "concordant": concordant & ok,
        "k": k,
        "ok": ok,
    }


def _reml_tau2(y: np.ndarray, v: np.ndarray, mask: np.ndarray, start: np.ndarray,
               max_iter: int = 200, tol: float = 1e-10):
    """Row-wise REML estimate of τ² by Fisher scoring (as metafor's ``rma``).

    ``v`` is inf where not measured. Returns ``(tau2, converged)``.
    """
    # scale each row by its median variance, so the tolerance means the same for all
    scale = np.nanmedian(np.where(mask, v, np.nan), axis=1)
    y = y / np.sqrt(scale)[:, None]
    v = v / scale[:, None]
    t = np.maximum(start / scale, 0.0)
    done = np.zeros(len(t), dtype=bool)
    step_size = np.ones(len(t))
    previous = np.zeros(len(t))
    for _ in range(max_iter):
        i = np.flatnonzero(~done)
        if not i.size:
            break
        w = np.where(mask[i], 1.0 / (v[i] + t[i, None]), 0.0)
        s1, s2, s3 = w.sum(axis=1), (w ** 2).sum(axis=1), (w ** 3).sum(axis=1)
        mu = (w * y[i]).sum(axis=1) / s1
        score = (w ** 2 * (y[i] - mu[:, None]) ** 2).sum(axis=1) - (s1 - s2 / s1)
        info = s2 - 2.0 * s3 / s1 + (s2 / s1) ** 2
        step = score / info
        # a step that turns back is an overshoot: shorten the steps of that row
        step_size[i] = np.where(step * previous[i] < 0, step_size[i] * 0.5, step_size[i])
        new = np.maximum(t[i] + step_size[i] * step, 0.0)
        done[i] = np.abs(new - t[i]) <= tol * (1.0 + t[i])
        previous[i] = step
        t[i] = new
    return t * scale, done


def random_effects_matrix(Y: np.ndarray, S: np.ndarray, method: str = "DL",
                          ci: str = "wald") -> Dict[str, np.ndarray]:
    """Row-wise random-effects meta-analysis. Rows with < 2 usable studies → NaN.

    ``method``: τ² by DerSimonian-Laird ("DL") or "REML" (a row that does not
    converge falls back to DL; ``fallback`` marks it).
    ``ci``: "wald" (normal), "hksj" (Hartung-Knapp-Sidik-Jonkman: t with k-1
    degrees of freedom and a variance scaled by the observed spread) or
    "hksj_mod" (the same, never narrower than the unscaled variance allows).

    Returns arrays: effect, se, ci_low, ci_high, p, i2, tau2, k, ok, fallback,
    pi_low, pi_high (95% prediction interval, t with k-2 df; NaN for k < 3).
    """
    if method not in TAU2_METHODS:
        raise ValueError(f"method must be one of {TAU2_METHODS}, got {method!r}")
    if ci not in CI_METHODS:
        raise ValueError(f"ci must be one of {CI_METHODS}, got {ci!r}")
    Y = np.asarray(Y, dtype=float)
    S = np.asarray(S, dtype=float)
    mask = np.isfinite(Y) & np.isfinite(S) & (S > 0)
    k = mask.sum(axis=1)
    ok = k >= 2
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(mask, S ** 2, np.inf)
        w = np.where(mask, 1.0 / v, 0.0)
        y = np.where(mask, Y, 0.0)
        sw = w.sum(axis=1)
        y_fixed = (w * y).sum(axis=1) / sw
        Q = (w * (y - y_fixed[:, None]) ** 2 * mask).sum(axis=1)
        c = sw - (w ** 2).sum(axis=1) / sw
        tau2 = np.where(c > 0, np.maximum(0.0, (Q - (k - 1)) / c), 0.0)
        i2 = np.where(Q > 0, np.maximum(0.0, (Q - (k - 1)) / Q) * 100.0, 0.0)
        fallback = np.zeros(len(k), dtype=bool)
        if method == "REML" and ok.any():
            reml, converged = _reml_tau2(y[ok], v[ok], mask[ok], tau2[ok])
            converged &= np.isfinite(reml)
            tau2[ok] = np.where(converged, reml, tau2[ok])
            fallback[ok] = ~converged
        w_re = np.where(mask, 1.0 / (v + tau2[:, None]), 0.0)
        sw_re = w_re.sum(axis=1)
        effect = (w_re * y).sum(axis=1) / sw_re
        se = np.sqrt(1.0 / sw_re)
        pi_half = np.where(k >= 3, st.t.ppf(0.975, np.maximum(k - 2, 1))
                           * np.sqrt(tau2 + se ** 2), np.nan)
        if ci != "wald":
            q = (w_re * (y - effect[:, None]) ** 2).sum(axis=1) / np.maximum(k - 1, 1)
            se = se * np.sqrt(np.maximum(q, 1.0) if ci == "hksj_mod" else q)
        z = np.where(se > 0, effect / se, 0.0)
    if ci == "wald":
        p, half = 2.0 * st.norm.sf(np.abs(z)), 1.96 * se
    else:
        df = np.maximum(k - 1, 1)
        p, half = 2.0 * st.t.sf(np.abs(z), df), st.t.ppf(0.975, df) * se
    nan = np.full(Y.shape[0], np.nan)
    pick = lambda a: np.where(ok, a, nan)   # noqa: E731
    return {
        "effect": pick(effect), "se": pick(se),
        "ci_low": pick(effect - half), "ci_high": pick(effect + half),
        "p": pick(p), "i2": pick(i2), "tau2": pick(tau2), "k": k, "ok": ok,
        "pi_low": pick(effect - pi_half), "pi_high": pick(effect + pi_half),
        "fallback": fallback,
    }


def leave_one_out_matrix(Y: np.ndarray, S: np.ndarray, method: str = "DL"):
    """Largest change of the random-effects estimate when one study is dropped.

    Returns ``(max_abs_delta, column_index)`` per row; NaN / -1 where fewer than
    3 usable studies (dropping one would leave < 2).
    """
    Y = np.asarray(Y, dtype=float)
    S = np.asarray(S, dtype=float)
    full = random_effects_matrix(Y, S, method)["effect"]
    n_rows, n_cols = Y.shape
    deltas = np.full((n_rows, n_cols), np.nan)
    mask = np.isfinite(Y) & np.isfinite(S) & (S > 0)
    k = mask.sum(axis=1)
    for j in range(n_cols):
        Yj = Y.copy()
        Yj[:, j] = np.nan
        eff = random_effects_matrix(Yj, S, method)["effect"]
        deltas[:, j] = np.where(mask[:, j] & (k >= 3), np.abs(eff - full), np.nan)
    has = np.isfinite(deltas).any(axis=1)
    best = np.where(has, np.nanargmax(np.where(np.isfinite(deltas), deltas, -np.inf), axis=1), -1)
    max_delta = np.where(has, np.nanmax(np.where(np.isfinite(deltas), deltas, -np.inf), axis=1), np.nan)
    return max_delta, best
