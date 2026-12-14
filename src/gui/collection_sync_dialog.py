"""Sync Collection dialog (Database Browser) — P3 of docs/planning/COLLECTION_SYNC_PLAN.md.

Pick a local copy of a dataset collection (the downloaded folder, or its zip
files), review what a sync would do, untick what you do not want, decide each
conflict, and Apply. All decisions come from ``services.collection_sync``; this
dialog only shows them and passes the user's choices back.
"""

import logging
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QSettings, Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog,
                             QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                             QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)

from services.collection_sync import (CONTENT, DROPPED, INVALID, METADATA, NEW, NOT_IN_COPY,
                                      NOT_READY, UNCHANGED, CollectionCopy, CollectionError,
                                      apply, preview, read_mapping)
from utils.dialog_geometry import remember_geometry

STATUS_LABELS = {
    NEW: "New", CONTENT: "Content updated", METADATA: "Metadata updated",
    UNCHANGED: "Unchanged", NOT_IN_COPY: "Not in this copy", NOT_READY: "File not ready",
    INVALID: "Invalid", DROPPED: "Dropped from collection",
}
MOVE_LABELS = {"mapping": "mapping CSV", "renamed": "renamed in the collection",
               "sha256": "same file"}
ITEM_COLUMNS = ["Apply", "Status", "Dataset", "Project", "Details", "Dataset ID"]
CONFLICT_COLUMNS = ["Keep my value", "Dataset", "Field", "Database value", "Collection value"]
_SETTINGS = ("RNASeqDataView", "MainWindow")
_LAST_LOCATION = "collectionSync/lastLocation"


