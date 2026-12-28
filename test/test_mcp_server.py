"""MCP server v1: tool service, policy, resources, and registration."""

import asyncio
import base64
import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

import mcp_server
from mcp_server import MCPPolicy, MCPToolService


def _de_csv(tmp_path):
    path = tmp_path / "de.csv"
    pd.DataFrame(
        {
            "gene_id": ["G1", "G2", "G3"],
            "log2fc": [2.0, -3.0, 0.1],
            "adj_pvalue": [0.01, 0.02, 0.8],
            "base_mean": [100.0, 200.0, 50.0],
        }
    ).to_csv(path, index=False)
    return path


def _de_csv_b(tmp_path):
    path = tmp_path / "de2.csv"
    pd.DataFrame(
        {
            "gene_id": ["G2", "G3", "G4"],
            "log2fc": [1.5, -2.0, 2.5],
            "adj_pvalue": [0.01, 0.02, 0.03],
        }
    ).to_csv(path, index=False)
    return path


def _service(tmp_path, **policy_kwargs):
    _de_csv(tmp_path)
    _de_csv_b(tmp_path)
    kwargs = {"workspace_root": tmp_path, "audit_log": tmp_path / "audit.jsonl"}
    kwargs.update(policy_kwargs)
    return MCPToolService(MCPPolicy(**kwargs))


def _seed_database(db_dir, **meta_kwargs):
    """Import one DE dataset into an isolated (non-global) local database."""
    from models.data_models import Dataset, DatasetType, PreloadedDatasetMetadata
    from utils.database_manager import DatabaseManager

    dataset = Dataset(
        "de",
        DatasetType.DIFFERENTIAL_EXPRESSION,
        dataframe=pd.DataFrame(
            {
                "gene_id": ["G1", "G2", "G3"],
                "log2fc": [2.0, -3.0, 0.1],
                "adj_pvalue": [0.01, 0.02, 0.8],
            }
        ),
    )
    meta_fields = dict(
        dataset_id="",
        alias="Test DE dataset",
        original_filename="de.csv",
        dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION,
        researcher=["jdoe"],
        notes="internal pilot notes",
        project_name="secret-project",
    )
    meta_fields.update(meta_kwargs)
    metadata = PreloadedDatasetMetadata(**meta_fields)
    manager = DatabaseManager(database_dir=Path(db_dir))
    assert manager.import_dataset(dataset, metadata)
    return metadata.dataset_id


def _service_with_db(tmp_path, db_dir, **policy_kwargs):
    _de_csv(tmp_path)
    kwargs = {"workspace_root": tmp_path, "audit_log": tmp_path / "audit.jsonl"}
    kwargs.update(policy_kwargs)
    return MCPToolService(MCPPolicy(**kwargs), database_dir=db_dir)


def test_policy_defaults_are_schema_only(tmp_path):
    policy = MCPPolicy(workspace_root=tmp_path, audit_log=None)
    assert policy.data_policy == "schema_only"
    assert policy.allow_row_preview is False
    assert policy.allow_images is False
    assert policy.allow_write is False
    assert policy.allow_network is False
    assert policy.allow_database is False
    assert policy.max_preview_rows == 20


def test_preview_policy_requires_preview_level(tmp_path):
    with pytest.raises(ValueError, match="allow_row_preview"):
        MCPPolicy(workspace_root=tmp_path, allow_row_preview=True, audit_log=None)
    policy = MCPPolicy(workspace_root=tmp_path, data_policy="preview", audit_log=None)
    assert policy.allow_row_preview is True


