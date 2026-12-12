"""
seqviewer_manifest.json 반입 테스트.

파이프라인이 manifest에 dataset_id/original_filename/file_path를 모두 채우지
않아도 반입되어야 하고(이전에는 조용히 컬럼 추측으로 fallback), 폴더명
/YYYY-[MM-]initials-…/ 실행 폴더명에서 project/researcher/analysis_date가 보완되어야 한다.
"""

import json

import pandas as pd
import pytest

from models.data_models import Dataset, DatasetType, PreloadedDatasetMetadata
from utils.database_manager import DatabaseManager, _parse_researcher_from_path


def _write_parquet(path):
    df = pd.DataFrame({
        "gene_id": ["G1", "G2"],
        "log2fc": [1.0, -2.0],
        "adj_pvalue": [0.01, 0.02],
        "baseMean": [100.0, 200.0],
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def test_manifest_minimal_fields_are_derived_and_path_fallback_applied(tmp_path):
    source = tmp_path / "2026-ljh-human-de"
    _write_parquet(source / "datasets" / "de.parquet")
    (source / "seqviewer_manifest.json").write_text(json.dumps({
        "datasets": [{
            "alias": "Tcell IFN DE",
            "original_filename": "de.parquet",
            "dataset_type": "differential_expression",
            "organism": "human",
        }]
    }), encoding="utf-8")

    db = DatabaseManager(database_dir=tmp_path / "db")
    imported, skipped_dup, skipped_no_file = db.import_from_folder(source)

    assert (imported, skipped_dup, skipped_no_file) == (1, 0, 0)
    meta = db.metadata_list[0]
    assert meta.alias == "Tcell IFN DE"
    assert meta.file_path == "de.parquet"          # original_filename에서 보완
    assert meta.dataset_id                         # manifest에 없어도 생성
    assert meta.researcher == ["ljh"]              # 폴더명에서 추론
    assert meta.analysis_date == "2026-01-01"
    assert "ljh" in meta.tags


@pytest.mark.parametrize("folder,researcher,date", [
    ("2026-03-abc-rna", ["abc"], "2026-03-01"),
    ("2026-07-xyz-rna-human", ["xyz"], "2026-07-01"),
    ("2026-05-abc-mouse-rna", ["abc"], "2026-05-01"),
    ("2026-abc-human-de", ["abc"], "2026-01-01"),           # older rule, no month
    ("2025-abc-xyz-mouse-atac", ["abc", "xyz"], "2025-01-01"),
    ("2026-05-abc-hic", ["abc"], "2026-05-01"),             # unknown assay word
    ("GSE000001-demo-mouse", [], ""),
    ("results", [], ""),
])
def test_researcher_and_month_from_run_folder_name(folder, researcher, date):
    assert _parse_researcher_from_path(folder) == (researcher, date)


def _manifest(source, items):
    for item in items:
        _write_parquet(source / "datasets" / item["original_filename"])
    (source / "seqviewer_manifest.json").write_text(
        json.dumps({"datasets": items}), encoding="utf-8")


def test_public_data_folder_names_the_project(tmp_path):
    source = tmp_path / "GSE000001-demo-mouse"
    _manifest(source, [{"original_filename": "a.parquet", "alias": "A vs B DE",
                        "dataset_type": "differential_expression", "organism": "mouse"}])
    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(source)[0] == 1
    meta = db.metadata_list[0]
    assert meta.project_name == "GSE000001-demo-mouse"
    assert (meta.researcher, meta.analysis_date) == ([], "")


def test_manifest_values_win_over_the_folder_name(tmp_path):
    source = tmp_path / "2026-05-abc-mouse-rna"
    _manifest(source, [{"original_filename": "a.parquet", "dataset_type": "differential_expression",
                        "project_name": "2026-05-abc-mouse-rna-v2", "researcher": ["xyz"],
                        "analysis_date": "2026-05-20"}])
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(source)
    meta = db.metadata_list[0]
    assert (meta.project_name, meta.researcher, meta.analysis_date) == (
        "2026-05-abc-mouse-rna-v2", ["xyz"], "2026-05-20")


def test_manifest_source_accession_and_sample_ids_are_kept(tmp_path):
    source = tmp_path / "GSE000001-demo-mouse"
    _manifest(source, [
        {"original_filename": "pub.parquet", "alias": "Pub DE",
         "dataset_type": "differential_expression", "source": "public",
         "accession": "GSE000001", "samples_case": ["S4", "S5"], "samples_control": "S1",
         "subjects_case": ["m2"], "subjects_control": ["m1"]},
        {"original_filename": "mg.parquet", "alias": "Pub MG", "dataset_type": "time_series",
         "samples": ["S1", "S4"], "subjects": ["m1", "m2"]},
        {"original_filename": "lab.parquet", "alias": "Lab DE",
         "dataset_type": "differential_expression", "project_name": "2026-05-abc-rna"},
    ])
    db_dir = tmp_path / "db"
    DatabaseManager(database_dir=db_dir).import_from_folder(source)

    db = DatabaseManager(database_dir=db_dir)          # read back from metadata.json
    by_alias = {m.alias: m for m in db.metadata_list}
    pub, mg, lab = by_alias["Pub DE"], by_alias["Pub MG"], by_alias["Lab DE"]
    assert (pub.source, pub.accession) == ("public", "GSE000001")
    assert (pub.samples_case, pub.samples_control) == (["S4", "S5"], ["S1"])
    assert (pub.subjects_case, pub.subjects_control) == (["m2"], ["m1"])
    assert (mg.samples, mg.subjects) == (["S1", "S4"], ["m1", "m2"])
    assert lab.to_dict()["samples_case"] == [] and lab.to_dict()["accession"] == ""

    # empty optional fields are left out of metadata.json
    stored = {d["alias"]: d for d in json.loads((db_dir / "metadata.json").read_text())["datasets"]}
    assert "accession" not in stored["Lab DE"] and "samples_case" not in stored["Lab DE"]
    assert stored["Pub DE"]["accession"] == "GSE000001"

    # the accession is searchable
    assert [m.alias for m in db.search_datasets(query="gse000001")] == ["Pub DE"]


def test_folder_without_manifest_leaves_existing_datasets_alone(tmp_path):
    db = DatabaseManager(database_dir=tmp_path / "db")
    frame = pd.DataFrame({"gene_id": ["G1", "G2"], "log2fc": [1.0, -1.0],
                          "adj_pvalue": [0.01, 0.2], "pvalue": [0.001, 0.1]})
    older = PreloadedDatasetMetadata(dataset_id="", alias="older DE", original_filename="older.csv",
                                     dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION)
    assert db.import_dataset(Dataset("older", DatasetType.DIFFERENTIAL_EXPRESSION,
                                     dataframe=frame), older)
    source = tmp_path / "2026-05-abc-mouse-rna"
    (source / "datasets").mkdir(parents=True)
    frame.to_parquet(source / "datasets" / "A_vs_B_DE.parquet", index=False)

    assert db.import_from_folder(source)[0] == 1
    by_alias = {m.alias: m for m in db.metadata_list}
    assert by_alias["older DE"].project_name == ""
    assert by_alias["older DE"].researcher == []
    assert by_alias["older DE"].analysis_date == ""
    new = by_alias["A_vs_B_DE"]
    assert (new.project_name, new.researcher, new.analysis_date) == (
        "2026-05-abc-mouse-rna", ["abc"], "2026-05-01")


def test_manifest_reimport_is_idempotent(tmp_path):
    source = tmp_path / "data"
    _write_parquet(source / "datasets" / "de.parquet")
    (source / "seqviewer_manifest.json").write_text(json.dumps({
        "datasets": [{
            "alias": "DE",
            "original_filename": "de.parquet",
            "dataset_type": "differential_expression",
        }]
    }), encoding="utf-8")

    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(source)[0] == 1
    # dataset_id가 파일명 기반 uuid5로 고정되므로 재반입은 중복으로 건너뛴다.
    assert db.import_from_folder(source)[:2] == (0, 1)


def test_expression_pipeline_manifest_is_adapted(tmp_path):
    """파이프라인 고유 manifest.json(table=expression, files=...)을 인식한다."""
    source = tmp_path / "output_test" / "export" / "expression"
    source.mkdir(parents=True)
    pd.DataFrame({"gene_id": ["G1", "G2"],
                  "CT_A": [1.0, 2.0], "CT_B": [3.0, 4.0]}).to_parquet(
        source / "expression_wide_mean.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"],
                  "CT_A": [10.0, 20.0], "CT_B": [30.0, 40.0]}).to_parquet(
        source / "expression_wide_pct.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"], "gene_name": ["A", "B"],
                  "max_mean_expression": [4.0, 3.0],
                  "max_pct_expressing": [30.0, 40.0],
                  "n_cell_types_detected": [2, 2]}).to_parquet(
        source / "gene_index.parquet")
    pd.DataFrame({"cell_type": ["CT_A", "CT_B"],
                  "n_cells": [100, 200]}).to_parquet(
        source / "cell_type_summary.parquet")
    (source / "manifest.json").write_text(json.dumps({
        "schema_version": "1.0",
        "table": "expression",
        "species": "mouse",
        "gene_id_type": "symbol",
        "cell_type_column": "C66_named",
        "by_dataset": False,
        "n_genes": 2,
        "normalization": "value_layer",
        "detection": "raw counts > 0",
        "files": {
            "expression_wide_mean": "expression_wide_mean.parquet",
            "expression_wide_pct": "expression_wide_pct.parquet",
            "gene_index": "gene_index.parquet",
            "cell_type_summary": "cell_type_summary.parquet",
        },
    }), encoding="utf-8")

    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(source)[0] == 1
    meta = db.metadata_list[0]
    assert meta.dataset_type.value == "expression_summary"
    assert meta.organism == "Mus musculus"
    assert "output_test" in meta.alias
    schema = meta.expression_schema
    assert schema["layout"] == "wide"
    assert schema["pct_scale"] == "0-100"
    assert schema["cell_type_columns"] == ["CT_A", "CT_B"]
    assert meta.cell_type_count == 2

    dataset = db.load_dataset(meta.dataset_id)
    assert dataset is not None
    assert dataset.metadata["cell_types"] == ["CT_A", "CT_B"]
    assert dataset.metadata["pct_scale"] == "0-100"
    assert dataset.metadata["gene_index"] is not None


