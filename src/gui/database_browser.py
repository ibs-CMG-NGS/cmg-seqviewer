"""
Database Browser Dialog

Pre-loaded 데이터셋 데이터베이스를 브라우징하고 관리하는 GUI 다이얼로그
"""

from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton,
                            QTableWidget, QTableWidgetItem, QLineEdit, QLabel,
                            QComboBox, QMessageBox, QHeaderView, QGroupBox,
                            QFormLayout, QTextEdit, QCheckBox, QSplitter, QWidget,
                            QMenu)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from pathlib import Path
from typing import Dict, List, Optional
import logging

from models.data_models import PreloadedDatasetMetadata, DatasetType
from utils.database_manager import DatabaseManager


class DatabaseBrowserDialog(QDialog):
    """
    Pre-loaded 데이터셋 브라우저 다이얼로그
    
    기능:
    - 데이터베이스 내 데이터셋 목록 표시
    - 검색 및 필터링
    - 단일/다중 선택하여 로드
    - 데이터셋 삭제
    """
    
    # Signals
    datasets_selected = pyqtSignal(list)  # 선택된 dataset_id 리스트
    
    def __init__(self, database_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        
        self.logger = logging.getLogger(__name__)
        self.db_manager = database_manager
        self.selected_ids: List[str] = []
        
        self._init_ui()
        self._load_datasets()
    
    def _init_ui(self):
        """UI 초기화"""
        self.setWindowTitle("Database Browser - Pre-loaded Datasets")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        self.setGeometry(100, 100, 1200, 700)
        from utils.dialog_geometry import remember_geometry
        remember_geometry(self)

        layout = QVBoxLayout(self)
        
        # 상단: 검색 및 필터
        search_group = QGroupBox("Search && Filter")
        search_layout = QHBoxLayout(search_group)
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by alias, condition, tags, researcher...")
        self.search_input.textChanged.connect(self._on_search)
        search_layout.addWidget(QLabel("Search:"))
        search_layout.addWidget(self.search_input, stretch=1)

        self.type_filter = QComboBox()
        self.type_filter.addItem("All Types")
        self.type_filter.currentTextChanged.connect(self._on_filter_changed)
        search_layout.addWidget(QLabel("Type:"))
        search_layout.addWidget(self.type_filter)

        self.organism_filter = QComboBox()
        self.organism_filter.addItem("All Organisms")
        self.organism_filter.currentTextChanged.connect(self._on_filter_changed)
        search_layout.addWidget(QLabel("Organism:"))
        search_layout.addWidget(self.organism_filter)

        self.researcher_filter = QComboBox()
        self.researcher_filter.addItem("All Researchers")
        self.researcher_filter.currentTextChanged.connect(self._on_filter_changed)
        search_layout.addWidget(QLabel("Researcher:"))
        search_layout.addWidget(self.researcher_filter)

        self.cell_type_filter = QComboBox()
        self.cell_type_filter.addItem("All Cell Types")
        self.cell_type_filter.currentTextChanged.connect(self._on_filter_changed)
        search_layout.addWidget(QLabel("Cell Type:"))
        search_layout.addWidget(self.cell_type_filter)
        
        # Refresh 버튼
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.setToolTip("Scan for new parquet files in data folder")
        refresh_btn.clicked.connect(self._on_refresh_database)
        search_layout.addWidget(refresh_btn)
        
        # Open Data Folder 버튼
        open_folder_btn = QPushButton("📂 Open Data Folder")
        open_folder_btn.setToolTip("Open external data folder to add parquet files")
        open_folder_btn.clicked.connect(self._on_open_data_folder)
        search_layout.addWidget(open_folder_btn)
        
        # Import Folder 버튼
        import_folder_btn = QPushButton("📥 Import Folder")
        import_folder_btn.setToolTip(
            "Import datasets from a folder containing metadata.json + parquet files.\n"
            "Use this to merge pipeline output directly into the database."
        )
        import_folder_btn.clicked.connect(self._on_import_folder)
        search_layout.addWidget(import_folder_btn)

        # Sync Collection 버튼 (컬렉션 사본과 DB 맞추기)
        sync_btn = QPushButton("📚 Sync Collection...")
        sync_btn.setToolTip(
            "Bring the database in step with a downloaded dataset collection\n"
            "(a folder or zip files with collection.json): new and changed datasets only.")
        sync_btn.clicked.connect(self._on_sync_collection)
        search_layout.addWidget(sync_btn)

        # Export All 버튼
        export_all_btn = QPushButton("📤 Export All")
        export_all_btn.setToolTip(
            "Export the entire database (metadata.json + all parquet files) to a folder.\n"
            "Share the folder (e.g. via Google Drive) so others can merge it with 'Import Folder'."
        )
        export_all_btn.clicked.connect(self._on_export_all)
        search_layout.addWidget(export_all_btn)

        layout.addWidget(search_group)
        
        # 중앙: Splitter (테이블 + 상세 정보)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 테이블
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)  # 편집 불가 (read-only)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        
        # 선택 강조를 위한 스타일시트 적용
        self.table.setStyleSheet("""
            QTableWidget::item:selected {
                background-color: #0078d4;
                color: white;
            }
            QTableWidget::item:selected:!active {
                background-color: #0078d4;
                color: white;
            }
            QTableWidget {
                selection-background-color: #0078d4;
                gridline-color: #d0d0d0;
            }
        """)
        
        # 컬럼 설정
        columns = ["Alias", "Type", "Researcher", "Condition", "Organism",
                   "Sig. Genes", "Analysis Date", "Import Date", "Tags"]
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)

        # 모든 컬럼을 사용자가 드래그로 자유롭게 조절할 수 있도록 Interactive 모드
        header = self.table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            # 마지막 컬럼(Tags)은 남은 공간을 채우도록 Stretch
            header.setStretchLastSection(True)

        # 초기 컬럼 너비 설정 (픽셀)
        initial_widths = {
            0: 200,   # Alias
            1:  90,   # Type
            2:  80,   # Researcher
            3: 180,   # Condition
            4: 100,   # Organism
            5:  70,   # Sig. Genes
            6: 100,   # Analysis Date
            7: 130,   # Import Date
            8: 140,   # Tags
        }
        for col, width in initial_widths.items():
            self.table.setColumnWidth(col, width)
        
        # 더블클릭 시 로드
        self.table.doubleClicked.connect(self._on_load_selected)

        # 헤더 클릭으로 정렬 활성화
        self.table.setSortingEnabled(True)

        # 우클릭 컨텍스트 메뉴 (Edit Metadata / Delete Selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        
        splitter.addWidget(self.table)
        
        # 우측: 상세 정보 패널
        detail_panel = QWidget()
        detail_layout = QVBoxLayout(detail_panel)
        
        detail_group = QGroupBox("Dataset Details")
        detail_form = QFormLayout(detail_group)
        
        self.detail_alias = QLabel("-")
        self.detail_alias.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        detail_form.addRow("Alias:", self.detail_alias)
        
        self.detail_filename = QLabel("-")
        detail_form.addRow("Original File:", self.detail_filename)
        
        self.detail_type = QLabel("-")
        detail_form.addRow("Type:", self.detail_type)
        
        self.detail_condition = QLabel("-")
        self.detail_condition.setWordWrap(True)
        detail_form.addRow("Condition:", self.detail_condition)
        
        self.detail_cell_type = QLabel("-")
        detail_form.addRow("Cell Type:", self.detail_cell_type)
        
        self.detail_organism = QLabel("-")
        detail_form.addRow("Organism:", self.detail_organism)
        
        self.detail_tissue = QLabel("-")
        detail_form.addRow("Tissue:", self.detail_tissue)
        
        self.detail_timepoint = QLabel("-")
        detail_form.addRow("Timepoint:", self.detail_timepoint)
        
        self.detail_stats = QLabel("-")
        detail_form.addRow("Statistics:", self.detail_stats)
        
        self.detail_import_date = QLabel("-")
        detail_form.addRow("Import Date:", self.detail_import_date)

        self.detail_experiment = QLabel("-")
        self.detail_experiment.setWordWrap(True)
        detail_form.addRow("Experiment:", self.detail_experiment)

        self.detail_collection = QLabel("-")
        self.detail_collection.setWordWrap(True)
        detail_form.addRow("Collection:", self.detail_collection)
        
        self.detail_notes = QTextEdit()
        self.detail_notes.setReadOnly(True)
        self.detail_notes.setMaximumHeight(100)
        detail_form.addRow("Notes:", self.detail_notes)
        
        detail_layout.addWidget(detail_group)
        
        # 관리 버튼들
        mgmt_layout = QVBoxLayout()
        
        self.edit_btn = QPushButton("✏️ Edit Metadata")
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._on_edit_selected)
        mgmt_layout.addWidget(self.edit_btn)

        self.export_selected_btn = QPushButton("📤 Export Selected")
        self.export_selected_btn.setEnabled(False)
        self.export_selected_btn.setToolTip(
            "Export the selected dataset(s) to a folder (metadata.json + parquet).\n"
            "Share that folder with others; they can merge it via 'Import Folder'."
        )
        self.export_selected_btn.clicked.connect(self._on_export_selected)
        mgmt_layout.addWidget(self.export_selected_btn)

        suggest_btn = QPushButton("🧪 Suggest Experiments...")
        suggest_btn.setToolTip(
            "Propose Project / Experiment ID / contrast for the selected datasets (or all),\n"
            "review them in a table, and save the ones you confirm.\n"
            "Meta-analysis treats datasets with the same Experiment ID as one experiment.")
        suggest_btn.clicked.connect(self._on_suggest_experiments)
        mgmt_layout.addWidget(suggest_btn)

        delete_btn = QPushButton("🗑️ Delete Selected")
        delete_btn.clicked.connect(self._on_delete_selected)
        mgmt_layout.addWidget(delete_btn)
        
        detail_layout.addLayout(mgmt_layout)
        detail_layout.addStretch()
        
        splitter.addWidget(detail_panel)
        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)
        
        layout.addWidget(splitter, stretch=1)
        
        # 하단: 통계 및 버튼
        stats_layout = QHBoxLayout()
        self.stats_label = QLabel("")
        stats_layout.addWidget(self.stats_label)
        stats_layout.addStretch()
        layout.addLayout(stats_layout)
        
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        self.load_btn = QPushButton("📂 Load Selected Dataset(s)")
        self.load_btn.setEnabled(False)
        self.load_btn.clicked.connect(self._on_load_selected)
        button_layout.addWidget(self.load_btn)
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        
        layout.addLayout(button_layout)
    
    def _load_datasets(self):
        """데이터베이스에서 데이터셋 목록 로드"""
        try:
            metadata_list = self.db_manager.get_all_metadata()
            self._populate_table(metadata_list)
            
            # 필터 콤보박스 업데이트
            self._update_filters()
            
            # 통계 업데이트 (선택 상태 초기화)
            self._update_selection_status()
            
            self.logger.info(f"Loaded {len(metadata_list)} datasets from database")
            
        except Exception as e:
            self.logger.error(f"Failed to load datasets: {e}")
            QMessageBox.warning(self, "Error", f"Failed to load datasets:\n{str(e)}")
    
    def _populate_table(self, metadata_list: List[PreloadedDatasetMetadata]):
        """테이블에 데이터셋 목록 표시"""
        # 데이터를 채우는 동안 정렬을 끔:
        # setSortingEnabled 상태에서 insertRow/setItem 하면 행이 즉시 재정렬되어
        # dataset_id UserRole 매핑이 틀어지는 것을 방지
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for meta in metadata_list:
            row = self.table.rowCount()
            self.table.insertRow(row)

            # 데이터셋 ID를 숨겨진 데이터로 저장
            alias_item = QTableWidgetItem(meta.alias)
            alias_item.setData(Qt.ItemDataRole.UserRole, meta.dataset_id)
            self.table.setItem(row, 0, alias_item)

            self.table.setItem(row, 1, QTableWidgetItem(meta.dataset_type.value))
            researcher_str = ", ".join(meta.researcher) if meta.researcher else "-"
            self.table.setItem(row, 2, QTableWidgetItem(researcher_str))
            self.table.setItem(row, 3, QTableWidgetItem(meta.experiment_condition))
            self.table.setItem(row, 4, QTableWidgetItem(meta.organism))

            # Sig. Genes (숫자 정렬)
            sig_item = QTableWidgetItem()
            sig_item.setData(Qt.ItemDataRole.DisplayRole, meta.significant_genes)
            self.table.setItem(row, 5, sig_item)

            # Analysis Date (파이프라인 분석일)
            self.table.setItem(row, 6, QTableWidgetItem(meta.analysis_date or "-"))

            # Import Date
            import_date = meta.import_date.split('T')[0] if meta.import_date else "-"
            self.table.setItem(row, 7, QTableWidgetItem(import_date))

            # Tags
            tags_str = ", ".join(meta.tags) if meta.tags else "-"
            self.table.setItem(row, 8, QTableWidgetItem(tags_str))

        # 데이터를 다 채운 뒤 정렬 복원
        self.table.setSortingEnabled(True)
    
    def _update_filters(self):
        """필터 콤보박스 업데이트"""
        metadata_list = self.db_manager.get_all_metadata()

        def _refresh_combo(combo, all_label, values):
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(all_label)
            combo.addItems(sorted(values))
            if current in values:
                combo.setCurrentText(current)
            combo.blockSignals(False)

        # Dataset Type
        types = set(m.dataset_type.value for m in metadata_list)
        _refresh_combo(self.type_filter, "All Types", types)

        # Organism
        organisms = set(m.organism for m in metadata_list if m.organism)
        _refresh_combo(self.organism_filter, "All Organisms", organisms)

        # Researcher
        researchers = set(r for m in metadata_list for r in m.researcher if r)
        _refresh_combo(self.researcher_filter, "All Researchers", researchers)

        # Cell Type
        cell_types = set(m.cell_type for m in metadata_list if m.cell_type)
        _refresh_combo(self.cell_type_filter, "All Cell Types", cell_types)
    
    def _on_search(self):
        """검색 텍스트 변경 시"""
        self._apply_filters()
    
    def _on_filter_changed(self):
        """필터 변경 시"""
        self._apply_filters()
    
    def _apply_filters(self):
        """검색 및 필터 적용"""
        query      = self.search_input.text()
        dtype      = self.type_filter.currentText()
        organism   = self.organism_filter.currentText()
        researcher = self.researcher_filter.currentText()
        cell_type  = self.cell_type_filter.currentText()

        dtype      = "" if dtype      == "All Types"       else dtype
        organism   = "" if organism   == "All Organisms"   else organism
        researcher = "" if researcher == "All Researchers" else researcher
        cell_type  = "" if cell_type  == "All Cell Types"  else cell_type

        results = self.db_manager.search_datasets(
            query=query,
            cell_type=cell_type,
            organism=organism,
            dataset_type=dtype,
            researcher=researcher,
        )
        self._populate_table(results)
    
    def _on_selection_changed(self):
        """테이블 선택 변경 시"""
        selected_rows = self.table.selectionModel().selectedRows()
        self.selected_ids = []
        
        for index in selected_rows:
            dataset_id = self.table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole)
            self.selected_ids.append(dataset_id)
        
        self.load_btn.setEnabled(len(self.selected_ids) > 0)

        # 편집 버튼: 1개 선택 시 단일 편집, 2개 이상이면 일괄 편집
        self.edit_btn.setEnabled(len(self.selected_ids) > 0)
        if len(self.selected_ids) > 1:
            self.edit_btn.setText(f"✏️ Bulk Edit ({len(self.selected_ids)})")
        else:
            self.edit_btn.setText("✏️ Edit Metadata")

        # Export Selected 버튼
        self.export_selected_btn.setEnabled(len(self.selected_ids) > 0)
        if len(self.selected_ids) > 1:
            self.export_selected_btn.setText(f"📤 Export Selected ({len(self.selected_ids)})")
        else:
            self.export_selected_btn.setText("📤 Export Selected")

        # 선택된 항목 수 업데이트
        self._update_selection_status()
        
        # 상세 정보 업데이트 (단일 선택 시)
        if len(self.selected_ids) == 1:
            self._show_details(self.selected_ids[0])
        else:
            self._clear_details()

    def _on_table_context_menu(self, pos):
        """테이블 우클릭 시 컨텍스트 메뉴 (Load / Edit Metadata / Export Selected / Delete Selected)"""
        index = self.table.indexAt(pos)

        # 선택되지 않은 행에서 우클릭하면 해당 행만 선택
        if index.isValid() and not self.table.item(index.row(), 0).isSelected():
            self.table.selectRow(index.row())

        if not self.selected_ids:
            return

        menu = QMenu(self)

        load_action = menu.addAction("📂 Load Selected Dataset(s)")
        load_action.triggered.connect(self._on_load_selected)

        menu.addSeparator()

        if len(self.selected_ids) > 1:
            edit_action = menu.addAction(f"✏️ Bulk Edit ({len(self.selected_ids)})")
        else:
            edit_action = menu.addAction("✏️ Edit Metadata")
        edit_action.triggered.connect(self._on_edit_selected)

        menu.addSeparator()

        export_action = menu.addAction(f"📤 Export Selected ({len(self.selected_ids)})")
        export_action.triggered.connect(self._on_export_selected)

        if len(self.selected_ids) == 1:
            meta = self.db_manager.get_metadata(self.selected_ids[0])
            if meta is not None and meta.dataset_type == DatasetType.META_ANALYSIS:
                recompute_action = menu.addAction("🔁 Recompute from Recipe…")
                recompute_action.triggered.connect(self._on_recompute_selected)

        menu.addSeparator()

        delete_action = menu.addAction("🗑️ Delete Selected")
        delete_action.triggered.connect(self._on_delete_selected)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _on_recompute_selected(self):
        """저장된 meta-analysis 결과를 recipe로 다시 계산해 저장된 표와 비교한다 (P5b)."""
        if len(self.selected_ids) != 1:
            return
        from PyQt6.QtWidgets import QApplication
        from services.meta_recipe import (MetaRecipeError, compare_tables,
                                          describe_comparison, describe_recipe,
                                          input_changes, recompute)
        dataset_id = self.selected_ids[0]
        meta = self.db_manager.get_metadata(dataset_id)
        if meta is None:
            return
        recipe = meta.analysis_recipe or {}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            stored = self.db_manager.load_dataset(dataset_id)
            if stored is None or stored.dataframe is None:
                raise MetaRecipeError("The stored result could not be read.")
            result, notes = recompute(recipe, self.db_manager.load_dataset)
            report = compare_tables(stored.dataframe, result.table)
            changes = input_changes(recipe, self.db_manager.input_fingerprint)
        except Exception as exc:  # noqa: BLE001 — show any failure to the researcher
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Recompute from Recipe",
                                f"'{meta.alias}' could not be recomputed:\n\n{exc}\n\n"
                                + describe_recipe(recipe))
            return
        QApplication.restoreOverrideCursor()
        text = describe_comparison(report, changes, recipe)
        if notes:
            text += "\n\nNotes:\n  " + "\n  ".join(notes)
        box = QMessageBox(QMessageBox.Icon.Information if report["identical"]
                          else QMessageBox.Icon.Warning,
                          "Recompute from Recipe", f"{meta.alias}\n\n{text}",
                          QMessageBox.StandardButton.Ok, self)
        box.setDetailedText(describe_recipe(recipe))
        box.exec()

    def _update_selection_status(self):
        """선택된 항목 수 표시 업데이트"""
        stats = self.db_manager.get_statistics()
        total = stats.get('total_datasets', 0)
        
        if len(self.selected_ids) == 0:
            status_text = f"Total: {total} dataset(s)"
        elif len(self.selected_ids) == 1:
            status_text = f"Total: {total} dataset(s) | ✓ 1 selected"
        else:
            status_text = f"Total: {total} dataset(s) | ✓ {len(self.selected_ids)} selected"
        
        self.stats_label.setText(status_text)
        self.stats_label.setStyleSheet("font-weight: bold; color: #0078d4;" if len(self.selected_ids) > 0 else "")
    
    def _show_details(self, dataset_id: str):
        """데이터셋 상세 정보 표시"""
        metadata = self.db_manager.get_metadata(dataset_id)
        if metadata:
            self.detail_alias.setText(metadata.alias)
            self.detail_filename.setText(metadata.original_filename)
            self.detail_type.setText(metadata.dataset_type.value)
            self.detail_condition.setText(metadata.experiment_condition or "-")
            self.detail_cell_type.setText(metadata.cell_type or "-")
            self.detail_organism.setText(metadata.organism or "-")
            self.detail_tissue.setText(metadata.tissue or "-")
            self.detail_timepoint.setText(metadata.timepoint or "-")
            
            stats_text = (f"{metadata.row_count:,} rows | "
                         f"{metadata.gene_count:,} genes | "
                         f"{metadata.significant_genes:,} significant")
            self.detail_stats.setText(stats_text)
            
            import_date = metadata.import_date.split('T')[0] if metadata.import_date else "-"
            self.detail_import_date.setText(import_date)
            exp_parts = []
            if metadata.project_name:
                exp_parts.append(f"project {metadata.project_name}")
            if metadata.experiment_id:
                exp_parts.append(f"ID {metadata.experiment_id}")
            if metadata.contrast_case and metadata.contrast_control:
                exp_parts.append(f"{metadata.contrast_case} vs {metadata.contrast_control}")
            self.detail_experiment.setText(" · ".join(exp_parts) or "(not set)")
            record = metadata.collection or {}
            self.detail_collection.setText(
                f"{record.get('name', '')}, release {record.get('release') or '?'}"
                if record.get("name") else "-")
            
            self.detail_notes.setText(metadata.notes or "(No notes)")
    
    def _clear_details(self):
        """상세 정보 초기화"""
        self.detail_alias.setText("-")
        self.detail_filename.setText("-")
        self.detail_type.setText("-")
        self.detail_condition.setText("-")
        self.detail_cell_type.setText("-")
        self.detail_organism.setText("-")
        self.detail_tissue.setText("-")
        self.detail_timepoint.setText("-")
        self.detail_stats.setText("-")
        self.detail_import_date.setText("-")
        self.detail_experiment.setText("-")
        self.detail_collection.setText("-")
        self.detail_notes.setText("")
    
    def _on_load_selected(self):
        """선택된 데이터셋 로드"""
        if not self.selected_ids:
            return
        
        # Signal 발송
        self.datasets_selected.emit(self.selected_ids)
        self.accept()
    
    def _on_delete_selected(self):
        """선택된 데이터셋 삭제"""
        if not self.selected_ids:
            QMessageBox.warning(self, "No Selection", "Please select dataset(s) to delete.")
            return
        
        # 확인 메시지
        count = len(self.selected_ids)
        reply = QMessageBox.question(
            self,
            "Confirm Deletion",
            f"Are you sure you want to delete {count} dataset(s)?\n\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            success_count = 0
            for dataset_id in self.selected_ids:
                if self.db_manager.delete_dataset(dataset_id):
                    success_count += 1
            
            QMessageBox.information(
                self,
                "Deletion Complete",
                f"Successfully deleted {success_count} out of {count} dataset(s)."
            )
            
            # 목록 새로고침
            self._load_datasets()
            self.selected_ids = []
    
    def _on_edit_selected(self):
        """선택된 데이터셋 메타데이터 편집 (단일 선택: 개별 편집, 다중 선택: 일괄 편집)"""
        if not self.selected_ids:
            return

        if len(self.selected_ids) == 1:
            dataset_id = self.selected_ids[0]
            metadata = self.db_manager.get_metadata(dataset_id)

            if not metadata:
                QMessageBox.warning(self, "Error", "Dataset not found.")
                return

            from gui.dataset_edit_dialog import DatasetEditDialog

            dialog = DatasetEditDialog(metadata, self.db_manager, self)
            dialog.edit_completed.connect(self._on_edit_completed)
            dialog.exec()
        else:
            metadata_list = [
                self.db_manager.get_metadata(dataset_id)
                for dataset_id in self.selected_ids
            ]
            metadata_list = [m for m in metadata_list if m is not None]

            if not metadata_list:
                QMessageBox.warning(self, "Error", "Datasets not found.")
                return

            from gui.dataset_bulk_edit_dialog import BulkEditDialog

            dialog = BulkEditDialog(metadata_list, self.db_manager, self)
            dialog.edit_completed.connect(self._on_bulk_edit_completed)
            dialog.exec()

    def _on_edit_completed(self, dataset_id: str):
        """편집 완료 후 목록 새로고침"""
        self.logger.info(f"Dataset metadata edited: {dataset_id}")
        self._load_datasets()

    def _on_bulk_edit_completed(self, dataset_ids: List[str]):
        """일괄 편집 완료 후 목록 새로고침"""
        self.logger.info(f"Bulk edited {len(dataset_ids)} dataset(s): {dataset_ids}")
        self._load_datasets()
    
    def _on_refresh_database(self):
        """데이터베이스 새로고침 - 새로운 parquet 파일 스캔 및 자동 등록"""
        self.logger.info("Refreshing database...")

        try:
            json_added, auto_imported = self.db_manager.refresh_database()

            # 목록 새로고침
            self._load_datasets()

            total = len(self.db_manager.metadata_list)

            if auto_imported > 0 and json_added > 0:
                msg = (
                    f"✅ {json_added} dataset(s) loaded from metadata.json\n"
                    f"✅ {auto_imported} parquet file(s) auto-registered\n\n"
                    f"Total datasets: {total}"
                )
            elif auto_imported > 0:
                msg = (
                    f"✅ {auto_imported} parquet file(s) were automatically registered.\n"
                    f"   (alias = filename, other fields left blank)\n\n"
                    f"Total datasets: {total}\n\n"
                    f"Tip: Select each dataset and click '✏️ Edit Metadata' "
                    f"to fill in condition, organism, etc."
                )
            elif json_added > 0:
                msg = (
                    f"✅ {json_added} new dataset(s) loaded from metadata.json\n\n"
                    f"Total datasets: {total}"
                )
            else:
                msg = (
                    f"No new datasets found.\n\n"
                    f"Current datasets: {total}"
                )

            QMessageBox.information(self, "Refresh Complete", msg)

        except Exception as e:
            self.logger.error(f"Failed to refresh database: {e}")
            QMessageBox.critical(
                self,
                "Refresh Failed",
                f"Failed to refresh database:\n{str(e)}"
            )
    
    def _on_open_data_folder(self):
        """외부 데이터 폴더를 파일 탐색기에서 열기"""
        try:
            self.db_manager.open_external_data_folder()
            
            QMessageBox.information(
                self,
                "Data Folder Opened",
                "External data folder has been opened.\n\n"
                "Add your parquet files to the 'datasets' subfolder,\n"
                "then click 'Refresh' to import them."
            )
            
        except Exception as e:
            self.logger.error(f"Failed to open data folder: {e}")
            QMessageBox.warning(
                self,
                "Error",
                f"Failed to open data folder:\n{str(e)}"
            )

    def _on_import_folder(self):
        """외부 폴더에서 metadata.json + parquet 파일 병합"""
        from PyQt6.QtWidgets import QFileDialog

        folder = QFileDialog.getExistingDirectory(
            self,
            "Select folder containing metadata.json and parquet files",
            "",
        )
        if not folder:
            return

        try:
            ids_before = {m.dataset_id for m in self.db_manager.metadata_list}
            imported, skipped_dup, skipped_no_file = self.db_manager.import_from_folder(
                Path(folder)
            )
            new_metas = [m for m in self.db_manager.metadata_list
                         if m.dataset_id not in ids_before]

            # 테이블 갱신
            self._load_datasets()

            # 결과 메시지
            lines = []
            if imported > 0:
                lines.append(f"✅ {imported} dataset(s) imported successfully.")
            if skipped_dup > 0:
                lines.append(f"⚠️ {skipped_dup} duplicate(s) skipped (already in database).")
            if skipped_no_file > 0:
                lines.append(f"⚠️ {skipped_no_file} entry/entries skipped (parquet file not found).")
            if not lines:
                lines.append("No new datasets found in the selected folder.")
            lines.extend(self._missing_field_lines(new_metas))

            QMessageBox.information(
                self,
                "Import Folder — Result",
                "\n".join(lines),
            )

        except Exception as e:
            self.logger.error(f"Failed to import folder: {e}")
            QMessageBox.critical(
                self,
                "Import Folder Failed",
                f"An error occurred while importing the folder:\n{str(e)}",
            )

    @staticmethod
    def _missing_field_lines(metas) -> List[str]:
        """Import check: warn (never block) when meta-analysis key fields are empty."""
        from utils.experiment_suggest import missing_fields
        counts: Dict[str, int] = {}
        for meta in metas:
            for name in missing_fields(meta):
                counts[name] = counts.get(name, 0) + 1
        if not counts:
            return []
        labels = {"organism": "organism", "contrast": "contrast (case vs control)",
                  "experiment_id": "Experiment ID"}
        parts = [f"{labels[k]}: {n}" for k, n in counts.items()]
        return ["", "ℹ️ Some imported datasets are missing fields used by Meta-analysis "
                f"({', '.join(parts)}).",
                "Use '🧪 Suggest Experiments...' to review and fill them in."]

    def _on_sync_collection(self):
        from gui.collection_sync_dialog import CollectionSyncDialog
        dialog = CollectionSyncDialog(self.db_manager, self)
        dialog.sync_applied.connect(lambda _result: self._load_datasets())
        dialog.exec()

    def _on_suggest_experiments(self):
        from gui.experiment_suggest_dialog import ExperimentSuggestDialog
        ids = list(self.selected_ids) if self.selected_ids else None
        dialog = ExperimentSuggestDialog(self.db_manager, ids, self)
        if not dialog._rows:
            QMessageBox.information(
                self, "Suggest Experiments",
                "No DE, GO/KEGG, ATAC or Multi-Group datasets in the selection.")
            return
        dialog.annotations_applied.connect(lambda _ids: self._load_datasets())
        dialog.exec()

    def _on_export_selected(self):
        """선택된 데이터셋을 폴더로 내보내기"""
        if not self.selected_ids:
            QMessageBox.warning(self, "No Selection", "Please select dataset(s) to export.")
            return

        self._export_datasets(self.selected_ids)

    def _on_export_all(self):
        """전체 데이터베이스를 폴더로 내보내기"""
        all_ids = [m.dataset_id for m in self.db_manager.metadata_list]
        if not all_ids:
            QMessageBox.information(self, "Nothing to Export", "The database is empty.")
            return

        reply = QMessageBox.question(
            self,
            "Confirm Export All",
            f"Export all {len(all_ids)} dataset(s) to a folder?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._export_datasets(all_ids)

    def _export_datasets(self, dataset_ids: List[str]):
        """dataset_id 목록을 사용자가 선택한 폴더로 내보내기 (Export Selected/All 공통 로직)"""
        from PyQt6.QtWidgets import QFileDialog

        folder = QFileDialog.getExistingDirectory(
            self,
            f"Select destination folder to export {len(dataset_ids)} dataset(s)",
            "",
        )
        if not folder:
            return

        export_dir = Path(folder)
        success_count = 0
        failed_aliases = []

        try:
            for dataset_id in dataset_ids:
                metadata = self.db_manager.get_metadata(dataset_id)
                alias = metadata.alias if metadata else dataset_id
                if self.db_manager.export_dataset(dataset_id, export_dir):
                    success_count += 1
                else:
                    failed_aliases.append(alias)

            lines = [f"✅ {success_count} dataset(s) exported to:\n{export_dir}"]
            if failed_aliases:
                lines.append(f"\n⚠️ {len(failed_aliases)} failed: {', '.join(failed_aliases)}")
            lines.append(
                "\nShare this folder (e.g. upload to Google Drive) — "
                "others can merge it via '📥 Import Folder'."
            )

            QMessageBox.information(self, "Export Complete", "\n".join(lines))

        except Exception as e:
            self.logger.error(f"Failed to export dataset(s): {e}")
            QMessageBox.critical(
                self,
                "Export Failed",
                f"An error occurred while exporting:\n{str(e)}",
            )