def test_load_describe_summary_and_close(tmp_path):
    svc = _service(tmp_path)
    loaded = svc.load_dataset("de.csv", "differential_expression")
    assert loaded["dataset_type"] == "differential_expression"
    assert loaded["rows"] == 3
    assert loaded["handle"]
    assert "G1" not in json.dumps(loaded)
    assert str(tmp_path) not in json.dumps(loaded)

    described = svc.describe_dataset(loaded["handle"])
    assert described["dtypes"]["log2fc"] == "float64"
    assert "G1" not in json.dumps(described)
    assert str(tmp_path) not in json.dumps(described)

    summary = svc.summarize_dataset(loaded["handle"])
    assert summary["summary"]["row_count"] == 3
    assert str(tmp_path) not in json.dumps(summary)
    assert svc.list_datasets()["datasets"][0]["rows"] == 3

    assert svc.close_dataset(loaded["handle"])["closed"] is True
    assert svc.describe_dataset(loaded["handle"])["error_code"] == "UNKNOWN_HANDLE"


def test_default_policy_denies_rows_images_and_writes(tmp_path):
    svc = _service(tmp_path)
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]

    assert svc.query_rows(handle)["error_code"] == "ROW_PREVIEW_DENIED"
    assert (
        svc.plot(handle, "volcano", out_path="out.png")["error_code"] == "IMAGES_DENIED"
    )
    assert svc.export_table(handle, "out.csv")["error_code"] == "WRITE_DENIED"


def test_plot_also_requires_write_permission(tmp_path):
    svc = _service(tmp_path, allow_images=True)
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    assert (
        svc.plot(handle, "volcano", out_path="out.png")["error_code"] == "WRITE_DENIED"
    )


def test_filter_returns_child_handle_without_rows(tmp_path):
    svc = _service(tmp_path)
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    child = svc.filter_dataset(
        handle, "statistical", {"adj_pvalue_max": 0.05, "log2fc_min": 1.0}
    )
    assert child["parent_handle"] == handle
    assert child["handle"] != handle
    assert child["rows_before"] == 3
    assert child["rows_after"] == 2
    assert "G1" not in json.dumps(child)


def test_compare_defaults_to_counts_only(tmp_path):
    svc = _service(tmp_path)
    a = svc.load_dataset("de.csv", "differential_expression")["handle"]
    b = svc.load_dataset("de2.csv", "differential_expression")["handle"]
    out = svc.compare_datasets([a, b])
    assert out["overlap_stats"]["common_genes_count"] == 1
    assert "common_genes" not in out
    assert "unique_genes" not in out
    assert "comparison_table" not in out
    assert "G1" not in json.dumps(out)


def test_compare_gene_lists_require_aggregate(tmp_path):
    svc = _service(tmp_path)
    a = svc.load_dataset("de.csv", "differential_expression")["handle"]
    b = svc.load_dataset("de2.csv", "differential_expression")["handle"]
    denied = svc.compare_datasets([a, b], include_genes=True)
    assert denied["error_code"] == "GENE_LIST_DENIED"

    aggregate = _service(tmp_path, data_policy="aggregate")
    a = aggregate.load_dataset("de.csv", "differential_expression")["handle"]
    b = aggregate.load_dataset("de2.csv", "differential_expression")["handle"]
    out = aggregate.compare_datasets([a, b], include_genes=True)
    assert set(out["common_genes"]) == {"G2"}
    assert out["unique_genes"]["de"] == ["G1"]
    assert set(out["unique_genes"]["de2"]) == {"G3", "G4"}


def test_compare_table_requires_preview(tmp_path):
    svc = _service(tmp_path)
    a = svc.load_dataset("de.csv", "differential_expression")["handle"]
    b = svc.load_dataset("de2.csv", "differential_expression")["handle"]
    denied = svc.compare_datasets([a, b], include_table=True)
    assert denied["error_code"] == "TABLE_DENIED"

    preview = _service(tmp_path, data_policy="preview")
    a = preview.load_dataset("de.csv", "differential_expression")["handle"]
    b = preview.load_dataset("de2.csv", "differential_expression")["handle"]
    out = preview.compare_datasets(
        [a, b], include_table=True, include_genes=True, table_limit=2
    )
    assert len(out["comparison_table"]) == 2
    assert set(out["common_genes"]) == {"G2"}


