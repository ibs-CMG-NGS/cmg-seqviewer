"""Sync Collection dialog (P3) — synthetic collections from test_collection_sync."""

import shutil

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from test_collection_sync import (P1, P2, _reindex, build, did, edit_manifest,  # noqa: E402
                                  next_release, sync, zip_folder)
from utils.database_manager import DatabaseManager  # noqa: E402


@pytest.fixture
def boxes(monkeypatch):
    """Answer Yes to confirmations; record the other message boxes."""
    shown = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda *a, _k=kind, **k: shown.append((_k, a[2] if len(a) > 2 else "")))
    return shown


@pytest.fixture
def isolated_settings(monkeypatch, tmp_path):
    """The last-location setting goes to a scratch file, not the user's settings."""
    from PyQt6.QtCore import QSettings
    from gui.collection_sync_dialog import CollectionSyncDialog
    path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(CollectionSyncDialog, "_settings",
                        lambda self: QSettings(path, QSettings.Format.IniFormat))
    return path


def _dialog(qtbot, db):
    from gui.collection_sync_dialog import CollectionSyncDialog
    dlg = CollectionSyncDialog(db)
    qtbot.addWidget(dlg)
    return dlg


def _row(dlg, dataset_id):
    return next(r for r, item in enumerate(dlg._shown) if item.dataset_id == dataset_id)


def test_preview_then_apply_imports_the_ticked_datasets(tmp_path, qtbot, boxes, isolated_settings):
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    dlg = _dialog(qtbot, db)
    assert not dlg.apply_btn.isEnabled()                     # nothing chosen yet
    applied = []
    dlg.sync_applied.connect(applied.append)
    assert dlg.load_copy([col])
    assert dlg._start_dir() == str(col)                     # remembered for next time
    assert dlg.table.rowCount() == 3 and dlg.apply_btn.isEnabled()
    assert "New: 3" in dlg.summary_label.text()
    c = did(P2, "c_vs_ctrl_DE.parquet")
    dlg.table.item(_row(dlg, c), 0).setCheckState(Qt.CheckState.Unchecked)
    dlg._on_apply()
    assert len(applied) == 1 and len(applied[0]["imported"]) == 2
    assert db.get_metadata(c) is None and len(db.metadata_list) == 2
    # the preview is rebuilt: the two imported ones are now unchanged (hidden), c still new
    assert [i.dataset_id for i in dlg._shown] == [c]
    dlg.show_all.setChecked(True)
    assert dlg.table.rowCount() == 3


def test_zip_files_and_conflict_keep_my_value(tmp_path, qtbot, boxes, isolated_settings):
    col1 = build(tmp_path / "r1")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col1)
    b = did(P1, "b_vs_ctrl_DE.parquet")
    db.get_metadata(b).experiment_id = "my-split"
    db._save_metadata()
    col2 = tmp_path / "r2"
    shutil.copytree(col1, col2)
    edit_manifest(col2, P1, "b_vs_ctrl_DE.parquet", experiment_id=f"{P1}/Ctrl", timepoint="6H")
    _reindex(col2, "2026-12-20")
    part1 = zip_folder(col2, tmp_path / "p1.zip",
                       only=lambda rel: rel == "collection.json" or rel.startswith(f"projects/{P1}/"))
    part2 = zip_folder(col2, tmp_path / "p2.zip", only=lambda rel: rel.startswith(f"projects/{P2}/"))

    dlg = _dialog(qtbot, db)
    assert dlg.load_copy([part1, part2])
    assert dlg.conflict_table.rowCount() == 1
    assert dlg.conflict_table.item(0, 2).text() == "experiment_id"
    assert "conflict" in dlg.summary_label.text()
    dlg.conflict_table.item(0, 0).setCheckState(Qt.CheckState.Checked)   # keep my value
    assert dlg.keep_local() == {b: ["experiment_id"]}
    dlg._on_apply()
    meta = db.get_metadata(b)
    assert (meta.experiment_id, meta.timepoint) == ("my-split", "6H")


def test_older_copy_needs_the_override(tmp_path, qtbot, boxes, isolated_settings):
    col_old = build(tmp_path / "old")
    col_new = next_release(col_old, tmp_path / "new", "2026-12-20")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col_new)
    dlg = _dialog(qtbot, db)
    dlg.load_copy([col_old])
    assert not dlg.allow_older.isHidden() and not dlg.apply_btn.isEnabled()
    assert "older" in dlg.summary_label.text()
    dlg.allow_older.setChecked(True)
    assert dlg.apply_btn.isEnabled()


def test_not_a_copy_is_explained(tmp_path, qtbot, boxes, isolated_settings):
    (tmp_path / "empty").mkdir()
    dlg = _dialog(qtbot, DatabaseManager(database_dir=tmp_path / "db"))
    assert not dlg.load_copy([tmp_path / "empty"])
    assert boxes and boxes[-1][0] == "warning" and "collection" in boxes[-1][1]
    assert not dlg.apply_btn.isEnabled()


def test_mapping_csv_pairs_old_entries(tmp_path, qtbot, boxes, isolated_settings):
    from test_collection_sync import _old_delivery
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    db.import_from_folder(_old_delivery(col, P1, tmp_path / "old-delivery",
                                        rewrite={"a_vs_ctrl_DE.parquet": 4}))
    old_a = next(m.dataset_id for m in db.metadata_list if m.original_filename.startswith("a_"))
    mapping = tmp_path / "map.csv"
    mapping.write_text(f"dataset_id,collection_dataset_id\n{old_a},{did(P1, 'a_vs_ctrl_DE.parquet')}\n",
                       encoding="utf-8")
    dlg = _dialog(qtbot, db)
    dlg.load_copy([col])
    a = did(P1, "a_vs_ctrl_DE.parquet")
    assert dlg._shown[_row(dlg, a)].status == "new"          # file differs, no mapping yet
    dlg.set_mapping(mapping)
    item = dlg._shown[_row(dlg, a)]
    assert item.move_from == old_a and "ID move" in dlg.table.item(_row(dlg, a), 4).text()
    dlg._on_apply()
    assert db.get_metadata(old_a).dataset_id == a and len(db.metadata_list) == 3


def test_database_browser_shows_the_collection_release(tmp_path, qtbot, boxes, isolated_settings):
    import gui.database_browser as dbb
    col = build(tmp_path / "col")
    db = DatabaseManager(database_dir=tmp_path / "db")
    sync(db, col)
    browser = dbb.DatabaseBrowserDialog(db)
    qtbot.addWidget(browser)
    browser._show_details(did(P1, "a_vs_ctrl_DE.parquet"))
    assert browser.detail_collection.text() == "Test lab collection, release 2026-12-13"
    # the status line counts the datasets in the database
    assert browser.stats_label.text().startswith(f"Total: {len(db.metadata_list)} dataset(s)")
    assert len(db.metadata_list) > 0
