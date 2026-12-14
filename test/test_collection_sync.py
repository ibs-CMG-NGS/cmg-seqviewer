"""
Dataset collection sync (P1, docs/planning/COLLECTION_SYNC_PLAN.md).

Synthetic collections only: a collection is projects/<id>/ Import Folder
folders plus a collection.json index with a sha256 and size per file.
"""

import hashlib
import json
import shutil
import uuid
import zipfile
from pathlib import Path

import pandas as pd
import pytest

import cli
from models.data_models import DatasetType, PreloadedDatasetMetadata
from services.collection_sync import (CONTENT, DROPPED, INVALID, METADATA, NEW, NOT_IN_COPY,
                                      NOT_READY, UNCHANGED, CollectionCopy, CollectionError,
                                      apply, preview)
from utils.database_manager import DatabaseManager

NS = uuid.uuid5(uuid.NAMESPACE_URL, "cmg-seqviewer")
P1, P2 = "2026-05-abc-mouse-rna", "2026-06-xyz-mouse-rna"


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_de(path, n=3, extra=False):
    df = pd.DataFrame({"gene_id": [f"{path.stem}_G{i}" for i in range(n)],   # distinct per file
                       "log2fc": [1.5 - i for i in range(n)],
                       "adj_pvalue": [0.01 * (i + 1) for i in range(n)],
                       "baseMean": [100.0 + i for i in range(n)]})
    if extra:
        df["gene_symbol"] = [f"S{i}" for i in range(n)]
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def did(project, file):
    return str(uuid.uuid5(NS, f"{project}/{file}"))


def _reindex(root, release, name="Test lab collection", retired=None):
    """collection.json from the project manifests and files (what the core's release does)."""
    projects = []
    for folder in sorted((root / "projects").iterdir()):
        manifest = json.loads((folder / "seqviewer_manifest.json").read_text(encoding="utf-8"))
        entries = []
        for item in manifest["datasets"]:
            f = folder / "datasets" / item["file_path"]
            entries.append({"dataset_id": item["dataset_id"], "alias": item["alias"],
                            "dataset_type": item["dataset_type"], "file_path": item["file_path"],
                            "size": f.stat().st_size, "sha256": _sha(f)})
        projects.append({"id": folder.name, "folder": f"projects/{folder.name}",
                         "datasets": entries})
    (root / "collection.json").write_text(json.dumps({
        "collection": name, "release": release, "generated": f"{release[:10]}T03:00:00",
        "projects": projects, "retired": retired or []}), encoding="utf-8")


def build(root, release="2026-12-13"):
    """Two projects, three DE datasets."""
    spec = {P1: ["a_vs_ctrl_DE.parquet", "b_vs_ctrl_DE.parquet"], P2: ["c_vs_ctrl_DE.parquet"]}
    for project, files in spec.items():
        folder = root / "projects" / project
        items = []
        for file in files:
            _write_de(folder / "datasets" / file)
            items.append({"dataset_id": did(project, file), "alias": Path(file).stem,
                          "dataset_type": "differential_expression", "file_path": file,
                          "original_filename": file, "organism": "mouse",
                          "project_name": project, "experiment_id": project,
                          "contrast_case": file[0].upper(), "contrast_control": "Ctrl",
                          "researcher": [project.split("-")[2]]})
        (folder / "seqviewer_manifest.json").write_text(
            json.dumps({"datasets": items}), encoding="utf-8")
    _reindex(root, release)
    return root


def edit_manifest(root, project, file, **fields):
    path = root / "projects" / project / "seqviewer_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for item in manifest["datasets"]:
        if item["file_path"] == file:
            item.update(fields)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def drop(root, project, file):
    path = root / "projects" / project / "seqviewer_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["datasets"] = [i for i in manifest["datasets"] if i["file_path"] != file]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    (root / "projects" / project / "datasets" / file).unlink()


def next_release(src, dst, release):
    shutil.copytree(src, dst)
    _reindex(dst, release)
    return dst


def sync(db, *paths, **kw):
    with CollectionCopy([Path(p) for p in paths]) as copy:
        plan = preview(db, copy)
        return plan, apply(db, copy, plan, **kw)


def look(db, *paths):
    with CollectionCopy([Path(p) for p in paths]) as copy:
        return preview(db, copy)


