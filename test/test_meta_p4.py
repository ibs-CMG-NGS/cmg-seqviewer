"""Roadmap P4: statistical soundness of the meta-analysis.

- vectorized statistics equal reference implementations (scipy, statsmodels)
- directional Stouffer is the default significance; Fisher ignores direction
- experiments (recorded experiment_id) count once — simulated type I error / power
- significant-only GO lists are left out of the term combination by default
"""
import numpy as np
import pandas as pd
import pytest
from scipy import stats as st

from models.data_models import Dataset, DatasetType
from services.meta_analysis_service import (MetaAnalysisService, experiment_units,
                                            primary_fdr_column, result_payload)
from utils.meta_stats import (benjamini_hochberg, combine_pvalues_matrix,
                              leave_one_out_matrix, random_effects_matrix)
from meta_fixtures import GO_TERMS, de_datasets, go_datasets

RNG = np.random.default_rng(20261211)


# ── reference implementations ────────────────────────────────────────────────

def test_fisher_and_stouffer_match_scipy():
    P = RNG.uniform(1e-12, 1, (300, 4))
    L = RNG.normal(0, 2, (300, 4))
    out = combine_pvalues_matrix(P, L)
    for i in range(300):
        fisher = st.combine_pvalues(P[i], method="fisher").pvalue
        # our Stouffer: signed z from two-sided p; scipy takes one-sided p
        one_sided = st.norm.sf(st.norm.isf(P[i] / 2) * np.sign(L[i]))
        z = st.combine_pvalues(one_sided, method="stouffer").statistic
        np.testing.assert_allclose(out["fisher"][i], fisher, rtol=1e-8)
        np.testing.assert_allclose(out["stouffer"][i], 2 * st.norm.sf(abs(z)), rtol=1e-8)


def test_random_effects_matches_statsmodels():
    from statsmodels.stats.meta_analysis import combine_effects
    Y = RNG.normal(0, 1.5, (200, 5))
    S = RNG.uniform(0.1, 1.0, (200, 5))
    out = random_effects_matrix(Y, S)
    truncated = 0
    for i in range(200):
        ref = combine_effects(Y[i], S[i] ** 2, method_re="dl")
        if ref.tau2 < 0:
            # statsmodels leaves the DL moment estimate negative; DerSimonian-Laird
            # truncates tau2 at 0, i.e. the fixed-effect estimate
            truncated += 1
            assert out["tau2"][i] == 0 and out["i2"][i] == 0
            np.testing.assert_allclose(out["effect"][i], ref.mean_effect_fe, rtol=1e-8)
            np.testing.assert_allclose(out["se"][i], ref.sd_eff_w_fe, rtol=1e-8)
            continue
        np.testing.assert_allclose(out["effect"][i], ref.mean_effect_re, rtol=1e-8)
        np.testing.assert_allclose(out["se"][i], ref.sd_eff_w_re, rtol=1e-8)
        np.testing.assert_allclose(out["tau2"][i], ref.tau2, rtol=1e-8, atol=1e-12)
        np.testing.assert_allclose(out["i2"][i], ref.i2 * 100, rtol=1e-8, atol=1e-10)
    assert 0 < truncated < 200          # both branches exercised


def test_leave_one_out_names_the_outlier():
    Y = np.array([[1.0, 1.1, 0.9, 5.0]])
    S = np.full_like(Y, 0.2)
    delta, best = leave_one_out_matrix(Y, S)
    assert best[0] == 3 and delta[0] > 0.5
    d2, b2 = leave_one_out_matrix(Y[:, :2], S[:, :2])      # < 3 studies: not computed
    assert np.isnan(d2[0]) and b2[0] == -1


# ── direction ────────────────────────────────────────────────────────────────

def test_opposite_directions_are_fisher_only():
    P = np.array([[1e-8, 1e-8], [1e-8, 1e-8]])
    L = np.array([[2.0, -2.0], [2.0, 2.0]])
    out = combine_pvalues_matrix(P, L)
    assert out["fisher"][0] < 1e-10                      # any direction: significant
    assert out["stouffer"][0] == pytest.approx(1.0)      # directional: cancels
    assert out["stouffer"][1] < 1e-10 and out["concordant"][1] and not out["concordant"][0]


def _de(name, lfc, p, se=0.3, exp=""):
    genes = [f"G{i}" for i in range(len(lfc))]
    df = pd.DataFrame({"gene_id": genes, "symbol": genes, "log2fc": lfc, "pvalue": p,
                       "adj_pvalue": p, "lfcse": se})
    return Dataset(name=name, dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION,
                   dataframe=df, metadata={"organism": "human", "experiment_id": exp})


