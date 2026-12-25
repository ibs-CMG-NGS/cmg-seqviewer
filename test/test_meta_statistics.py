"""Meta-analysis options: REML, Hartung-Knapp, prediction interval, sample-size weights,
and a standard error taken from the test statistic."""
import dataclasses
import json

import numpy as np
import pandas as pd
import pytest
from scipy import stats as st
from scipy.optimize import minimize_scalar

import cli
from meta_fixtures import de_datasets, go_datasets
from models.data_models import Dataset, DatasetType as T, PreloadedDatasetMetadata
from services import meta_recipe as mr
from services.capabilities import Context, capabilities
from services.database_service import DatabaseService
from services.meta_analysis_service import (MetaAnalysisService, effective_sample_size,
                                            implied_se)
from utils.database_manager import DatabaseManager
from utils.meta_stats import (benjamini_hochberg, combine_pvalues_matrix, random_effects_matrix)

# BCG vaccine trials (metafor's dat.bcg): tpos, tneg, cpos, cneg
BCG = np.array([[4, 119, 11, 128], [6, 300, 29, 274], [3, 228, 11, 209], [62, 13536, 248, 12619],
                [33, 5036, 47, 5761], [180, 1361, 372, 1079], [8, 2537, 10, 619],
                [505, 87886, 499, 87892], [29, 7470, 45, 7232], [17, 1699, 65, 1600],
                [186, 50448, 141, 27197], [5, 2493, 3, 2338], [27, 16886, 29, 17825]], float)


def _bcg():
    a, b, c, d = BCG.T
    return (np.log(a / (a + b) / (c / (c + d)))[None],
            np.sqrt(1 / a - 1 / (a + b) + 1 / c - 1 / (c + d))[None])


# ── statistics ───────────────────────────────────────────────────────────────
def test_reml_and_hartung_knapp_match_the_published_metafor_example():
    # metafor documentation: rma(yi, vi, data=dat) and rma(..., test="knha")
    r = random_effects_matrix(*_bcg(), method="REML")
    assert [round(float(r[k][0]), 4) for k in ("effect", "se", "ci_low", "ci_high", "tau2")] == [
        -0.7145, 0.1798, -1.0669, -0.3622, 0.3132]
    r = random_effects_matrix(*_bcg(), method="REML", ci="hksj")
    assert [round(float(r[k][0]), 4) for k in ("effect", "se")] == [-0.7145, 0.1808]
    assert float(r["p"][0]) == pytest.approx(0.0019, abs=5e-5)


def _nll(t, y, v):
    w = 1 / (v + t)
    mu = (w * y).sum() / w.sum()
    return .5 * (np.log(v + t).sum() + np.log(w.sum()) + (w * (y - mu) ** 2).sum())


def test_reml_is_the_maximum_of_the_restricted_likelihood():
    r = np.random.default_rng(0)
    for k in (2, 3, 5):
        se = r.uniform(.05, .8, (60, k))
        y = r.normal(0, 1, (60, k)) * r.choice([0, .3, 1, 3], (60, 1)) + r.normal(size=(60, k)) * se
        out = random_effects_matrix(y, se, "REML")
        grid = np.concatenate([[0], np.geomspace(1e-6, 200, 300)])
        for i in np.flatnonzero(~out["fallback"]):
            f = [_nll(t, y[i], se[i] ** 2) for t in grid]
            j = int(np.argmin(f))
            best = minimize_scalar(_nll, args=(y[i], se[i] ** 2), method="bounded",
                                   bounds=(grid[max(j - 1, 0)], grid[min(j + 1, 300)]),
                                   options={"xatol": 1e-12}).fun
            assert _nll(out["tau2"][i], y[i], se[i] ** 2) <= min(best, f[0]) + 1e-7


def test_hartung_knapp_covers_better_with_few_studies():
    r = np.random.default_rng(1)
    se = r.uniform(.1, .5, (4000, 3))
    y = 1 + r.normal(0, .5, se.shape) + r.normal(size=se.shape) * se
    cover = {}
    for ci in ("wald", "hksj", "hksj_mod"):
        x = random_effects_matrix(y, se, "REML", ci)
        cover[ci] = np.mean((x["ci_low"] <= 1) & (x["ci_high"] >= 1))
    assert cover["wald"] < .87 and cover["hksj"] > .91 and cover["hksj_mod"] > .95


def test_modified_interval_is_never_narrower_than_the_unscaled_one():
    y, se = np.array([[1.0, 1.0001, 0.9999]]), np.full((1, 3), .3)       # by chance almost equal
    plain, mod = (random_effects_matrix(y, se, "DL", c) for c in ("hksj", "hksj_mod"))
    assert plain["se"][0] < .001 < mod["se"][0] == pytest.approx(.3 / np.sqrt(3))


