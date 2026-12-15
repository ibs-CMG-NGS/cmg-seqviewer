# -*- coding: utf-8 -*-
"""
Interactive GO Term Clustering Dialog

This dialog provides an interface for clustering GO enrichment results
using Jaccard similarity and hierarchical clustering, with ClueGO-style
network visualization.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QSpinBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QSplitter, QWidget, QTabWidget, QTextEdit,
    QFileDialog, QMessageBox, QProgressBar, QGroupBox, QFormLayout,
    QSlider, QCheckBox, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy,
    QComboBox, QDialogButtonBox,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QBrush, QColor, QPixmap, QIcon

from models.standard_columns import StandardColumns
from gui.widgets.figure_style_panel import FigureStylePanel
from utils import figure_theme, figure_export
import pandas as pd
import matplotlib
import matplotlib.patches
matplotlib.use('QtAgg')
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
try:
    from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
except ImportError:
    from matplotlib.backends.backend_qt import NavigationToolbar2QT as NavigationToolbar  # type: ignore
from matplotlib.figure import Figure
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from scipy.spatial import ConvexHull

import pandas as pd
import numpy as np
import networkx as nx
import itertools
from math import ceil, sqrt

from utils.go_clustering import GOClustering
from utils.export_paths import remembered_save_path
from gui.ui_theme import CAPTION_PT, BODY_HTML_PT, ACTION_BUTTON_PT


class ClusteringWorker(QThread):
    """Background thread for performing GO term clustering"""
    
    finished = pyqtSignal(object, object, object)  # clustered_df, clusters, fitted GOClustering
    error = pyqtSignal(str)
    progress = pyqtSignal(int)
    
    def __init__(self, df, similarity_threshold, top_n=0):
        super().__init__()
        self.df = df
        self.similarity_threshold = similarity_threshold
        self.top_n = int(top_n or 0)   # >0 이면 FDR 상위 N개 term 만 클러스터링

    def run(self):
        """Execute clustering in background thread"""
        try:
            self.progress.emit(10)

            # Top N terms (by FDR) 사전 선별 — 적은 term 을 k 개로 자르는 컴팩트 모드용
            if self.top_n > 0 and StandardColumns.FDR in self.df.columns:
                self.df = (self.df.sort_values(StandardColumns.FDR)
                           .head(self.top_n).reset_index(drop=True))

            # Ensure _gene_set column exists
            if '_gene_set' not in self.df.columns:
                # Try to create _gene_set from gene columns
                # Check many possible column names (standard + common variations)
                gene_col = None
                possible_cols = [
                    'gene_symbols',  # standardized column name
                    'geneID', 'Genes', 'genes', 'GeneID',
                    'Gene Symbols', 'GeneSymbols', 'gene_id',
                    'core_enrichment', 'core enrichment'
                ]
                for col in possible_cols:
                    if col in self.df.columns:
                        gene_col = col
                        break
                
                import logging
                logger = logging.getLogger(__name__)
                logger.info(f"Available columns: {list(self.df.columns)}")
                logger.info(f"Found gene column: {gene_col}")
                
                if gene_col:
                    self.df['_gene_set'] = self.df[gene_col].apply(
                        lambda x: set(str(x).split('/')) if pd.notna(x) and str(x).strip() else set()
                    )
                    # Log sample gene sets
                    non_empty = [gs for gs in self.df['_gene_set'] if len(gs) > 0]
                    logger.info(f"Created _gene_set: {len(non_empty)} non-empty out of {len(self.df)}")
                else:
                    # No gene column found - create empty sets
                    logger.warning("No gene column found! Creating empty gene sets.")
                    self.df['_gene_set'] = [set() for _ in range(len(self.df))]
            
            self.progress.emit(30)
            # fit(비싼 Jaccard+linkage) 후 cut — 이후 다이얼로그가 이 인스턴스로 임계값만
            # 바꿔 즉시 재-cut(cut())할 수 있도록 fitted 인스턴스를 함께 넘긴다.
            clustering = GOClustering(similarity_threshold=self.similarity_threshold)
            clustering.fit(self.df)
            clustered_df, clusters = clustering.cut(self.similarity_threshold)
            
            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"Clustering result: {len(clusters)} clusters returned")
            if clusters:
                logger.info(f"Cluster sizes: {[len(m) for m in list(clusters.values())[:10]]}")
            
            # Verify clustered_df has the expected columns
            logger.info(f"Clustered DF columns: {list(clustered_df.columns)}")
            logger.info(f"Clustered DF cluster_id sample: {clustered_df['cluster_id'].value_counts().head()}")
            logger.info(f"Clustered DF representative count: {clustered_df['is_representative'].sum()}")
            
            self.progress.emit(90)
            self.finished.emit(clustered_df, clusters, clustering)
            self.progress.emit(100)
        except Exception as e:
            import traceback
            self.error.emit(f"{str(e)}\n\n{traceback.format_exc()}")


class GOClusteringDialog(QDialog):
    """Interactive dialog for GO term clustering and visualization"""
    
    # Signal to emit clustered data back to main GUI
    clustered_data_ready = pyqtSignal(pd.DataFrame)
    
    COLORS = [
        '#FF6B6B', '#4ECDC4', '#45B7D1', '#FFA07A', '#98D8C8',
        '#F7DC6F', '#BB8FCE', '#85C1E2', '#F8B739', '#52B788',
        '#EF476F', '#06FFA5', '#118AB2', '#FFD166', '#073B4C',
        '#A8DADC', '#E63946', '#F1FAEE', '#457B9D', '#1D3557'
    ]
    
    def __init__(self, dataset, parent=None):
        super().__init__(parent)
        # Extract DataFrame from Dataset object
        if hasattr(dataset, 'dataframe'):
            self.dataset = dataset.dataframe.copy()
        else:
            self.dataset = dataset.copy()
        self.clustered_df = None
        self.clusters = None
        self._clustering = None       # fit() 된 GOClustering 캐시 → 임계값 라이브 재-cut
        self.network_graph = None
        self.node_positions = None
        self.cluster_colors = {}
        
        # Visualization settings (will be updated from widgets)
        self.node_size = 100
        self.edge_alpha = 0.2
        self.label_size = 9
        self.show_hulls = True
        
        # Cluster size filter settings
        self.min_cluster_size = 2
        self.max_cluster_size = 100

        # Grid layout info — populated in _draw_network_graph for click detection
        self._grid_valid_clusters = None
        self._grid_cols = 4

        # Cluster detail state
        self._detail_cluster_id = None
        self._detail_members = None

        self.setWindowTitle("GO Term Clustering")
        self.resize(1400, 900)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        from utils.dialog_geometry import remember_geometry
        remember_geometry(self)
        self._init_ui()
        
    def _init_ui(self):
        """Initialize the user interface"""
        layout = QVBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        settings_panel = self._create_settings_panel()
        splitter.addWidget(settings_panel)
        results_panel = self._create_results_panel()
        splitter.addWidget(results_panel)
        # Adjust ratio: 2:8 to give more space to network visualization
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 8)
        # Set initial sizes (settings 유리하도록 최소폭 이상 확보, 나머지는 네트워크 뷰)
        total_width = 1400
        settings_width = max(360, int(total_width * 0.24))
        splitter.setSizes([settings_width, total_width - settings_width])
        layout.addWidget(splitter)
        button_layout = self._create_buttons()
        layout.addLayout(button_layout)
        
    def _create_settings_panel(self):
        """Create the left panel with clustering settings and help"""
        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)

        # 좁은 splitter 폭에서도 컨트롤이 잘리지 않도록 스크롤 영역에 담는다.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(340)
        content = QWidget()
        layout = QVBoxLayout(content)

        # ── Clustering Parameters ── 두 개의 하위 그룹으로 나눠 가독성을 높인다:
        # "Cut Strategy"(어떻게 자를지) 와 "Valid Cluster Size Range"(크기 필터).
        params_group = QGroupBox("Clustering Parameters")
        params_outer = QVBoxLayout(params_group)
        params_outer.setSpacing(10)

        # ── Cut Strategy ──
        cut_group = QGroupBox("Cut Strategy")
        cut_form = QFormLayout(cut_group)
        cut_form.setVerticalSpacing(10)
        cut_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # 자르는 방식을 먼저 고른다 — 아래 두 컨트롤 중 관련 있는 쪽만 활성화된다.
        self.cut_mode_combo = QComboBox()
        self.cut_mode_combo.addItems(["Similarity threshold", "Number of clusters (k)"])
        self.cut_mode_combo.setToolTip(
            "Similarity threshold: 데이터 기반, 모든 클러스터 + singleton 유지.\n"
            "Number of clusters (k): 트리를 정확히 k개로 자름(cutree). 컴팩트한 요약에 적합.")
        cut_form.addRow("Cut by:", self.cut_mode_combo)

        # Similarity Threshold — spin + slider
        threshold_container = QWidget()
        threshold_layout = QVBoxLayout(threshold_container)
        threshold_layout.setContentsMargins(0, 0, 0, 0)
        threshold_layout.setSpacing(3)
        threshold_input_layout = QHBoxLayout()
        threshold_input_layout.setSpacing(6)

        self.similarity_spin = QDoubleSpinBox()
        self.similarity_spin.setRange(0.0, 1.0)
        self.similarity_spin.setSingleStep(0.05)
        self.similarity_spin.setValue(0.7)
        self.similarity_spin.setDecimals(2)
        self.similarity_spin.setMinimumWidth(60)
        self.similarity_spin.setToolTip("Jaccard similarity threshold (0.0-1.0)")
        threshold_input_layout.addWidget(self.similarity_spin)

        self.similarity_slider = QSlider(Qt.Orientation.Horizontal)
        self.similarity_slider.setRange(0, 100)
        self.similarity_slider.setValue(70)
        self.similarity_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.similarity_slider.setTickInterval(10)
        self.similarity_slider.setMinimumHeight(24)
        threshold_input_layout.addWidget(self.similarity_slider, 1)
        threshold_layout.addLayout(threshold_input_layout)

        threshold_help = QLabel("<small><i>0.7 recommended · higher = tighter clusters</i></small>")
        threshold_help.setStyleSheet("color: #666;")
        threshold_help.setWordWrap(True)
        threshold_layout.addWidget(threshold_help)
        cut_form.addRow("Similarity:", threshold_container)

        self.k_spin = QSpinBox()
        self.k_spin.setRange(2, 100)
        self.k_spin.setValue(10)
        self.k_spin.setMinimumWidth(60)
        self.k_spin.setToolTip("트리를 이 개수(k)의 클러스터로 자른다 (k 모드).")
        cut_form.addRow("Clusters (k):", self.k_spin)

        self.top_n_terms_spin = QSpinBox()
        self.top_n_terms_spin.setRange(0, 100000)
        self.top_n_terms_spin.setValue(0)
        self.top_n_terms_spin.setMinimumWidth(60)
        self.top_n_terms_spin.setToolTip(
            "FDR 상위 N개 term 만 클러스터링 (0 = 전체).\n"
            "예: 50 + 'Number of clusters (k)' → 보기 쉬운 컴팩트 요약.\n"
            "이 값 변경은 Run Clustering 이 필요합니다(트리 재계산).")
        cut_form.addRow("Top N terms:", self.top_n_terms_spin)
        top_n_help = QLabel("<small><i>0 = use all filtered terms</i></small>")
        top_n_help.setStyleSheet("color: #666;")
        cut_form.addRow("", top_n_help)

        # Connect slider ↔ spinbox ↔ live re-cut (디바운스, Run 이후에만 동작)
        self.similarity_slider.valueChanged.connect(
            lambda v: self.similarity_spin.setValue(v / 100.0))
        self.similarity_spin.valueChanged.connect(
            lambda v: self.similarity_slider.setValue(int(v * 100)))
        self._recut_timer = QTimer(self)
        self._recut_timer.setSingleShot(True)
        self._recut_timer.setInterval(150)
        self._recut_timer.timeout.connect(self._live_recut)
        self.similarity_spin.valueChanged.connect(lambda _v: self._recut_timer.start())
        self.k_spin.valueChanged.connect(lambda _v: self._recut_timer.start())
        self.cut_mode_combo.currentTextChanged.connect(self._on_cut_mode_changed)
        self._on_cut_mode_changed(self.cut_mode_combo.currentText())

        params_outer.addWidget(cut_group)

        # ── Valid Cluster Size Range ──
        size_group = QGroupBox("Valid Cluster Size Range")
        size_form = QFormLayout(size_group)
        size_form.setVerticalSpacing(10)
        size_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.min_size_spin = QSpinBox()
        self.min_size_spin.setRange(2, 50)
        self.min_size_spin.setValue(2)
        self.min_size_spin.setToolTip("Minimum number of terms to form a valid cluster")
        self.min_size_spin.setMinimumWidth(60)
        size_form.addRow("Min Terms:", self.min_size_spin)

        self.max_size_spin = QSpinBox()
        self.max_size_spin.setRange(3, 200)
        self.max_size_spin.setValue(100)
        self.max_size_spin.setToolTip("Maximum number of terms in a valid cluster")
        self.max_size_spin.setMinimumWidth(60)
        size_form.addRow("Max Terms:", self.max_size_spin)

        size_help = QLabel("<small><i>Outside this range → shown separately</i></small>")
        size_help.setStyleSheet("color: #666;")
        size_help.setWordWrap(True)
        size_form.addRow("", size_help)

        params_outer.addWidget(size_group)
        layout.addWidget(params_group)

        # Run Button
        self.run_button = QPushButton("▶ Run Clustering")
        self.run_button.clicked.connect(self._run_clustering)
        self.run_button.setStyleSheet(f"""
            QPushButton {{
                background-color: #28a745;
                color: white;
                border: none;
                padding: 10px 16px;
                font-size: {ACTION_BUTTON_PT}pt;
                font-weight: bold;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: #218838;
            }}
            QPushButton:pressed {{
                background-color: #1e7e34;
            }}
            QPushButton:disabled {{
                background-color: #cccccc;
                color: #666666;
            }}
        """)
        layout.addWidget(self.run_button)
        
        # Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)
        
        layout.addSpacing(10)
        
        # How to Use
        howto_group = QGroupBox("How to Use")
        howto_layout = QVBoxLayout(howto_group)
        
        howto_text = QLabel(
            "<ol style='margin-left: -20px;'>"
            "<li><b>Set Similarity Threshold</b> — 0.7 recommended (higher = tighter clusters, more singletons)</li>"
            "<li><b>Set Min Terms</b> — minimum members for a valid cluster (default 2)</li>"
            "<li><b>Click 'Run Clustering'</b> — Jaccard similarity + hierarchical clustering</li>"
            "<li><b>Explore grid</b> — click a cluster cell to see its detail network</li>"
            "<li><b>Review tabs</b> — Summary / Clustered Terms / Representatives</li>"
            "<li><b>Click Apply</b> — creates Clustered tab, then open Cluster Dot Plot</li>"
            "</ol>"
        )
        howto_text.setWordWrap(True)
        howto_text.setStyleSheet(f"font-size: {CAPTION_PT}pt;")
        howto_layout.addWidget(howto_text)
        
        layout.addWidget(howto_group)
        
        # Visualization Guide
        guide_group = QGroupBox("Cluster Grid Guide")
        guide_layout = QVBoxLayout(guide_group)
        
        help_content = QTextEdit()
        help_content.setReadOnly(True)
        help_content.setMaximumHeight(280)
        help_content.setStyleSheet("background-color: #f8f9fa; border: 1px solid #dee2e6;")
        help_content.setHtml("""
        <style>
            body { font-family: 'Segoe UI', Arial; font-size: %spt; }
            h4 { color: #2c3e50; margin-top: 6px; margin-bottom: 3px; }
            ul { margin-top: 2px; margin-bottom: 2px; padding-left: 18px; }
            li { margin-bottom: 1px; }
            .highlight { color: #007bff; font-weight: bold; }
        </style>
        
        <h4>🔵 Grid Cells</h4>
        <ul>
            <li>각 셀 = 하나의 유효 클러스터 (C001, C002…)</li>
            <li><span class="highlight">헤더</span>: 클러스터 ID + 멤버 수 + 대표 term 이름</li>
            <li><span class="highlight">빨간 노드</span>: 대표 term (최저 FDR)</li>
            <li><span class="highlight">파란 노드</span>: 일반 멤버 term</li>
        </ul>

        <h4>🔗 Edges (셀 내부)</h4>
        <ul>
            <li>Jaccard 유사도로 연결 (edge threshold 이상)</li>
            <li>굵기 = 유사도 강도</li>
        </ul>

        <h4>🖱️ Interaction</h4>
        <ul>
            <li><b>셀 클릭</b>: Cluster Detail 탭에서 확대 뷰</li>
            <li><b>Zoom/Pan</b>: 상단 툴바 사용</li>
        </ul>
        """ % BODY_HTML_PT)
        guide_layout.addWidget(help_content)
        
        layout.addWidget(guide_group)

        # ── Figure Style & Export — 좌측 패널을 차지하지 않도록 팝업으로 이동 ──
        # self._style 객체 자체는 그대로 유지(_save_figure/_update_network_graph 가 참조).
        self._style = FigureStylePanel()
        self._style.changed.connect(self._on_style_changed)
        self._style_dialog = None  # lazy: 첫 클릭 때 생성
        style_btn = QPushButton("🎨 Figure Style && Export...")
        style_btn.setToolTip("Theme, export size/DPI/format 설정")
        style_btn.clicked.connect(self._open_style_dialog)
        layout.addWidget(style_btn)

        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)
        return panel

    def _open_style_dialog(self):
        """Figure Style & Export 패널을 작은 팝업 다이얼로그로 연다(좌측 패널 공간 절약)."""
        if self._style_dialog is None:
            dlg = QDialog(self)
            dlg.setWindowTitle("Figure Style & Export")
            dlg.setWindowFlags(
                dlg.windowFlags()
                | Qt.WindowType.WindowMaximizeButtonHint
                | Qt.WindowType.WindowMinimizeButtonHint
            )
            v = QVBoxLayout(dlg)
            v.addWidget(self._style)   # 재파렌팅 — self._style 객체는 그대로 재사용
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(dlg.close)
            buttons.button(QDialogButtonBox.StandardButton.Close).clicked.connect(dlg.close)
            v.addWidget(buttons)
            from utils.dialog_geometry import remember_geometry
            remember_geometry(dlg, "GOClusteringFigureStyle")
            self._style_dialog = dlg
        self._style_dialog.show()
        self._style_dialog.raise_()
        self._style_dialog.activateWindow()
        
    def _create_results_panel(self):
        """Create the right panel with results tabs"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        self.results_label = QLabel("No clustering results yet. Configure settings and click 'Run Clustering'.")
        self.results_label.setWordWrap(True)
        layout.addWidget(self.results_label)
        # 임계값 sweep 힌트: Run 이후 linkage 재사용으로 즉시 계산됨
        self.sweep_label = QLabel("")
        self.sweep_label.setWordWrap(True)
        self.sweep_label.setStyleSheet(f"color:#555; font-size:{CAPTION_PT}pt;")
        layout.addWidget(self.sweep_label)
        self.tab_widget = QTabWidget()
        self.tab_widget.setEnabled(False)
        network_tab = self._create_network_tab()
        self.tab_widget.addTab(network_tab, "Network Visualization")
        summary_tab = self._create_summary_tab()
        self.tab_widget.addTab(summary_tab, "Summary")
        cluster_tab = self._create_cluster_tab()
        self.tab_widget.addTab(cluster_tab, "Clustered Terms")
        representative_tab = self._create_representative_tab()
        self.tab_widget.addTab(representative_tab, "Representatives")
        detail_tab = self._create_cluster_detail_tab()
        self.tab_widget.addTab(detail_tab, "Cluster Detail")
        layout.addWidget(self.tab_widget)
        return panel
        
    def _create_network_tab(self):
        """Create the network visualization tab with customization settings"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # Settings panel with GroupBox
        settings_group = QGroupBox("Visualization Settings")
        settings_layout = QHBoxLayout(settings_group)
        settings_layout.setContentsMargins(8, 8, 8, 8)
        
        # Node size
        node_size_label = QLabel("Node Size:")
        settings_layout.addWidget(node_size_label)
        
        self.node_size_spin = QSpinBox()
        self.node_size_spin.setRange(100, 3000)
        self.node_size_spin.setSingleStep(100)
        self.node_size_spin.setValue(100)
        self.node_size_spin.setToolTip("Size of representative nodes (members are 30% of this)")
        self.node_size_spin.setMinimumWidth(80)
        settings_layout.addWidget(self.node_size_spin)
        
        settings_layout.addSpacing(20)
        
        # Edge transparency
        edge_alpha_label = QLabel("Edge Opacity:")
        settings_layout.addWidget(edge_alpha_label)
        
        self.edge_alpha_spin = QDoubleSpinBox()
        self.edge_alpha_spin.setRange(0.0, 1.0)
        self.edge_alpha_spin.setSingleStep(0.1)
        self.edge_alpha_spin.setValue(0.2)
        self.edge_alpha_spin.setDecimals(1)
        self.edge_alpha_spin.setToolTip("Transparency of edges (0=invisible, 1=opaque)")
        self.edge_alpha_spin.setMinimumWidth(60)
        settings_layout.addWidget(self.edge_alpha_spin)
        
        settings_layout.addSpacing(20)
        
        # Label font size
        label_size_label = QLabel("Label Size:")
        settings_layout.addWidget(label_size_label)
        
        self.label_size_spin = QSpinBox()
        self.label_size_spin.setRange(6, 16)
        self.label_size_spin.setValue(9)
        self.label_size_spin.setToolTip("Font size of term labels")
        self.label_size_spin.setMinimumWidth(60)
        settings_layout.addWidget(self.label_size_spin)
        
        settings_layout.addSpacing(20)
        
        # Show convex hulls
        self.show_hulls_checkbox = QCheckBox("Show Hulls")
        self.show_hulls_checkbox.setChecked(True)
        self.show_hulls_checkbox.setToolTip("Show convex hull boundaries around clusters")
        settings_layout.addWidget(self.show_hulls_checkbox)
        
        settings_layout.addSpacing(20)
        
        # Refresh button
        self.refresh_button = QPushButton("🔄 Refresh Plot")
        self.refresh_button.setStyleSheet("""
            QPushButton {
                background-color: #17a2b8;
                color: white;
                border: none;
                padding: 6px 12px;
                border-radius: 3px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #138496;
            }
            QPushButton:pressed {
                background-color: #117a8b;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        """)
        self.refresh_button.clicked.connect(self._draw_network_graph)
        self.refresh_button.setEnabled(False)
        self.refresh_button.setToolTip("Update the network visualization with current settings")
        settings_layout.addWidget(self.refresh_button)
        
        settings_layout.addStretch()
        
        layout.addWidget(settings_group)

        # Matplotlib figure — 실제 크기는 클러스터 수에 따라 _draw_network_graph에서 동적 조정
        self.figure = Figure(figsize=(10, 8))
        self.canvas = FigureCanvas(self.figure)
        self.canvas.mpl_connect('motion_notify_event', self._on_network_hover)
        self.canvas.mpl_connect('button_press_event', self._on_grid_click)
        # 가로는 뷰포트에 맞추고, 세로만 확장되도록 설정
        self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # Toolbar
        self.toolbar = NavigationToolbar(self.canvas, tab)

        # Place canvas and a Qt-side legend in a horizontal split so the
        # canvas fills the left area and the legend is a persistent Qt widget
        content_hbox = QHBoxLayout()

        # ── 캔버스를 QScrollArea로 감싸서 세로 스크롤 지원 ─────────────
        self.canvas_scroll = QScrollArea()
        self.canvas_scroll.setWidgetResizable(True)          # 가로는 뷰포트에 fit
        self.canvas_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)           # 가로 스크롤 없음
        self.canvas_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)            # 세로만 필요 시 표시
        self.canvas_scroll.setWidget(self.canvas)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.toolbar)
        left_layout.addWidget(self.canvas_scroll)

        # Legend container on the right (scrollable via QListWidget)
        legend_group = QGroupBox("Legend")
        legend_layout = QVBoxLayout(legend_group)
        legend_layout.setContentsMargins(6, 6, 6, 6)
        self.legend_list = QListWidget()
        self.legend_list.setWordWrap(True)
        self.legend_list.setMinimumWidth(260)
        legend_layout.addWidget(self.legend_list)

        content_hbox.addWidget(left_widget, 4)
        content_hbox.addWidget(legend_group, 1)

        layout.addLayout(content_hbox)

        return tab
        
    def _create_summary_tab(self):
        """Create the summary statistics tab"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.summary_text = QTextEdit()
        self.summary_text.setReadOnly(True)
        layout.addWidget(self.summary_text)
        return tab
        
    def _create_cluster_tab(self):
        """Create the clustered terms table tab"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.cluster_table = QTableWidget()
        self.cluster_table.setSortingEnabled(True)
        self.cluster_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.cluster_table)
        return tab
        
    def _create_representative_tab(self):
        """Create the representative terms table tab"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        self.representative_table = QTableWidget()
        self.representative_table.setSortingEnabled(True)
        self.representative_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.representative_table)
        return tab
        
    # ── Cluster Detail Tab ────────────────────────────────────────────────

    def _create_cluster_detail_tab(self):
        """5번째 탭: 클러스터 셀 클릭 시 단일 클러스터 확대 네트워크 표시."""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.detail_header_label = QLabel(
            "Network Visualization 탭에서 클러스터 셀을 클릭하면 여기에 확대 네트워크가 표시됩니다."
        )
        self.detail_header_label.setWordWrap(True)
        self.detail_header_label.setStyleSheet("color: #555; font-style: italic;")
        layout.addWidget(self.detail_header_label)

        # Settings bar
        settings_row = QHBoxLayout()
        settings_row.addWidget(QLabel("Edge threshold (Jaccard ≥):"))
        self.detail_edge_spin = QDoubleSpinBox()
        self.detail_edge_spin.setRange(0.0, 1.0)
        self.detail_edge_spin.setValue(0.1)
        self.detail_edge_spin.setDecimals(2)
        self.detail_edge_spin.setSingleStep(0.05)
        self.detail_edge_spin.setMinimumWidth(70)
        self.detail_edge_spin.valueChanged.connect(self._refresh_cluster_detail)
        settings_row.addWidget(self.detail_edge_spin)
        settings_row.addSpacing(24)

        settings_row.addWidget(QLabel("Node color:"))
        self.detail_color_combo = QComboBox()
        self.detail_color_combo.addItems(["FDR", "Uniform"])
        self.detail_color_combo.currentTextChanged.connect(self._refresh_cluster_detail)
        settings_row.addWidget(self.detail_color_combo)
        settings_row.addStretch()
        layout.addLayout(settings_row)

        # Matplotlib canvas
        self.detail_figure = Figure(figsize=(8, 6))
        self.detail_canvas = FigureCanvas(self.detail_figure)
        self.detail_canvas.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        detail_toolbar = NavigationToolbar(self.detail_canvas, tab)
        layout.addWidget(detail_toolbar)
        layout.addWidget(self.detail_canvas)

        return tab

    def _on_grid_click(self, event):
        """그리드 셀 클릭 → Cluster Detail 탭으로 전환."""
        if event.inaxes is None or self._grid_valid_clusters is None:
            return
        if self.clustered_df is None or event.xdata is None or event.ydata is None:
            return

        x, y = event.xdata, event.ydata
        CELL_W, CELL_H = 1.0, 1.0

        col = int(x / CELL_W)
        row = int(-y / CELL_H)   # y축은 음수 방향
        cluster_idx = row * self._grid_cols + col

        if 0 <= cluster_idx < len(self._grid_valid_clusters):
            cluster_id, members = self._grid_valid_clusters[cluster_idx]
            self._detail_cluster_id = cluster_id
            self._detail_members = members
            self._draw_cluster_detail(cluster_id, members)
            self.tab_widget.setCurrentIndex(4)  # Cluster Detail 탭

    def _draw_cluster_detail(self, cluster_id, members):
        """단일 클러스터의 확대 네트워크를 detail_figure에 렌더링."""
        if self.clustered_df is None or not members:
            return

        member_df = self.clustered_df.iloc[members].copy()

        # 대표 term 이름 찾기
        desc_col = next(
            (c for c in ['description', 'Description', 'Term', 'term']
             if c in member_df.columns), None
        )
        rep_term = f"Cluster {cluster_id}"
        for _, row in member_df.iterrows():
            if row.get('is_representative', False) and desc_col:
                rep_term = str(row[desc_col])
                break

        self.detail_header_label.setText(
            f"<b>Cluster {cluster_id}</b>  ·  {len(members)} terms  ·  "
            f"Representative: {rep_term[:80]}"
        )

        # 유전자 집합 구성
        gene_col = next(
            (c for c in ['_gene_set', 'gene_symbols', 'geneID', 'Genes', 'genes']
             if c in member_df.columns), None
        )
        if gene_col == '_gene_set':
            gene_sets = [
                gs if isinstance(gs, set) else set()
                for gs in member_df['_gene_set']
            ]
        elif gene_col:
            gene_sets = [
                set(str(g).split('/')) if pd.notna(g) else set()
                for g in member_df[gene_col]
            ]
        else:
            gene_sets = [set() for _ in members]

        # 네트워크 구성
        G = nx.Graph()
        node_list = list(member_df.index)
        for i, (idx, row) in enumerate(member_df.iterrows()):
            label = str(row[desc_col]) if desc_col else str(idx)
            G.add_node(idx, label=label, is_rep=bool(row.get('is_representative', False)),
                       gene_set=gene_sets[i])

        threshold = self.detail_edge_spin.value()
        for i in range(len(node_list)):
            for j in range(i + 1, len(node_list)):
                gi, gj = gene_sets[i], gene_sets[j]
                union = len(gi | gj)
                if union == 0:
                    continue
                jaccard = len(gi & gj) / union
                if jaccard >= threshold:
                    G.add_edge(node_list[i], node_list[j], weight=jaccard)

        self.detail_figure.clear()
        ax = self.detail_figure.add_subplot(111)

        if len(G.nodes()) == 0:
            ax.text(0.5, 0.5, 'No terms to display', ha='center', va='center')
            self.detail_canvas.draw()
            return

        # 레이아웃
        n = len(G.nodes())
        if n > 2:
            k_val = max(1.0, 3.0 / max(1, n ** 0.3))
            pos = nx.spring_layout(G, k=k_val, iterations=100, seed=42)
        elif n == 2:
            nlist = list(G.nodes())
            pos = {nlist[0]: (-0.5, 0), nlist[1]: (0.5, 0)}
        else:
            pos = {list(G.nodes())[0]: (0.0, 0.0)}

        # 노드 색
        color_by = self.detail_color_combo.currentText()
        fdr_col = next(
            (c for c in ['fdr', 'p.adjust', 'FDR', 'padj'] if c in member_df.columns), None
        )
        if color_by == "FDR" and fdr_col:
            fdr_vals = [
                float(member_df.loc[n, fdr_col]) if n in member_df.index else 1.0
                for n in G.nodes()
            ]
            node_colors = [-np.log10(max(v, 1e-300)) for v in fdr_vals]
            cmap = 'YlOrRd'
            use_cmap = True
        else:
            node_colors = [
                '#FF6B6B' if G.nodes[nd].get('is_rep') else '#4ECDC4'
                for nd in G.nodes()
            ]
            cmap = None
            use_cmap = False

        # 노드 크기: 대표 term은 크게
        node_sizes = [900 if G.nodes[nd].get('is_rep') else 350 for nd in G.nodes()]

        # 엣지
        if G.edges():
            weights = [G[u][v]['weight'] for u, v in G.edges()]
            nx.draw_networkx_edges(
                G, pos, alpha=0.45,
                width=[w * 5 for w in weights],
                edge_color='gray', ax=ax
            )

        # 노드
        if use_cmap:
            import matplotlib.pyplot as plt
            nc = nx.draw_networkx_nodes(
                G, pos, node_color=node_colors, node_size=node_sizes,
                cmap=cmap, alpha=0.85, edgecolors='black', linewidths=1.5, ax=ax
            )
            plt.colorbar(nc, ax=ax, shrink=0.65, label='-log10(FDR)')
        else:
            nx.draw_networkx_nodes(
                G, pos, node_color=node_colors, node_size=node_sizes,
                alpha=0.85, edgecolors='black', linewidths=1.5, ax=ax
            )

        # 레이블 (전체 term 이름)
        labels = nx.get_node_attributes(G, 'label')
        nx.draw_networkx_labels(
            G, pos, labels, font_size=7, font_weight='bold',
            bbox=dict(boxstyle='round,pad=0.3', facecolor='white',
                      edgecolor='none', alpha=0.8),
            ax=ax
        )

        ax.set_title(
            f"Cluster {cluster_id}: {rep_term[:60]}\n"
            f"{len(members)} terms  |  {len(G.edges())} edges  |  "
            f"Jaccard ≥ {threshold:.2f}  |  Red = Representative",
            fontsize=10, fontweight='bold'
        )
        ax.axis('off')
        self.detail_figure.tight_layout()
        self.detail_canvas.draw()

    def _refresh_cluster_detail(self):
        """엣지 threshold / 색 변경 시 현재 클러스터 재렌더링."""
        if self._detail_cluster_id is not None and self._detail_members is not None:
            self._draw_cluster_detail(self._detail_cluster_id, self._detail_members)

    # ─────────────────────────────────────────────────────────────────────────

    def _on_style_changed(self):
        """테마 변경 시 네트워크 그래프 다시 그리기."""
        self._draw_network_graph()

    def _save_figure(self):
        opts = self._style.export_opts()
        path, _ = remembered_save_path(
            self, "Save Figure",
            f"go_network.{opts['fmt']}",
            figure_export.filter_string(),
        )
        if not path:
            return
        try:
            saved = figure_export.save_figure(self.figure, path, **opts)
            QMessageBox.information(self, "Saved", f"Figure saved to:\n{saved}")
        except Exception as e:
            QMessageBox.critical(self, "Save Error", str(e))

    def _create_buttons(self):
        """Create bottom button layout"""
        layout = QHBoxLayout()
        layout.addStretch()
        save_figure_btn = QPushButton("Save Figure")
        save_figure_btn.clicked.connect(self._save_figure)
        layout.addWidget(save_figure_btn)
        self.export_button = QPushButton("Export Clusters")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_clusters)
        layout.addWidget(self.export_button)
        self.apply_button = QPushButton("Apply")
        self.apply_button.setEnabled(False)
        self.apply_button.setToolTip("Apply clustering and create filtered dataset")
        self.apply_button.clicked.connect(self._apply_clustering)
        layout.addWidget(self.apply_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        layout.addWidget(close_button)
        return layout
        
    def _run_clustering(self):
        """Execute clustering in background thread"""
        if self.dataset is None or self.dataset.empty:
            QMessageBox.warning(self, "No Data", "No GO enrichment data available for clustering.")
            return
        
        # Update cluster size parameters
        self.min_cluster_size = self.min_size_spin.value()
        self.max_cluster_size = self.max_size_spin.value()
        
        similarity_threshold = self.similarity_spin.value()
        top_n = self.top_n_terms_spin.value()
        self.run_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.worker = ClusteringWorker(self.dataset, similarity_threshold, top_n=top_n)
        self.worker.finished.connect(self._on_clustering_finished)
        self.worker.error.connect(self._on_clustering_error)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.start()
        
    def _on_cut_mode_changed(self, mode):
        """유사도 임계값 모드 ↔ 클러스터 개수(k) 모드 전환: 관련 컨트롤 활성화 + 라이브 갱신."""
        is_k = str(mode).startswith("Number")
        for w in (self.similarity_spin, self.similarity_slider):
            w.setEnabled(not is_k)
        self.k_spin.setEnabled(is_k)
        if getattr(self, '_clustering', None) is not None:
            self._recut_timer.start()

    def _on_clustering_finished(self, clustered_df, clusters, clustering=None):
        """Handle clustering completion"""
        self._clustering = clustering   # fitted 인스턴스 캐시 → 라이브 재-cut
        self.clustered_df = clustered_df
        self.clusters = clusters
        self.run_button.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.tab_widget.setEnabled(True)
        self.export_button.setEnabled(True)
        self.apply_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self._update_sweep_hint()
        # 현재 cut 모드(threshold/k)로 결과를 표시
        if clustering is not None:
            self._live_recut()
        else:
            self._update_results()
            n_clusters = len(clusters)
            n_singletons = len(clustered_df[clustered_df['cluster_id'] == -1])
            self.results_label.setText(
                f"Clustering complete: {n_clusters} clusters, {n_singletons} singletons")

    def _live_recut(self):
        """cut 모드에 맞춰 캐시된 linkage 를 즉시 다시 잘라 결과를 갱신(Run 재실행 불필요)."""
        clustering = getattr(self, '_clustering', None)
        if clustering is None:
            return   # 아직 한 번도 Run 하지 않음
        try:
            if self.cut_mode_combo.currentText().startswith("Number"):
                k = self.k_spin.value()
                clustered_df, clusters = clustering.cut_k(k)
                mode_txt = f"k = {k}"
            else:
                th = self.similarity_spin.value()
                clustered_df, clusters = clustering.cut(th)
                mode_txt = f"threshold {th:.2f}"
        except Exception:
            return
        self.clustered_df = clustered_df
        self.clusters = clusters
        self._update_results()
        n_clusters = len(clusters)
        n_singletons = int((clustered_df['cluster_id'] == -1).sum())
        self.results_label.setText(
            f"{mode_txt} → {n_clusters} clusters, {n_singletons} singletons  (live)")

    def _update_sweep_hint(self):
        """여러 임계값에서의 클러스터/singleton 수를 한 줄로 보여준다(값 선택 참고용)."""
        clustering = getattr(self, '_clustering', None)
        if clustering is None or getattr(clustering, '_linkage_matrix', None) is None:
            self.sweep_label.setText("")
            return
        pts = clustering.cluster_counts([0.4, 0.5, 0.6, 0.7, 0.8])
        txt = "   ".join(f"{t:.1f}: {nc}c/{ns}s" for t, nc, ns in pts)
        self.sweep_label.setText("Threshold sweep (clusters / singletons):   " + txt)
        
    def _on_clustering_error(self, error_message):
        """Handle clustering error"""
        self.run_button.setEnabled(True)
        self.progress_bar.setVisible(False)
        QMessageBox.critical(self, "Clustering Error", f"An error occurred during clustering:\\n\\n{error_message}")
        
    def _update_results(self):
        """Update all result displays"""
        if self.clustered_df is None:
            return
        self._draw_network_graph()
        self._update_summary()
        self._update_cluster_table()
        self._update_representative_table()
        
    def get_clustered_dataframe(self):
        """Get the clustered DataFrame for creating a filtered dataset"""
        return self.clustered_df

    def _update_network_graph(self):
        theme = self._style.theme_name() if hasattr(self, '_style') else 'Journal (sans-serif)'
        with figure_theme.theme_context(theme):
            self._draw_network_graph()

    def _draw_network_graph(self):
        """Update the network visualization with current settings"""
        if self.clustered_df is None or self.clusters is None:
            return
        
        # Update visualization settings from widgets
        self.node_size = self.node_size_spin.value()
        self.edge_alpha = self.edge_alpha_spin.value()
        self.label_size = self.label_size_spin.value()
        self.show_hulls = self.show_hulls_checkbox.isChecked()

        # ── Figure 크기: 가로는 뷰포트에 맞추고 세로는 클러스터 행 수에 비례 ──
        GRID_COLS   = 4
        n_valid     = sum(
            1 for members in self.clusters.values()
            if self.min_cluster_size <= len(members) <= self.max_cluster_size
        )
        grid_cols   = max(1, min(GRID_COLS, n_valid))
        grid_rows   = max(1, ceil(n_valid / grid_cols))
        # figure.dpi includes the screen's device pixel ratio; widget sizes are
        # logical pixels
        dpi         = self.figure.get_dpi() / self.canvas.device_pixel_ratio
        # 뷰포트 가로 픽셀 → 인치 (스크롤바 너비 약 20px 제외)
        viewport_w  = self.canvas_scroll.viewport().width() - 20
        fig_w_in    = max(8.0, viewport_w / dpi)
        # The cells are square (set_aspect('equal') below), so the grid is as tall
        # as its rows of cells: a fixed height per row left wide blank bands above
        # and below the grid. A cell is at most 4.5 inches (few clusters).
        cell_in     = min(fig_w_in / grid_cols, 4.5)
        fig_h_in    = grid_rows * cell_in + 0.3

        self.figure.set_size_inches(fig_w_in, fig_h_in)
        # 캔버스 고정 높이 업데이트 (QScrollArea가 세로 스크롤 담당)
        self.canvas.setFixedHeight(int(fig_h_in * dpi))

        self.figure.clear()
        ax = self.figure.add_subplot(111)
        self.figure.subplots_adjust(right=0.75)  # Reserve 25% for legend
        
        # Build network graph
        G = nx.Graph()
        for idx, row in self.clustered_df.iterrows():
            G.add_node(idx, **row.to_dict())
        
        # Add edges based on gene overlap
        gene_col = None
        for col in ['geneID', 'Genes', 'genes']:
            if col in self.clustered_df.columns:
                gene_col = col
                break
        
        if gene_col:
            # 각 row의 gene set을 한 번만 미리 만들어두고(이전엔 중첩 .iterrows()마다
            # 매번 다시 split), 모든 쌍을 한 번씩만 순회한다.
            gene_sets = {
                idx: set(str(val).split('/'))
                for idx, val in self.clustered_df[gene_col].items()
            }
            for i, j in itertools.combinations(gene_sets.keys(), 2):
                genes1, genes2 = gene_sets[i], gene_sets[j]
                union = len(genes1 | genes2)
                if union > 0:
                    similarity = len(genes1 & genes2) / union
                    if similarity > 0.3:
                        G.add_edge(i, j, weight=similarity)
        
        self.network_graph = G
        
        # Categorize clusters by size FIRST
        valid_clusters = []
        small_clusters = []
        large_clusters = []
        
        for cluster_id, members in self.clusters.items():
            size = len(members)
            if size == 1:  # Singletons handled separately
                continue
            elif size < self.min_cluster_size:
                small_clusters.append((cluster_id, members))
            elif size > self.max_cluster_size:
                large_clusters.append((cluster_id, members))
            else:
                valid_clusters.append((cluster_id, members))
        
        # Assign colors to clusters based on validity
        self.cluster_colors = {}
        cluster_ids = sorted(set(self.clustered_df['cluster_id']))
        
        # Color assignment
        color_idx = 0
        for cluster_id in cluster_ids:
            if cluster_id == -1:
                # Singletons: gray
                self.cluster_colors[cluster_id] = '#999999'
            elif any(c[0] == cluster_id for c in small_clusters):
                # Small clusters: light gray
                self.cluster_colors[cluster_id] = '#BBBBBB'
            elif any(c[0] == cluster_id for c in large_clusters):
                # Large clusters: dark gray
                self.cluster_colors[cluster_id] = '#777777'
            else:
                # Valid clusters: use color palette
                self.cluster_colors[cluster_id] = self.COLORS[color_idx % len(self.COLORS)]
                color_idx += 1
        
        # ══════════════════════════════════════════════════════════════════
        # GRID-CELL LAYOUT
        # 고정 열 수 × 동적 행 수. 각 셀에 클러스터 1개.
        # 셀 상단에 클러스터 헤더, 셀 경계는 light-grey 점선.
        # ══════════════════════════════════════════════════════════════════
        cluster_positions = {}   # node_idx → (canvas_x, canvas_y)
        cell_info = []           # (col, row, cluster_id, members, local_pos, color)
        header_texts = []        # (text artist, id line, full name, cell left x) — fitted below

        GRID_COLS   = 4          # 고정 열 수 (클러스터가 많으면 행만 추가)
        CELL_W      = 1.0        # 셀 너비 (정규화 단위)
        CELL_H      = 1.0        # 셀 높이
        HEADER_FRAC = 0.28       # 셀 높이 중 헤더가 차지하는 비율 (2줄 텍스트용)
        PAD         = 0.05       # 셀 내부 padding (비율)

        if valid_clusters:
            valid_clusters_sorted = sorted(valid_clusters, key=lambda x: len(x[1]), reverse=True)
            # Store for click-to-detail navigation
            self._grid_valid_clusters = valid_clusters_sorted
            n_clusters  = len(valid_clusters_sorted)
            grid_cols   = min(GRID_COLS, n_clusters)
            self._grid_cols = grid_cols
            grid_rows   = ceil(n_clusters / grid_cols)

            for cluster_idx, (cluster_id, members) in enumerate(valid_clusters_sorted):
                col = cluster_idx % grid_cols
                row = cluster_idx // grid_cols

                # ── 셀 내부 노드 배치 (spring_layout → [0,1]²로 정규화) ──
                subgraph = G.subgraph(members)
                n = len(members)
                if n > 1:
                    k_val   = max(1.0, 3.0 / (n ** 0.3))
                    raw_pos = nx.spring_layout(subgraph, k=k_val, iterations=80, seed=42)
                    # 정규화: [PAD, 1-PAD] 범위로
                    xs = [p[0] for p in raw_pos.values()]
                    ys = [p[1] for p in raw_pos.values()]
                    xmin, xmax = min(xs), max(xs)
                    ymin, ymax = min(ys), max(ys)
                    xspan = xmax - xmin if xmax > xmin else 1.0
                    yspan = ymax - ymin if ymax > ymin else 1.0
                    node_area_h = CELL_H * (1.0 - HEADER_FRAC - 2 * PAD)
                    node_area_w = CELL_W * (1.0 - 2 * PAD)
                    local_pos = {}
                    for node, (px, py) in raw_pos.items():
                        nx_ = PAD + ((px - xmin) / xspan) * node_area_w
                        ny_ = PAD + ((py - ymin) / yspan) * node_area_h
                        local_pos[node] = (nx_, ny_)
                else:
                    cx = CELL_W * 0.5
                    cy = CELL_H * (HEADER_FRAC + (1.0 - HEADER_FRAC) * 0.5)
                    local_pos = {members[0]: (cx, cy)}

                color = self.cluster_colors.get(cluster_id, '#999999')
                cell_info.append((col, row, cluster_id, members, local_pos, color))

                # 캔버스 절대좌표로 변환
                origin_x = col * CELL_W
                origin_y = -(row + 1) * CELL_H   # matplotlib y축 위가 +이므로 반전
                for node, (lx, ly) in local_pos.items():
                    canvas_y = origin_y + CELL_H - HEADER_FRAC * CELL_H - ly
                    cluster_positions[node] = (origin_x + lx, canvas_y)

        # Skip small clusters, large clusters, and singletons from visualization
        # They are still in the data and can be exported, just not drawn
        
        self.node_positions = cluster_positions

        # ── 그리드 셀 경계선 (light grey 점선) + 헤더 배경 ──────────────
        for col, row, cluster_id, members, local_pos, color in cell_info:
            ox = col * CELL_W
            oy = -(row + 1) * CELL_H

            # 셀 테두리
            rect_x = [ox, ox + CELL_W, ox + CELL_W, ox, ox]
            rect_y = [oy, oy, oy + CELL_H, oy + CELL_H, oy]
            ax.plot(rect_x, rect_y, color='#cccccc', linewidth=0.8,
                    linestyle='--', zorder=0)

            # 헤더 배경 (셀 색상 연하게)
            header_h = CELL_H * HEADER_FRAC
            header_rect = matplotlib.patches.FancyBboxPatch(
                (ox + 0.005, oy + CELL_H - header_h + 0.005),
                CELL_W - 0.01, header_h - 0.01,
                boxstyle='round,pad=0.005',
                facecolor=color, alpha=0.18, edgecolor='none', zorder=1
            )
            ax.add_patch(header_rect)

            # 헤더 텍스트: 2줄 — 1행: ID+크기, 2행: 대표 term 이름
            desc_col = None
            for dcol in ['description', 'Description', 'Term', 'term', 'GO Term', 'KEGG Pathway']:
                if dcol in self.clustered_df.columns:
                    desc_col = dcol
                    break
            id_line = f"C{cluster_id:03d}  (n={len(members)})"
            name_line = ""
            header_fs = max(5, self.label_size - 1)
            if desc_col:
                for m in members:
                    if self.clustered_df.loc[m, 'is_representative']:
                        name_line = str(self.clustered_df.loc[m, desc_col])
                        break
            txt = ax.text(ox + CELL_W * 0.5,
                          oy + CELL_H - header_h * 0.5,
                          f"{id_line}\n{name_line}" if name_line else id_line,
                          fontsize=header_fs,
                          ha='center', va='center',
                          color='#222222', weight='bold',
                          clip_on=True, zorder=3,
                          linespacing=1.4)
            if name_line:
                header_texts.append((txt, id_line, name_line, ox))

        # ── Convex hull (옵션) ────────────────────────────────────────────
        if self.show_hulls:
            for col, row, cluster_id, members, local_pos, color in cell_info:
                if len(members) < 3:
                    continue
                pts = np.array([cluster_positions[m] for m in members
                                if m in cluster_positions])
                if len(pts) < 3:
                    continue
                try:
                    hull = ConvexHull(pts)
                    polygon = Polygon(pts[hull.vertices],
                                      alpha=0.15,
                                      facecolor=color,
                                      edgecolor=color,
                                      linewidth=1.5, zorder=1)
                    ax.add_patch(polygon)
                except Exception:
                    pass

        # ── 엣지 ─────────────────────────────────────────────────────────
        for edge in G.edges(data=True):
            n1, n2, data = edge
            if n1 in cluster_positions and n2 in cluster_positions:
                x1, y1 = cluster_positions[n1]
                x2, y2 = cluster_positions[n2]
                weight = data.get('weight', 0.5)
                ax.plot([x1, x2], [y1, y2], color='gray',
                        alpha=self.edge_alpha, linewidth=weight * 1.2, zorder=1)

        # ── 노드 ─────────────────────────────────────────────────────────
        for node in G.nodes():
            if node not in cluster_positions:
                continue
            x, y = cluster_positions[node]
            cluster_id = G.nodes[node]['cluster_id']
            is_rep     = G.nodes[node].get('is_representative', False)
            color      = self.cluster_colors.get(cluster_id, '#999999')

            if is_rep:
                size       = self.node_size * 1.4
                edge_color = '#222222'
                edge_width = 2.0
            else:
                size       = self.node_size * 0.5
                edge_color = color
                edge_width = 1.0

            ax.scatter(x, y, s=size, c=color,
                       edgecolors=edge_color, linewidths=edge_width,
                       zorder=4)

        # ── Qt 레전드 리스트 업데이트 ─────────────────────────────────────
        try:
            self.legend_list.clear()
        except Exception:
            pass

        # Valid clusters - show up to a reasonable number
        for cluster_id, members in valid_clusters:
            color = self.cluster_colors.get(cluster_id, '#444444')
            # Get representative term (full text for tooltip, truncated for label)
            rep_term = None
            for m in members:
                if self.clustered_df.loc[m, 'is_representative']:
                    desc_col = None
                    # Try multiple possible column names (case-insensitive)
                    for col in ['description', 'Description', 'Term', 'term', 'GO Term', 'KEGG Pathway']:
                        if col in self.clustered_df.columns:
                            desc_col = col
                            break
                    if desc_col:
                        rep_term = str(self.clustered_df.loc[m, desc_col])
                    break

            if rep_term:
                label = f"C{cluster_id:03d} ({len(members)}): {rep_term if len(rep_term) <= 80 else rep_term[:77] + '...'}"
            else:
                label = f"C{cluster_id:03d} ({len(members)})"

            try:
                item = QListWidgetItem(label)
                pix = QPixmap(14, 14)
                pix.fill(QColor(color))
                item.setIcon(QIcon(pix))
                item.setToolTip(rep_term if rep_term else label)
                self.legend_list.addItem(item)
            except Exception:
                pass

        # Add small/large/singleton summaries (count from full data, not drawn)
        # Calculate singleton count from the full clustered_df
        singleton_count = len([idx for idx, row in self.clustered_df.iterrows() 
                              if row['cluster_id'] == -1])
        
        if small_clusters:
            item = QListWidgetItem(f"Small (<{self.min_cluster_size}): {len(small_clusters)} (not shown)")
            pix = QPixmap(12, 12)
            pix.fill(QColor('#CCCCCC'))
            item.setIcon(QIcon(pix))
            self.legend_list.addItem(item)

        if large_clusters:
            item = QListWidgetItem(f"Large (>{self.max_cluster_size}): {len(large_clusters)} (not shown)")
            pix = QPixmap(12, 12)
            pix.fill(QColor('#777777'))
            item.setIcon(QIcon(pix))
            self.legend_list.addItem(item)

        if singleton_count > 0:
            item = QListWidgetItem(f"Singletons: {singleton_count} (not shown)")
            pix = QPixmap(12, 12)
            pix.fill(QColor('#999999'))
            item.setIcon(QIcon(pix))
            self.legend_list.addItem(item)

        # Set axis limits — 그리드 전체 영역에 맞게 설정
        if cell_info:
            n_c = min(GRID_COLS, len(cell_info))
            n_r = ceil(len(cell_info) / n_c)
            ax.set_xlim(-0.02, n_c * CELL_W + 0.02)
            ax.set_ylim(-n_r * CELL_H - 0.02, 0.02)
        elif cluster_positions:
            x_coords = [pos[0] for pos in cluster_positions.values()]
            y_coords = [pos[1] for pos in cluster_positions.values()]
            x_min, x_max = min(x_coords), max(x_coords)
            y_min, y_max = min(y_coords), max(y_coords)
            x_range = x_max - x_min
            y_range = y_max - y_min
            x_margin = x_range * 0.05 if x_range > 0 else 1
            y_margin = y_range * 0.05 if y_range > 0 else 1
            ax.set_xlim(x_min - x_margin, x_max + x_margin)
            ax.set_ylim(y_min - y_margin, y_max + y_margin)
        
        ax.set_aspect('equal')
        ax.axis('off')
        
        # Apply tight_layout to optimize the plot area (since legend is Qt widget,
        # we can use full figure space)
        try:
            self.figure.tight_layout()
        except Exception:
            pass

        # shorten each cluster name until it fits its cell (after the limits, aspect
        # and layout are final), so a long name does not run into the next cell
        if header_texts:
            try:
                renderer = self.figure.canvas.get_renderer()
                ax.apply_aspect()
                room = 0.94 * abs(ax.transData.transform((CELL_W, 0))[0]
                                  - ax.transData.transform((0, 0))[0])
                for txt, id_line, full, _ox in header_texts:
                    n = len(full)
                    while n > 8 and txt.get_window_extent(renderer).width > room:
                        n = int(n * 0.92)
                        txt.set_text(f"{id_line}\n{full[:n].rstrip()}…")
            except Exception:
                pass

        self.canvas.draw()
        
    def _on_network_hover(self, event):
        """Handle mouse hover over network graph"""
        if event.inaxes is None or self.node_positions is None:
            return
        mouse_x, mouse_y = event.xdata, event.ydata
        closest_node = None
        min_distance = float('inf')
        for node, (x, y) in self.node_positions.items():
            distance = sqrt((mouse_x - x)**2 + (mouse_y - y)**2)
            is_rep = self.clustered_df.loc[node, 'is_representative']
            threshold = 0.3 if is_rep else 0.15
            if distance < threshold and distance < min_distance:
                closest_node = node
                min_distance = distance
        if closest_node is not None:
            row = self.clustered_df.loc[closest_node]
            desc_col = None
            # Try multiple possible column names (case-insensitive)
            for col in ['description', 'Description', 'Term', 'term', 'GO Term', 'KEGG Pathway']:
                if col in row.index:
                    desc_col = col
                    break
            fdr_col = None
            for col in ['fdr', 'p.adjust', 'FDR', 'padj', 'qvalue']:
                if col in row.index:
                    fdr_col = col
                    break
            count_col = None
            for col in ['gene_count', 'Count', 'count', 'GeneRatio']:
                if col in row.index:
                    count_col = col
                    break
            tooltip_text = ""
            if desc_col:
                tooltip_text += f"{row[desc_col]}\\n"
            if fdr_col:
                tooltip_text += f"FDR: {row[fdr_col]:.2e}\\n"
            if count_col:
                tooltip_text += f"Count: {row[count_col]}\\n"
            tooltip_text += f"Cluster: {row['cluster_id']}"
            self.canvas.setToolTip(tooltip_text)
        else:
            self.canvas.setToolTip("")
            
    def _update_summary(self):
        """Update the summary statistics tab"""
        if self.clustered_df is None or self.clusters is None:
            return
        
        n_total = len(self.clustered_df)
        
        # Categorize clusters
        valid_clusters = []
        small_clusters = []
        large_clusters = []
        
        # Count singletons from clustered_df (cluster_id == -1)
        n_singletons = len(self.clustered_df[self.clustered_df['cluster_id'] == -1])
        
        for cluster_id, members in self.clusters.items():
            size = len(members)
            # Note: clusters dict already excludes singletons (filtered in utils)
            if size < self.min_cluster_size:
                small_clusters.append(cluster_id)
            elif size > self.max_cluster_size:
                large_clusters.append(cluster_id)
            else:
                valid_clusters.append(cluster_id)
        
        cluster_sizes = [len(self.clusters[c]) for c in valid_clusters]
        if cluster_sizes:
            avg_size = np.mean(cluster_sizes)
            max_size = max(cluster_sizes)
            min_size = min(cluster_sizes)
        else:
            avg_size = max_size = min_size = 0
        
        n_representatives = self.clustered_df['is_representative'].sum()
        
        summary_html = f"""
        <html>
        <head>
        <style>
            body {{ font-family: Arial; font-size: {BODY_HTML_PT}pt; }}
            h2 {{ color: #2c3e50; }}
            table {{ border-collapse: collapse; width: 100%; margin-top: 10px; }}
            th {{ background-color: #3498db; color: white; padding: 8px; text-align: left; }}
            td {{ padding: 8px; border-bottom: 1px solid #ddd; }}
            tr:nth-child(even) {{ background-color: #f2f2f2; }}
            .filter-info {{ background-color: #fff3cd; padding: 10px; margin: 10px 0; 
                           border-left: 4px solid #ffc107; }}
        </style>
        </head>
        <body>
        
        <h2>Clustering Summary</h2>
        <table>
            <tr><th>Metric</th><th>Value</th></tr>
            <tr><td><b>Total GO Terms</b></td><td>{n_total}</td></tr>
            <tr><td><b>Valid Clusters</b></td><td>{len(valid_clusters)} 
                ({self.min_cluster_size}–{self.max_cluster_size} terms)</td></tr>
            <tr><td><b>Small Clusters</b></td><td>{len(small_clusters)} 
                (<{self.min_cluster_size} terms)</td></tr>
            <tr><td><b>Large Clusters</b></td><td>{len(large_clusters)} 
                (>{self.max_cluster_size} terms)</td></tr>
            <tr><td><b>Singleton Terms</b></td><td>{n_singletons}</td></tr>
            <tr><td><b>Representative Terms</b></td><td>{n_representatives}</td></tr>
            <tr><td><b>Average Valid Cluster Size</b></td><td>{avg_size:.1f}</td></tr>
            <tr><td><b>Largest Valid Cluster</b></td><td>{max_size} terms</td></tr>
            <tr><td><b>Smallest Valid Cluster</b></td><td>{min_size} terms</td></tr>
        </table>
        
        <div class="filter-info">
            <b>ℹ️ Cluster Details:</b> All cluster information including IDs,
            sizes, and representative terms are shown in the <b>Cluster Dot Plot</b>
            (Visualization → Cluster Dot Plot). Use the Y-axis labels to identify each cluster.
        </div>
        
        </body></html>
        """
        
        self.summary_text.setHtml(summary_html)
        
    def _update_cluster_table(self):
        """Update the clustered terms table with zebra striping"""
        if self.clustered_df is None:
            return
        
        import logging
        logger = logging.getLogger(__name__)
        logger.info(f"_update_cluster_table: clustered_df has {len(self.clustered_df)} rows")
        logger.info(f"_update_cluster_table: cluster_id unique values: {self.clustered_df['cluster_id'].unique()[:10]}")
        logger.info(f"_update_cluster_table: has cluster_id column: {'cluster_id' in self.clustered_df.columns}")
        
        df = self.clustered_df.copy()
        
        # Move cluster_id to first column
        if 'cluster_id' in df.columns:
            cols = df.columns.tolist()
            cols.remove('cluster_id')
            cols = ['cluster_id'] + cols
            df = df[cols]
        
        fdr_col = None
        for col in ['fdr', 'p.adjust', 'FDR', 'padj', 'qvalue']:
            if col in df.columns:
                fdr_col = col
                break
        if fdr_col:
            # Sort by cluster_id (descending so -1 singletons are at bottom), then by FDR
            df = df.sort_values(['cluster_id', fdr_col], ascending=[False, True])
        else:
            df = df.sort_values('cluster_id', ascending=False)
        
        self.cluster_table.setRowCount(len(df))
        self.cluster_table.setColumnCount(len(df.columns))
        self.cluster_table.setHorizontalHeaderLabels(df.columns.tolist())
        
        # Group by cluster for alternating colors BY CLUSTER (not by row)
        current_cluster = None
        cluster_color_index = 0  # Track which color to use for current cluster
        
        for i, (idx, row) in enumerate(df.iterrows()):
            cluster_id_raw = row['cluster_id']
            
            # Convert cluster_id to readable format
            if cluster_id_raw == -1:
                cluster_id_display = 'Singleton'
            elif cluster_id_raw in self.clusters:
                cluster_size = len(self.clusters[cluster_id_raw])
                if cluster_size >= self.min_cluster_size:
                    cluster_id_display = f"{int(cluster_id_raw):03d}"
                else:
                    cluster_id_display = 'Small'
            else:
                cluster_id_display = f"{int(cluster_id_raw):03d}" if cluster_id_raw != -1 else str(cluster_id_raw)
            
            # Debug: log first few rows
            if i < 3:
                import logging
                logger = logging.getLogger(__name__)
                logger.info(f"Table row {i}: cluster_id_raw={cluster_id_raw}, cluster_id_display={cluster_id_display}, rep_term='{row.get('representative_term', 'N/A')}'")
            
            # When cluster changes, toggle the color
            if cluster_id_raw != current_cluster:
                current_cluster = cluster_id_raw
                cluster_color_index = 1 - cluster_color_index  # Toggle between 0 and 1
            
            # Zebra striping BY CLUSTER: white and light gray alternate per cluster
            if cluster_color_index == 0:
                bg_color = QColor(255, 255, 255)  # White
            else:
                bg_color = QColor(240, 240, 240)  # Light gray
            
            for j, col in enumerate(df.columns):
                value = row[col]
                
                # Special handling for cluster_id column
                if col == 'cluster_id':
                    text = cluster_id_display
                elif isinstance(value, float):
                    if value < 0.001:
                        text = f"{value:.2e}"
                    else:
                        text = f"{value:.4f}"
                else:
                    text = str(value)
                item = QTableWidgetItem(text)
                item.setBackground(QBrush(bg_color))
                self.cluster_table.setItem(i, j, item)
        
        self.cluster_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        
    def _update_representative_table(self):
        """Update the representative terms table with zebra striping"""
        if self.clustered_df is None:
            return
        df = self.clustered_df[self.clustered_df['is_representative'] == True].copy()
        fdr_col = None
        for col in ['p.adjust', 'FDR', 'padj', 'qvalue']:
            if col in df.columns:
                fdr_col = col
                break
        if fdr_col:
            df = df.sort_values(fdr_col)
        
        self.representative_table.setRowCount(len(df))
        self.representative_table.setColumnCount(len(df.columns))
        self.representative_table.setHorizontalHeaderLabels(df.columns.tolist())
        
        for i, (idx, row) in enumerate(df.iterrows()):
            # Simple zebra striping: white and light gray
            if i % 2 == 0:
                bg_color = QColor(255, 255, 255)  # White
            else:
                bg_color = QColor(240, 240, 240)  # Light gray
            
            for j, col in enumerate(df.columns):
                value = row[col]
                if isinstance(value, float):
                    if value < 0.001:
                        text = f"{value:.2e}"
                    else:
                        text = f"{value:.4f}"
                else:
                    text = str(value)
                item = QTableWidgetItem(text)
                item.setBackground(QBrush(bg_color))
                self.representative_table.setItem(i, j, item)
        
        self.representative_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        
    def _build_clean_result_df(self):
        """clustered_df → 반입/업스트림 호환 결과 표.

        - 내부 컬럼(_gene_set, is_representative, representative_term) 제거
        - cluster_id 를 문자열로: 유효 클러스터='001'(zero-pad), singleton='Singleton',
          너무 작은 것='Small', 미군집=''
        _apply_clustering(앱 반입)과 _export_clusters(파일 저장)가 공유한다.
        """
        result_df = self.clustered_df.copy()
        for col in ['_gene_set', 'is_representative', 'representative_term']:
            if col in result_df.columns:
                result_df = result_df.drop(columns=[col])
        if 'cluster_id' not in result_df.columns:
            result_df['cluster_id'] = ''
        if 'cluster_id' in result_df.columns and StandardColumns.CLUSTER_ID != 'cluster_id':
            result_df = result_df.rename(columns={'cluster_id': StandardColumns.CLUSTER_ID})
        result_df[StandardColumns.CLUSTER_ID] = result_df[StandardColumns.CLUSTER_ID].astype(object)
        for idx in result_df.index:
            raw = result_df.loc[idx, StandardColumns.CLUSTER_ID]
            if raw == -1:
                val = 'Singleton'
            elif self.clusters and raw in self.clusters:
                val = f"{int(raw):03d}"
            else:
                val = 'Small'
            result_df.loc[idx, StandardColumns.CLUSTER_ID] = val
        return result_df

    def _export_clusters(self):
        """클러스터드 GO 표를 Excel/Parquet 로 저장 (반입·업스트림 호환: cluster_id 컬럼 포함).

        저장 파일을 다시 임포트하면 cluster_id 가 있으므로 Cluster Dot Plot 이 바로 열린다.
        """
        if self.clustered_df is None or self.clustered_df.empty:
            QMessageBox.warning(self, "No Clustering Results", "Please run clustering first.")
            return
        file_path, selected = remembered_save_path(
            self, "Export Clustered GO Table", "clustered_go",
            "Excel (*.xlsx);;Parquet (*.parquet)")
        if not file_path:
            return
        try:
            result_df = self._build_clean_result_df()
            # gene_symbols 가 set 이면 '/'-join (parquet/excel 직렬화 가능하게)
            gs_col = StandardColumns.GENE_SYMBOLS
            if gs_col in result_df.columns:
                result_df[gs_col] = result_df[gs_col].apply(
                    lambda v: '/'.join(sorted(v)) if isinstance(v, (set, frozenset)) else v)
            low = file_path.lower()
            as_parquet = low.endswith('.parquet') or (
                'parquet' in (selected or '').lower() and not low.endswith('.xlsx'))
            if as_parquet:
                if not low.endswith('.parquet'):
                    file_path += '.parquet'
                result_df.to_parquet(file_path, index=False)
            else:
                if not low.endswith('.xlsx'):
                    file_path += '.xlsx'
                result_df.to_excel(file_path, index=False)
            QMessageBox.information(
                self, "Export Successful",
                f"Clustered GO table (with cluster_id) exported to:\n{file_path}\n\n"
                f"Re-importing this file opens the Cluster Dot Plot directly.")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export:\n{str(e)}")
    
    def _apply_clustering(self):
        """
        Apply clustering results to the dataset and emit to main GUI
        
        Creates a new DataFrame with cluster_id column added:
        - Valid clusters (size >= min): cluster ID as string ("0", "1", "2", ...)
        - Small clusters (1 < size < min): "Small"
        - Singletons (size == 1): "Singleton"
        - Unclustered (no clustering run): empty string ""
        """
        if self.clustered_df is None or self.clustered_df.empty:
            QMessageBox.warning(
                self,
                "No Clustering Results",
                "Please run clustering first before applying results."
            )
            return
        
        try:
            # cluster_id 를 '001'/'Singleton'/'Small' 문자열로, 내부 컬럼 제거한 결과 표
            result_df = self._build_clean_result_df()
            import logging
            logger = logging.getLogger(__name__)

            # Emit the result to main GUI
            logger.info(f"Emitting clustered data with {len(result_df)} rows")
            logger.info(f"Result columns: {result_df.columns.tolist()}")
            logger.info(f"Cluster_id sample values: {result_df[StandardColumns.CLUSTER_ID].value_counts().head()}")
            
            self.clustered_data_ready.emit(result_df)
            
            # Show confirmation
            # Distinguish cluster groups (distinct IDs) from member terms
            valid_ids = {c for c in result_df[StandardColumns.CLUSTER_ID]
                         if isinstance(c, str) and c.isdigit()}
            n_valid_groups = len(valid_ids)
            n_valid_terms = sum(1 for c in result_df[StandardColumns.CLUSTER_ID]
                                if isinstance(c, str) and c.isdigit())
            n_small = len(result_df[result_df[StandardColumns.CLUSTER_ID] == 'Small'])
            n_singleton = len(result_df[result_df[StandardColumns.CLUSTER_ID] == 'Singleton'])
            n_unclustered = len(result_df[result_df[StandardColumns.CLUSTER_ID] == ''])

            msg = "Clustering applied successfully!\n\n"
            msg += f"✓ Valid cluster groups: {n_valid_groups}  ({n_valid_terms} terms assigned)\n"
            if n_small > 0:
                msg += f"⚠ Small clusters: {n_small} terms\n"
            msg += f"○ Singletons: {n_singleton} terms\n"
            if n_unclustered > 0:
                msg += f"- Unclustered: {n_unclustered} terms\n"
            msg += f"\n📊 Total: {len(result_df)} terms"
            
            QMessageBox.information(self, "Apply Successful", msg)
            
            # Close the dialog
            self.accept()
            
        except Exception as e:
            import traceback
            QMessageBox.critical(
                self,
                "Apply Error",
                f"Failed to apply clustering results:\\n\\n{str(e)}\\n\\n{traceback.format_exc()}"
            )
