"""
Filter Panel Widget

좌측 필터 패널 구현 - Tab 기반 인터페이스
"""

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
                            QLabel, QLineEdit, QTextEdit, QPushButton,
                            QDoubleSpinBox, QSpinBox, QCheckBox, QComboBox, QRadioButton,
                            QButtonGroup, QFileDialog, QTabWidget, QFormLayout,
                            QSizePolicy)
from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from models.data_models import FilterCriteria, FilterMode
from typing import List
from pathlib import Path
import logging
from utils.export_paths import remembered_save_path
from gui.ui_theme import ACTION_BUTTON_PT, CAPTION_PT

# 폼 입력칸 폭 (DE / GO·KEGG / ATAC 공통) — 같은 폭으로 라벨 오른쪽에 한 열로 정렬
_FIELD_W = 100


class FilterPanel(QWidget):
    """
    필터 패널
    
    유전자 리스트 입력 및 필터링 조건 설정
    
    두 가지 필터링 모드를 Tab으로 구분:
    1. Gene List 탭: 특정 유전자 목록으로 필터링
    2. Statistical 탭: p-value, FC 기준으로 필터링
    """
    
    filter_requested = pyqtSignal()
    analysis_requested = pyqtSignal(str)  # analysis_type
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.logger = logging.getLogger(__name__)
        self._init_ui()
        
        # 드래그 앤 드롭 활성화 (gene_input에만 적용)
        # gene_input은 _init_ui에서 생성되므로 여기서 설정
    
    def _init_ui(self):
        """UI 초기화"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)   # 좁은 패널: 바깥 여백 최소화
        layout.setSpacing(6)

        # 필터가 적용될 시트 (현재 데이터 탭) — main_window가 탭 전환 시 set_target() 호출
        self.target_label = QLabel()
        self.target_label.setWordWrap(True)
        self.target_label.setStyleSheet(f"color:#555; font-size:{CAPTION_PT}pt; padding:0 2px;")
        layout.addWidget(self.target_label)
        self.set_target(None)

        # === Tab Widget 생성 ===
        self.filter_tabs = QTabWidget()
        self.filter_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #cccccc;
                border-radius: 5px;
            }
            QTabBar::tab {
                padding: 7px 12px;
                margin: 2px;
            }
            QTabBar::tab:selected {
                background-color: #4CAF50;
                color: white;
                font-weight: bold;
            }
            QTabBar::tab:!selected {
                background-color: #e0e0e0;
            }
        """)
        
        # === Tab 1: Gene List Filter ===
        gene_tab = QWidget()
        gene_layout = QVBoxLayout(gene_tab)
        gene_layout.setContentsMargins(8, 8, 8, 8)
        
        # === GO Term ID 모드 토글 (GO_ANALYSIS dataset일 때만 표시) ===
        self.go_mode_widget = QWidget()
        go_mode_outer = QVBoxLayout(self.go_mode_widget)
        go_mode_outer.setContentsMargins(0, 0, 0, 4)
        go_mode_outer.setSpacing(2)
        go_mode_outer.addWidget(QLabel("Filter GO terms by:"))
        go_mode_layout = QHBoxLayout()
        go_mode_layout.setContentsMargins(8, 0, 0, 0)
        go_mode_outer.addLayout(go_mode_layout)

        self.gene_list_mode_btn = QButtonGroup(self)
        self.gene_symbol_radio = QRadioButton("Gene Symbol")
        self.gene_symbol_radio.setChecked(True)
        self.gene_symbol_radio.setToolTip(
            "Filter GO terms that contain any of the listed gene symbols\n"
            "(searches the gene_symbols column)"
        )
        self.go_term_id_radio = QRadioButton("GO Term ID")
        self.go_term_id_radio.setToolTip(
            "Filter GO terms whose term_id exactly matches\n"
            "any of the listed IDs (e.g. GO:0006955)"
        )
        self.gene_list_mode_btn.addButton(self.gene_symbol_radio, 0)
        self.gene_list_mode_btn.addButton(self.go_term_id_radio, 1)
        go_mode_layout.addWidget(self.gene_symbol_radio)
        go_mode_layout.addWidget(self.go_term_id_radio)
        go_mode_layout.addStretch()

        # 라디오 버튼 변경 시 placeholder 업데이트 (양쪽 모두 연결)
        self.gene_symbol_radio.toggled.connect(self._update_gene_input_placeholder)
        self.go_term_id_radio.toggled.connect(self._update_gene_input_placeholder)

        self.go_mode_widget.setVisible(False)  # 기본 숨김; MainWindow에서 제어
        gene_layout.addWidget(self.go_mode_widget)

        # 유전자 리스트 텍스트 입력
        self._input_label = QLabel("Gene List:")
        gene_layout.addWidget(self._input_label)
        self.gene_input = QTextEdit()   # 남는 높이를 채운다 (긴 목록 붙여넣기)
        self.gene_input.textChanged.connect(self._update_gene_count)
        
        # 키 이벤트 핸들러 연결 (Ctrl+V 자동 포맷팅용)
        self.gene_input.keyPressEvent = self._gene_input_key_press
        
        # 드래그 앤 드롭 설정
        self.gene_input.setAcceptDrops(True)
        self.gene_input.dragEnterEvent = self._gene_drag_enter
        self.gene_input.dropEvent = self._gene_drop
        
        gene_layout.addWidget(self.gene_input, stretch=1)
        
        # 입력 개수 라벨
        self.gene_count_label = QLabel("Genes: 0")
        gene_layout.addWidget(self.gene_count_label)
        
        # gene_count_label 생성 이후에 placeholder 초기화
        self._update_gene_input_placeholder()
        
        # 파일에서 로드 버튼
        # 좁은 패널에서도 한 줄에 들어가도록 짧은 이름 + 같은 폭 (자세한 설명은 툴팁)
        load_file_layout = QHBoxLayout()
        load_file_layout.setSpacing(4)
        self.load_file_btn = QPushButton("📁 Load…")
        self.load_file_btn.setToolTip("Load a gene list from a file (txt / csv / xlsx)")
        self.load_file_btn.clicked.connect(self._on_load_file)

        self.save_file_btn = QPushButton("💾 Save…")
        self.save_file_btn.setToolTip("Save the gene list to a file")
        self.save_file_btn.clicked.connect(self._on_save_file)

        self.clear_gene_btn = QPushButton("🗑️ Clear")
        self.clear_gene_btn.setToolTip("Clear the gene list")
        self.clear_gene_btn.clicked.connect(lambda: self.gene_input.clear())
        for btn in (self.load_file_btn, self.save_file_btn, self.clear_gene_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            load_file_layout.addWidget(btn, stretch=1)
        gene_layout.addLayout(load_file_layout)

        # Apply 버튼은 각 탭 안, 입력 바로 아래 — 보이는 탭의 필터가 적용됨을 드러낸다
        self.apply_gene_btn = self._make_apply_button()
        gene_layout.addWidget(self.apply_gene_btn)
        self.filter_tabs.addTab(gene_tab, "🧬 Gene List")
        
        # === Tab 2: Statistical Filter ===
        stats_tab = QWidget()
        stats_layout = QVBoxLayout(stats_tab)
        stats_layout.setContentsMargins(8, 8, 8, 8)

        # === DE/DA Analysis Filtering Section (동적 표시) ===
        self.de_filter_widget = QWidget()
        de_inner = QVBoxLayout(self.de_filter_widget)
        de_inner.setContentsMargins(0, 0, 0, 0)
        de_inner.setSpacing(4)

        self.de_label = QLabel("<b>DE Analysis Filtering:</b>")
        de_inner.addWidget(self.de_label)

        # 한 줄에 하나씩 (GO/KEGG·ATAC 섹션과 같은 폼) — 좁은 패널에서도 잘리지 않는다
        de_form = self._make_form()

        self.adj_pvalue_input = QDoubleSpinBox()
        self.adj_pvalue_input.setRange(0.0, 1.0)
        self.adj_pvalue_input.setSingleStep(0.01)
        self.adj_pvalue_input.setDecimals(3)
        self.adj_pvalue_input.setValue(0.05)
        self.adj_pvalue_input.setFixedWidth(_FIELD_W)
        self.adj_pvalue_input.setToolTip("Maximum adjusted p-value")
        de_form.addRow("padj ≤", self.adj_pvalue_input)

        self.log2fc_input = QDoubleSpinBox()
        self.log2fc_input.setRange(0.0, 10.0)
        self.log2fc_input.setSingleStep(0.1)
        self.log2fc_input.setDecimals(4)
        self.log2fc_input.setValue(1.0)
        self.log2fc_input.setFixedWidth(_FIELD_W)
        self.log2fc_input.setToolTip("Minimum absolute log2 fold change")
        de_form.addRow("|log₂FC| ≥", self.log2fc_input)

        # Regulation Direction for DE/DA
        de_direction = QWidget()
        de_direction_layout = QHBoxLayout(de_direction)
        de_direction_layout.setContentsMargins(0, 0, 0, 0)
        de_direction_layout.setSpacing(8)
        self.regulation_group = QButtonGroup()

        self.both_radio = QRadioButton("Both")
        self.both_radio.setChecked(True)
        self.both_radio.setToolTip("Show both up- and down-regulated genes")
        self.regulation_group.addButton(self.both_radio, 0)
        de_direction_layout.addWidget(self.both_radio)

        self.up_radio = QRadioButton("Up")
        self.up_radio.setToolTip("Show only up-regulated genes (log2FC > 0)")
        self.regulation_group.addButton(self.up_radio, 1)
        de_direction_layout.addWidget(self.up_radio)

        self.down_radio = QRadioButton("Down")
        self.down_radio.setToolTip("Show only down-regulated genes (log2FC < 0)")
        self.regulation_group.addButton(self.down_radio, 2)
        de_direction_layout.addWidget(self.down_radio)
        de_direction_layout.addStretch()
        de_form.addRow("Direction", de_direction)

        de_inner.addLayout(de_form)

        stats_layout.addWidget(self.de_filter_widget)

        # === GO/KEGG Analysis Filtering Section (동적 표시) ===
        self.go_filter_widget = QWidget()
        go_inner = QVBoxLayout(self.go_filter_widget)
        go_inner.setContentsMargins(0, 0, 0, 0)
        go_inner.setSpacing(4)

        # 구분선 — go_filter_widget 안에 포함시켜 GO 섹션과 함께 표시/숨김
        go_separator = QLabel()
        go_separator.setStyleSheet("border-top: 2px solid #cccccc; margin: 10px 0px;")
        go_separator.setFixedHeight(2)
        go_inner.addWidget(go_separator)
        go_inner.addSpacing(5)

        go_label = QLabel("<b>GO/KEGG Analysis Filtering:</b>")
        go_inner.addWidget(go_label)
        self.go_filter_label = go_label

        # GO/KEGG 필터 컨트롤 — 한 줄에 하나씩 배치해 라벨을 정렬하고 여백을 확보한다
        go_form = self._make_form()

        # FDR cutoff (자유 입력, scientific notation 지원)
        self.go_fdr_input = QLineEdit()
        self.go_fdr_input.setText("0.05")
        self.go_fdr_input.setFixedWidth(_FIELD_W)
        self.go_fdr_input.setPlaceholderText("e.g., 1e-5")
        self.go_fdr_input.setToolTip("Enter FDR threshold (supports scientific notation like 1e-5)")

        from PyQt6.QtGui import QDoubleValidator
        validator = QDoubleValidator(0.0, 1.0, 20)
        validator.setNotation(QDoubleValidator.Notation.ScientificNotation)
        self.go_fdr_input.setValidator(validator)
        go_form.addRow("FDR ≤", self.go_fdr_input)

        self.go_fe_input = QDoubleSpinBox()
        self.go_fe_input.setRange(0.0, 100.0)
        self.go_fe_input.setSingleStep(0.5)
        self.go_fe_input.setDecimals(1)
        self.go_fe_input.setValue(0.0)
        self.go_fe_input.setFixedWidth(_FIELD_W)
        self.go_fe_input.setToolTip("Minimum fold enrichment (gene_ratio / bg_ratio). 0 = no filter")
        go_form.addRow("FE ≥", self.go_fe_input)

        self.go_min_count_input = QSpinBox()
        self.go_min_count_input.setRange(0, 10000)
        self.go_min_count_input.setValue(3)
        self.go_min_count_input.setFixedWidth(_FIELD_W)
        self.go_min_count_input.setToolTip(
            "이 term에 걸린 내 유전자 개수(Count)의 최소값.\n"
            "1~2개는 우연히 유의해질 수 있어 보통 3 이상을 씁니다. 0 = 필터 안 함")
        go_form.addRow("Count ≥", self.go_min_count_input)

        self.ontology_combo = QComboBox()
        self.ontology_combo.addItems(["All", "BP", "MF", "CC", "KEGG"])
        self.ontology_combo.setFixedWidth(_FIELD_W)
        self.ontology_combo.setToolTip("Biological Process / Molecular Function / Cellular Component / KEGG")
        go_form.addRow("Ontology", self.ontology_combo)

        self.go_direction_combo = QComboBox()
        self.go_direction_combo.addItems(["All", "UP", "DOWN", "TOTAL"])
        self.go_direction_combo.setFixedWidth(_FIELD_W)
        self.go_direction_combo.setToolTip(
            "GO/KEGG 분석에 쓰인 유전자 집합(gene_set)으로 필터.\n"
            "데이터에 따라 UP/DOWN/TOTAL 또는 Cluster01… 등이 나타납니다.")
        go_form.addRow("Gene Set", self.go_direction_combo)

        go_inner.addLayout(go_form)
        go_inner.addSpacing(8)
        self._go_form = go_form

        self.advanced_go_filter_btn = QPushButton("⚙️ Advanced Filtering...")
        self.advanced_go_filter_btn.setToolTip("Open advanced GO/KEGG filtering dialog")
        self.advanced_go_filter_btn.clicked.connect(lambda: self.analysis_requested.emit("go_advanced_filter"))
        go_inner.addWidget(self.advanced_go_filter_btn)

        self.go_filter_widget.setVisible(False)  # 기본 숨김; update_for_dataset에서 제어
        stats_layout.addWidget(self.go_filter_widget)

        # === RNA-ATAC integrated sheet: concordance category ===
        self.mo_filter_widget = QWidget()
        mo_layout = QVBoxLayout(self.mo_filter_widget)
        mo_layout.setContentsMargins(0, 0, 0, 0)
        mo_layout.setSpacing(4)
        mo_layout.addWidget(QLabel("<b>RNA-ATAC Integration Filtering:</b>"))
        mo_form = self._make_form()
        self.mo_concordance_combo = QComboBox()
        self.mo_concordance_combo.setToolTip(
            "Keep the genes of one concordance category (gene counts in brackets).\n"
            "Concordant: RNA and ATAC change in the same direction; Discordant, RNA up:\n"
            "RNA up and ATAC down (RNA down: the reverse). The categories come from\n"
            "the cutoffs set in the RNA + ATAC Workbench; change them there.")
        self.mo_concordance_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mo_concordance_combo.setMinimumContentsLength(18)
        self.mo_concordance_combo.setMinimumWidth(_FIELD_W)
        mo_form.addRow("Category", self.mo_concordance_combo)
        mo_layout.addLayout(mo_form)
        self._fill_concordance_combo(None)
        stats_layout.addWidget(self.mo_filter_widget)
        self.mo_filter_widget.setVisible(False)  # 기본 숨김; update_for_dataset에서 제어

        # === ATAC-seq Filtering Section ===
        self.atac_filter_widget = QWidget()
        atac_outer_layout = QVBoxLayout(self.atac_filter_widget)
        atac_outer_layout.setContentsMargins(0, 0, 0, 0)
        atac_outer_layout.setSpacing(4)

        atac_sep = QLabel()
        atac_sep.setStyleSheet("border-top: 2px solid #cccccc; margin: 10px 0px;")
        atac_sep.setFixedHeight(2)
        atac_outer_layout.addWidget(atac_sep)

        atac_label = QLabel("<b>ATAC-seq Filtering:</b>")
        atac_outer_layout.addWidget(atac_label)

        # 한 줄에 하나씩 (DE·GO/KEGG 섹션과 같은 폼)
        atac_form = self._make_form()

        self.atac_annotation_combo = QComboBox()
        self.atac_annotation_combo.addItem("All")
        self.atac_annotation_combo.setToolTip(
            "Filter peaks by genomic annotation category.\n"
            "Categories are populated from the loaded dataset."
        )
        self.atac_annotation_combo.setMinimumWidth(_FIELD_W)   # 긴 범주 이름은 조금 더 넓게
        self.atac_annotation_combo.setMaximumWidth(_FIELD_W + 40)
        atac_form.addRow("Annotation", self.atac_annotation_combo)

        self.atac_distance_input = QLineEdit()
        self.atac_distance_input.setPlaceholderText("any")
        self.atac_distance_input.setFixedWidth(70)
        self.atac_distance_input.setToolTip(
            "Filter peaks by absolute distance to TSS (bp).\n"
            "Leave blank to disable this filter."
        )
        atac_form.addRow("|TSS| ≤", self._with_unit(self.atac_distance_input))

        self.atac_width_min_input = QLineEdit()
        self.atac_width_min_input.setPlaceholderText("min")
        self.atac_width_min_input.setFixedWidth(56)
        self.atac_width_min_input.setToolTip("Minimum peak width in bp (blank = no limit)")
        self.atac_width_max_input = QLineEdit()
        self.atac_width_max_input.setPlaceholderText("max")
        self.atac_width_max_input.setFixedWidth(56)
        self.atac_width_max_input.setToolTip("Maximum peak width in bp (blank = no limit)")
        atac_form.addRow("Peak width", self._with_unit(
            self.atac_width_min_input, QLabel("–"), self.atac_width_max_input))

        atac_outer_layout.addLayout(atac_form)

        stats_layout.addWidget(self.atac_filter_widget)
        self.atac_filter_widget.setVisible(False)  # 기본 숨김; update_for_dataset에서 제어

        self.apply_stats_btn = self._make_apply_button()
        stats_layout.addWidget(self.apply_stats_btn)
        stats_layout.addStretch()
        self.filter_tabs.addTab(stats_tab, "📊 Statistical")
        
        # Tab Widget 추가 — 패널 높이를 채운다 (Gene List 입력칸이 늘어남)
        layout.addWidget(self.filter_tabs, stretch=1)

        # 최소 폭은 고정값 대신 내용(폼·버튼)의 최소 크기로 정해진다 — 모든 섹션을
        # 한 줄에 하나씩 배치해 좁은 패널(약 260px)에서도 잘리지 않는다.

    @staticmethod
    def _make_form() -> QFormLayout:
        """DE / GO·KEGG / ATAC 섹션 공통 폼: 오른쪽 정렬 라벨 + 한 줄에 컨트롤 하나."""
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        form.setContentsMargins(4, 4, 4, 4)
        return form

    @staticmethod
    def _with_unit(*widgets) -> QWidget:
        """입력칸(들) 뒤에 'bp' 단위를 붙인 한 줄 위젯."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for w in widgets:
            row.addWidget(w)
        row.addWidget(QLabel("bp"))
        row.addStretch()
        return box

    def _make_apply_button(self) -> QPushButton:
        btn = QPushButton("🔍 Apply Filter")
        btn.setToolTip("Filter the current sheet with this tab's settings "
                       "(the result opens as a new 'Filtered' sheet)")
        btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                padding: 10px;
                font-weight: bold;
                font-size: %spt;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """ % ACTION_BUTTON_PT)
        btn.clicked.connect(self.filter_requested.emit)
        return btn

    def set_target(self, text) -> None:
        """'Applies to: …' — the sheet Apply Filter works on (None: nothing open)."""
        self.target_label.setText(f"Applies to: {text}" if text
                                  else "Applies to: (open a dataset first)")
        self.target_label.setToolTip(text or "")
    
    def _update_gene_input_placeholder(self):
        """모드에 따라 gene_input의 placeholder 텍스트 업데이트"""
        if hasattr(self, 'go_term_id_radio') and self.go_term_id_radio.isChecked():
            self._input_label.setText("GO Term ID List:")
            self.gene_input.setPlaceholderText(
                "Enter GO/KEGG Term IDs (one per line)\n"
                "or drag & drop a text file\n\n"
                "Filters GO terms whose term_id\n"
                "exactly matches the listed IDs.\n\n"
                "Example:\n"
                "GO:0006955\n"
                "GO:0002376\n"
                "hsa04110"
            )
            self.gene_count_label.setText("IDs: 0")
        else:
            self._input_label.setText("Gene List:")
            self.gene_input.setPlaceholderText(
                "Enter gene IDs (one per line)\n"
                "or paste from Excel (Ctrl+V)\n"
                "or drag & drop a gene list file\n\n"
                "── DE data ──────────────────\n"
                "Filters rows where gene ID / symbol\n"
                "exactly matches the list.\n\n"
                "── GO/KEGG data ─────────────\n"
                "Filters GO terms that contain\n"
                "any of the listed genes in\n"
                "their gene_symbols column.\n\n"
                "Example:\n"
                "BRCA1\n"
                "TP53\n"
                "EGFR"
            )
            self.gene_count_label.setText("Genes: 0")
        self._update_gene_count()

    def _update_gene_count(self):
        """입력 개수 업데이트"""
        items = self.get_gene_list()
        if hasattr(self, 'go_term_id_radio') and self.go_term_id_radio.isChecked():
            self.gene_count_label.setText(f"IDs: {len(items)}")
        else:
            self.gene_count_label.setText(f"Genes: {len(items)}")
    
    def get_gene_list(self) -> List[str]:
        """입력된 유전자 리스트 반환"""
        text = self.gene_input.toPlainText()
        
        # 여러 구분자로 분리
        separators = ['\n', '\r\n', '\t', ',', ';', ' ']
        genes = [text]
        
        for sep in separators:
            new_genes = []
            for gene in genes:
                new_genes.extend(gene.split(sep))
            genes = new_genes
        
        # 공백 제거 및 중복 제거 (입력 순서 유지)
        seen = set()
        result = []
        for gene in genes:
            g = gene.strip()
            if g and g not in seen:
                seen.add(g)
                result.append(g)
        
        return result
    
    def set_gene_list(self, genes: List[str]):
        """유전자 리스트 설정"""
        self.gene_input.setPlainText('\n'.join(genes))
    
    def _on_load_file(self):
        """파일에서 유전자 리스트 로드"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Load Gene List",
            "",
            "Gene List Files (*.txt *.csv *.gmt);;Text Files (*.txt);;CSV Files (*.csv);;GMT Files (*.gmt);;All Files (*.*)"
        )
        
        if not file_path:
            return
        
        try:
            genes = self._parse_gene_file(Path(file_path))
            self.set_gene_list(genes)
            self.logger.info(f"Loaded {len(genes)} genes from {file_path}")
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self,
                "File Load Error",
                f"Failed to load gene list:\n{str(e)}"
            )
            self.logger.error(f"Failed to load gene list: {e}", exc_info=True)
    
    def _on_save_file(self):
        """유전자 리스트를 파일로 저장"""
        genes = self.get_gene_list()
        
        if not genes:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self,
                "No Genes",
                "Gene list is empty. Nothing to save."
            )
            return
        
        file_path, _ = remembered_save_path(
            self,
            "Save Gene List",
            f"gene_list_{len(genes)}_genes.txt",
            "Text Files (*.txt);;CSV Files (*.csv);;All Files (*.*)"
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                for gene in genes:
                    f.write(f"{gene}\n")
            
            self.logger.info(f"Saved {len(genes)} genes to {file_path}")
            
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(
                self,
                "Save Successful",
                f"Saved {len(genes)} genes to:\n{file_path}"
            )
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self,
                "File Save Error",
                f"Failed to save gene list:\n{str(e)}"
            )
            self.logger.error(f"Failed to save gene list: {e}", exc_info=True)
    
    def _parse_gene_file(self, file_path: Path) -> List[str]:
        """
        유전자 리스트 파일 파싱
        
        지원 형식:
        - TXT: 한 줄에 하나씩
        - CSV: 첫 번째 컬럼
        - GMT: GSEA gene set format
        """
        genes = []
        
        with open(file_path, 'r', encoding='utf-8') as f:
            if file_path.suffix.lower() == '.gmt':
                # GMT 형식: gene_set_name\tdescription\tgene1\tgene2\t...
                for line in f:
                    if line.strip():
                        parts = line.strip().split('\t')
                        if len(parts) > 2:
                            genes.extend(parts[2:])  # 3번째 컬럼부터 유전자
            elif file_path.suffix.lower() == '.csv':
                # CSV 형식: 첫 번째 컬럼만 사용
                for line in f:
                    if line.strip():
                        first_col = line.split(',')[0].strip()
                        if first_col and not first_col.startswith('#'):
                            genes.append(first_col)
            else:
                # TXT 형식: 한 줄에 하나씩
                for line in f:
                    gene = line.strip()
                    if gene and not gene.startswith('#'):
                        genes.append(gene)
        
        # 중복 제거
        genes = list(set(gene.strip() for gene in genes if gene.strip()))
        return genes
    
    def get_filter_criteria(self) -> FilterCriteria:
        """현재 필터 조건 반환 (활성화된 Tab 기준)"""
        # 현재 선택된 탭 확인 (0: Gene List, 1: Statistical, 2+: 기타)
        current_tab = self.filter_tabs.currentIndex()
        if current_tab == 0:
            mode = FilterMode.GENE_LIST
        else:
            mode = FilterMode.STATISTICAL

        # Gene List 탭: GO Term ID 모드인지 Gene Symbol 모드인지 구분
        gene_list = None
        term_id_list = None
        if mode == FilterMode.GENE_LIST:
            items = self.get_gene_list()
            if hasattr(self, 'go_term_id_radio') and self.go_term_id_radio.isChecked():
                term_id_list = items if items else None
            else:
                gene_list = items if items else None

        # Regulation direction 결정
        regulation_direction = "both"  # 기본값
        if hasattr(self, 'regulation_group'):
            checked_button_id = self.regulation_group.checkedId()
            if checked_button_id == 1:  # Up
                regulation_direction = "up"
            elif checked_button_id == 2:  # Down
                regulation_direction = "down"

        return FilterCriteria(
            mode=mode,
            adj_pvalue_max=self.adj_pvalue_input.value(),
            log2fc_min=self.log2fc_input.value(),
            gene_list=gene_list,
            term_id_list=term_id_list,
            fdr_max=self._get_go_fdr_value(),
            fold_enrichment_min=self.go_fe_input.value(),
            go_min_gene_count=self.go_min_count_input.value(),
            regulation_direction=regulation_direction,
            ontology=self.ontology_combo.currentText(),
            go_direction=self.go_direction_combo.currentText(),
            mg_padj_max=0.05,
            mg_basemean_min=10.0,
            atac_annotation=self.atac_annotation_combo.currentText(),
            atac_distance_max=self._get_atac_int(self.atac_distance_input),
            atac_peak_width_min=self._get_atac_int(self.atac_width_min_input),
            atac_peak_width_max=self._get_atac_int(self.atac_width_max_input),
            mo_concordance=self.mo_concordance_combo.currentData() or "All",
        )

    def _fill_concordance_combo(self, df) -> None:
        """Concordance choices, with each one's gene count when a sheet is given."""
        from models.multi_omics_dataset import (
            CONCORDANCE_FILTERS, IntegratedColumns, concordance_categories)
        counts = None
        if df is not None and IntegratedColumns.CONCORDANCE in df.columns:
            counts = df[IntegratedColumns.CONCORDANCE].astype(str).value_counts()
        combo = self.mo_concordance_combo
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for key, label in CONCORDANCE_FILTERS:
            if counts is not None:
                cats = concordance_categories(key)
                n = int(counts.sum()) if not cats else int(sum(counts.get(c, 0) for c in cats))
                label = f"{label} ({n})"
            combo.addItem(label, key)
        idx = combo.findData(current) if current else -1
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)
    
    def _get_go_fdr_value(self) -> float:
        """GO FDR 입력값을 float로 변환"""
        try:
            return float(self.go_fdr_input.text())
        except ValueError:
            return 0.05  # 기본값
    
    def _set_go_fdr_value(self, value: float):
        """GO FDR 값 설정 (preset 버튼용)"""
        if value >= 0.001:
            self.go_fdr_input.setText(f"{value:.3f}")
        else:
            self.go_fdr_input.setText(f"{value:.2e}")
    
    def set_filter_criteria(self, criteria: FilterCriteria):
        """필터 조건 설정"""
        # 탭 전환
        if criteria.mode == FilterMode.GENE_LIST:
            self.filter_tabs.setCurrentIndex(0)  # Gene List 탭
        else:
            self.filter_tabs.setCurrentIndex(1)  # Statistical 탭
        
        # 값 설정
        self.adj_pvalue_input.setValue(criteria.adj_pvalue_max)
        self.log2fc_input.setValue(criteria.log2fc_min)
        self._set_go_fdr_value(criteria.fdr_max)
        if criteria.gene_list:
            self.set_gene_list(criteria.gene_list)
    
    def get_go_filter_criteria(self):
        """GO/KEGG 필터링 기준 반환"""
        return {
            'fdr_max': self._get_go_fdr_value(),
            'ontology': self.ontology_combo.currentText(),
            'direction': self.go_direction_combo.currentText(),
        }

    def _get_atac_int(self, line_edit) -> 'int | None':
        """QLineEdit에서 정수값 파싱. 비어있거나 유효하지 않으면 None 반환."""
        text = line_edit.text().strip()
        if not text:
            return None
        try:
            val = int(text)
            return val if val >= 0 else None
        except ValueError:
            return None

    def _set_composition_filter_mode(self, enabled: bool) -> None:
        """composition 데이터셋에서는 FDR 입력만 남기고 GO 전용 행을 숨긴다."""
        go_only = (self.go_fe_input, self.go_min_count_input,
                   self.ontology_combo, self.go_direction_combo)
        for w in go_only:
            w.setVisible(not enabled)
            label = self._go_form.labelForField(w)
            if label is not None:
                label.setVisible(not enabled)
        self.advanced_go_filter_btn.setVisible(not enabled)
        if enabled:
            self.go_filter_label.setText("<b>Cell-Type Composition Filtering:</b>")
            self.go_fdr_input.setToolTip("FDR threshold for composition results")
        else:
            self.go_filter_label.setText("<b>GO/KEGG Analysis Filtering:</b>")
            self.go_fdr_input.setToolTip(
                "Enter FDR threshold (supports scientific notation like 1e-5)")

    def update_for_dataset(self, dataset) -> None:
        """
        데이터셋 타입에 따라 Statistical 탭의 섹션과 Gene List 탭의 모드 토글을
        동적으로 표시/숨김합니다.

        Args:
            dataset: Dataset 객체 (None이면 DE 섹션만 표시)
        """
        from models.data_models import DatasetType
        is_atac = (dataset is not None and
                   dataset.dataset_type == DatasetType.ATAC_SEQ)
        is_go = (dataset is not None and
                 dataset.dataset_type == DatasetType.GO_ANALYSIS)
        is_composition = (dataset is not None and
                          dataset.dataset_type == DatasetType.COMPOSITION)
        is_expression = (dataset is not None and
                         dataset.dataset_type == DatasetType.EXPRESSION_SUMMARY)
        is_distribution = (dataset is not None and
                           dataset.dataset_type == DatasetType.EXPRESSION_DISTRIBUTION)
        is_multi_omics = (dataset is not None and
                          dataset.dataset_type == DatasetType.MULTI_OMICS)

        # Statistical 탭: DE/DA 섹션 — GO/composition/expression/distribution/통합 시트일 때 숨김
        self.de_filter_widget.setVisible(
            not (is_go or is_composition or is_expression or is_distribution
                 or is_multi_omics))
        # RNA-ATAC 통합 시트: concordance 범주
        self.mo_filter_widget.setVisible(is_multi_omics)
        if is_multi_omics:
            self._fill_concordance_combo(dataset.dataframe)
        # Statistical 탭: GO/KEGG 섹션 — GO 또는 composition일 때 표시
        # (composition은 FDR 입력만 재사용하고 나머지 GO 전용 행은 숨긴다)
        self.go_filter_widget.setVisible(is_go or is_composition)
        self._set_composition_filter_mode(is_composition)
        # Statistical 탭: ATAC 섹션 — ATAC 데이터일 때만 표시
        self.atac_filter_widget.setVisible(is_atac)

        # DE ↔ DA 레이블 전환
        self.de_label.setText(
            "<b>DA Analysis Filtering:</b>" if is_atac else "<b>DE Analysis Filtering:</b>"
        )

        # Gene List 탭: GO Term ID 모드 토글 — GO 데이터일 때만 표시
        if hasattr(self, 'go_mode_widget'):
            self.go_mode_widget.setVisible(is_go)
            if not is_go and hasattr(self, 'gene_symbol_radio'):
                self.gene_symbol_radio.setChecked(True)

        # GO: "Gene Set" 드롭다운을 데이터의 실제 gene_set 값으로 동적 구성한다.
        # DEG 기반이면 UP/DOWN/TOTAL, 클러스터 GO 결과면 Cluster01… 이 뜬다. 프리젠터는
        # gene_set 컬럼을 이 값으로 필터하므로, 항목만 갱신하면 클러스터별 필터가 가능해진다.
        if is_go and dataset is not None and dataset.dataframe is not None:
            from models.standard_columns import StandardColumns
            gs_col = StandardColumns.GENE_SET
            values = []
            if gs_col in dataset.dataframe.columns:
                raw = [str(v).strip() for v in dataset.dataframe[gs_col].dropna().unique()]
                values = [v for v in raw if v and v.upper() != 'UNKNOWN']
            # 보기 좋은 순서: UP/DOWN/TOTAL 우선, 나머지(클러스터 등)는 이름순
            _prio = {'UP': 0, 'DOWN': 1, 'TOTAL': 2}
            values = sorted(set(values), key=lambda v: (_prio.get(v.upper(), 3), v.upper()))
            self.go_direction_combo.blockSignals(True)
            current = self.go_direction_combo.currentText()
            self.go_direction_combo.clear()
            self.go_direction_combo.addItem("All")
            self.go_direction_combo.addItems(values if values else ["UP", "DOWN", "TOTAL"])
            idx = self.go_direction_combo.findText(current)
            self.go_direction_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.go_direction_combo.blockSignals(False)

        if not is_atac:
            return

        # annotation 드롭다운 갱신
        categories = []
        if dataset.metadata:
            categories = dataset.metadata.get('annotation_categories', [])

        self.atac_annotation_combo.blockSignals(True)
        current = self.atac_annotation_combo.currentText()
        self.atac_annotation_combo.clear()
        self.atac_annotation_combo.addItem("All")
        for cat in categories:
            self.atac_annotation_combo.addItem(cat)
        idx = self.atac_annotation_combo.findText(current)
        if idx >= 0:
            self.atac_annotation_combo.setCurrentIndex(idx)
        self.atac_annotation_combo.blockSignals(False)

        # peak_width 컬럼 유무에 따라 필드 활성화/비활성화
        has_width = (dataset.dataframe is not None and
                     'peak_width' in dataset.dataframe.columns)
        self.atac_width_min_input.setEnabled(has_width)
        self.atac_width_max_input.setEnabled(has_width)

        # distance_to_tss 컬럼 유무에 따라 필드 활성화/비활성화
        has_dist = (dataset.dataframe is not None and
                    'distance_to_tss' in dataset.dataframe.columns)
        self.atac_distance_input.setEnabled(has_dist)

    def _gene_drag_enter(self, event: QDragEnterEvent):
        """Gene input 드래그 진입 이벤트"""
        if event.mimeData().hasUrls():
            # 파일 확장자 체크
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                if file_path.lower().endswith(('.txt', '.csv', '.gmt')):
                    event.accept()
                    return
        # 텍스트 드래그는 기본 동작 허용
        elif event.mimeData().hasText():
            event.accept()
            return
        event.ignore()
    
    def _gene_drop(self, event: QDropEvent):
        """Gene input 드롭 이벤트"""
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                if file_path.lower().endswith(('.txt', '.csv', '.gmt')):
                    try:
                        genes = self._parse_gene_file(Path(file_path))
                        self.set_gene_list(genes)
                        self.logger.info(f"Loaded {len(genes)} genes from dropped file: {file_path}")
                        event.accept()
                    except Exception as e:
                        self.logger.error(f"Failed to load gene list from dropped file: {e}")
                        event.ignore()
                    return
        # 텍스트 드래그는 기본 동작 허용
        elif event.mimeData().hasText():
            # QTextEdit의 기본 드롭 동작 호출
            from PyQt6.QtWidgets import QTextEdit
            QTextEdit.dropEvent(self.gene_input, event)
            return
        event.ignore()
    
    def _gene_input_key_press(self, event):
        """Gene input 키 이벤트 핸들러 (Ctrl+V 자동 포맷팅)"""
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTextEdit, QApplication
        
        # Ctrl+V 감지
        if event.key() == Qt.Key.Key_V and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            # 클립보드 텍스트 가져오기
            clipboard = QApplication.clipboard()
            text = clipboard.text()
            
            if text:
                # gene1/gene2/gene3 형식을 gene1\ngene2\ngene3으로 변환
                # 여러 구분자 지원: /, \t, ,
                import re
                # 슬래시, 탭, 쉼표를 개행으로 변환
                formatted_text = re.sub(r'[/\t,]+', '\n', text)
                # 연속된 개행을 하나로
                formatted_text = re.sub(r'\n+', '\n', formatted_text)
                # 양쪽 공백 제거
                formatted_text = formatted_text.strip()
                
                # 포맷팅된 텍스트를 삽입
                cursor = self.gene_input.textCursor()
                cursor.insertText(formatted_text)
                
                # 이벤트 처리 완료
                event.accept()
                return
        
        # 다른 키는 기본 동작
        QTextEdit.keyPressEvent(self.gene_input, event)