def statuses(plan):
    return {i.dataset_id: i.status for i in plan.items}


def zip_folder(folder, out, top="Test lab collection", only=None):
    """A Drive-style download: everything under one top folder."""
    with zipfile.ZipFile(out, "w") as zf:
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder).as_posix()
            if f.is_file() and (only is None or only(rel)):
                zf.write(f, f"{top}/{rel}")
    return out


# ── first sync / idempotence ──────────────────────────────────────────────

def test_first_sync_imports_everything_then_nothing_changes(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    plan, result = sync(db, col)
    assert plan.counts()[NEW] == 3 and all(i.selected for i in plan.items)
    assert len(result["imported"]) == 3 and not result["failed"]

    meta = db.get_metadata(did(P1, "a_vs_ctrl_DE.parquet"))
    assert meta.experiment_id == P1 and meta.contrast_case == "A"
    assert meta.analysis_date == "2026-05-01"          # folder-name fallback, as Import Folder
    assert meta.collection["release"] == "2026-12-13"
    assert meta.collection["sha256"] == _sha(col / "projects" / P1 / "datasets" / "a_vs_ctrl_DE.parquet")
    assert _sha(db.datasets_dir / meta.file_path) == meta.collection["sha256"]

    stored = (tmp_path / "db" / "metadata.json").read_text(encoding="utf-8")
    again = DatabaseManager(database_dir=tmp_path / "db")   # record survives a reload
    plan, result = sync(again, col)
    assert set(statuses(plan).values()) == {UNCHANGED}
    assert result == {"imported": [], "replaced": [], "updated": [], "recorded": 0,
                      "moved": [], "backup": "", "failed": []}
    assert (tmp_path / "db" / "metadata.json").read_text(encoding="utf-8") == stored


def test_sync_record_is_written_only_when_present():
    meta = PreloadedDatasetMetadata(dataset_id="x", alias="x", original_filename="x.parquet",
                                    dataset_type=DatasetType.DIFFERENTIAL_EXPRESSION)
    assert "collection" not in meta.to_disk_dict()
    meta.collection = {"name": "Lab", "release": "2026-12-13"}
    back = PreloadedDatasetMetadata.from_dict(meta.to_disk_dict())
    assert back.collection == {"name": "Lab", "release": "2026-12-13"}


# ── next release ──────────────────────────────────────────────────────────

def test_next_release_replaces_files_updates_metadata_and_reports_dropped(tmp_path):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)

    col2 = tmp_path / "r2"
    shutil.copytree(col1, col2)
    _write_de(col2 / "projects" / P1 / "datasets" / "a_vs_ctrl_DE.parquet", n=5, extra=True)
    edit_manifest(col2, P1, "b_vs_ctrl_DE.parquet", experiment_id=f"{P1}/Ctrl")
    drop(col2, P2, "c_vs_ctrl_DE.parquet")
    _reindex(col2, "2026-12-20")

    a, b, c = did(P1, "a_vs_ctrl_DE.parquet"), did(P1, "b_vs_ctrl_DE.parquet"), did(P2, "c_vs_ctrl_DE.parquet")
    plan = look(db, col2)
    assert statuses(plan) == {a: CONTENT, b: METADATA, c: DROPPED}
    item_a = next(i for i in plan.items if i.dataset_id == a)
    assert item_a.rows == {"database": 3, "collection": 5}
    assert item_a.columns_added == ["gene_symbol"] and item_a.selected
    item_b = next(i for i in plan.items if i.dataset_id == b)
    assert item_b.changes == [{"field": "experiment_id", "database": P1,
                               "collection": f"{P1}/Ctrl", "kind": "update"}]
    assert not next(i for i in plan.items if i.dataset_id == c).selected

    plan, result = sync(db, col2)
    assert result["replaced"] == [a] and result["updated"] == [b] and not result["failed"]
    meta_a = db.get_metadata(a)
    assert len(db.load_dataset(a).dataframe) == 5
    assert _sha(db._find_dataset_file(meta_a.file_path)) == meta_a.collection["sha256"]
    assert db.get_metadata(b).experiment_id == f"{P1}/Ctrl"
    assert db.get_metadata(c) is not None                   # never deleted
    assert not list(db.datasets_dir.glob("*.sync-tmp"))

    plan = look(db, col2)
    assert statuses(plan) == {a: UNCHANGED, b: UNCHANGED, c: DROPPED}
    assert plan.last_synced_release == "2026-12-20"