def test_expression_long_only_pipeline_manifest_is_pivoted(tmp_path):
    source = tmp_path / "output_long" / "export" / "expression"
    source.mkdir(parents=True)
    pd.DataFrame({
        "gene_id": ["G1", "G1", "G2", "G2"],
        "gene_name": ["A", "A", "B", "B"],
        "cell_type": ["CT_A", "CT_B", "CT_A", "CT_B"],
        "dataset": ["ds1"] * 4,
        "n_cells": [10, 10, 10, 10],
        "n_expressing": [5, 0, 10, 2],
        "pct_expressing": [50.0, 0.0, 100.0, 20.0],
        "mean_expression": [1.0, 2.0, 3.0, 4.0],
        "mean_counts": [0.1, 0.2, 0.3, 0.4],
    }).to_parquet(source / "expression_long.parquet")
    pd.DataFrame({
        "gene_id": ["G1", "G2"], "gene_name": ["A", "B"],
        "max_mean_expression": [2.0, 4.0],
        "n_cell_types_detected": [2, 2],
    }).to_parquet(source / "gene_index.parquet")
    pd.DataFrame({"cell_type": ["CT_A", "CT_B"], "dataset": ["ds1", "ds1"],
                  "n_cells": [10, 10]}).to_parquet(source / "cell_type_summary.parquet")
    (source / "manifest.json").write_text(json.dumps({
        "table": "expression",
        "species": "mouse",
        "cell_type_column": "C185_named",
        "by_dataset": True,
        "dataset_column": "Dataset",
        "n_genes": 2,
        "files": {
            "expression_long": "expression_long.parquet",
            "gene_index": "gene_index.parquet",
            "cell_type_summary": "cell_type_summary.parquet",
        },
    }), encoding="utf-8")

    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(source)[0] == 1
    meta = db.metadata_list[0]
    assert meta.expression_schema["layout"] == "long"

    dataset = db.load_dataset(meta.dataset_id)
    assert dataset is not None
    assert dataset.metadata["layout"] == "long"
    assert dataset.metadata["pct_scale"] == "0-100"
    assert dataset.metadata["cell_types"] == ["CT_A || ds1", "CT_B || ds1"]
    assert len(dataset.dataframe) == 2
    assert dataset.metadata["pct_matrix"] is not None


