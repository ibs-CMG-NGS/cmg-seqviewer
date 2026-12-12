"""Roadmap P3: project / experiment_id metadata, suggestions, and their use in meta-analysis."""
import json
from pathlib import Path

import pandas as pd
import pytest

import cli
from models.data_models import Dataset, DatasetType, PreloadedDatasetMetadata
from services.meta_analysis_service import (MetaAnalysisService, SHARED_CONTROL_TITLE,
                                            shared_control_groups)
from utils.database_manager import DatabaseManager
from utils.experiment_suggest import (apply_annotations, missing_fields, project_from_name,
                                      suggest_experiments, timepoint_from_label)
from test_meta_p2 import _de

DE, GO, MG, ATAC = (DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.GO_ANALYSIS,
                    DatasetType.MULTI_GROUP, DatasetType.ATAC_SEQ)


def _meta(alias, dtype=DE, organism="mouse", day="2026-07-10", condition="", **kw):
    fields = dict(dataset_id=f"id-{alias}", alias=alias, original_filename=f"{alias}.parquet",
                  dataset_type=dtype, organism=organism, experiment_condition=condition,
                  import_date=f"{day}T10:00:00")
    fields.update(kw)
    return PreloadedDatasetMetadata(**fields)


# ── model ─────────────────────────────────────────────────────────────────────

def test_old_metadata_loads_with_empty_new_fields():
    old = _meta("x").to_dict()
    for key in ("experiment_id", "contrast_case", "contrast_control"):
        old.pop(key)
    meta = PreloadedDatasetMetadata.from_dict(old)
    assert (meta.experiment_id, meta.contrast_case, meta.contrast_control) == ("", "", "")
    meta.experiment_id = "2026-05-abc-rna"
    assert PreloadedDatasetMetadata.from_dict(meta.to_dict()).experiment_id == "2026-05-abc-rna"


# ── name parsing ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,expected", [
    ("2026-05-abc-rna Multi-Group", "2026-05-abc-rna"),
    ("2026_05_abc_rna_Multi_Group.parquet", "2026-05-abc-rna"),
    ("2026-06-xyz-human-rna-qc-1 Multi-Group", "2026-06-xyz-human-rna-qc-1"),
    ("2026-ljh-mouse-rna", "2026-ljh-mouse-rna"),
    ("6H vs Ctrl DE", ""),
    ("results", ""),
    ("2026_DE", ""),
    # pipeline exports: "<run folder>_<comparison>" and underscored run results
    ("2026-05-abc-rna_6H_vs_Ctrl_DE.parquet", "2026-05-abc-rna"),
    ("2026-07-xyz-rna-human_A_vs_B_GO_KEGG.parquet", "2026-07-xyz-rna-human"),
    ("2026_05_abc_rna_Coexpression_Modules.parquet", "2026-05-abc-rna"),
    ("2026_05_abc_rna_Cross_Condition_GO.parquet", "2026-05-abc-rna"),
    ("GSE000001-demo-mouse_A_vs_B_DE.parquet", "GSE000001-demo-mouse"),
    ("GSE000001_demo_mouse_Multi_Group.parquet", "GSE000001-demo-mouse"),
    ("GSE000001-demo-mouse Coexpression-Modules", "GSE000001-demo-mouse"),
    ("6H_vs_Ctrl_DE.parquet", ""),
    ("2026-05-01_results.parquet", ""),   # a date, not a run
])
def test_project_from_name(name, expected):
    assert project_from_name(name) == expected


@pytest.mark.parametrize("label,expected", [
    ("6H", "6h"), ("Acute_D1", "1d"), ("Chronic_24h", "24h"), ("Acute_200uM_D3", "3d"),
    ("Acute_1D", "1d"), ("2wk", "2w"), ("Treated", ""),
])
def test_timepoint_from_label(label, expected):
    assert timepoint_from_label(label) == expected


# ── suggestions ───────────────────────────────────────────────────────────────