def test_default_significance_is_directional():
    a = _de("A", [3.0, 3.0], [1e-9, 1e-9])
    b = _de("B", [3.0, -3.0], [1e-9, 1e-9])
    r = MetaAnalysisService().gene_meta([a, b], log2fc_min=0)
    t = r.table.set_index("symbol")
    assert primary_fdr_column(t.columns) == "meta_fdr_stouffer"
    assert t.loc["G0", "meta_fdr_stouffer"] < 0.05 and t.loc["G1", "meta_fdr_stouffer"] > 0.5
    assert t.loc["G1", "meta_fdr_fisher"] < 0.05
    counts = result_payload(r)["meta_counts"]
    assert (counts["significant"], counts["significant_fisher"], counts["discordant"]) == (1, 2, 0)


# ── experiments count once ───────────────────────────────────────────────────

def test_shared_experiment_contributes_one_comparison():
    a1 = _de("A 24h", [3.0, 1.0], [1e-9, 0.2], exp="exp-a")
    a2 = _de("A 48h", [-3.0, 1.0], [1e-9, 0.2], exp="EXP-A")
    b = _de("B", [3.0, 1.0], [1e-9, 0.2], exp="exp-b")
    svc = MetaAnalysisService()
    r = svc.gene_meta([a1, a2, b], log2fc_min=0)
    t = r.table.set_index("symbol")
    assert t.loc["G0", "meta_found_in"] == "2/2" and t.loc["G0", "meta_n_experiments"] == 2
    assert t.loc["G0", "meta_direction"] == "concordant"        # used A 24h, not A 48h
    assert "A 48h_log2FC" in t.columns                            # still shown
    assert r.summary["experiments"][0] == {"datasets": ["A 24h", "A 48h"], "used": "A 24h"}
    assert r.recipe["representatives"] == ["A 24h"]
    assert "One Comparison per Experiment" in [n.title for n in r.notices]
    r2 = svc.gene_meta([a1, a2, b], log2fc_min=0, representatives=["A 48h"])
    assert r2.table.set_index("symbol").loc["G0", "meta_direction"] == "discordant"


def test_one_experiment_gives_no_combined_p():
    a1 = _de("A 24h", [3.0, 1.0], [1e-9, 0.2], exp="e")
    a2 = _de("A 48h", [3.0, 1.0], [1e-9, 0.2], exp="e")
    svc = MetaAnalysisService()
    r = svc.gene_meta([a1, a2], log2fc_min=0)
    assert not any(c.startswith("meta_") for c in r.table.columns)
    assert [n.title for n in r.notices] == ["Only One Experiment"]
    # same table as Compare, named like a Compare sheet (no Meta Volcano on it)
    assert r.title == "Comparison: Statistics (2 datasets, one experiment)"
    pd.testing.assert_frame_equal(r.table, svc.gene_meta([a1, a2], log2fc_min=0,
                                                         meta_stats=False).table)
    assert result_payload(r)["meta_counts"]["significant"] == 0


def test_three_experiments_add_leave_one_out_and_no_few_notice():
    a = _de("A", [1.0, 2.0, 0.5], [1e-4, 1e-6, 0.3], exp="a")
    b = _de("B", [1.2, 2.2, -0.5], [1e-4, 1e-6, 0.3], exp="b")
    c = _de("C", [4.0, 1.8, 0.1], [1e-9, 1e-6, 0.3], exp="c")
    r = MetaAnalysisService().gene_meta([a, b, c], log2fc_min=0)
    assert {"meta_loo_max_delta", "meta_loo_dataset", "meta_fdr_re"} <= set(r.table.columns)
    assert r.table.set_index("symbol").loc["G0", "meta_loo_dataset"] == "C"   # the outlier
    assert "Few Experiments" not in [n.title for n in r.notices]
    ds = de_datasets()
    r2 = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"]])
    assert "meta_loo_max_delta" not in r2.table.columns
    assert "Few Experiments" in [n.title for n in r2.notices]


def test_name_guess_never_changes_the_numbers():
    a = _de("X vs Control", [3.0, 1.0], [1e-9, 0.2])
    b = _de("Y vs Control", [3.0, 1.0], [1e-9, 0.2])
    units = experiment_units([a, b])
    assert [u.members for u in units] == [["X vs Control"], ["Y vs Control"]]


# ── simulation: type I error and power ───────────────────────────────────────

def _simulate(n_genes, n_reps, comparisons=(2, 3, 4), rho=0.5, signal=0, shift=3.0, seed=0):
    """z per comparison; comparisons of one experiment share a control (corr = rho)."""
    rng = np.random.default_rng(seed)
    rep_cols, all_p, all_l = [], [], []
    col = 0
    blocks_p, blocks_l = [], []
    for c in comparisons:
        shared = rng.standard_normal((n_reps, n_genes, 1))
        own = rng.standard_normal((n_reps, n_genes, c))
        z = np.sqrt(rho) * shared + np.sqrt(1 - rho) * own
        z[:, :signal, :] += shift
        blocks_p.append(2 * st.norm.sf(np.abs(z)))
        blocks_l.append(z)
        rep_cols.append(col)
        col += c
    P = np.concatenate(blocks_p, axis=2).reshape(-1, col)
    L = np.concatenate(blocks_l, axis=2).reshape(-1, col)
    return P, L, rep_cols