def test_app_edit_is_kept_until_the_collection_changes_that_field(tmp_path):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)
    b = did(P1, "b_vs_ctrl_DE.parquet")
    meta = db.get_metadata(b)
    meta.experiment_id, meta.notes = "my-split", "checked by hand"
    meta.tags.remove("abc")
    db._save_metadata()

    col2 = next_release(col1, tmp_path / "r2", "2026-12-20")      # collection unchanged
    plan = look(db, col2)
    item = next(i for i in plan.items if i.dataset_id == b)
    assert item.status == UNCHANGED and item.kept_local == ["experiment_id"]
    assert not item.new_tags                                       # removed tag not re-added
    sync(db, col2)
    assert db.get_metadata(b).experiment_id == "my-split"

    col3 = tmp_path / "r3"
    shutil.copytree(col2, col3)
    edit_manifest(col3, P1, "b_vs_ctrl_DE.parquet", experiment_id=f"{P1}/Ctrl",
                  timepoint="6H")
    _reindex(col3, "2026-12-27")
    plan = look(db, col3)
    item = next(i for i in plan.items if i.dataset_id == b)
    assert item.status == METADATA
    kinds = {c["field"]: c["kind"] for c in item.changes}
    assert kinds == {"experiment_id": "conflict", "timepoint": "update"}

    sync(db, col3, keep_local={b: ["experiment_id"]})
    meta = db.get_metadata(b)
    assert (meta.experiment_id, meta.timepoint, meta.notes) == ("my-split", "6H", "checked by hand")
    item = next(i for i in look(db, col3).items if i.dataset_id == b)
    assert item.status == UNCHANGED and item.kept_local == ["experiment_id"]


def test_renamed_dataset_moves_to_its_new_id(tmp_path):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)
    col2 = tmp_path / "r2"
    shutil.copytree(col1, col2)
    folder = col2 / "projects" / P1
    old_file, new_file = "a_vs_ctrl_DE.parquet", "A_vs_Ctrl_DE.parquet"
    (folder / "datasets" / old_file).rename(folder / "datasets" / new_file)
    edit_manifest(col2, P1, old_file, file_path=new_file, original_filename=new_file,
                  dataset_id=did(P1, new_file))
    old_id, new_id = did(P1, old_file), did(P1, new_file)
    _reindex(col2, "2026-12-20", retired=[{
        "project": P1, "dataset_id": old_id, "file_path": old_file, "reason": "renamed",
        "replaced_by": new_id, "retired_in": "2026-12-20"}])
    plan = look(db, col2)
    assert old_id not in statuses(plan)                     # not reported dropped
    item = next(i for i in plan.items if i.dataset_id == new_id)
    assert (item.status, item.move_from, item.move_basis, item.selected) == \
        (UNCHANGED, old_id, "renamed", True)
    plan, result = sync(db, col2)
    assert result["moved"] == [{"from": old_id, "to": new_id, "basis": "renamed"}]
    meta = db.get_metadata(old_id)                          # old ID still finds it
    assert meta.dataset_id == new_id and meta.previous_ids == [old_id]
    assert len(db.metadata_list) == 3
    assert set(statuses(look(db, col2)).values()) == {UNCHANGED}


@pytest.mark.parametrize("older,newer", [
    ("2026-12-13", "2026-12-13.2"),
    ("2026-12-13.2", "2026-12-13.10"),     # (date, number), not text order
    ("2026-12-13.3", "2026-12-14"),
])
def test_release_order(older, newer):
    from services.collection_sync import _release_key
    assert _release_key(older, "") < _release_key(newer, "")


def test_same_day_rerelease_is_newer(tmp_path):
    col1 = build(tmp_path / "r1", release="2026-12-13.2")
    col2 = next_release(col1, tmp_path / "r2", "2026-12-13.10")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col2)
    plan = look(db, col1)
    assert plan.older_release and plan.last_synced_release == "2026-12-13.10"
    assert not look(db, col2).older_release