def test_expression_summary_companions_imported_and_loaded(tmp_path):
    source = tmp_path / "hypomap_C66"
    ds_dir = source / "datasets"
    ds_dir.mkdir(parents=True)

    pd.DataFrame({"gene_id": ["G1", "G2"], "gene_name": ["A", "B"],
                  "CT_A": [1.0, 2.0], "CT_B": [3.0, 4.0]}).to_parquet(
        ds_dir / "mean.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"], "CT_A": [10.0, 20.0],
                  "CT_B": [30.0, 40.0]}).to_parquet(ds_dir / "pct.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"], "max_mean": [4.0, 3.0]}).to_parquet(
        ds_dir / "gene_index.parquet")
    pd.DataFrame({"cell_type": ["CT_A", "CT_B"], "n_cells": [100, 200]}).to_parquet(
        ds_dir / "summary.parquet")

    (source / "seqviewer_manifest.json").write_text(json.dumps({
        "datasets": [{
            "alias": "HypoMap C66",
            "file_path": "mean.parquet",
            "dataset_type": "expression_summary",
            "organism": "Mus musculus",
            "cell_type_count": 2,
            "expression_schema": {
                "layout": "wide",
                "pct_scale": "0-100",
                "companion_files": {
                    "pct": "pct.parquet",
                    "gene_index": "gene_index.parquet",
                    "cell_type_summary": "summary.parquet",
                },
            },
        }]
    }), encoding="utf-8")

    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(source)[0] == 1
    meta = db.metadata_list[0]
    assert meta.dataset_type.value == "expression_summary"
    assert meta.cell_type_count == 2
    # companion 파일은 datasets/에 복사되어야 한다.
    for name in ("pct.parquet", "gene_index.parquet", "summary.parquet"):
        assert (tmp_path / "db" / "datasets" / name).exists()

    dataset = db.load_dataset(meta.dataset_id)
    assert dataset is not None
    assert dataset.dataset_type.value == "expression_summary"
    assert dataset.metadata["cell_types"] == ["CT_A", "CT_B"]
    assert dataset.metadata["pct_matrix"] is not None
    assert dataset.metadata["gene_index"] is not None
    assert dataset.metadata["cell_type_summary"] is not None

    # metadata.json 재로드 후에도 expression_schema가 유지되어야 한다.
    db2 = DatabaseManager(database_dir=tmp_path / "db")
    reloaded = next(m for m in db2.metadata_list if m.dataset_type.value == "expression_summary")
    assert reloaded.expression_schema["companion_files"]["pct"] == "pct.parquet"