@pytest.mark.parametrize("method", ["stouffer", "fisher"])
def test_type_one_error_experiment_unit_vs_all_comparisons(method):
    P, L, reps = _simulate(n_genes=10_000, n_reps=20)
    unit = combine_pvalues_matrix(P[:, reps], L[:, reps])[method]
    naive = combine_pvalues_matrix(P, L)[method]
    rate_unit = float(np.mean(unit < 0.05))
    rate_naive = float(np.mean(naive < 0.05))
    assert 0.04 <= rate_unit <= 0.06, rate_unit
    assert rate_naive > 0.08, rate_naive          # treating comparisons as independent inflates


def test_power_on_consistent_signal():
    n_genes, signal = 10_000, 200
    P, L, reps = _simulate(n_genes=n_genes, n_reps=1, signal=signal, shift=3.0, seed=3)
    fdr = benjamini_hochberg(combine_pvalues_matrix(P[:, reps], L[:, reps])["stouffer"])
    recovered = float(np.mean(fdr[:signal] <= 0.05))
    false = float(np.mean(fdr[signal:] <= 0.05))
    assert recovered >= 0.8, recovered
    assert false < 0.01


# ── GO lists that keep only significant terms ────────────────────────────────

def test_truncated_go_lists_are_left_out_by_default():
    go = go_datasets()
    svc = MetaAnalysisService()
    datasets = [go["GO_1"], go["GO_2"], go["GO_3"]]          # GO_3 is significant-only
    r = svc.term_meta(datasets, GO_TERMS)
    assert "Significant-only GO Lists" in [n.title for n in r.notices]
    assert r.table["meta_found_in"].dropna().str.endswith("/2").all()
    assert "GO_3_fe" in r.table.columns                       # columns kept for reference
    assert r.title == "Meta-analysis: GO Terms (3 datasets)"
    only_one = svc.term_meta([go["GO_1"], go["GO_3"]], GO_TERMS)      # 1 usable list left
    assert only_one.title == "Comparison: GO Terms (2 datasets, no combined statistics)"
    r_all = svc.term_meta(datasets, GO_TERMS, include_truncated=True)
    assert r_all.table["meta_found_in"].dropna().str.endswith("/3").any()
    assert r_all.recipe["include_truncated"] is True
    # Compare (merge only) is untouched by this rule
    assert not [n for n in svc.term_meta(datasets, GO_TERMS, meta_stats=False).notices]


# ── interfaces ───────────────────────────────────────────────────────────────

def test_mcp_representatives_and_truncated(tmp_path):
    from mcp_server import MCPPolicy, MCPToolService
    svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None))
    a1 = _de("A 24h", [3.0, 1.0], [1e-9, 0.2], exp="e")
    a2 = _de("A 48h", [-3.0, 1.0], [1e-9, 0.2], exp="e")
    b = _de("B", [3.0, 1.0], [1e-9, 0.2], exp="f")
    h = [svc.registry.add(d, "test") for d in (a1, a2, b)]
    out = svc.meta_genes(h, log2fc_min=0, representatives=[h[1]])
    assert out["n_experiments"] == 2 and out["recipe"]["representatives"] == ["A 48h"]
    assert "e" not in [n["text"] for n in out["notices"]]
    go = go_datasets()
    hg = [svc.registry.add(go[k], "test") for k in ("GO_1", "GO_2", "GO_3")]
    assert svc.meta_terms(hg, term_ids=GO_TERMS)["n_experiments"] == 2
    assert svc.meta_terms(hg, term_ids=GO_TERMS, include_truncated=True)["n_experiments"] == 3


def test_meta_dialog_offers_representatives_and_truncated_option(qtbot):
    pytest.importorskip("PyQt6")
    from gui.meta_analysis_dialog import MetaAnalysisDialog
    datasets = {"A 24h": _de("A 24h", [1.0], [0.01], exp="e"),
                "A 48h": _de("A 48h", [1.0], [0.01], exp="e"),
                "B": _de("B", [1.0], [0.01], exp="f")}
    dlg = MetaAnalysisDialog(datasets)
    qtbot.addWidget(dlg)
    dlg.set_checked(["A 24h", "A 48h", "B"])
    assert dlg.rep_box.isVisibleTo(dlg) and len(dlg._rep_combos) == 1
    next(iter(dlg._rep_combos.values())).setCurrentText("A 48h")
    assert dlg.params()["representatives"] == ["A 48h"]
    assert "2 experiments" in dlg.experiment_label.text()
    dlg.set_checked(["A 24h", "A 48h"])
    assert "Same experiment" in dlg.experiment_label.text()

    dlg2 = MetaAnalysisDialog(go_datasets())
    qtbot.addWidget(dlg2)
    dlg2.terms_radio.setChecked(True)
    dlg2.set_checked(["GO_1", "GO_2", "GO_3"])
    assert dlg2.truncated_names() == ["GO_3"]
    assert "left out" in dlg2.experiment_label.text()
    dlg2.include_truncated_check.setChecked(True)
    assert dlg2.params()["include_truncated"] is True