def test_saved_meta_result_using_a_replaced_input_is_named(tmp_path):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)
    a = did(P1, "a_vs_ctrl_DE.parquet")
    db.metadata_list.append(PreloadedDatasetMetadata(
        dataset_id="meta-1", alias="Meta: A and C", original_filename="", file_path="m.parquet",
        dataset_type=DatasetType.META_ANALYSIS,
        analysis_recipe={"inputs": [{"dataset_id": a, "name": "a"}]}))
    col2 = tmp_path / "r2"
    shutil.copytree(col1, col2)
    _write_de(col2 / "projects" / P1 / "datasets" / "a_vs_ctrl_DE.parquet", n=4)
    _reindex(col2, "2026-12-20")
    item = next(i for i in look(db, col2).items if i.dataset_id == a)
    assert item.status == CONTENT and item.saved_results == ["Meta: A and C"]


# ── copies: zip, split zips, partial, incomplete, older ──────────────────

def test_zip_copy_and_split_zips_read_like_the_folder(tmp_path):
    col = build(tmp_path / "col")
    folder_plan = look(DatabaseManager(database_dir=tmp_path / "db0"), col)
    whole = zip_folder(col, tmp_path / "collection.zip")
    part1 = zip_folder(col, tmp_path / "part-001.zip",
                       only=lambda rel: rel == "collection.json" or rel.startswith(f"projects/{P1}/"))
    part2 = zip_folder(col, tmp_path / "part-002.zip",
                       only=lambda rel: rel.startswith(f"projects/{P2}/"))

    expected = [(i.dataset_id, i.status, i.selected) for i in folder_plan.items]
    db1 = DatabaseManager(database_dir=tmp_path / "db1")
    assert [(i.dataset_id, i.status, i.selected) for i in look(db1, whole).items] == expected
    db2 = DatabaseManager(database_dir=tmp_path / "db2")
    plan, result = sync(db2, part1, part2)
    assert [(i.dataset_id, i.status, i.selected) for i in plan.items] == expected
    assert len(result["imported"]) == 3
    for meta in db2.metadata_list:
        assert _sha(db2.datasets_dir / meta.file_path) == meta.collection["sha256"]


def test_extracted_download_folder_is_found_one_level_down(tmp_path):
    build(tmp_path / "Downloads" / "Test lab collection")
    plan = look(DatabaseManager(database_dir=tmp_path / "db"), tmp_path / "Downloads")
    assert plan.counts()[NEW] == 3


def test_partial_copy_skips_missing_projects_and_does_not_report_them_dropped(tmp_path):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)
    col2 = next_release(col1, tmp_path / "r2", "2026-12-20")
    shutil.rmtree(col2 / "projects" / P2)            # only P1 downloaded
    plan = look(db, col2)
    c = did(P2, "c_vs_ctrl_DE.parquet")
    assert statuses(plan)[c] == NOT_IN_COPY
    assert plan.counts()[DROPPED] == 0

    fresh = DatabaseManager(database_dir=tmp_path / "fresh")
    plan, result = sync(fresh, col2)
    assert len(result["imported"]) == 2 and fresh.get_metadata(c) is None


def test_incomplete_file_is_not_ready_and_not_imported(tmp_path):
    col = build(tmp_path / "col")
    f = col / "projects" / P2 / "datasets" / "c_vs_ctrl_DE.parquet"
    f.write_bytes(f.read_bytes()[:100])               # download cut short
    db = DatabaseManager(database_dir=tmp_path / "db")
    plan, result = sync(db, col)
    c = did(P2, "c_vs_ctrl_DE.parquet")
    item = next(i for i in plan.items if i.dataset_id == c)
    assert item.status == NOT_READY and not item.selected and "size" in item.detail
    assert len(result["imported"]) == 2 and db.get_metadata(c) is None


def test_same_size_damaged_file_is_not_ready(tmp_path):
    col = build(tmp_path / "col")
    f = col / "projects" / P2 / "datasets" / "c_vs_ctrl_DE.parquet"
    data = bytearray(f.read_bytes())
    data[50] ^= 0xFF
    f.write_bytes(bytes(data))
    item = next(i for i in look(DatabaseManager(database_dir=tmp_path / "db"), col).items
                if i.dataset_id == did(P2, "c_vs_ctrl_DE.parquet"))
    assert item.status == NOT_READY and "checksum" in item.detail


