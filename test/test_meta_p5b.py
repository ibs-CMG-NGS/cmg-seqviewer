"""Roadmap P5b (a): meta-analysis results stored in the database with a recipe.

- recomputing a stored result from its recipe reproduces the stored table (gene/term)
- the database stays readable by older app versions (no new dataset_type on disk,
  recipe copy inside the parquet survives an older version rewriting metadata.json)
- CLI ``meta … --save-db`` / ``meta recompute``, MCP schema_only withholding, GUI save
- the recipe records each input's database file (rows, SHA-256), so a recomputation
  that differs says whether an input file changed or the calculation did
"""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from meta_fixtures import GO_TERMS, de_datasets, go_datasets
from models.data_models import DatasetType, PreloadedDatasetMetadata
from services import meta_recipe as mr
from services.meta_analysis_service import MetaAnalysisService
from utils.database_manager import DatabaseManager

# dataset_type strings an app before P5b understands
PRE_P5B_TYPES = {t.value for t in DatasetType} - {DatasetType.META_ANALYSIS.value}


def _put(db_dir, ds, experiment_id=""):
    meta = PreloadedDatasetMetadata(
        dataset_id="", alias=ds.name, original_filename=f"{ds.name}.csv",
        dataset_type=ds.dataset_type, organism=str(ds.metadata.get("organism", "")),
        experiment_id=experiment_id)
    assert DatabaseManager(database_dir=db_dir).import_dataset(ds, meta)
    return meta.dataset_id


def _save_meta(db_dir, result, inputs, alias="stored meta", record_files=True):
    fingerprint = DatabaseManager(database_dir=db_dir).input_fingerprint if record_files else None
    ds = mr.meta_dataset(result, inputs, name=alias, fingerprint=fingerprint)
    meta = PreloadedDatasetMetadata(
        dataset_id="", alias=alias, original_filename=f"{alias}.parquet",
        dataset_type=DatasetType.META_ANALYSIS,
        analysis_recipe=ds.metadata["analysis_recipe"])
    assert DatabaseManager(database_dir=db_dir).import_dataset(ds, meta)
    return meta.dataset_id


@pytest.fixture
def gene_db(tmp_path):
    """4 DE inputs in a database (A and B one experiment), a gene meta stored from them."""
    db = tmp_path / "db"
    de = de_datasets()
    ids = {name: _put(db, ds, "exp-ab" if name in ("DE_A", "DE_B") else "")
           for name, ds in de.items()}
    manager = DatabaseManager(database_dir=db)
    inputs = [manager.load_dataset(ids[n]) for n in ("DE_B", "DE_A", "DE_C", "DE_M")]
    result = MetaAnalysisService().gene_meta(inputs, log2fc_min=0.5, cross_species=True,
                                             representatives=["DE_A"])
    stored_id = _save_meta(db, result, inputs)
    return SimpleNamespace(db=db, ids=ids, inputs=inputs, result=result, stored_id=stored_id)


# ── recompute reproduces the stored table ─────────────────────────────────────