def test_datasets_dir_auto_detects_expression_wide_bundle(tmp_path):
    """manifest 없이 companion 파일명 세트만 있어도 Refresh에서 자동 감지된다."""
    db_dir = tmp_path / "db"
    ds_dir = db_dir / "datasets"
    ds_dir.mkdir(parents=True)
    pd.DataFrame({"gene_id": ["G1", "G2"],
                  "CT_A": [1.0, 2.0], "CT_B": [3.0, 4.0]}).to_parquet(
        ds_dir / "test_wide_mean.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"],
                  "CT_A": [10.0, 20.0], "CT_B": [30.0, 40.0]}).to_parquet(
        ds_dir / "test_wide_pct.parquet")
    pd.DataFrame({"gene_id": ["G1", "G2"], "gene_name": ["A", "B"],
                  "max_mean_expression": [4.0, 3.0]}).to_parquet(
        ds_dir / "test_gene_index.parquet")
    pd.DataFrame({"cell_type": ["CT_A", "CT_B"],
                  "n_cells": [100, 200]}).to_parquet(
        ds_dir / "test_cell_type_summary.parquet")

    db = DatabaseManager(database_dir=db_dir)
    assert db._scan_and_auto_import(db.datasets_dir) == 1
    assert len(db.metadata_list) == 1
    meta = db.metadata_list[0]
    assert meta.dataset_type.value == "expression_summary"
    assert meta.expression_schema["layout"] == "wide"
    assert meta.expression_schema["companion_files"]["pct"] == "test_wide_pct.parquet"

    dataset = db.load_dataset(meta.dataset_id)
    assert dataset is not None
    assert dataset.metadata["cell_types"] == ["CT_A", "CT_B"]
    assert dataset.metadata["pct_matrix"] is not None