def _db_like():
    """Shape of the real database: three DE experiments, GO results, multi-group
    results named after their projects, and an ATAC batch."""
    metas = []
    for case in ("1D", "3H", "6H"):        # mouse, project named by its multi-group
        metas.append(_meta(f"{case} vs Ctrl DE", day="2026-08-16"))
        metas.append(_meta(f"{case} vs Ctrl GO+KEGG", GO, day="2026-08-16"))
    metas.append(_meta("2026-05-abc-rna Multi-Group", MG, day="2026-08-16",
                       condition="Ctrl / 1D / 3H / 6H"))
    for case in ("Acute_1D", "Chronic_24H"):  # human
        metas.append(_meta(f"{case} vs Cont DE", organism="human", day="2026-08-20"))
    metas.append(_meta("2026-06-xyz-human-rna-qc-1 Multi-Group", MG, organism="human",
                       day="2026-08-20"))
    for case in ("Acute_D1", "Chronic_24h"):  # mouse, no project anywhere
        metas.append(_meta(f"{case} vs Control DE", day="2026-07-10",
                           condition=f"{case} vs Control"))
    metas.append(_meta("1D vs CONTROL DA", ATAC, day="2026-06-22"))
    return metas


def _by_alias(rows):
    return {r["alias"]: r for r in rows}


def test_db_like_de_datasets_form_three_experiments():
    rows = _by_alias(suggest_experiments(_db_like()))
    de = {a: r["suggested_experiment_id"] for a, r in rows.items() if r["dataset_type"] == DE.value}
    assert len(set(de.values())) == 3
    assert de["1D vs Ctrl DE"] == "2026-05-abc-rna"
    assert rows["1D vs Ctrl GO+KEGG"]["suggested_experiment_id"] == "2026-05-abc-rna"
    assert rows["2026-05-abc-rna Multi-Group"]["suggested_experiment_id"] == "2026-05-abc-rna"
    assert rows["1D vs Ctrl DE"]["suggested_project"] == "2026-05-abc-rna"
    assert de["Acute_1D vs Cont DE"] == "2026-06-xyz-human-rna-qc-1"
    assert de["Acute_D1 vs Control DE"] == "2026-07-10_mouse"
    assert rows["Acute_D1 vs Control DE"]["suggested_project"] == ""
    assert rows["1D vs CONTROL DA"]["suggested_experiment_id"] == "2026-06-22_mouse"
    r = rows["6H vs Ctrl DE"]
    assert (r["contrast_case"], r["contrast_control"], r["timepoint"]) == ("6H", "Ctrl", "6h")


def test_project_is_split_by_assay_and_by_control():
    metas = [
        _meta("1D vs Ctrl DE", project_name="p1"),
        _meta("3H vs Ctrl DE", project_name="p1"),
        _meta("1D vs CONTROL GO+KEGG", GO, project_name="p1", tags=["ATAC"]),
        _meta("A vs Sham DE", project_name="p1"),
        _meta("p1 Multi-Group", MG, project_name="p1", condition="Ctrl / 1D / 3H"),
        _meta("X vs WT DE", project_name="p2", day="2026-01-01"),
    ]
    rows = _by_alias(suggest_experiments(metas))
    assert rows["1D vs Ctrl DE"]["suggested_experiment_id"] == "p1/rna/Ctrl"
    assert rows["A vs Sham DE"]["suggested_experiment_id"] == "p1/rna/Sham"
    assert rows["p1 Multi-Group"]["suggested_experiment_id"] == "p1/rna/Ctrl"
    assert rows["1D vs CONTROL GO+KEGG"]["suggested_experiment_id"] == "p1/atac"
    assert rows["X vs WT DE"]["suggested_experiment_id"] == "p2"
    assert rows["X vs WT DE"]["basis"] == "project"


def test_existing_experiment_id_is_kept():
    rows = suggest_experiments([_meta("1D vs Ctrl DE", experiment_id="mine"),
                                _meta("3H vs Ctrl DE")])
    by = _by_alias(rows)
    assert by["1D vs Ctrl DE"]["suggested_experiment_id"] == "mine"
    assert by["1D vs Ctrl DE"]["basis"] == "already set"


def test_apply_never_overwrites_with_empty_values():
    metas = [_meta("1D vs Ctrl DE", timepoint="day 1", project_name="keep")]
    changed = apply_annotations(metas, [{"dataset_id": "id-1D vs Ctrl DE",
                                         "suggested_project": "", "suggested_experiment_id": "e1",
                                         "contrast_case": "1D", "contrast_control": "Ctrl",
                                         "timepoint": ""}])
    assert changed == ["id-1D vs Ctrl DE"]
    m = metas[0]
    assert (m.project_name, m.experiment_id, m.timepoint) == ("keep", "e1", "day 1")
    assert (m.contrast_case, m.contrast_control) == ("1D", "Ctrl")
    assert apply_annotations(metas, [{"dataset_id": m.dataset_id, "suggested_experiment_id": "e1"}]) == []