def test_gene_meta_recomputed_from_recipe_equals_stored(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    meta = manager.get_metadata(gene_db.stored_id)
    assert meta.dataset_type == DatasetType.META_ANALYSIS
    recipe = meta.analysis_recipe
    assert recipe["level"] == "gene" and recipe["representatives"] == ["DE_A"]
    assert [i["name"] for i in recipe["inputs"]] == ["DE_B", "DE_A", "DE_C", "DE_M"]
    assert recipe["inputs"][0]["experiment_id"] == "exp-ab"
    assert recipe["params"]["cross_species"] is True and recipe["app_version"]

    stored = manager.load_dataset(gene_db.stored_id)
    assert stored.metadata["analysis_recipe"] == recipe
    result, notes = mr.recompute(recipe, manager.load_dataset)
    report = mr.compare_tables(stored.dataframe, result.table)
    assert report["identical"], mr.describe_comparison(report)
    assert notes == []
    # and the stored table is the one computed in the session
    assert mr.compare_tables(gene_db.result.table, stored.dataframe)["identical"]
    # significant count = Stouffer FDR < 0.05
    assert meta.significant_genes == int((gene_db.result.table["meta_fdr_stouffer"] < 0.05).sum())


def test_term_meta_recomputed_and_opens_as_go_comparison(tmp_path):
    db = tmp_path / "db"
    go = go_datasets()
    ids = [_put(db, ds) for ds in go.values()]
    manager = DatabaseManager(database_dir=db)
    inputs = [manager.load_dataset(i) for i in ids]
    result = MetaAnalysisService().term_meta(inputs, GO_TERMS[:30])
    stored_id = _save_meta(db, result, inputs, alias="terms")

    manager = DatabaseManager(database_dir=db)
    stored = manager.load_dataset(stored_id)
    assert stored.dataset_type == DatasetType.META_ANALYSIS
    recomputed, _ = mr.recompute(stored.metadata["analysis_recipe"], manager.load_dataset)
    assert mr.compare_tables(stored.dataframe, recomputed.table)["identical"]
    # in the app a term result opens as a GO comparison table (GO comparison plots work)
    view = mr.stored_view(stored)
    assert view.dataset_type == DatasetType.GO_ANALYSIS
    assert view.metadata["is_go_comparison"] is True
    assert view.metadata["safe_names"] == result.summary["safe_names"]
    assert view.metadata["dataset_names"] == ["GO_1", "GO_2", "GO_3"]


def test_compare_tables_reports_differences(gene_db):
    a = gene_db.result.table
    b = a.copy()
    row = b["meta_fdr_stouffer"].first_valid_index()
    b.loc[row, "meta_fdr_stouffer"] *= 1.5
    b.loc[5, "symbol"] = "XYZ"
    report = mr.compare_tables(a, b.drop(columns=["meta_i2"]))
    assert not report["identical"]
    assert report["mismatched_columns"] == {"meta_fdr_stouffer": 1, "symbol": 1}
    assert report["missing_columns"] == ["meta_i2"]
    assert "Different." in mr.describe_comparison(report)
    assert not mr.compare_tables(a, a.iloc[:-1])["identical"]
    # a long list is cut in the message (the report keeps every column)
    many = {"identical": False, "rows": [3, 3], "missing_columns": [], "extra_columns": [],
            "mismatched_columns": {f"c{i}": 1 for i in range(mr.MAX_LISTED_COLUMNS + 2)}}
    text = mr.describe_comparison(many)
    assert text.endswith(f"c{mr.MAX_LISTED_COLUMNS - 1} (1) and 2 more.")


def test_recompute_uses_recorded_experiment_id_and_says_so(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    meta = manager.get_metadata(gene_db.ids["DE_B"])
    meta.experiment_id = "regrouped"
    manager._save_metadata()
    manager = DatabaseManager(database_dir=gene_db.db)
    assert manager.get_metadata(gene_db.ids["DE_B"]).experiment_id == "regrouped"
    recipe = manager.get_metadata(gene_db.stored_id).analysis_recipe
    result, notes = mr.recompute(recipe, manager.load_dataset)
    assert mr.compare_tables(manager.load_dataset(gene_db.stored_id).dataframe,
                             result.table)["identical"]
    assert len(notes) == 1 and "DE_B" in notes[0] and "regrouped" in notes[0]


def test_recipe_saved_before_the_genome_wide_fdr_says_why_it_differs(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    recipe = json.loads(json.dumps(manager.get_metadata(gene_db.stored_id).analysis_recipe))
    assert recipe["recipe_version"] == mr.RECIPE_VERSION == 3
    recipe["recipe_version"] = 1
    _, notes = mr.recompute(recipe, manager.load_dataset)
    assert len(notes) == 1 and "every measured gene" in notes[0]


def test_recompute_refuses_missing_or_file_inputs(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    recipe = manager.get_metadata(gene_db.stored_id).analysis_recipe
    broken = json.loads(json.dumps(recipe))
    broken["inputs"][1]["dataset_id"] = ""
    with pytest.raises(mr.MetaRecipeError, match="not loaded from the database"):
        mr.recompute(broken, manager.load_dataset)
    broken["inputs"][1]["dataset_id"] = "no-such-id"
    with pytest.raises(mr.MetaRecipeError, match="not found"):
        mr.recompute(broken, manager.load_dataset)
    broken["recipe_version"] = mr.RECIPE_VERSION + 1
    with pytest.raises(mr.MetaRecipeError, match="newer version"):
        mr.recompute(broken, manager.load_dataset)
    # a result computed from files records that (stored, but not recomputable)
    files = list(de_datasets().values())[:2]
    r = MetaAnalysisService().gene_meta(files, log2fc_min=0.5)
    assert mr.inputs_not_in_database(mr.build_recipe(r, files)) == ["DE_A", "DE_B"]


# ── input files: why a recomputation differs ─────────────────────────────────

def _input_file(gene_db, name):
    manager = DatabaseManager(database_dir=gene_db.db)
    return manager._find_dataset_file(manager.get_metadata(gene_db.ids[name]).file_path)


def _tamper_stored_table(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    path = manager._find_dataset_file(manager.get_metadata(gene_db.stored_id).file_path)
    df = pd.read_parquet(path)
    df.loc[0, "meta_fdr_stouffer"] = 0.123456
    df.to_parquet(path)


def _recheck(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    recipe = manager.get_metadata(gene_db.stored_id).analysis_recipe
    result, _ = mr.recompute(recipe, manager.load_dataset)
    report = mr.compare_tables(manager.load_dataset(gene_db.stored_id).dataframe, result.table)
    changes = mr.input_changes(recipe, manager.input_fingerprint)
    return report, changes, mr.describe_comparison(report, changes, recipe)


def test_recipe_records_each_input_file(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    recipe = manager.get_metadata(gene_db.stored_id).analysis_recipe
    for inp, ds in zip(recipe["inputs"], gene_db.inputs):
        assert inp["n_rows"] == len(ds.dataframe)
        assert len(inp["file_sha256"]) == 64
        assert manager.input_fingerprint(inp["dataset_id"])["file_sha256"] == inp["file_sha256"]
    report, changes, text = _recheck(gene_db)
    assert report["identical"] and {c["status"] for c in changes} == {"same"}
    assert mr.difference_cause(report, changes) is None
    assert text.startswith("Identical") and "changed" not in text
    assert manager.input_fingerprint("no-such-id") is None


def test_same_inputs_but_a_different_table_points_at_the_calculation(gene_db):
    _tamper_stored_table(gene_db)
    report, changes, text = _recheck(gene_db)
    assert not report["identical"]
    assert mr.difference_cause(report, changes) == "calculation"
    assert "input files are the same as when the result was saved" in text


def test_a_changed_input_file_is_named_as_the_cause(gene_db):
    path = _input_file(gene_db, "DE_C")
    df = pd.read_parquet(path)
    df["log2fc"] = -df["log2fc"]                  # the file under that ID was replaced
    df.iloc[:-5].to_parquet(path)
    report, changes, text = _recheck(gene_db)
    by_name = {c["name"]: c for c in changes}
    assert by_name["DE_C"]["status"] == "changed"
    assert by_name["DE_C"]["rows_then"] - by_name["DE_C"]["rows_now"] == 5
    assert {by_name[n]["status"] for n in ("DE_A", "DE_B", "DE_M")} == {"same"}
    assert not report["identical"]
    assert mr.difference_cause(report, changes) == "inputs"
    assert "Cause: input files changed since the result was saved: DE_C (rows " in text


def test_a_rewritten_input_with_the_same_content_still_matches(gene_db):
    path = _input_file(gene_db, "DE_A")
    pd.read_parquet(path).to_parquet(path, compression="gzip")   # same rows, other bytes
    report, changes, text = _recheck(gene_db)
    assert report["identical"]
    assert "DE_A changed since the result was saved, but the result is the same" in text


def test_a_recipe_without_file_records_cannot_tell_the_cause(gene_db):
    manager = DatabaseManager(database_dir=gene_db.db)
    stored_id = _save_meta(gene_db.db, gene_db.result, gene_db.inputs, alias="no record",
                           record_files=False)
    recipe = DatabaseManager(database_dir=gene_db.db).get_metadata(stored_id).analysis_recipe
    assert not any("file_sha256" in i for i in recipe["inputs"])
    changes = mr.input_changes(recipe, manager.input_fingerprint)
    assert {c["status"] for c in changes} == {"unrecorded"}
    different = {"identical": False, "rows": [1, 2], "missing_columns": [],
                 "extra_columns": [], "mismatched_columns": {}}
    assert mr.difference_cause(different, changes) == "unknown"
    assert "cannot tell" in mr.describe_comparison(different, changes, recipe)
    # without changes the text is the plain comparison (callers that do not check)
    assert mr.describe_comparison(different) == "Different. Row count differs: stored 1, recomputed 2."


# ── older app versions ────────────────────────────────────────────────────────

def test_disk_format_is_readable_by_older_versions(gene_db):
    raw = json.loads((gene_db.db / "metadata.json").read_text(encoding="utf-8"))
    types = {d["dataset_type"] for d in raw["datasets"]}
    assert types <= PRE_P5B_TYPES                       # no new type string on disk
    stored = next(d for d in raw["datasets"] if d["dataset_id"] == gene_db.stored_id)
    assert stored["dataset_type"] == "unknown"
    assert stored["analysis_recipe"]["kind"] == "meta_analysis"
    assert not any("analysis_recipe" in d for d in raw["datasets"]
                   if d["dataset_id"] != gene_db.stored_id)


def test_recipe_recovered_after_an_older_version_rewrites_metadata(gene_db):
    path = gene_db.db / "metadata.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    for d in raw["datasets"]:
        d.pop("analysis_recipe", None)                   # an older app drops unknown fields
    path.write_text(json.dumps(raw), encoding="utf-8")
    manager = DatabaseManager(database_dir=gene_db.db)
    meta = manager.get_metadata(gene_db.stored_id)
    assert meta.dataset_type == DatasetType.META_ANALYSIS
    result, _ = mr.recompute(meta.analysis_recipe, manager.load_dataset)
    assert mr.compare_tables(manager.load_dataset(gene_db.stored_id).dataframe,
                             result.table)["identical"]
    # DE inputs (no recipe in their parquet) stay what they were
    assert manager.get_metadata(gene_db.ids["DE_A"]).dataset_type \
        == DatasetType.DIFFERENTIAL_EXPRESSION


def test_unknown_future_type_round_trips_unchanged():
    raw = {"dataset_id": "x", "alias": "a", "original_filename": "a.csv",
           "dataset_type": "spatial_niche"}
    meta = PreloadedDatasetMetadata.from_dict(raw)
    assert meta.dataset_type == DatasetType.UNKNOWN
    assert meta.to_disk_dict()["dataset_type"] == "spatial_niche"


# ── CLI ───────────────────────────────────────────────────────────────────────

def test_cli_saves_and_recomputes(gene_db, capsys):
    import cli
    db = str(gene_db.db)
    args = ["meta", "genes", "--db-id", gene_db.ids["DE_A"], "--db-id", gene_db.ids["DE_C"],
            "--database-dir", db, "--log2fc-min", "0.5", "--save-db", "cli meta", "--json"]
    assert cli.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    saved = out["saved_dataset_id"]
    meta = DatabaseManager(database_dir=gene_db.db).get_metadata(saved)
    assert meta.alias == "cli meta" and meta.dataset_type == DatasetType.META_ANALYSIS

    assert cli.main(["meta", "recompute", saved, "--database-dir", db, "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["identical"] is True and rep["n_inputs"] == 2 and rep["level"] == "gene"
    assert rep["cause"] is None
    assert [c["status"] for c in rep["input_changes"]] == ["same", "same"]

    # a stored table that no longer matches → exit 1; a non-meta dataset → exit 2
    manager = DatabaseManager(database_dir=gene_db.db)
    path = manager._find_dataset_file(meta.file_path)
    df = pd.read_parquet(path)
    df.loc[0, "meta_fdr_stouffer"] = 0.123456
    df.to_parquet(path)
    assert cli.main(["meta", "recompute", saved, "--database-dir", db]) == 1
    out = capsys.readouterr().out
    assert "Cells that differ: meta_fdr_stouffer (1)" in out
    assert "input files are the same" in out
    assert cli.main(["meta", "recompute", saved, "--database-dir", db, "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["cause"] == "calculation"
    assert cli.main(["meta", "recompute", gene_db.ids["DE_A"], "--database-dir", db]) == 2


# ── MCP ───────────────────────────────────────────────────────────────────────

def test_mcp_withholds_input_names_at_schema_only(gene_db, tmp_path):
    from mcp_server import MCPPolicy, MCPToolService
    svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None,
                                   allow_database=True), database_dir=gene_db.db)
    entry = next(d for d in svc.list_database()["datasets"]
                 if d["dataset_id"] == gene_db.stored_id)
    loaded = svc.load_from_database(gene_db.stored_id)
    # the inputs' own rows list their aliases, and per-dataset columns (schema) carry
    # them too; the stored result's metadata must not name them
    for name in ("DE_A", "DE_B", "exp-ab"):
        assert name not in json.dumps(entry)
        assert name not in json.dumps(loaded["metadata"])
    assert entry["analysis_recipe"]["n_inputs"] == 4
    svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None, allow_database=True,
                                   data_policy="aggregate"), database_dir=gene_db.db)
    entry = next(d for d in svc.list_database()["datasets"]
                 if d["dataset_id"] == gene_db.stored_id)
    assert [i["name"] for i in entry["analysis_recipe"]["inputs"]][:2] == ["DE_B", "DE_A"]


# ── GUI ───────────────────────────────────────────────────────────────────────

@pytest.fixture
def window(qtbot, monkeypatch, gene_db):
    import gui.main_window as mw
    monkeypatch.setattr(mw.MainWindow, "closeEvent", lambda self, event: event.accept())
    win = mw.MainWindow()
    qtbot.addWidget(win)
    win.db_manager = DatabaseManager(database_dir=gene_db.db)
    win.boxes = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(mw.QMessageBox, kind,
                            lambda *a, _k=kind, **k: win.boxes.append((_k, a[1])))
    return win


def test_ctrl_i_on_a_meta_sheet_saves_the_result_with_its_recipe(window, gene_db, monkeypatch):
    import gui.dataset_import_dialog as did
    from PyQt6.QtWidgets import QDialog
    win = window
    for ds in gene_db.inputs:
        win.presenter.datasets[ds.name] = ds
    win.presenter.current_dataset = gene_db.inputs[0]     # the bug: this got imported
    win._run_meta_analysis([ds.name for ds in gene_db.inputs],
                           {"level": "genes", "log2fc_min": 0.5, "cross_species": True})
    seen = []

    def fake_exec(self):
        seen.append(self.dataset)
        self.alias_input.setText("saved from sheet")
        self._on_import()
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(did.DatasetImportDialog, "exec", fake_exec)
    monkeypatch.setattr(did.QMessageBox, "information", lambda *a, **k: None)
    win._on_import_to_database()
    assert seen and seen[0].dataset_type == DatasetType.META_ANALYSIS
    meta = next(m for m in DatabaseManager(database_dir=gene_db.db).metadata_list
                if m.alias == "saved from sheet")
    assert meta.dataset_type == DatasetType.META_ANALYSIS
    assert meta.analysis_recipe["inputs"][0]["dataset_id"] == gene_db.ids["DE_B"]
    assert all(len(i["file_sha256"]) == 64 for i in meta.analysis_recipe["inputs"])
    manager = DatabaseManager(database_dir=gene_db.db)
    result, _ = mr.recompute(meta.analysis_recipe, manager.load_dataset)
    assert mr.compare_tables(manager.load_dataset(meta.dataset_id).dataframe,
                             result.table)["identical"]


def test_ctrl_i_on_a_compare_sheet_does_not_import_another_dataset(window, gene_db, monkeypatch):
    import gui.main_window as mw
    import gui.dataset_import_dialog as did
    win = window
    for ds in gene_db.inputs:
        win.presenter.datasets[ds.name] = ds
    win.presenter.current_dataset = gene_db.inputs[0]
    table = win._create_data_tab("Comparison: Statistics", sheet_type="comparison")
    win.populate_table(table, gene_db.result.table.iloc[:, :6])
    win.data_tabs.setCurrentIndex(win.data_tabs.indexOf(table))
    opened = []
    monkeypatch.setattr(did.DatasetImportDialog, "exec", lambda self: opened.append(1))
    win.boxes.clear()
    win._on_import_to_database()
    assert win.boxes == [("information", "Import to Database")] and not opened


def test_loading_a_stored_term_meta_from_the_database_opens_a_go_comparison(window, tmp_path):
    db = tmp_path / "db_terms"
    ids = [_put(db, ds) for ds in go_datasets().values()]
    manager = DatabaseManager(database_dir=db)
    inputs = [manager.load_dataset(i) for i in ids]
    stored_id = _save_meta(db, MetaAnalysisService().term_meta(inputs, GO_TERMS[:20]),
                           inputs, alias="terms")
    window.db_manager = DatabaseManager(database_dir=db)
    ds = window._load_db_dataset(stored_id)
    assert ds.dataset_type == DatasetType.GO_ANALYSIS and ds.metadata["is_go_comparison"]


def test_database_browser_recompute_reports_identical(qtbot, gene_db, monkeypatch):
    import gui.database_browser as dbb
    shown = []

    class Box:
        class Icon:
            Information, Warning = "info", "warn"

        class StandardButton:
            Ok = 1

        def __init__(self, icon, title, text, *a):
            shown.append((icon, text))

        def setDetailedText(self, text):
            shown.append(("details", text))

        def exec(self):
            return 0
        warning = staticmethod(lambda *a, **k: shown.append(("warning", a[2])))
    monkeypatch.setattr(dbb, "QMessageBox", Box)
    browser = dbb.DatabaseBrowserDialog(DatabaseManager(database_dir=gene_db.db))
    qtbot.addWidget(browser)
    browser.selected_ids = [gene_db.stored_id]
    browser._on_recompute_selected()
    assert shown[0][0] == "info" and "Identical" in shown[0][1]
    assert shown[1][0] == "details" and "4 input datasets" in shown[1][1]


def test_forest_plot_opens_on_the_selected_gene_and_marks_unused_comparisons(window, gene_db,
                                                                            monkeypatch):
    import gui.meta_forest_dialog as mfd
    win = window
    for ds in gene_db.inputs:
        win.presenter.datasets[ds.name] = ds
    win._run_meta_analysis([ds.name for ds in gene_db.inputs],
                           {"level": "genes", "log2fc_min": 0.5, "cross_species": True,
                            "representatives": ["DE_A"]})
    view = win.data_tabs.currentWidget()
    df = view.model().dataframe()
    view.setCurrentIndex(view.model().index(3, 0))
    seen = []
    monkeypatch.setattr(mfd.MetaForestDialog, "exec", lambda self: seen.append(self))
    win._on_meta_forest_requested()
    assert seen, win.boxes
    dlg = seen[0]
    assert dlg.gene_combo.currentText() == df.iloc[3]["symbol"]
    assert dlg._not_combined == ["DE_B"]          # DE_B shares exp-ab; DE_A represents it
    combined = {r["dataset"]: r["combined"] for r in dlg._rows}
    assert (combined["DE_A"], combined["DE_B"]) == (True, False)