def test_compare_requires_two_handles(tmp_path):
    svc = _service(tmp_path)
    a = svc.load_dataset("de.csv", "differential_expression")["handle"]
    out = svc.compare_datasets([a])
    assert out["error_code"] == "TOO_FEW_DATASETS"


def _fake_enrichment_result(source="dataset", dataset_name="Enrichment: de"):
    from models.enrichment_models import EnrichmentRequest, EnrichmentResult

    request = EnrichmentRequest(
        source=source,
        dataset_name="de",
        fc_min=1.0,
        fdr_max=0.05,
        direction="TOTAL",
        organism="human",
        libraries=["BP"],
        engine="offline",
    )
    return EnrichmentResult(
        dataframe=pd.DataFrame(
            {
                "term_id": ["GO:1", "GO:2"],
                "description": ["Term 1", "Term 2"],
                "fdr": [0.01, 0.02],
                "gene_count": [2, 1],
                "ontology": ["BP", "BP"],
                "direction": ["TOTAL", "TOTAL"],
            }
        ),
        request=request,
        metadata={"n_deg": 2, "engine_effective": "fake"},
        warnings=[],
        engine_used="fake",
        dataset_name=dataset_name,
    )


def _meta_csv(tmp_path):
    path = tmp_path / "meta.csv"
    pd.DataFrame(
        {
            "gene_id": ["G1", "G2", "G3"],
            "symbol": ["G1", "G2", "G3"],
            "log2fc": [2.0, -2.0, 0.1],
            "adj_pvalue": [0.01, 0.02, 0.8],
            "meta_fdr_fisher": [0.01, 0.02, 0.8],
            "meta_log2fc_mean": [2.0, -2.0, 0.1],
            "meta_z": [3.0, -3.0, 0.1],
        }
    ).to_csv(path, index=False)
    return path


def test_enrichment_requires_network_and_aggregate_policy(tmp_path):
    svc = _service(tmp_path)
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    assert svc.run_enrichment(handle)["error_code"] == "NETWORK_DENIED"

    network = _service(tmp_path, allow_network=True)
    handle = network.load_dataset("de.csv", "differential_expression")["handle"]
    assert network.run_enrichment(handle)["error_code"] == "ENRICHMENT_POLICY_DENIED"


def test_enrichment_top_terms_and_table_policy(tmp_path, monkeypatch):
    svc = _service(tmp_path, allow_network=True, data_policy="aggregate")
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    monkeypatch.setattr(
        svc.enrichment,
        "run_dataset",
        lambda dataset, request: _fake_enrichment_result(),
    )
    out = svc.run_enrichment(handle)
    assert out["n_terms"] == 2
    assert len(out["top_terms"]) == 2
    assert "table" not in out
    assert (
        svc.run_enrichment(handle, include_table=True)["error_code"] == "TABLE_DENIED"
    )

    preview = _service(tmp_path, allow_network=True, data_policy="preview")
    handle = preview.load_dataset("de.csv", "differential_expression")["handle"]
    monkeypatch.setattr(
        preview.enrichment,
        "run_dataset",
        lambda dataset, request: _fake_enrichment_result(),
    )
    out = preview.run_enrichment(handle, include_table=True, top_n=1)
    assert len(out["table"]) == 1


def test_enrichment_paste_requires_network_and_aggregate_policy(tmp_path):
    svc = _service(tmp_path)
    assert svc.run_enrichment_paste(["G1", "G2"])["error_code"] == "NETWORK_DENIED"

    network = _service(tmp_path, allow_network=True)
    assert (
        network.run_enrichment_paste(["G1", "G2"])["error_code"]
        == "ENRICHMENT_POLICY_DENIED"
    )