def test_prediction_interval_needs_three_studies():
    y, se = np.array([[1., 2., np.nan], [1., 2., 4.]]), np.full((2, 3), .2)
    r = random_effects_matrix(y, se)
    assert np.isnan(r["pi_low"][0]) and np.isfinite(r["effect"][0])
    assert r["pi_low"][1] < r["ci_low"][1] and r["pi_high"][1] > r["ci_high"][1]


def test_weighted_stouffer_matches_scipy_and_ignores_missing_studies():
    r = np.random.default_rng(2)
    p, lfc, w = r.uniform(.001, 1, (10, 4)), np.abs(r.normal(size=(10, 4))), np.array([2., 3., 1., 5.])
    got = combine_pvalues_matrix(p, lfc, w)
    for i in range(10):
        z = st.combine_pvalues(p[i] / 2, method="stouffer", weights=w)[0]
        assert got["z"][i] == pytest.approx(z, abs=1e-9)
    p[0, 2] = np.nan
    keep = [0, 1, 3]
    assert combine_pvalues_matrix(p, lfc, w)["z"][0] == pytest.approx(
        combine_pvalues_matrix(p[:1, keep], lfc[:1, keep], w[keep])["z"][0])
    np.testing.assert_allclose(combine_pvalues_matrix(p, lfc, np.full(4, 7.))["stouffer"],
                               combine_pvalues_matrix(p, lfc)["stouffer"])


def test_effective_sample_size():
    assert effective_sample_size((4, 4)) == 8
    assert effective_sample_size((3, 30)) == pytest.approx(10.909, abs=1e-3)
    assert effective_sample_size((0, 4)) is None and effective_sample_size(None) is None


# ── standard error from the statistic ────────────────────────────────────────
def test_se_comes_from_a_signed_statistic_only():
    lfc, se = np.array([1., -2., .5, 0.]), np.array([.2, .4, .1, .3])
    df = pd.DataFrame({"log2fc": lfc, "stat": lfc / se})
    np.testing.assert_allclose(implied_se(df)[:3], se[:3])
    assert np.isnan(implied_se(df)[3])                                   # 0/0: unknown
    assert implied_se(df.assign(stat=np.abs(df["stat"]))) is None        # F or LRT statistic
    assert implied_se(df.drop(columns="stat")) is None


def test_limma_table_enters_the_random_effects_result():
    ds = de_datasets()
    full = MetaAnalysisService().gene_meta([ds["DE_A"], ds["DE_B"]], log2fc_min=0, adj_pvalue_max=1)
    b = ds["DE_B"].dataframe
    limma = dataclasses.replace(ds["DE_B"], dataframe=b.assign(
        stat=b["log2fc"] / b["lfcse"]).drop(columns="lfcse"))
    result = MetaAnalysisService().gene_meta([ds["DE_A"], limma], log2fc_min=0, adj_pvalue_max=1)
    pd.testing.assert_series_equal(result.table["meta_effect_log2fc"], full.table["meta_effect_log2fc"])
    assert any("DE_B" in n.text and "statistic" in n.text for n in result.notices)
    np.testing.assert_allclose(result.table["DE_B_lfcSE"], full.table["DE_B_lfcSE"])
    caps = {c.key: c for c in capabilities(Context(loaded=(ds["DE_A"], limma)))}
    assert caps["meta_analysis"].state == "ready"


# ── service, recipe ──────────────────────────────────────────────────────────
def _three():
    ds = de_datasets()
    se = ds["DE_A"].dataframe["lfcse"].median()
    c = ds["DE_C"]
    return [ds["DE_A"], ds["DE_B"], dataclasses.replace(c, dataframe=c.dataframe.assign(lfcse=se))]


def _run(datasets, **options):
    return MetaAnalysisService().gene_meta(datasets, log2fc_min=0, adj_pvalue_max=1, **options)