def test_missing_fields():
    assert missing_fields(_meta("no contrast", organism="")) == ["organism", "contrast", "experiment_id"]
    assert missing_fields(_meta("1D vs Ctrl DE", experiment_id="e")) == []
    assert missing_fields(_meta("mg", MG, experiment_id="e")) == []


# ── database round trip ──────────────────────────────────────────────────────

def _seed(db_dir: Path, **meta_kwargs) -> str:
    ds = Dataset(name="x", dataset_type=DE, dataframe=pd.DataFrame(
        {"gene_id": ["G1", "G2"], "log2fc": [1.0, -2.0], "adj_pvalue": [0.01, 0.2]}))
    meta = PreloadedDatasetMetadata(dataset_id="", alias=meta_kwargs.pop("alias", "6H vs Ctrl DE"),
                                    original_filename="de.csv", dataset_type=DE,
                                    organism="mouse", **meta_kwargs)
    assert DatabaseManager(database_dir=db_dir).import_dataset(ds, meta)
    return meta.dataset_id


def test_loaded_dataset_carries_experiment_fields(tmp_path):
    did = _seed(tmp_path / "db", project_name="p1", experiment_id="p1",
                contrast_case="6H", contrast_control="Ctrl")
    ds = DatabaseManager(database_dir=tmp_path / "db").load_dataset(did)
    assert ds.metadata["experiment_id"] == "p1"
    assert ds.metadata["project_name"] == "p1"
    assert ds.metadata["contrast_control"] == "Ctrl"


def test_project_inferred_from_pipeline_folder_on_import(tmp_path):
    from utils.database_manager import _parse_project_from_path
    assert _parse_project_from_path(tmp_path / "2026-ljh-mouse-rna") == "2026-ljh-mouse-rna"
    assert _parse_project_from_path(tmp_path / "results") == ""


# ── meta-analysis uses experiment_id ─────────────────────────────────────────

def _with_exp(ds, exp):
    ds.metadata["experiment_id"] = exp
    return ds


def test_experiment_id_decides_shared_experiment():
    # different control labels, same experiment_id -> one experiment
    groups = shared_control_groups([_with_exp(_de("A vs Ctrl"), "e1"),
                                    _with_exp(_de("B vs Sham"), "E1")])
    assert [(g["basis"], g["datasets"]) for g in groups] == [("experiment_id", ["A vs Ctrl", "B vs Sham"])]
    # same control label, different experiment_id -> independent (no name guess)
    assert shared_control_groups([_with_exp(_de("A vs CONTROL"), "e1"),
                                  _with_exp(_de("B vs CONTROL"), "e2")]) == []


def test_notice_does_not_echo_experiment_id():
    r = MetaAnalysisService().gene_meta([_with_exp(_de("A vs Ctrl"), "secret-proj"),
                                         _with_exp(_de("B vs Sham"), "secret-proj")])
    # P4: a recorded experiment is handled (no combined p), not merely warned about
    assert [n.title for n in r.notices] == ["Only One Experiment"]
    assert all("secret-proj" not in n.text for n in r.notices)
    assert "meta_pvalue_fisher" not in r.table.columns


# ── CLI ───────────────────────────────────────────────────────────────────────

def test_cli_annotate_suggests_then_applies(tmp_path, capsys):
    db = tmp_path / "db"
    did = _seed(db)
    assert cli.main(["datasets", "annotate", "--database-dir", str(db), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["applied"] is False and out["rows"][0]["contrast_case"] == "6H"
    assert DatabaseManager(database_dir=db).get_metadata(did).experiment_id == ""
    assert cli.main(["datasets", "annotate", "--database-dir", str(db),
                     "--project", "p", "--apply"]) == 2

    assert cli.main(["datasets", "annotate", did, "--database-dir", str(db),
                     "--project", "2026-05-abc-rna", "--apply"]) == 0
    assert "saved: 1" in capsys.readouterr().out
    meta = DatabaseManager(database_dir=db).get_metadata(did)
    assert (meta.project_name, meta.experiment_id) == ("2026-05-abc-rna", "2026-05-abc-rna")
    assert (meta.contrast_case, meta.contrast_control, meta.timepoint) == ("6H", "Ctrl", "6h")


# ── MCP ───────────────────────────────────────────────────────────────────────

def test_mcp_withholds_experiment_labels_at_schema_only(tmp_path):
    from mcp_server import MCPPolicy, MCPToolService
    db = tmp_path / "db"
    did = _seed(db, project_name="secret-proj", experiment_id="secret-proj")
    svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None,
                                   allow_database=True), database_dir=db)
    assert "secret-proj" not in json.dumps(svc.list_database())
    assert "secret-proj" not in json.dumps(svc.load_from_database(did))
    svc = MCPToolService(MCPPolicy(workspace_root=tmp_path, audit_log=None, allow_database=True,
                                   data_policy="aggregate"), database_dir=db)
    assert svc.list_database()["datasets"][0]["experiment_id"] == "secret-proj"