def test_enrichment_paste_top_terms_and_table_policy(tmp_path, monkeypatch):
    svc = _service(tmp_path, allow_network=True, data_policy="aggregate")
    monkeypatch.setattr(
        svc.enrichment,
        "run_paste",
        lambda request: _fake_enrichment_result(
            source="paste", dataset_name="Enrichment: Gene List"
        ),
    )
    out = svc.run_enrichment_paste(["G1", "G2"])
    assert out["n_terms"] == 2
    assert out["dataset_name"] == "Enrichment: Gene List"
    assert "handle" not in out
    assert "table" not in out
    assert (
        svc.run_enrichment_paste(["G1", "G2"], include_table=True)["error_code"]
        == "TABLE_DENIED"
    )

    preview = _service(tmp_path, allow_network=True, data_policy="preview")
    monkeypatch.setattr(
        preview.enrichment,
        "run_paste",
        lambda request: _fake_enrichment_result(
            source="paste", dataset_name="Enrichment: Gene List"
        ),
    )
    out = preview.run_enrichment_paste(["G1", "G2"], include_table=True, top_n=1)
    assert len(out["table"]) == 1


def test_enrichment_meta_requires_network_and_aggregate_policy(tmp_path):
    _meta_csv(tmp_path)
    svc = _service(tmp_path)
    handle = svc.load_dataset("meta.csv", "differential_expression")["handle"]
    assert svc.run_enrichment_meta(handle)["error_code"] == "NETWORK_DENIED"

    network = _service(tmp_path, allow_network=True)
    handle = network.load_dataset("meta.csv", "differential_expression")["handle"]
    assert (
        network.run_enrichment_meta(handle)["error_code"] == "ENRICHMENT_POLICY_DENIED"
    )


def test_enrichment_meta_top_terms_table_and_prerank(tmp_path, monkeypatch):
    _meta_csv(tmp_path)
    svc = _service(tmp_path, allow_network=True, data_policy="aggregate")
    handle = svc.load_dataset("meta.csv", "differential_expression")["handle"]
    monkeypatch.setattr(
        svc.enrichment,
        "run_meta",
        lambda dataset, request: _fake_enrichment_result(
            source="meta", dataset_name="Enrichment: Meta Comparison"
        ),
    )
    out = svc.run_enrichment_meta(handle, prerank=True)
    assert out["n_terms"] == 2
    assert out["prerank"] is True
    assert out["handle"] == handle
    assert "table" not in out
    assert (
        svc.run_enrichment_meta(handle, include_table=True)["error_code"]
        == "TABLE_DENIED"
    )

    preview = _service(tmp_path, allow_network=True, data_policy="preview")
    handle = preview.load_dataset("meta.csv", "differential_expression")["handle"]
    monkeypatch.setattr(
        preview.enrichment,
        "run_meta",
        lambda dataset, request: _fake_enrichment_result(
            source="meta", dataset_name="Enrichment: Meta Comparison"
        ),
    )
    out = preview.run_enrichment_meta(handle, include_table=True, top_n=1)
    assert len(out["table"]) == 1


def _expr_csv(tmp_path):
    path = tmp_path / "expr.csv"
    pd.DataFrame(
        {
            "gene_id": ["Nkx2-4", "Sim1"],
            "gene_name": ["Nkx2-4", "Sim1"],
            "CT1": [5.0, 0.5],
            "CT2": [1.0, 3.0],
            "CT3": [0.0, 2.0],
        }
    ).to_csv(path, index=False)
    return path


def test_search_genes_is_always_allowed(tmp_path):
    _expr_csv(tmp_path)
    svc = _service(tmp_path)
    handle = svc.load_dataset("expr.csv", "expression_summary")["handle"]
    out = svc.search_genes(handle, "nkx")
    assert out["genes"] == [{"gene_id": "Nkx2-4", "gene_name": "Nkx2-4"}]
    assert out["count"] == 1