def test_options_change_only_their_own_columns_and_are_named_in_the_table():
    base = _run(_three()).table
    assert "meta_method" not in base and "meta_pi_low" not in base
    re_ = _run(_three(), tau2_method="REML", ci_method="hksj_mod", prediction_interval=True).table
    same = [c for c in base if not c.startswith(("meta_effect", "meta_ci", "meta_pvalue_re",
                                                 "meta_fdr_re", "meta_loo"))]
    pd.testing.assert_frame_equal(re_[same], base[same])
    assert not np.allclose(re_["meta_pvalue_re"], base["meta_pvalue_re"], equal_nan=True)
    assert set(re_["meta_method"]) == {"REML random effects, modified Hartung–Knapp CI"}
    assert re_["meta_pi_low"].notna().any()

    sizes = {"DE_A": (20, 20), "DE_B": (3, 3), "DE_C": (3, 3)}
    w = _run(_three(), stouffer_weights="sample_size", sample_sizes=sizes)
    assert not np.allclose(w.table["meta_pvalue_stouffer"], base["meta_pvalue_stouffer"], equal_nan=True)
    np.testing.assert_allclose(w.table["meta_pvalue_fisher"], base["meta_pvalue_fisher"])
    np.testing.assert_allclose(w.table["meta_fdr_stouffer"],
                               benjamini_hochberg(w.table["meta_pvalue_stouffer"]))
    assert w.recipe["sample_sizes"]["DE_A"] == [20, 20]


def test_a_missing_sample_size_gives_equal_weights_and_says_so():
    base = _run(_three()).table
    out = _run(_three(), stouffer_weights="sample_size", sample_sizes={"DE_A": (4, 4)})
    pd.testing.assert_frame_equal(out.table, base)
    notice = next(n for n in out.notices if n.title == "Sample Sizes Missing")
    assert "DE_B" in notice.text and "DE_A" not in notice.text


def test_unknown_option_is_refused():
    with pytest.raises(ValueError, match="REML"):
        _run(_three(), tau2_method="PM")


def test_terms_can_be_weighted_too():
    go = list(go_datasets().values())[:2]
    ids = MetaAnalysisService.all_term_ids(go)
    run = lambda **k: MetaAnalysisService().term_meta(go, ids, include_truncated=True, **k)  # noqa: E731
    base, w = run().table, run(stouffer_weights="sample_size", sample_sizes={
        go[0].name: (30, 30), go[1].name: (3, 3)}).table
    assert not np.allclose(base["meta_pvalue_stouffer"], w["meta_pvalue_stouffer"], equal_nan=True)
    assert "Stouffer weighted by sample size" in set(w["meta_method"].dropna())


@pytest.fixture
def database(tmp_path):
    manager, ids = DatabaseManager(database_dir=tmp_path / "db"), []
    for ds in _three():
        meta = PreloadedDatasetMetadata(dataset_id="", alias=ds.name, original_filename="f",
                                        dataset_type=ds.dataset_type)
        assert manager.import_dataset(ds, meta)
        ids.append(meta.dataset_id)
    return str(tmp_path / "db"), ids


def test_stored_result_recomputes_with_its_options(database):
    folder, ids = database
    db = DatabaseService(folder)
    db.edit(ids, {"n_case": "4", "n_control": 5}, apply=True)
    datasets = [db.load(i) for i in ids]
    result = _run(datasets, tau2_method="REML", ci_method="hksj", stouffer_weights="sample_size",
                  prediction_interval=True)
    recipe = json.loads(json.dumps(mr.build_recipe(result, datasets)))
    db.edit(ids, {"n_case": 9}, apply=True)                    # the recorded counts are used
    again, notes = mr.recompute(recipe, DatabaseManager(database_dir=folder).load_dataset)
    assert mr.compare_tables(result.table, again.table)["identical"] and not notes
    text = mr.describe_recipe(recipe)
    assert "REML, Hartung–Knapp CI" in text and "DE_A 4/5" in text


# ── the number of samples in the metadata ────────────────────────────────────
def test_sample_counts_fall_back_to_the_sample_lists():
    meta = PreloadedDatasetMetadata.from_dict({
        "dataset_id": "1", "alias": "a", "original_filename": "f",
        "dataset_type": "differential_expression", "samples_case": ["a", "b", "c"],
        "samples_control": ["d", "e"], "n_case": "x"})
    assert meta.sample_counts() == (3, 2) and "n_case" not in meta.to_disk_dict()
    meta.n_case = 7
    assert meta.sample_counts() == (7, 2)
    assert PreloadedDatasetMetadata.from_dict(meta.to_disk_dict()).sample_counts() == (7, 2)


