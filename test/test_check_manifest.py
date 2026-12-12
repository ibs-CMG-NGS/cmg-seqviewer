"""scripts/check_manifest.py — the delivery check the CMG pipelines run.

The pipelines run a copy of this script, so it must accept exactly what the app
accepts: its types follow the app's experiment types, and a run it passes
imports with no missing-field notice (docs/developer/pipeline-integration.md §10).
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from models.data_models import DATASET_TYPE_ALIASES, DatasetType
from utils.database_manager import DatabaseManager
from utils.experiment_suggest import CONTRAST_TYPES, EXPERIMENT_TYPES, missing_fields

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_manifest.py"
_spec = importlib.util.spec_from_file_location("check_manifest", SCRIPT)
check_manifest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_manifest)


def _with_aliases(types):
    values = {t.value for t in types}
    return values | {alias for alias, target in DATASET_TYPE_ALIASES.items() if target in values}


def test_types_match_the_app():
    importable = [t for t in DatasetType if t not in (DatasetType.UNKNOWN, DatasetType.META_ANALYSIS)]
    assert check_manifest.TYPES == _with_aliases(importable)
    assert check_manifest.EXPERIMENT == _with_aliases(EXPERIMENT_TYPES)
    assert check_manifest.CONTRAST == _with_aliases(CONTRAST_TYPES)


def _item(file_path, dataset_type="differential_expression", **kw):
    item = {"dataset_id": f"id-{file_path}", "dataset_type": dataset_type,
            "file_path": file_path, "organism": "mouse",
            "project_name": "2026-05-abc-rna", "experiment_id": "2026-05-abc-rna"}
    if dataset_type in check_manifest.CONTRAST:
        item.update(contrast_case="6H", contrast_control="Ctrl")
    item.update(kw)
    return item


def _run(tmp_path, items, files=None):
    run = tmp_path / "2026-05-abc-rna"
    (run / "datasets").mkdir(parents=True)
    frame = pd.DataFrame({"gene_id": ["G1", "G2"], "log2fc": [1.0, -1.0],
                          "pvalue": [0.001, 0.1], "adj_pvalue": [0.01, 0.2]})
    for name in files if files is not None else [it["file_path"] for it in items]:
        frame.to_parquet(run / "datasets" / name, index=False)
    (run / "seqviewer_manifest.json").write_text(json.dumps({"datasets": items}), encoding="utf-8")
    return run


def test_a_passing_run_imports_without_missing_fields(tmp_path):
    run = _run(tmp_path, [_item("6H_DE.parquet"), _item("6H_GO.parquet", "go_analysis"),
                          _item("ts.parquet", "time_series")])
    assert check_manifest.check(run) == ([], 3)
    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(run)[0] == 3
    assert [missing_fields(m) for m in db.metadata_list] == [[], [], []]


@pytest.mark.parametrize("change,files,problem", [
    ({"organism": ""}, None, "a.parquet: organism is empty"),
    ({"experiment_id": ""}, None, "a.parquet: experiment_id is empty"),
    ({"dataset_type": "DE"}, None, "a.parquet: unknown dataset_type 'DE'"),
    ({"contrast_control": ""}, None, "a.parquet: contrast_case / contrast_control is empty"),
    ({}, [], "a.parquet: file not found in datasets/"),
])
def test_each_problem_is_reported(tmp_path, change, files, problem):
    run = _run(tmp_path, [_item("a.parquet", **change)], files)
    assert check_manifest.check(run)[0] == [problem]


def test_results_outside_experiments_need_no_experiment_id(tmp_path):
    # e.g. an ATAC delivery's chromVAR result sits in datasets[] next to its DA results
    run = _run(tmp_path, [_item("da.parquet", "atac_seq"),
                          _item("tf.parquet", "chromvar_diff_tf", experiment_id="")])
    assert check_manifest.check(run) == ([], 2)


def test_duplicates_and_a_leftover_metadata_json_are_reported(tmp_path):
    run = _run(tmp_path, [_item("a.parquet", dataset_id="same"),
                          _item("b.parquet", dataset_id="same")])
    (run / "metadata.json").write_text("{}", encoding="utf-8")
    assert check_manifest.check(run)[0] == [
        "metadata.json exists: the app reads it instead of seqviewer_manifest.json",
        "b.parquet: duplicate dataset_id"]


def test_command_line(tmp_path):
    good = _run(tmp_path, [_item("a.parquet")])
    done = subprocess.run([sys.executable, str(SCRIPT), str(good)], capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (0, "OK: 1 datasets")
    (good / "datasets" / "a.parquet").unlink()
    done = subprocess.run([sys.executable, str(SCRIPT), str(good)], capture_output=True, text=True)
    assert done.returncode == 1 and "file not found" in done.stdout