def test_expression_lookup_requires_aggregate_policy(tmp_path):
    _expr_csv(tmp_path)
    svc = _service(tmp_path)
    handle = svc.load_dataset("expr.csv", "expression_summary")["handle"]
    assert (
        svc.expression_lookup(handle, ["Nkx2-4"])["error_code"]
        == "EXPRESSION_VALUES_DENIED"
    )


def test_expression_lookup_returns_ranked_rows(tmp_path):
    _expr_csv(tmp_path)
    svc = _service(tmp_path, data_policy="aggregate")
    handle = svc.load_dataset("expr.csv", "expression_summary")["handle"]
    out = svc.expression_lookup(handle, ["Nkx2-4"], top_n_cell_types=2)
    assert out["n_rows"] == 2
    cell_types = {row["cell_type"] for row in out["rows"]}
    assert cell_types == {"CT1", "CT2"}


def test_plot_preview_is_png_and_optional(tmp_path):
    svc = _service(tmp_path, allow_images=True, allow_write=True)
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    out = svc.plot(handle, "volcano", out_path="v.svg")
    assert out["artifact"] == "v.svg"
    preview = out["image_preview"]
    assert preview["mime_type"] == "image/png"  # PNG even when the artifact is SVG
    assert base64.b64decode(preview["data"])[:8] == b"\x89PNG\r\n\x1a\n"

    out = svc.plot(handle, "volcano", out_path="v2.png", return_image=False)
    assert "image_preview" not in out


def test_with_image_content_splits_text_and_image():
    pytest.importorskip("mcp_types")
    result = mcp_server._with_image_content(
        {"artifact": "v.png", "image_preview": {"mime_type": "image/png", "data": "QUJD"}}
    )
    assert [b.type for b in result.content] == ["text", "image"]
    assert json.loads(result.content[0].text) == {"artifact": "v.png"}
    assert result.content[1].data == "QUJD"

    errored = mcp_server._with_image_content({"error_code": "IMAGES_DENIED"})
    assert [b.type for b in errored.content] == ["text"]


def test_enrichment_result_handle_is_plottable_and_exportable(tmp_path, monkeypatch):
    svc = _service(
        tmp_path, allow_network=True, data_policy="aggregate",
        allow_images=True, allow_write=True,
    )
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    monkeypatch.setattr(
        svc.enrichment, "run_dataset", lambda dataset, request: _fake_enrichment_result()
    )
    out = svc.run_enrichment(handle)
    result_handle = out["result_handle"]
    described = svc.describe_dataset(result_handle)
    assert described["dataset_type"] == "go_analysis"
    assert described["rows"] == 2
    assert svc.list_datasets()["datasets"][-1]["handle"] == result_handle

    exported = svc.export_table(result_handle, "go.csv")
    assert exported["artifact"] == "go.csv"
    assert len(pd.read_csv(tmp_path / "go.csv")) == 2


def test_enrichment_paste_and_meta_also_return_result_handle(tmp_path, monkeypatch):
    _meta_csv(tmp_path)
    svc = _service(tmp_path, allow_network=True, data_policy="aggregate")
    monkeypatch.setattr(
        svc.enrichment, "run_paste",
        lambda request: _fake_enrichment_result("paste", "Enrichment: Gene List"),
    )
    monkeypatch.setattr(
        svc.enrichment, "run_meta",
        lambda dataset, request: _fake_enrichment_result("meta", "Enrichment: Meta Comparison"),
    )
    paste = svc.run_enrichment_paste(["G1", "G2"])
    assert svc.describe_dataset(paste["result_handle"])["name"] == "Enrichment: Gene List"
    meta_handle = svc.load_dataset("meta.csv", "differential_expression")["handle"]
    meta = svc.run_enrichment_meta(meta_handle)
    assert svc.describe_dataset(meta["result_handle"])["dataset_type"] == "go_analysis"