def test_cli_edits_and_uses_the_counts(database, capsys):
    folder, ids = database
    common = ["--database-dir", folder]
    assert cli.main(["datasets", "edit", *ids, "--n-case", "4", "--n-control", "4",
                     "--apply", *common]) == 0
    assert DatabaseManager(database_dir=folder).load_dataset(ids[0]).metadata["n_case"] == 4
    assert cli.main(["datasets", "edit", ids[0], "--n-case", "four", *common]) == 1
    capsys.readouterr()
    inputs = [a for i in ids for a in ("--db-id", i)]
    out = f"{folder}/m.csv"
    assert cli.main(["meta", "genes", *inputs, *common, "--weight-by-n", "--n", "DE_A=20,20",
                     "--random-effects", "reml", "--ci", "hksj-mod", "--prediction-interval",
                     "--out", out]) == 0
    want = _run(_three(), tau2_method="REML", ci_method="hksj_mod", prediction_interval=True,
                stouffer_weights="sample_size",
                sample_sizes={"DE_A": (20, 20), "DE_B": (4, 4), "DE_C": (4, 4)}).table
    got = pd.read_csv(out)
    np.testing.assert_allclose(got["meta_pvalue_stouffer"], want["meta_pvalue_stouffer"])
    np.testing.assert_allclose(got["meta_pi_low"], want["meta_pi_low"])
    assert cli.main(["meta", "genes", *inputs, *common, "--n", "nobody=3,3"]) == 1
    assert "nobody" in capsys.readouterr().err


def test_mcp_options():
    from mcp_server import MCPToolService
    service = MCPToolService()
    handles = [service.registry.add(d, d.name) for d in _three()]
    out = service.meta_genes(handles, random_effects="REML", ci="hksj",
                             sample_sizes={h: [5, 5] for h in handles})
    table = service.registry.get(out["result_handle"]).dataframe
    assert "REML" in table["meta_method"].iloc[0] and "sample size" in table["meta_method"].iloc[0]
    assert "error_code" in service.meta_genes(handles, ci="nope")


# ── GUI ──────────────────────────────────────────────────────────────────────
def test_dialog_asks_for_the_counts_of_the_combined_studies(qtbot):
    from gui.meta_analysis_dialog import MetaAnalysisDialog
    datasets = {d.name: d for d in _three()}
    datasets["DE_A"].metadata = {**(datasets["DE_A"].metadata or {}), "n_case": 6, "n_control": 5}
    dlg = MetaAnalysisDialog(datasets)
    qtbot.addWidget(dlg)
    dlg.set_checked(["DE_A", "DE_B"])
    assert dlg.sizes_box.isHidden() and dlg.params()["sample_sizes"] == {}
    dlg.weights_combo.setCurrentIndex(1)
    assert not dlg.sizes_box.isHidden()
    assert dlg.params()["sample_sizes"] == {"DE_A": [6, 5], "DE_B": [0, 0]}
    dlg._size_spins["DE_B"][0].setValue(3)
    dlg.set_checked(["DE_A", "DE_B", "DE_C"])                 # what was typed is kept
    assert dlg.params()["sample_sizes"]["DE_B"] == [3, 0]
    dlg.ci_combo.setCurrentIndex(2)
    assert dlg.params()["ci_method"] == "hksj_mod"
    dlg.terms_radio.setChecked(True)
    assert dlg.ci_combo.isHidden() and "ci_method" not in dlg.params()


def test_edit_dialogs_write_the_counts(qtbot, database, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    for name in ("information", "warning", "critical"):      # modal: nobody answers here
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: None)
    from gui.dataset_bulk_edit_dialog import BulkEditDialog
    from gui.dataset_edit_dialog import DatasetEditDialog
    folder, ids = database
    manager = DatabaseManager(database_dir=folder)
    dlg = DatasetEditDialog(manager.get_metadata(ids[0]), manager)
    qtbot.addWidget(dlg)
    dlg.n_case_spin.setValue(3)
    dlg.n_control_spin.setValue(4)
    dlg._on_save()
    assert DatabaseManager(database_dir=folder).get_metadata(ids[0]).sample_counts() == (3, 4)
    bulk = BulkEditDialog([manager.get_metadata(i) for i in ids[:2]], manager)
    qtbot.addWidget(bulk)
    bulk.n_control_check.setChecked(True)
    bulk.n_control_input.setText("8")
    metas = [manager.get_metadata(i) for i in ids[:2]]
    for meta in metas:
        bulk._apply_fields(meta)
    assert [m.sample_counts() for m in metas] == [(3, 8), (0, 8)]


def test_forest_plot_shows_the_prediction_interval_and_the_method():
    from matplotlib.figure import Figure
    from plots.meta_forest import render_meta_forest
    ax = Figure().add_subplot(111)
    render_meta_forest(ax, _run(_three(), ci_method="hksj", prediction_interval=True).table, {})
    assert "95% prediction interval" in [t.get_text() for t in ax.get_yticklabels()]
    assert "Hartung–Knapp" in ax.get_title()