# ── GUI ───────────────────────────────────────────────────────────────────────

def test_suggest_dialog_saves_ticked_edited_rows(tmp_path, qtbot, monkeypatch):
    pytest.importorskip("PyQt6")
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QMessageBox
    from gui.experiment_suggest_dialog import COLUMNS, ExperimentSuggestDialog
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    db = tmp_path / "db"
    a = _seed(db)
    b = _seed(db, alias="3H vs Ctrl DE")
    manager = DatabaseManager(database_dir=db)
    dlg = ExperimentSuggestDialog(manager)
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() == 2
    from PyQt6.QtWidgets import QHeaderView
    header = dlg.table.horizontalHeader()
    assert all(header.sectionResizeMode(c) == QHeaderView.ResizeMode.Interactive
               for c in range(dlg.table.columnCount()))   # user can drag column widths
    exp_col = 1 + [k for k, _, _ in COLUMNS].index("suggested_experiment_id")
    row_a = next(r for r in range(2) if dlg._rows[r]["dataset_id"] == a)
    dlg.table.item(row_a, exp_col).setText("my-exp")
    dlg.table.item(1 - row_a, 0).setCheckState(Qt.CheckState.Unchecked)
    dlg._on_apply()
    reloaded = DatabaseManager(database_dir=db)
    assert reloaded.get_metadata(a).experiment_id == "my-exp"
    assert reloaded.get_metadata(b).experiment_id == ""


def test_meta_dialog_reports_recorded_experiment(qtbot):
    pytest.importorskip("PyQt6")
    from gui.meta_analysis_dialog import MetaAnalysisDialog
    datasets = {"A vs Ctrl": _with_exp(_de("A vs Ctrl"), "e1"),
                "B vs Sham": _with_exp(_de("B vs Sham"), "e1"),
                "C vs Cont": _with_exp(_de("C vs Cont", organism="human"), "e2")}
    dlg = MetaAnalysisDialog(datasets)
    qtbot.addWidget(dlg)
    dlg.set_checked(["A vs Ctrl", "B vs Sham"])
    assert "Same experiment" in dlg.experiment_label.text()
    dlg.set_checked(["A vs Ctrl", "C vs Cont"])
    assert "from their experiment IDs" in dlg.experiment_label.text()


def test_edit_dialogs_store_project_and_experiment(tmp_path, qtbot, monkeypatch):
    pytest.importorskip("PyQt6")
    from PyQt6.QtWidgets import QMessageBox
    from gui.dataset_bulk_edit_dialog import BulkEditDialog
    from gui.dataset_edit_dialog import DatasetEditDialog
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    db = tmp_path / "db"
    a, b = _seed(db), _seed(db, alias="3H vs Ctrl DE")
    manager = DatabaseManager(database_dir=db)
    dlg = DatasetEditDialog(manager.get_metadata(a), manager)
    qtbot.addWidget(dlg)
    dlg.project_input.setText("p1")
    dlg.experiment_input.setText("p1/rna")
    dlg._on_save()
    assert DatabaseManager(database_dir=db).get_metadata(a).experiment_id == "p1/rna"

    bulk = BulkEditDialog([manager.get_metadata(a), manager.get_metadata(b)], manager)
    qtbot.addWidget(bulk)
    bulk.project_check.setChecked(True)
    bulk.project_input.textEdited.emit("p2")   # typing a project mirrors it to Experiment ID
    bulk.project_input.setText("p2")
    assert bulk.experiment_check.isChecked() and bulk.experiment_input.text() == "p2"
    bulk._on_apply()
    reloaded = DatabaseManager(database_dir=db)
    assert {reloaded.get_metadata(i).experiment_id for i in (a, b)} == {"p2"}
    assert reloaded.get_metadata(a).project_name == "p2"