def test_compare_result_handle_holds_comparison_table(tmp_path):
    svc = _service(tmp_path, allow_write=True)
    a = svc.load_dataset("de.csv", "differential_expression")["handle"]
    b = svc.load_dataset("de2.csv", "differential_expression")["handle"]
    out = svc.compare_datasets([a, b])
    assert "comparison_table" not in out  # still counts-only at schema_only
    result_handle = out["result_handle"]
    described = svc.describe_dataset(result_handle)
    assert described["name"] == "Comparison: de vs de2"
    assert "Gene" in described["columns"]
    assert "G1" not in json.dumps(described)  # handle itself exposes no row values
    svc.export_table(result_handle, "cmp.csv")
    assert set(pd.read_csv(tmp_path / "cmp.csv")["Gene"]) == {"G1", "G2", "G3", "G4"}


def test_preview_images_write_and_audit(tmp_path):
    svc = _service(
        tmp_path,
        data_policy="preview",
        allow_images=True,
        allow_write=True,
        max_preview_rows=5,
    )
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]

    rows = svc.query_rows(handle, ["gene_id", "log2fc"], limit=1)
    assert rows["rows"] == 1
    assert rows["data"][0]["gene_id"] == "G1"

    plotted = svc.plot(handle, "volcano", out_path="out.png")
    assert plotted["artifact"] == "out.png"
    assert (tmp_path / "out.png").exists()

    exported = svc.export_table(handle, "out.csv")
    assert exported["artifact"] == "out.csv"
    assert (tmp_path / "out.csv").exists()

    audit = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert '"tool": "query_rows"' in audit
    assert "G1" not in audit


def test_database_tools_denied_by_default(tmp_path):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir)
    assert svc.list_database()["error_code"] == "DATABASE_DENIED"
    assert svc.describe_database("whatever")["error_code"] == "DATABASE_DENIED"
    assert svc.load_from_database("whatever")["error_code"] == "DATABASE_DENIED"


def test_database_list_redacts_identifying_fields_at_schema_only(tmp_path):
    db_dir = tmp_path / "appdb"
    dataset_id = _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir, allow_database=True)
    out = svc.list_database()
    assert len(out["datasets"]) == 1
    entry = out["datasets"][0]
    assert entry["dataset_id"] == dataset_id
    assert entry["alias"] == "Test DE dataset"
    assert entry["row_count"] == 3
    assert "researcher" not in entry
    assert "notes" not in entry
    assert "project_name" not in entry
    assert "file_path" not in entry  # never resolves inside the MCP workspace


def test_database_list_redacts_accession_and_sample_ids_at_schema_only(tmp_path):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir, source="public", accession="GSE000001",
                   samples_case=["S4"], subjects_case=["m2"], subjects=["m1", "m2"],
                   collection={"name": "Lab", "fields": {"researcher": ["jdoe"]}})
    hidden = ("accession", "samples_case", "subjects_case", "subjects", "collection")
    entry = _service_with_db(tmp_path, db_dir, allow_database=True).list_database()["datasets"][0]
    assert entry["source"] == "public"
    assert not [key for key in hidden if key in entry]
    shown = _service_with_db(tmp_path, db_dir, allow_database=True,
                             data_policy="aggregate").list_database()["datasets"][0]
    assert shown["accession"] == "GSE000001" and shown["subjects"] == ["m1", "m2"]
    assert shown["collection"]["name"] == "Lab"


def test_database_list_shows_identifying_fields_with_aggregate_policy(tmp_path):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir, allow_database=True, data_policy="aggregate")
    entry = svc.list_database()["datasets"][0]
    assert entry["researcher"] == ["jdoe"]
    assert entry["notes"] == "internal pilot notes"
    assert entry["project_name"] == "secret-project"
    # the DB-internal filename must be dropped even when other identifying
    # fields are shown — it's never a workspace path.
    assert "file_path" not in entry