def test_older_release_copy_warns_and_is_not_applied(tmp_path):
    col_old = build(tmp_path / "old")
    col_new = next_release(col_old, tmp_path / "new", "2026-12-20")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col_new)
    with CollectionCopy([col_old]) as copy:
        plan = preview(db, copy)
        assert plan.older_release and plan.warnings
        with pytest.raises(CollectionError):
            apply(db, copy, plan)
        apply(db, copy, plan, allow_older=True)        # explicit override works


# ── problems ──────────────────────────────────────────────────────────────

def test_not_a_collection_copy(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(CollectionError):
        CollectionCopy([tmp_path / "empty"])
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as zf:
        zf.writestr("notes/readme.txt", "hello")
    with pytest.raises(CollectionError):
        CollectionCopy([other])
    col = build(tmp_path / "col")
    part2 = zip_folder(col, tmp_path / "part-002.zip",
                       only=lambda rel: rel.startswith(f"projects/{P2}/"))
    with pytest.raises(CollectionError, match="collection.json"):
        CollectionCopy([part2])                       # a part without the index alone


def test_copies_from_different_releases_are_refused(tmp_path):
    col1 = build(tmp_path / "r1")
    col2 = next_release(col1, tmp_path / "r2", "2026-12-20")
    with pytest.raises(CollectionError, match="different"):
        CollectionCopy([col1, col2])


def test_index_and_manifest_disagree_skips_that_project(tmp_path):
    col = build(tmp_path / "col")
    edit_manifest(col, P1, "a_vs_ctrl_DE.parquet", file_path="renamed.parquet")
    plan, result = sync(DatabaseManager(database_dir=tmp_path / "db"), col)
    st = statuses(plan)
    assert st[did(P1, "a_vs_ctrl_DE.parquet")] == INVALID
    assert st[did(P1, "b_vs_ctrl_DE.parquet")] == INVALID
    assert st[did(P2, "c_vs_ctrl_DE.parquet")] == NEW
    assert any(P1 in w for w in plan.warnings) and len(result["imported"]) == 1


def test_zip_member_paths_cannot_escape(tmp_path):
    col = build(tmp_path / "col")
    bad = zip_folder(col, tmp_path / "bad.zip")
    with zipfile.ZipFile(bad, "a") as zf:
        zf.writestr("Test lab collection/../../evil.parquet", b"x")
    with CollectionCopy([bad]) as copy:
        assert not copy.has("../evil.parquet") and not copy.has("evil.parquet")
    assert not (tmp_path.parent / "evil.parquet").exists()


# ── entries already in the database ───────────────────────────────────────

def test_project_imported_earlier_with_the_same_ids_gets_a_record(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    assert db.import_from_folder(col / "projects" / P1)[0] == 2
    plan = look(db, col)
    a = did(P1, "a_vs_ctrl_DE.parquet")
    item = next(i for i in plan.items if i.dataset_id == a)
    assert item.status == UNCHANGED and item.no_record
    plan, result = sync(db, col)
    assert result["recorded"] == 2 and len(result["imported"]) == 1
    assert db.get_metadata(a).collection["sha256"]


def test_no_record_difference_is_a_conflict(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(col / "projects" / P1)
    a = did(P1, "a_vs_ctrl_DE.parquet")
    db.get_metadata(a).tissue = "cortex"
    item = next(i for i in look(db, col).items if i.dataset_id == a)
    assert item.status == METADATA
    assert item.changes == [{"field": "tissue", "database": "cortex", "collection": "",
                             "kind": "conflict"}]


def _old_delivery(col, project, dest, strip=("dataset_id",), rewrite=None):
    """An earlier delivery of a project: no fixed IDs (and optionally fewer fields or
    different files), as entries imported before the collection."""
    shutil.copytree(col / "projects" / project, dest)
    path = dest / "seqviewer_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for item in manifest["datasets"]:
        for key in strip:
            item.pop(key, None)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    for file, n in (rewrite or {}).items():
        _write_de(dest / "datasets" / file, n=n)
    return dest


def test_same_file_under_another_id_moves_to_the_collection_id(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(_old_delivery(col, P2, tmp_path / "old-run" / P2))
    old_id = db.metadata_list[0].dataset_id
    c = did(P2, "c_vs_ctrl_DE.parquet")
    plan, result = sync(db, col)
    item = next(i for i in plan.items if i.dataset_id == c)
    assert (item.status, item.move_from, item.move_basis) == (UNCHANGED, old_id, "sha256")
    assert plan.moves == [{"from": old_id, "to": c, "basis": "sha256", "alias": item.alias}]
    assert len(result["imported"]) == 2 and result["moved"][0]["to"] == c
    assert len(db.metadata_list) == 3 and db.get_metadata(old_id).dataset_id == c
    backup = Path(result["backup"])
    assert backup.parent.name == "backups" and old_id in backup.read_text(encoding="utf-8")


def test_mapping_pairs_entries_whose_files_differ(tmp_path):
    col = build(tmp_path / "col")
    old = _old_delivery(col, P1, tmp_path / "old-delivery",
                        strip=("dataset_id", "project_name", "experiment_id"),
                        rewrite={"a_vs_ctrl_DE.parquet": 4})       # re-run since then
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(old)
    old_ids = {m.original_filename: m.dataset_id for m in db.metadata_list}
    mapping = tmp_path / "backfill.csv"
    mapping.write_text("dataset_id,alias,collection_dataset_id\n" + "".join(
        f"{old_ids[f]},x,{did(P1, f)}\n" for f in old_ids), encoding="utf-8")
    a = did(P1, "a_vs_ctrl_DE.parquet")

    assert cli.main(["datasets", "sync-collection", str(col), "--database-dir",
                     str(tmp_path / "db"), "--mapping", str(mapping)]) == 0
    db = DatabaseManager(database_dir=tmp_path / "db")
    from services.collection_sync import read_mapping
    plan = look_with(db, col, read_mapping(mapping))
    item = next(i for i in plan.items if i.dataset_id == a)
    assert (item.status, item.move_basis) == (CONTENT, "mapping")
    assert item.rows == {"database": 4, "collection": 3}
    kinds = {c["field"]: c["kind"] for c in item.changes}
    assert kinds["project_name"] == "update" and kinds["experiment_id"] == "update"  # were empty

    with CollectionCopy([col]) as copy:
        result = apply(db, copy, plan)
    assert len(result["moved"]) == 2 and result["replaced"] == [a]
    meta = db.get_metadata(old_ids["a_vs_ctrl_DE.parquet"])
    assert meta.dataset_id == a and meta.experiment_id == P1
    assert len(db.load_dataset(old_ids["a_vs_ctrl_DE.parquet"]).dataframe) == 3


def look_with(db, path, mapping):
    with CollectionCopy([Path(path)]) as copy:
        return preview(db, copy, mapping=mapping)


def test_old_ids_still_open_projects_and_recipes_after_the_move(tmp_path):
    from services.meta_recipe import input_changes
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(_old_delivery(col, P2, tmp_path / "old-run" / P2))
    old_id = db.metadata_list[0].dataset_id
    recipe = {"inputs": [{"dataset_id": old_id, "name": "c", **db.input_fingerprint(old_id)}]}
    sync(db, col)

    again = DatabaseManager(database_dir=tmp_path / "db")      # previous_ids persisted
    c = did(P2, "c_vs_ctrl_DE.parquet")
    dataset = again.load_dataset(old_id)                        # what .cmgproj restore calls
    assert dataset is not None and dataset.metadata["dataset_id"] == c
    assert [x["status"] for x in input_changes(recipe, again.input_fingerprint)] == ["same"]
    # re-importing the old delivery does not add it again
    assert again.import_from_folder(tmp_path / "old-run" / P2)[:2] == (0, 1)


def test_ambiguous_pairs_are_not_moved(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    old = _old_delivery(col, P2, tmp_path / "old-run" / P2)
    db.import_from_folder(old)
    twin = tmp_path / "other-run" / P2
    shutil.copytree(old, twin)                                  # the same file, another name
    (twin / "datasets" / "c_vs_ctrl_DE.parquet").rename(twin / "datasets" / "c_copy.parquet")
    edit_manifest_at(twin, "c_vs_ctrl_DE.parquet", file_path="c_copy.parquet",
                     original_filename="c_copy.parquet")
    db.import_from_folder(twin)
    assert len(db.metadata_list) == 2
    plan, result = sync(db, col)
    item = next(i for i in plan.items if i.dataset_id == did(P2, "c_vs_ctrl_DE.parquet"))
    assert not item.move_from and item.status == NEW and item.duplicate_of and not item.selected
    assert any("several entries" in w for w in plan.warnings) and not result["moved"]


def edit_manifest_at(folder, file, **fields):
    path = folder / "seqviewer_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for item in manifest["datasets"]:
        if item["file_path"] == file:
            item.update(fields)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_mapping_problems_are_reported(tmp_path):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col)
    a = did(P1, "a_vs_ctrl_DE.parquet")
    plan = look_with(db, col, [("no-such-entry", a), (a, "no-such-dataset"),
                               (a, did(P2, "c_vs_ctrl_DE.parquet"))])
    text = " ".join(plan.warnings)
    assert "no-such-entry is not in the database" in text
    assert "no-such-dataset is not in collection.json" in text
    assert "already in the database" in text and not plan.moves
    bad = tmp_path / "bad.csv"
    bad.write_text("id,collection\nx,y\n", encoding="utf-8")
    from services.collection_sync import read_mapping
    with pytest.raises(CollectionError, match="columns"):
        read_mapping(bad)


# ── CLI ───────────────────────────────────────────────────────────────────

def test_cli_previews_by_default_and_applies_with_flag(tmp_path, capsys):
    col = build(tmp_path / "col")
    dbdir = str(tmp_path / "db")
    assert cli.main(["datasets", "sync-collection", str(col), "--database-dir", dbdir,
                     "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"][NEW] == 3 and out["applied"] is None
    assert not (tmp_path / "db" / "metadata.json").exists() or \
        not json.loads((tmp_path / "db" / "metadata.json").read_text())["datasets"]

    assert cli.main(["datasets", "sync-collection", str(col), "--database-dir", dbdir,
                     "--apply"]) == 0
    text = capsys.readouterr().out
    assert "imported: 3" in text

    assert cli.main(["datasets", "sync-collection", str(col), "--database-dir", dbdir]) == 0
    assert "unchanged: 3" in capsys.readouterr().out


def test_cli_rejects_a_folder_that_is_not_a_copy(tmp_path, capsys):
    (tmp_path / "x").mkdir()
    assert cli.main(["datasets", "sync-collection", str(tmp_path / "x"),
                     "--database-dir", str(tmp_path / "db")]) == 2
    assert "error:" in capsys.readouterr().err


def test_index_keys_the_app_does_not_know_are_ignored(tmp_path):
    """Catalog extras in collection.json (pipeline-integration §9.10) change nothing:
    metadata always comes from the project manifests."""
    plain = build(tmp_path / "plain")
    extra = tmp_path / "extra"
    shutil.copytree(plain, extra)
    index = json.loads((extra / "collection.json").read_text(encoding="utf-8"))
    index.update(note="release note", not_included=[{"id": "x", "reason": "no data"}])
    for project in index["projects"]:
        project.update(title="T", organism="mouse", groups=["A", "B"],
                       relations=[{"detail": "free text"}])
        for entry in project["datasets"]:
            entry.update(alias="index alias", dataset_type="go_analysis",
                         experiment_id="index/exp", contrast_case="Z", meta_sha256="0" * 64)
    (extra / "collection.json").write_text(json.dumps(index), encoding="utf-8")

    def summary(plan):
        return sorted((i.dataset_id, i.status, i.alias, tuple(c["field"] for c in i.changes))
                      for i in plan.items)

    db_plain = DatabaseManager(database_dir=tmp_path / "db-plain")
    db_extra = DatabaseManager(database_dir=tmp_path / "db-extra")
    assert summary(look(db_extra, extra)) == summary(look(db_plain, plain))
    sync(db_plain, plain)
    sync(db_extra, extra)
    assert summary(look(db_extra, extra)) == summary(look(db_plain, plain))
    meta = db_extra.get_metadata(did(P1, "a_vs_ctrl_DE.parquet"))
    assert meta.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION
    assert (meta.alias, meta.experiment_id, meta.contrast_case) == ("a_vs_ctrl_DE", P1, "A")