def _text(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "(empty)"
    return str(value) if value not in ("", None) else "(empty)"


def _actionable(item) -> bool:
    """Apply acts on this item when it is ticked."""
    if item.move_from:
        return item.status in (UNCHANGED, CONTENT, METADATA)
    return item.status in (NEW, CONTENT, METADATA)


def _details(item) -> List[str]:
    parts = []
    if item.move_from:
        parts.append(f"ID move: {item.move_from} → this ID "
                     f"({MOVE_LABELS.get(item.move_basis, item.move_basis)})")
    if item.detail:
        parts.append(item.detail)
    if item.rows:
        parts.append(f"rows {item.rows.get('database')} → {item.rows.get('collection')}")
    if item.columns_added:
        parts.append(f"columns added: {', '.join(item.columns_added)}")
    if item.columns_removed:
        parts.append(f"columns removed: {', '.join(item.columns_removed)}")
    for change in item.changes:
        if change["kind"] == "conflict":
            parts.append(f"{change['field']}: conflict (see below)")
        else:
            parts.append(f"{change['field']}: {_text(change['database'])} → "
                         f"{_text(change['collection'])}")
    if item.kept_local:
        parts.append(f"your edits kept: {', '.join(item.kept_local)}")
    if item.new_tags:
        parts.append(f"new tags: {', '.join(item.new_tags)}")
    if item.saved_results:
        parts.append("saved results using it (Recompute will show the input changed): "
                     + ", ".join(item.saved_results))
    return parts


class CollectionSyncDialog(QDialog):
    """Preview and apply a sync from a local collection copy."""

    sync_applied = pyqtSignal(dict)   # apply() result

    def __init__(self, db_manager, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger(__name__)
        self.db_manager = db_manager
        self._paths: List[Path] = []
        self._mapping: Optional[List[Tuple[str, str]]] = None
        self._mapping_path: Optional[Path] = None
        self._copy: Optional[CollectionCopy] = None
        self._plan = None
        self._shown: list = []                 # items in the table, row order
        self._conflicts: list = []             # (item, change) in the conflicts table, row order
        self.setWindowTitle("Sync Collection")
        self.resize(1150, 720)
        remember_geometry(self)
        self._build_ui()
        self._update_state()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        intro = QLabel(
            "A <b>dataset collection</b> is a set of project folders with a "
            "<code>collection.json</code> index, such as your lab's shared collection. "
            "Download it (the whole folder, or the project folders <b>together with "
            "collection.json</b>), then choose the downloaded folder or zip files here. "
            "The preview shows what would change. Nothing changes until you click "
            "<b>Apply</b>.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("Copy:"))
        self.source_label = QLabel("(none chosen)")
        self.source_label.setWordWrap(True)
        source_row.addWidget(self.source_label, 1)
        folder_btn = QPushButton("Choose Folder...")
        folder_btn.setToolTip("The downloaded (or extracted) collection folder")
        folder_btn.clicked.connect(self._on_choose_folder)
        source_row.addWidget(folder_btn)
        zip_btn = QPushButton("Choose Zip Files...")
        zip_btn.setToolTip("The downloaded zip file. If the download came as several zip "
                           "files, select all of them.")
        zip_btn.clicked.connect(self._on_choose_zips)
        source_row.addWidget(zip_btn)
        layout.addLayout(source_row)

        mapping_row = QHBoxLayout()
        mapping_row.addWidget(QLabel("ID mapping (optional):"))
        self.mapping_label = QLabel("(none)")
        mapping_row.addWidget(self.mapping_label, 1)
        mapping_btn = QPushButton("Choose CSV...")
        mapping_btn.setToolTip(
            "For datasets imported before the collection: a CSV with the columns "
            "dataset_id (your database ID) and collection_dataset_id")
        mapping_btn.clicked.connect(self._on_choose_mapping)
        mapping_row.addWidget(mapping_btn)
        self.clear_mapping_btn = QPushButton("Clear")
        self.clear_mapping_btn.clicked.connect(lambda: self.set_mapping(None))
        mapping_row.addWidget(self.clear_mapping_btn)
        layout.addLayout(mapping_row)

        self.summary_label = QLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.summary_label)

        self.show_all = QCheckBox("Show unchanged and not-in-copy datasets")
        self.show_all.toggled.connect(lambda _on: self._populate())
        layout.addWidget(self.show_all)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = self._make_table(ITEM_COLUMNS)
        splitter.addWidget(self.table)
        conflict_box = QWidget()
        conflict_layout = QVBoxLayout(conflict_box)
        conflict_layout.setContentsMargins(0, 0, 0, 0)
        self.conflict_label = QLabel(
            "<b>Conflicts</b>: fields you edited in the app that the collection also changed. "
            "The collection's value is used unless you tick <b>Keep my value</b>. To make a "
            "correction permanent, ask the collection's maintainer to change it there.")
        self.conflict_label.setWordWrap(True)
        conflict_layout.addWidget(self.conflict_label)
        self.conflict_table = self._make_table(CONFLICT_COLUMNS)
        conflict_layout.addWidget(self.conflict_table)
        splitter.addWidget(conflict_box)
        splitter.setSizes([480, 180])
        layout.addWidget(splitter, 1)

        self.allow_older = QCheckBox(
            "Apply even though this copy is older than the release already synced "
            "(this undoes newer changes)")
        self.allow_older.toggled.connect(lambda _on: self._update_state())
        layout.addWidget(self.allow_older)

        buttons = QHBoxLayout()
        all_btn = QPushButton("Select All")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton("Select None")
        none_btn.clicked.connect(lambda: self._set_all(False))
        buttons.addWidget(all_btn)
        buttons.addWidget(none_btn)
        buttons.addStretch()
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.clicked.connect(self._on_apply)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(self.apply_btn)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

    @staticmethod
    def _make_table(headers: Sequence[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    # ── choosing the copy ─────────────────────────────────────────────────
    def _settings(self) -> QSettings:
        return QSettings(*_SETTINGS)

    def _start_dir(self) -> str:
        return str(self._settings().value(_LAST_LOCATION, "") or "")

    def _on_choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Select the downloaded collection folder", self._start_dir())
        if folder:
            self.load_copy([Path(folder)])

    def _on_choose_zips(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select the downloaded zip file(s)", self._start_dir(),
            "Zip files (*.zip);;All files (*)")
        if files:
            self.load_copy([Path(f) for f in files])

    def _on_choose_mapping(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select the ID mapping CSV", self._start_dir(), "CSV files (*.csv);;All files (*)")
        if path:
            self.set_mapping(Path(path))

    def set_mapping(self, path: Optional[Path]) -> None:
        if path is None:
            self._mapping, self._mapping_path = None, None
        else:
            try:
                self._mapping = read_mapping(path)
            except CollectionError as e:
                QMessageBox.warning(self, "ID mapping", str(e))
                return
            self._mapping_path = Path(path)
        self.mapping_label.setText(
            f"{self._mapping_path.name} ({len(self._mapping)} rows)" if self._mapping_path
            else "(none)")
        if self._copy is not None:
            self._run_preview()
        self._update_state()

    def load_copy(self, paths: Sequence[Path]) -> bool:
        """Open the copy and show its preview. False (with a message) if unusable."""
        self._close_copy()
        self._plan, self._paths = None, [Path(p) for p in paths]
        try:
            self._copy = CollectionCopy(self._paths)
        except CollectionError as e:
            self._paths = []
            self.source_label.setText("(none chosen)")
            self._populate()
            self._update_state()
            QMessageBox.warning(self, "Sync Collection", str(e))
            return False
        first = self._paths[0]
        self._settings().setValue(_LAST_LOCATION, str(first if first.is_dir() else first.parent))
        self.source_label.setText("; ".join(str(p) for p in self._paths))
        self._run_preview()
        return True

    def _run_preview(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._plan = preview(self.db_manager, self._copy, mapping=self._mapping)
        except Exception as e:  # noqa: BLE001 — show it, keep the dialog usable
            self.logger.exception("collection preview failed")
            self._plan = None
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Sync Collection", f"Could not read the copy:\n{e}")
            self._populate()
            self._update_state()
            return
        QApplication.restoreOverrideCursor()
        self._populate()
        self._update_state()

    # ── tables ────────────────────────────────────────────────────────────
    def _populate(self) -> None:
        plan = self._plan
        items = list(plan.items) if plan else []
        if not self.show_all.isChecked():
            items = [i for i in items
                     if not (i.status in (UNCHANGED, NOT_IN_COPY) and not i.move_from)]
        self._shown = items
        self.table.setRowCount(len(items))
        for r, item in enumerate(items):
            check = QTableWidgetItem()
            if _actionable(item):
                check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                check.setCheckState(Qt.CheckState.Checked if item.selected
                                    else Qt.CheckState.Unchecked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 0, check)
            details = _details(item)
            values = [STATUS_LABELS.get(item.status, item.status), item.alias, item.project,
                      "; ".join(details), item.dataset_id]
            for c, value in enumerate(values, start=1):
                cell = QTableWidgetItem(value)
                if c == 4 and details:
                    cell.setToolTip("\n".join(details))
                self.table.setItem(r, c, cell)
        self.table.resizeColumnsToContents()
        if self.table.columnWidth(4) > 520:
            self.table.setColumnWidth(4, 520)

        self._conflicts = [(item, change) for item in (plan.items if plan else [])
                           if _actionable(item) for change in item.conflicts]
        self.conflict_table.setRowCount(len(self._conflicts))
        for r, (item, change) in enumerate(self._conflicts):
            keep = QTableWidgetItem()
            keep.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            keep.setCheckState(Qt.CheckState.Unchecked)
            self.conflict_table.setItem(r, 0, keep)
            for c, value in enumerate([item.alias, change["field"], _text(change["database"]),
                                       _text(change["collection"])], start=1):
                self.conflict_table.setItem(r, c, QTableWidgetItem(value))
        self.conflict_table.resizeColumnsToContents()
        self.conflict_label.setVisible(bool(self._conflicts))
        self.conflict_table.setVisible(bool(self._conflicts))
        self._update_summary()

    def _update_summary(self) -> None:
        plan = self._plan
        if plan is None:
            self.summary_label.setText("")
            return
        counts = plan.counts()
        lines = [f"<b>{plan.collection}</b>, release {plan.release or '?'} "
                 f"(last synced: {plan.last_synced_release or 'never'})",
                 " · ".join(f"{STATUS_LABELS[s]}: {n}" for s, n in counts.items() if n)]
        if plan.moves:
            lines.append(f"{len(plan.moves)} dataset(s) imported before the collection are "
                         "paired with it: their IDs move to the collection's (old IDs keep "
                         "working)")
        if self._conflicts:
            lines.append(f"{len(self._conflicts)} conflict(s), listed below")
        for warning in plan.warnings:
            lines.append(f"<span style='color:#b00020'>⚠ {warning}</span>")
        self.summary_label.setText("<br>".join(lines))

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(state)

    def selected_ids(self) -> List[str]:
        return [self._shown[r].dataset_id for r in range(self.table.rowCount())
                if self.table.item(r, 0).flags() & Qt.ItemFlag.ItemIsUserCheckable
                and self.table.item(r, 0).checkState() == Qt.CheckState.Checked]

    def keep_local(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {}
        for r, (item, change) in enumerate(self._conflicts):
            if self.conflict_table.item(r, 0).checkState() == Qt.CheckState.Checked:
                out.setdefault(item.dataset_id, []).append(change["field"])
        return out

    def _update_state(self) -> None:
        plan = self._plan
        older = bool(plan and plan.older_release)
        self.allow_older.setVisible(older)
        if not older:
            self.allow_older.setChecked(False)
        self.clear_mapping_btn.setEnabled(self._mapping_path is not None)
        self.apply_btn.setEnabled(plan is not None and (not older or self.allow_older.isChecked()))

    # ── apply ─────────────────────────────────────────────────────────────
    def _on_apply(self) -> None:
        plan = self._plan
        if plan is None or self._copy is None:
            return
        ids = set(self.selected_ids())
        chosen = [i for i in plan.items if i.dataset_id in ids]
        n_new = sum(1 for i in chosen if i.status == NEW)
        n_content = sum(1 for i in chosen if i.status == CONTENT)
        n_meta = sum(1 for i in chosen if i.status == METADATA)
        n_move = sum(1 for i in chosen if i.move_from)
        n_record = sum(1 for i in plan.items
                       if i.status == UNCHANGED and not i.move_from and i.no_record)
        if not (n_new or n_content or n_meta or n_move or n_record):
            QMessageBox.information(self, "Sync Collection", "Nothing to apply.")
            return
        lines = [f"Import {n_new} new dataset(s)", f"Replace {n_content} file(s)",
                 f"Update metadata of {n_meta} dataset(s)"]
        if n_move:
            lines.append(f"Move {n_move} dataset(s) to collection IDs (metadata.json is "
                         "backed up first)")
        if n_content:
            lines.append("Saved results that use a replaced file will show "
                         "'input changed' on Recompute.")
        reply = QMessageBox.question(
            self, "Sync Collection", "\n".join(lines) + "\n\nApply?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = apply(self.db_manager, self._copy, plan, selected=ids,
                           keep_local=self.keep_local(),
                           allow_older=self.allow_older.isChecked())
        except CollectionError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Sync Collection", str(e))
            return
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self.logger.exception("collection sync failed")
            QMessageBox.critical(self, "Sync Collection", f"The sync failed:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        done = [f"Imported: {len(result['imported'])}", f"Replaced: {len(result['replaced'])}",
                f"Metadata updated: {len(result['updated'])}",
                f"IDs moved: {len(result['moved'])}"]
        if result.get("backup"):
            done.append(f"metadata.json before the ID move: {result['backup']}")
        for fail in result["failed"]:
            done.append(f"FAILED: {fail['alias']}: {fail['error']}")
        done.append("\nYou can delete the downloaded copy now.")
        box = QMessageBox.warning if result["failed"] else QMessageBox.information
        box(self, "Sync Collection — Result", "\n".join(done))
        self.sync_applied.emit(result)
        self._run_preview()

    # ── cleanup ───────────────────────────────────────────────────────────
    def _close_copy(self) -> None:
        if self._copy is not None:
            self._copy.close()
            self._copy = None

    def done(self, result: int) -> None:
        self._close_copy()
        super().done(result)