def test_database_list_drops_file_path_even_when_cwd_equals_workspace(tmp_path, monkeypatch):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir)
    monkeypatch.chdir(tmp_path)  # file_path is a bare filename; make it resolvable under cwd
    svc = _service_with_db(tmp_path, db_dir, allow_database=True, data_policy="preview")
    entry = svc.list_database()["datasets"][0]
    assert "file_path" not in entry


def test_database_list_filters_by_query(tmp_path):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir, alias="Alpha")
    _seed_database(db_dir, alias="Beta")
    svc = _service_with_db(tmp_path, db_dir, allow_database=True)
    out = svc.list_database(query="alpha")
    assert [d["alias"] for d in out["datasets"]] == ["Alpha"]


def test_describe_database_redacts_and_includes_schema(tmp_path):
    db_dir = tmp_path / "appdb"
    dataset_id = _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir, allow_database=True)
    out = svc.describe_database(dataset_id)
    assert out["dataset_id"] == dataset_id
    assert "researcher" not in out
    assert out["schema"]["rows"] == 3


def test_load_from_database_returns_usable_handle(tmp_path):
    db_dir = tmp_path / "appdb"
    dataset_id = _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir, allow_database=True, data_policy="preview")
    loaded = svc.load_from_database(dataset_id)
    assert loaded["rows"] == 3
    handle = loaded["handle"]
    rows = svc.query_rows(handle)
    assert rows["rows"] == 3


def test_database_tools_do_not_touch_disk_until_enabled(tmp_path, monkeypatch):
    db_dir = tmp_path / "appdb"
    _seed_database(db_dir)
    svc = _service_with_db(tmp_path, db_dir)  # allow_database defaults to False
    # Constructing the service must not have scanned/created the DB dir on its own —
    # only _seed_database (the test fixture) touched it so far.
    assert svc._database is None


def test_path_traversal_and_absolute_outside_are_denied(tmp_path):
    svc = _service(tmp_path, allow_write=True)
    assert svc.load_dataset("../outside.csv")["error_code"] == "PATH_OUTSIDE_WORKSPACE"
    handle = svc.load_dataset("de.csv", "differential_expression")["handle"]
    assert (
        svc.export_table(handle, "../outside.csv")["error_code"]
        == "PATH_OUTSIDE_WORKSPACE"
    )


def test_help_tool_and_resources(tmp_path):
    svc = _service(tmp_path)
    hits = svc.get_help(query="command line")["sections"]
    assert any("command-line" in h["slug"] for h in hits)
    assert all("path" not in h for h in hits)
    section = svc.get_help(section="19-command-line-interface")["markdown"]
    assert "# " in section


def test_policy_file_opt_in(tmp_path):
    (tmp_path / ".cmg-mcp-policy.json").write_text(
        json.dumps(
            {
                "data_policy": "preview",
                "allow_images": True,
                "allow_write": True,
                "allow_network": True,
                "max_preview_rows": 5,
                "audit_log": None,
            }
        ),
        encoding="utf-8",
    )
    policy = MCPPolicy.from_file(tmp_path)
    assert policy.data_policy == "preview"
    assert policy.allow_images is True
    assert policy.allow_write is True
    assert policy.allow_network is True
    assert policy.max_preview_rows == 5


def test_build_server_registers_v1_tools_resources_and_prompts(tmp_path):
    pytest.importorskip("mcp.server.mcpserver")
    server = mcp_server.build_server(MCPPolicy(workspace_root=tmp_path, audit_log=None))

    async def inspect():
        tools = await server.list_tools()
        resources = await server.list_resources()
        templates = await server.list_resource_templates()
        prompts = await server.list_prompts()
        return tools, resources, templates, prompts

    tools, resources, templates, prompts = asyncio.run(inspect())
    names = {t.name for t in tools}
    assert {
        "load_dataset",
        "describe_dataset",
        "query_rows",
        "plot",
        "export_table",
        "get_help",
    } <= names
    assert any(r.uri == "help://index" for r in resources)
    assert any(r.uri_template == "help://section/{slug}" for r in templates)
    assert any(r.uri_template == "schema://dataset/{dataset_type}" for r in templates)
    assert {"de-analysis", "expression-summary", "composition", "compare-datasets"} <= {
        p.name for p in prompts
    }


def test_call_tool_dispatch(tmp_path):
    pytest.importorskip("mcp.server.mcpserver")
    _de_csv(tmp_path)
    server = mcp_server.build_server(MCPPolicy(workspace_root=tmp_path, audit_log=None))

    async def call():
        return await server.call_tool(
            "load_dataset", {"path": "de.csv", "type_hint": "differential_expression"}
        )

    result = asyncio.run(call())
    assert result.is_error is False
    payload = json.loads(result.content[0].text)
    assert payload["dataset_type"] == "differential_expression"
    assert payload["rows"] == 3
    assert payload["handle"]


def test_stdio_end_to_end(tmp_path):
    pytest.importorskip("mcp.server.mcpserver")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    _de_csv(tmp_path)
    repo = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "PYTHONPATH": str(repo / "src"),
        "CMG_MCP_WORKSPACE": str(tmp_path),
    }
    env.pop("CMG_MCP_DISABLE", None)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server"],
        env=env,
        cwd=str(repo),
    )

    async def run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.server_info.name == "cmg-seqviewer"
                tools = await session.list_tools()
                assert len(tools.tools) == 26      # + link_results (P5a), module tools (P5b), integrate_rna_atac, tf_activity
                assert {"link_results", "list_modules", "run_enrichment_modules"} \
                    <= {t.name for t in tools.tools}
                result = await session.call_tool(
                    "load_dataset",
                    {"path": "de.csv", "type_hint": "differential_expression"},
                )
                assert result.is_error is False
                payload = json.loads(result.content[0].text)
                assert payload["rows"] == 3
                assert payload["handle"]

    asyncio.run(run())


def test_stdio_plot_returns_image_content(tmp_path):
    pytest.importorskip("mcp.server.mcpserver")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    _de_csv(tmp_path)
    (tmp_path / ".cmg-mcp-policy.json").write_text(
        json.dumps({"allow_images": True, "allow_write": True, "audit_log": None}),
        encoding="utf-8",
    )
    repo = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(repo / "src"), "CMG_MCP_WORKSPACE": str(tmp_path)}
    env.pop("CMG_MCP_DISABLE", None)
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_server"], env=env, cwd=str(repo)
    )

    async def run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {t.name: t for t in (await session.list_tools()).tools}
                plot_args = tools["plot"].input_schema["properties"]
                assert {"handle", "plot_type", "out_path", "return_image"} <= set(plot_args)

                loaded = await session.call_tool(
                    "load_dataset", {"path": "de.csv", "type_hint": "differential_expression"}
                )
                handle = json.loads(loaded.content[0].text)["handle"]
                result = await session.call_tool(
                    "plot", {"handle": handle, "plot_type": "volcano", "out_path": "v.png"}
                )
                assert result.is_error is False
                kinds = [block.type for block in result.content]
                assert kinds == ["text", "image"]
                text = json.loads(result.content[0].text)
                assert text["artifact"] == "v.png"
                assert "image_preview" not in text  # base64 only in the image block
                assert result.content[1].mime_type == "image/png"
                assert base64.b64decode(result.content[1].data)[:8] == b"\x89PNG\r\n\x1a\n"

                no_image = await session.call_tool(
                    "plot",
                    {"handle": handle, "plot_type": "volcano", "out_path": "v2.png",
                     "return_image": False},
                )
                assert [block.type for block in no_image.content] == ["text"]

    asyncio.run(run())


def test_kill_switch(monkeypatch):
    monkeypatch.setenv("CMG_MCP_DISABLE", "1")
    assert mcp_server.main() == 1
