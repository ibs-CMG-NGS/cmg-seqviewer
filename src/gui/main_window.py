"""
Main Window for RNA-Seq Data Analysis Program

Excel 스타일의 메인 윈도우를 구현합니다.
"""

from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                            QSplitter, QTabWidget, QTableView,
                            QTextEdit, QMenuBar, QMenu, QToolBar, QStatusBar,
                            QLabel, QPushButton, QFileDialog, QMessageBox,
                            QProgressBar, QInputDialog, QLineEdit, QHeaderView,
                            QSizePolicy, QDialog, QToolButton, QFrame,
                            QDockWidget, QScrollArea)
from PyQt6.QtCore import (Qt, pyqtSignal, QThread, QSortFilterProxyModel, QTimer,
                         QObject, QEvent, QPoint)
from PyQt6.QtGui import (QAction, QIcon, QFont, QActionGroup, QPixmap, QShortcut,
                         QKeySequence, QGuiApplication, QCursor)
import logging
import os
from pathlib import Path
from typing import Optional, List, Dict
import pandas as pd

from core.fsm import FSM, State, Event
from core.logger import QtLogHandler, LogBuffer, get_audit_logger
from gui.filter_panel import FilterPanel
from gui.ui_theme import CAPTION_PT, PANEL_TITLE_PT, ACTIVITY_BAR_ICON_PX
from gui.dataset_tree_panel import DatasetTreePanel
from gui.visualization_dialog import VolcanoPlotWidget, VolcanoPlotDialog, HeatmapWidget, HeatmapDialog, PadjHistogramDialog, DotPlotDialog
from utils.figure_bundle_export import export_fig_atlas_bundle, FIG_ATLAS_PLOT_TYPES
from gui.pca_dialog import PCADialog
from gui.venn_dialog import VennDiagramDialog
from gui.venn_dialog_comparison import VennDiagramFromComparisonDialog
from gui.upset_plot_dialog import UpsetPlotDialog
from gui.help_dialog import HelpDialog
from gui.pandas_table_model import DataFrameTableModel
from models.data_models import FilterMode, DatasetType
from presenters.main_presenter import MainPresenter
from utils.export_paths import remembered_save_path

try:
    from version import __version__ as APP_VERSION
except ImportError:  # package-relative import (src.gui.main_window)
    from ..version import __version__ as APP_VERSION

#: every table format load_any_dataset reads; the open dialogs and drag-and-drop share it
DATA_FILE_SUFFIXES = ('.xlsx', '.xls', '.xlsm', '.csv', '.tsv', '.txt', '.parquet')
DATA_FILE_FILTER = (f"Data Files ({' '.join('*' + s for s in DATA_FILE_SUFFIXES)});;"
                    "Excel Files (*.xlsx *.xls *.xlsm);;CSV / TSV Files (*.csv *.tsv *.txt);;"
                    "Parquet Files (*.parquet);;All Files (*)")


def _is_wsl() -> bool:
    """WSL/WSLg 환경인지 감지한다."""
    try:
        import platform
        return ('microsoft' in platform.uname().release.lower()
                or bool(os.environ.get('WSL_DISTRO_NAME')))
    except Exception:
        return False


class _CursorMenuAnchorFilter(QObject):
    """Linux/WSLg에서 top-level QMenu 팝업을 커서 위치 기준으로 재배치한다.

    혼합 DPI(120%/100%) 환경에서 Qt의 mapToGlobal()/window.pos()가 전역
    좌표를 제대로 주지 않아 팝업이 창 왼쪽 위에 뜨는 경우가 있다. 커서
    위치는 이러한 환경에서도 올바른 전역 좌표이므로, 메뉴바 클릭 지점
    아래에 팝업을 배치한다.
    """

    def __init__(self, menubar):
        super().__init__(menubar)
        self._menubar = menubar
        self._actions = {a.menu(): a for a in menubar.actions() if a.menu() is not None}
        self._logged = False
        self._logger = logging.getLogger(__name__)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show and obj in self._actions:
            try:
                # WSLg에서는 mapToGlobal()/window.pos()가 전역 좌표를
                # 제대로 주지 않아 팝업이 창 왼쪽 위에 뜬다. 마우스 커서
                # 위치는 WSLg에서도 올바른 전역 좌표이므로, 메뉴바 클릭
                # 지점(커서) 아래에 팝업을 배치한다.
                pos = QCursor.pos() + QPoint(0, 4)
                screen = QGuiApplication.screenAt(QCursor.pos()) or obj.screen()
                if screen is not None:
                    avail = screen.availableGeometry()
                    hint = obj.sizeHint()
                    pos.setX(max(avail.left(), min(pos.x(), avail.right() - hint.width())))
                    pos.setY(max(avail.top(), min(pos.y(), avail.bottom() - hint.height())))
                obj.move(pos)
                # Qt가 Show 직후 자체 위치를 다시 적용할 수 있어 한 틱 뒤 재적용.
                QTimer.singleShot(0, lambda p=pos, m=obj: m.move(p))
                if not self._logged:
                    self._logged = True
                    self._logger.info(
                        f"menu anchor: cursor=({QCursor.pos().x()},{QCursor.pos().y()}) "
                        f"-> popup=({pos.x()},{pos.y()})")
            except Exception:
                pass
        return False


# 저장된 패널 폭(QSplitter 상태) 키. v2: Filter 패널이 좁아져(최소 360px → 약 280px)
# 예전에 저장된 넓은 폭 대신 새 기본 폭이 한 번 적용되도록 키를 바꿨다.
_SPLITTER_KEY = "mainSplitterV2"


class MainWindow(QMainWindow):
    """
    메인 윈도우 (Parent Window)
    
    Excel과 유사한 구조를 가진 GUI를 제공합니다.
    - 좌측: 필터 패널 및 유전자 입력
    - 우측: 데이터 뷰 (탭 형태)
    - 하단: 로그 터미널
    """
    
    def __init__(self):
        super().__init__()
        
        self.logger = logging.getLogger(__name__)
        self.audit_logger = get_audit_logger()
        
        # QSettings 초기화 (UI 설정 저장/복원용)
        from PyQt6.QtCore import QSettings
        self.settings = QSettings("RNASeqDataView", "MainWindow")
        
        # Presenter 초기화 (MVP 패턴)
        self.presenter = MainPresenter(self)
        
        # Presenter 시그널 연결
        self.presenter.filter_completed.connect(self._on_filter_completed)
        self.presenter.error_occurred.connect(self._on_presenter_error)
        self.presenter.progress_updated.connect(self._on_progress_updated)
        # DE 데이터셋 로드/등록 시 enrichment 메뉴 활성 갱신 (P2-1)
        self.presenter.dataset_loaded.connect(self._update_enrichment_action)
        
        # 설정 값
        self.column_display_level = "basic"  # "basic", "de", "full" - 기본값: basic
        self.decimal_precision = 3
        
        # 각 탭의 원본 데이터 저장 (탭 인덱스 -> (DataFrame, Dataset))
        self.tab_data: Dict[int, dict] = {}
        
        # 최근 파일 히스토리 (최대 10개)
        self.recent_files = []
        self.max_recent_files = 10
        self._load_recent_files()

        # 최근 프로젝트 히스토리
        self.recent_projects: list = []
        self._load_recent_projects()

        # 현재 열려 있는 프로젝트 파일 경로 (연 적/저장한 적 없으면 None).
        # 상용 프로그램과 동일하게: Save 는 이 경로가 있으면 대화상자 없이 바로 덮어쓰고,
        # 없으면(새 세션) Save As 와 동일하게 대화상자를 띄운다. 창 제목에도 반영한다.
        self._current_project_path: Optional[str] = None
        
        # Database Manager 초기화
        from utils.database_manager import DatabaseManager
        self.db_manager = DatabaseManager()
        
        # FSM 상태 변경 리스너 등록
        self.presenter.fsm.add_state_change_listener(self._on_state_changed)
        
        # GUI 초기화
        self._init_ui()
        self._create_menu_bar()
        # self._create_tool_bar()  # 툴바 제거 (세로 공간 절약)
        self._create_status_bar()
        
        # UI 설정 복원
        self._restore_ui_settings()
        
        # 로그 핸들러 연결
        self._setup_logging()
        
        # 메뉴는 항상 활성화 상태 유지
        
        self.logger.info("Main window initialized")
        self.audit_logger.log_action("Application Started")
    
    def showEvent(self, event):
        """창이 표시될 때 screenChanged 시그널을 연결한다 (혼합 DPI 대응)."""
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not getattr(self, '_screen_signal_connected', False):
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_signal_connected = True

    def _on_screen_changed(self, screen):
        """모니터 이동 후 메뉴바 geometry/repaint를 갱신해 팝업 좌표가 stale해지지 않게 한다."""
        try:
            for menu in self.menuBar().findChildren(QMenu):
                menu.close()
            self.menuBar().updateGeometry()
            self.menuBar().repaint()
            self.update()
        except Exception:
            pass

    def _update_window_title(self):
        """창 제목을 갱신한다. 프로젝트를 연/저장한 적이 있으면 파일명을 덧붙인다."""
        if self._current_project_path:
            from pathlib import Path as _Path
            self.setWindowTitle(f"CMG-SeqViewer - {_Path(self._current_project_path).name}")
        else:
            self.setWindowTitle("CMG-SeqViewer")

    def _set_current_project_path(self, path: Optional[str]):
        """현재 프로젝트 경로를 기억(다음 Save 의 대상)하고 창 제목을 갱신한다."""
        self._current_project_path = path
        self._update_window_title()

    def _init_ui(self):
        """UI 구성 요소 초기화"""
        self.setWindowTitle("CMG-SeqViewer")
        self.setGeometry(100, 100, 1400, 900)
        self.setMinimumSize(1280, 720)  # 최소 창 크기 설정
        
        # Window Icon 설정
        self._set_window_icon()
        
        # 중앙 위젯
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 메인 레이아웃
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)

        # ── 3-way horizontal splitter ──────────────────────────────────
        # [트리 패널] | [기능 패널] | [데이터 탭]
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)  # 드래그로 완전 접힘 방지

        # ── 패널 0: Dataset Tree ───────────────────────────────────────
        tree_container = QWidget()
        tree_container.setMinimumWidth(140)
        tree_container.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        tree_container_layout = QVBoxLayout(tree_container)
        tree_container_layout.setContentsMargins(0, 0, 0, 0)
        tree_container_layout.setSpacing(0)

        # 트리 헤더 (제목)
        tree_header = QWidget()
        tree_header.setStyleSheet("background:#f5f5f5; border-bottom:1px solid #ddd;")
        tree_header_layout = QHBoxLayout(tree_header)
        tree_header_layout.setContentsMargins(6, 3, 3, 3)
        tree_title = QLabel("Datasets")
        tree_title.setStyleSheet(f"font-weight:bold; font-size:{PANEL_TITLE_PT}pt;")
        tree_header_layout.addWidget(tree_title)
        tree_container_layout.addWidget(tree_header)

        self.dataset_manager = DatasetTreePanel()
        self.dataset_manager.dataset_selected.connect(self._on_dataset_selected)
        self.dataset_manager.add_requested.connect(self._on_add_dataset)
        self.dataset_manager.dataset_removed.connect(self._on_dataset_removed)
        self.dataset_manager.rename_requested.connect(self._on_dataset_renamed)
        self.dataset_manager.sheet_rename_requested.connect(self._on_sheet_renamed)
        self.dataset_manager.file_dropped.connect(self._on_file_dropped)
        # 트리의 ⇄ Compare… 버튼 / 오른쪽 클릭 'Compare selected…' — 2개 이상 골랐으면 그것을,
        # 아니면 현재 데이터셋을 미리 체크한다
        self.dataset_manager.compare_requested.connect(
            lambda names: self._on_compare_datasets(
                preselect=list(names) if len(names) >= 2 else None))
        self.dataset_manager.sheet_selected.connect(self._on_tree_sheet_selected)
        self.dataset_manager.dataset_added.connect(self._on_dataset_tree_root_added)
        tree_container_layout.addWidget(self.dataset_manager)
        self.tree_container = tree_container
        self.main_splitter.addWidget(tree_container)

        # ── 패널 1: 기능 패널 (현재 시트 필터) ─────────────────────────
        func_container = QWidget()
        func_container.setMinimumWidth(200)
        func_container.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        func_container_layout = QVBoxLayout(func_container)
        func_container_layout.setContentsMargins(0, 0, 0, 0)
        func_container_layout.setSpacing(0)

        # 기능 패널 헤더 (제목)
        func_header = QWidget()
        func_header.setStyleSheet("background:#f5f5f5; border-bottom:1px solid #ddd;")
        func_header_layout = QHBoxLayout(func_header)
        func_header_layout.setContentsMargins(6, 3, 3, 3)
        func_title = QLabel("Filter")
        func_title.setStyleSheet(f"font-weight:bold; font-size:{PANEL_TITLE_PT}pt;")
        func_header_layout.addWidget(func_title)
        func_container_layout.addWidget(func_header)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 4, 0, 0)
        left_layout.setSpacing(5)

        self.filter_panel = FilterPanel()
        self.filter_panel.filter_requested.connect(self._on_filter_requested)
        self.filter_panel.analysis_requested.connect(self._on_analysis_requested)
        left_layout.addWidget(self.filter_panel)

        # Apply Filter 버튼은 FilterPanel의 각 탭 안에 있다. Compare는 데이터셋 간 작업이라
        # Datasets 트리 상단(⇄ Compare…)에, RNA+ATAC 통합은 Analysis 메뉴의 대화상자로 옮겼다.

        func_container_layout.addWidget(left_widget)
        self.func_container = func_container
        self.main_splitter.addWidget(func_container)

        # ── 패널 2: 데이터 탭 ─────────────────────────────────────────
        self.data_tabs = QTabWidget()
        self.data_tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.data_tabs.setTabsClosable(True)
        self.data_tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self.data_tabs.currentChanged.connect(self._on_tab_changed)
        self.data_tabs.setAcceptDrops(True)
        self.data_tabs.dragEnterEvent = self._data_tabs_drag_enter
        self.data_tabs.dropEvent = self._data_tabs_drop

        # 컴팩트 키워드 검색: 탭 바 우측 돋보기 + Ctrl+F 로 아래 검색 바 토글
        self._build_search_bar()
        data_container = QWidget()
        dc = QVBoxLayout(data_container)
        dc.setContentsMargins(0, 0, 0, 0)
        dc.setSpacing(0)
        dc.addWidget(self._search_bar)   # 숨김 상태로 시작, 토글 시 탭 위에 펼쳐짐
        dc.addWidget(self.data_tabs)
        self.main_splitter.addWidget(data_container)

        # splitter 스트레치 / collapsible 설정
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setStretchFactor(2, 1)
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, False)
        self.main_splitter.setCollapsible(2, False)

        # ── Plot Settings Dock (우측) ─────────────────────────────────
        self.plot_settings_dock = QDockWidget("Plot Settings", self)
        self.plot_settings_dock.setObjectName("PlotSettingsDock")
        self.plot_settings_dock.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.plot_settings_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QDockWidget.DockWidgetFeature.DockWidgetFloatable |
            QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.plot_settings_dock.setMinimumWidth(300)
        # 빈 placeholder 위젯으로 초기화
        _dock_placeholder = QLabel("No plot settings")
        _dock_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _dock_placeholder.setStyleSheet(f"color: grey; font-size: {CAPTION_PT}pt;")
        self.plot_settings_dock.setWidget(_dock_placeholder)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.plot_settings_dock)
        self.plot_settings_dock.hide()
        self._current_settings_widget: QWidget | None = None  # 현재 도크에 들어있는 설정 패널

        # 패널 크기 저장용 (숨기기/복원)
        self._tree_panel_width: int = 200
        self._func_panel_width: int = 280
        self._split_view_active: bool = False

        # 초기 상태: 트리 숨김, 필터 표시
        self.tree_container.setVisible(False)
        self.main_splitter.setSizes([0, 280, 920])

        # 초기 탭 생성
        self._create_data_tab("Whole Dataset")

        # Activity Bar + Main Splitter 래이아웃
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._build_activity_bar())
        content_layout.addWidget(self.main_splitter)
        main_layout.addWidget(content_widget, stretch=100)
        
        # 하단: 로그 터미널 (폰트 8pt 기준 5줄 표시)
        self.log_terminal = QTextEdit()
        self.log_terminal.setReadOnly(True)
        self.log_terminal.setMinimumHeight(90)   # 5줄 최소 높이
        self.log_terminal.setMaximumHeight(110)  # 5줄 최대 높이
        self.log_terminal.setSizePolicy(
            QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        )
        self.log_terminal.setFont(QFont("Consolas", 9))  # 폰트 크기 9pt
        self.log_terminal.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #3e3e3e;
            }
        """)
        main_layout.addWidget(self.log_terminal)
        
        # 로그 버퍼
        self.log_buffer = LogBuffer()
    
    def _create_menu_bar(self):
        """메뉴바 생성"""
        menubar = self.menuBar()

        # NOTE: QMenuBar/QMenu에 부분 스타일시트를 적용하면 Windows에서 메뉴 팝업이
        # 닫힌 뒤 이전 팝업 프레임이 남는(ghost menu) 렌더링 문제가 재현된다.
        # 폰트만 조정하고 배경/테두리/패딩은 플랫폼 기본 스타일에 맡긴다.
        menu_font = menubar.font()
        menu_font.setPointSize(10)
        menubar.setFont(menu_font)
        
        # File 메뉴
        file_menu = menubar.addMenu("&File")
        
        self.open_action = QAction("&Open Dataset...", self)
        self.open_action.setShortcut("Ctrl+O")
        self.open_action.triggered.connect(self._on_open_dataset)
        file_menu.addAction(self.open_action)
        
        self.open_genes_action = QAction("Open Gene List...", self)
        self.open_genes_action.triggered.connect(self._on_open_gene_list)
        file_menu.addAction(self.open_genes_action)
        
        # GO/KEGG 결과 로딩
        self.open_go_kegg_action = QAction("Open GO/KEGG Results...", self)
        self.open_go_kegg_action.setShortcut("Ctrl+G")
        self.open_go_kegg_action.triggered.connect(self._on_open_go_kegg_results)
        file_menu.addAction(self.open_go_kegg_action)

        self.open_atac_action = QAction("Open ATAC-seq Dataset...", self)
        self.open_atac_action.setShortcut("Ctrl+A")
        self.open_atac_action.triggered.connect(self._on_open_atac_dataset)
        file_menu.addAction(self.open_atac_action)

        self.open_motif_action = QAction("Open TF Motif Results...", self)
        self.open_motif_action.triggered.connect(self._on_open_motif_results)
        file_menu.addAction(self.open_motif_action)

        self.open_footprint_action = QAction("Open TF Footprint Results...", self)
        self.open_footprint_action.triggered.connect(self._on_open_footprint_results)
        file_menu.addAction(self.open_footprint_action)

        self.open_chromvar_action = QAction("Open chromVAR Results...", self)
        self.open_chromvar_action.triggered.connect(self._on_open_chromvar_results)
        file_menu.addAction(self.open_chromvar_action)

        file_menu.addSeparator()
        
        # Database 서브메뉴
        database_menu = file_menu.addMenu("📚 Database")
        
        self.db_browser_action = QAction("Browse Pre-loaded Datasets...", self)
        self.db_browser_action.setShortcut("Ctrl+B")
        self.db_browser_action.triggered.connect(self._on_open_database_browser)
        database_menu.addAction(self.db_browser_action)
        
        self.db_import_action = QAction("Import Current Dataset to Database...", self)
        self.db_import_action.setShortcut("Ctrl+I")
        self.db_import_action.triggered.connect(self._on_import_to_database)
        database_menu.addAction(self.db_import_action)
        
        file_menu.addSeparator()

        # 프로젝트 저장/불러오기
        # "Save Project"는 이미 연/저장한 프로젝트가 있으면 대화상자 없이 그 경로에 바로
        # 덮어쓴다(상용 프로그램의 Save와 동일) — 새 경로로/다른 이름으로 저장하려면
        # "Save Project As...".
        self.save_project_action = QAction("Save Project", self)
        self.save_project_action.setShortcut("Ctrl+Shift+S")
        self.save_project_action.triggered.connect(self._on_save_project)
        file_menu.addAction(self.save_project_action)

        self.save_project_as_action = QAction("Save Project As...", self)
        self.save_project_as_action.setShortcut("Ctrl+Alt+S")
        self.save_project_as_action.triggered.connect(self._on_save_project_as)
        file_menu.addAction(self.save_project_as_action)

        self.open_project_action = QAction("Open Project...", self)
        self.open_project_action.setShortcut("Ctrl+Shift+O")
        self.open_project_action.triggered.connect(self._on_open_project)
        file_menu.addAction(self.open_project_action)

        file_menu.addSeparator()

        # 최근 파일 메뉴
        self.recent_menu = file_menu.addMenu("Recent Files")
        self._update_recent_files_menu()

        # 최근 프로젝트 메뉴
        self.recent_projects_menu = file_menu.addMenu("Recent Projects")
        self._update_recent_projects_menu()

        file_menu.addSeparator()
        
        self.export_action = QAction("&Export Current Tab...", self)
        self.export_action.setShortcut("Ctrl+E")
        self.export_action.triggered.connect(self._on_export_data)
        # 항상 활성화
        file_menu.addAction(self.export_action)

        self.export_bundle_action = QAction("Export Figure Bundle...", self)
        self.export_bundle_action.triggered.connect(self._on_export_figure_bundle)
        file_menu.addAction(self.export_bundle_action)

        self.export_multi_omics_action = QAction("Export Multi-Omics Results (Excel)...", self)
        self.export_multi_omics_action.triggered.connect(self._on_export_multi_omics)
        file_menu.addAction(self.export_multi_omics_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("E&xit", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # Analysis 메뉴
        analysis_menu = menubar.addMenu("&Analysis")
        
        self.filter_action = QAction("Apply &Filter", self)
        # Ctrl+F 는 시트 내 검색(Find)에 양보. Apply Filter 는 Ctrl+Shift+F 로 이동.
        # (예전 Ctrl+F 중복 바인딩은 ambiguous shortcut 이 되어 검색 바가 안 열렸다.)
        self.filter_action.setShortcut("Ctrl+Shift+F")
        self.filter_action.triggered.connect(self._on_filter_requested)
        # 항상 활성화
        analysis_menu.addAction(self.filter_action)
        
        self.fisher_action = QAction("Fisher's Exact Test", self)
        self.fisher_action.triggered.connect(lambda: self._on_analysis_requested("fisher"))
        # 항상 활성화
        analysis_menu.addAction(self.fisher_action)
        
        self.gsea_action = QAction("GSEA Lite", self)
        self.gsea_action.triggered.connect(lambda: self._on_analysis_requested("gsea"))
        # 항상 활성화
        analysis_menu.addAction(self.gsea_action)
        
        # GO/KEGG Enrichment Analysis (plan §10-2 — GSEA Lite 직후)
        self.enrichment_action = QAction("🧬 GO/KEGG Enrichment Analysis...", self)
        self.enrichment_action.triggered.connect(self._on_enrichment_analysis)
        # DE 데이터셋 로드 시 활성 (P2-1)
        self.enrichment_action.setEnabled(False)
        analysis_menu.addAction(self.enrichment_action)
        
        analysis_menu.addSeparator()
        
        self.compare_action = QAction("Compare Datasets...", self)
        # triggered(bool checked) 인자가 preselect 로 들어가지 않도록 람다로 감싼다
        self.compare_action.triggered.connect(lambda _checked=False: self._on_compare_datasets())
        # 항상 활성화
        analysis_menu.addAction(self.compare_action)

        # 실험 간 meta 분석 — Compare(단순 병합)와 분리된 별도 경로 (roadmap §2.5)
        self.meta_analysis_action = QAction("🧮 Meta-analysis (across experiments)...", self)
        self.meta_analysis_action.setToolTip(
            "여러 실험의 DE 또는 GO/KEGG 결과를 유전자/term 단위로 결합합니다 "
            "(Fisher/Stouffer/random-effects).")
        self.meta_analysis_action.triggered.connect(self._on_meta_analysis)
        analysis_menu.addAction(self.meta_analysis_action)

        # 결과 연결 (roadmap P5): meta 결과 × 실험 안 결과(time-series/module) × DE
        self.link_results_action = QAction("🔗 Link Results (across × within experiments)...", self)
        self.link_results_action.setToolTip(
            "Meta-analysis 결과와 Multi-Group(LRT/time-series padj, module), DE 결과를 "
            "유전자 기준 한 표로 잇고 조건식으로 유전자를 고릅니다.")
        self.link_results_action.triggered.connect(self._on_link_results)
        analysis_menu.addAction(self.link_results_action)

        # 컬럼 부분선택 → 자식 시트 (비파괴적)
        self.column_subset_action = QAction("🧾 Select Columns → Subset Sheet...", self)
        self.column_subset_action.setToolTip(
            "현재 데이터셋에서 남길 컬럼만 골라 새 자식 시트를 만듭니다(원본 보존).")
        self.column_subset_action.triggered.connect(self._on_column_subset)
        analysis_menu.addAction(self.column_subset_action)

        analysis_menu.addSeparator()

        # GO/KEGG 분석 메뉴 (서브메뉴 없이 직접 추가)
        self.cluster_go_action = QAction("🧬 Cluster GO Terms...", self)
        self.cluster_go_action.triggered.connect(self._on_cluster_go_terms)
        analysis_menu.addAction(self.cluster_go_action)
        
        self.filter_go_action = QAction("🧬 Filter GO/KEGG Results...", self)
        self.filter_go_action.triggered.connect(self._on_filter_go_results)
        analysis_menu.addAction(self.filter_go_action)

        analysis_menu.addSeparator()

        # Multi-Omics 통합 분석
        self.integrate_action = QAction("🔗 Integrate RNA + ATAC...", self)
        self.integrate_action.triggered.connect(lambda _checked=False: self._on_integrate_rna_atac())
        analysis_menu.addAction(self.integrate_action)

        self.tf_integration_action = QAction("🧬 TF Activity × Expression...", self)
        self.tf_integration_action.setToolTip(
            "Which transcription factors may drive the change? TF activity from ATAC-seq next to "
            "the expression of the TF.")
        self.tf_integration_action.triggered.connect(lambda _checked=False: self._on_tf_integration())
        analysis_menu.addAction(self.tf_integration_action)

        # View 메뉴
        view_menu = menubar.addMenu("&View")

        # ── Panels 서브메뉴 ──────────────────────────────────────────
        panels_menu = view_menu.addMenu("Panels")

        self._menu_datasets_action = QAction("Datasets", self, checkable=True)
        self._menu_datasets_action.setChecked(False)
        self._menu_datasets_action.setShortcut("Ctrl+1")
        self._menu_datasets_action.triggered.connect(self._on_menu_datasets_toggled)
        panels_menu.addAction(self._menu_datasets_action)

        self._menu_filter_action = QAction("Filter", self, checkable=True)
        self._menu_filter_action.setChecked(True)
        self._menu_filter_action.setShortcut("Ctrl+2")
        self._menu_filter_action.triggered.connect(self._on_menu_filter_toggled)
        panels_menu.addAction(self._menu_filter_action)

        panels_menu.addSeparator()

        self._menu_split_action = QAction("Split View", self, checkable=True)
        self._menu_split_action.setChecked(False)
        self._menu_split_action.setShortcut("Ctrl+\\")
        self._menu_split_action.triggered.connect(self._on_menu_split_toggled)
        panels_menu.addAction(self._menu_split_action)

        view_menu.addSeparator()

        # 컬럼 표시 레벨 서브메뉴
        column_level_menu = view_menu.addMenu("📊 Column Display Level")
        
        self.column_level_group = QActionGroup(self)
        self.column_level_group.setExclusive(True)
        
        basic_action = QAction("Basic", self, checkable=True)
        basic_action.setData("basic")
        basic_action.setChecked(True)  # 기본값: Basic
        basic_action.triggered.connect(lambda: self._on_column_level_changed("basic"))
        self.column_level_group.addAction(basic_action)
        column_level_menu.addAction(basic_action)

        de_action = QAction("Stat", self, checkable=True)
        de_action.setData("de")
        de_action.triggered.connect(lambda: self._on_column_level_changed("de"))
        self.column_level_group.addAction(de_action)
        column_level_menu.addAction(de_action)

        full_action = QAction("Full", self, checkable=True)
        full_action.setData("full")
        full_action.triggered.connect(lambda: self._on_column_level_changed("full"))
        self.column_level_group.addAction(full_action)
        column_level_menu.addAction(full_action)
        
        view_menu.addSeparator()
        
        # 유효숫자 설정
        precision_menu = view_menu.addMenu("🔢 Decimal Precision")
        
        self.precision_group = QActionGroup(self)
        self.precision_group.setExclusive(True)
        
        for precision in [2, 3, 4, 5, 6]:
            action = QAction(f"{precision} decimal places", self, checkable=True)
            action.setData(precision)
            action.triggered.connect(lambda checked, p=precision: self._on_precision_changed(p))
            if precision == 3:  # 기본값
                action.setChecked(True)
            self.precision_group.addAction(action)
            precision_menu.addAction(action)
        
        view_menu.addSeparator()
        
        clear_log_action = QAction("Clear Log", self)
        clear_log_action.triggered.connect(self._on_clear_log)
        view_menu.addAction(clear_log_action)

        view_menu.addSeparator()
        igv_settings_action = QAction("🔬 IGV Settings...", self)
        igv_settings_action.triggered.connect(self._on_igv_settings)
        view_menu.addAction(igv_settings_action)

        # Visualization 메뉴
        viz_menu = menubar.addMenu("&Visualization")
        
        self.volcano_action = QAction("📊 Volcano Plot", self)
        self.volcano_action.setShortcut("Ctrl+V")
        self.volcano_action.triggered.connect(lambda: self._on_visualization_requested("volcano"))
        # 항상 활성화
        viz_menu.addAction(self.volcano_action)
        
        self.histogram_action = QAction("📈 P-adj Histogram", self)
        self.histogram_action.triggered.connect(lambda: self._on_visualization_requested("histogram"))
        # 항상 활성화
        viz_menu.addAction(self.histogram_action)
        
        self.heatmap_action = QAction("🔥 Heatmap", self)
        self.heatmap_action.triggered.connect(lambda: self._on_visualization_requested("heatmap"))
        # 항상 활성화
        viz_menu.addAction(self.heatmap_action)

        # Multi-Group Heatmap — 그림을 만드는 기능이라 Visualization에 둔다
        # (Analysis = 새 시트를 만드는 기능). 3+ 그룹 발현 clustermap.
        self.multi_heatmap_action = QAction("🌡️ Multi-Group Heatmap...", self)
        self.multi_heatmap_action.triggered.connect(self._on_multi_group_heatmap)
        viz_menu.addAction(self.multi_heatmap_action)
        
        self.pca_action = QAction("🔵 PCA Plot", self)
        self.pca_action.setShortcut("Ctrl+P")
        self.pca_action.triggered.connect(lambda: self._on_visualization_requested("pca"))
        viz_menu.addAction(self.pca_action)

        self.expr_bar_action = QAction("📊 Gene Expression Bar+Scatter (Grouped)", self)
        self.expr_bar_action.triggered.connect(self._on_gene_expression_bar)
        viz_menu.addAction(self.expr_bar_action)

        # Single-cell RNA-seq 전용 서브메뉴
        single_cell_menu = viz_menu.addMenu("🧬 Single-cell RNA-seq")

        self.composition_action = QAction("🧫 Cell-Type Composition", self)
        self.composition_action.setToolTip(
            "Visualize propeller/limma cell-type proportion changes "
            "(PropRatio or condition mean proportions).")
        self.composition_action.triggered.connect(self._on_composition_plot)
        single_cell_menu.addAction(self.composition_action)

        self.expression_summary_action = QAction("🧬 Gene × Cell-Type Expression", self)
        self.expression_summary_action.setToolTip(
            "Explore gene × cell-type expression summaries (HypoMap-style "
            "mean/pct matrices).")
        self.expression_summary_action.triggered.connect(self._on_expression_summary)
        single_cell_menu.addAction(self.expression_summary_action)

        self.expression_distribution_action = QAction(
            "🎻 Gene Expression Distribution", self)
        self.expression_distribution_action.setToolTip(
            "Visualize per-sample expression distributions (violin/box) "
            "across cell types.")
        self.expression_distribution_action.triggered.connect(
            self._on_expression_distribution)
        single_cell_menu.addAction(self.expression_distribution_action)

        viz_menu.addSeparator()

        # GO/KEGG 시각화 서브메뉴
        go_menu = viz_menu.addMenu("🧬 GO/KEGG Enrichment")

        self.go_dotplot_action = QAction("⚫ Dot Plot", self)
        self.go_dotplot_action.triggered.connect(lambda: self._on_go_visualization("dotplot"))
        go_menu.addAction(self.go_dotplot_action)

        self.go_barplot_action = QAction("📊 Bar Chart", self)
        self.go_barplot_action.triggered.connect(lambda: self._on_go_visualization("barplot"))
        go_menu.addAction(self.go_barplot_action)

        self.go_network_action = QAction("🔵 Cluster Dot Plot", self)
        self.go_network_action.triggered.connect(lambda: self._on_go_visualization("network"))
        go_menu.addAction(self.go_network_action)

        # ATAC-seq 전용 시각화 서브메뉴 (각 항목은 ATAC/모티프 등 탭 활성 시에만 활성화)
        atac_menu = viz_menu.addMenu("🔓 ATAC-seq")

        self.genomic_dist_action = QAction("🧬 Genomic Distribution Plot", self)
        self.genomic_dist_action.triggered.connect(lambda: self._on_atac_visualization("genomic_distribution"))
        self.genomic_dist_action.setEnabled(False)
        atac_menu.addAction(self.genomic_dist_action)

        self.tss_distance_action = QAction("📏 TSS Distance Plot", self)
        self.tss_distance_action.triggered.connect(lambda: self._on_atac_visualization("tss_distance"))
        self.tss_distance_action.setEnabled(False)
        atac_menu.addAction(self.tss_distance_action)

        self.ma_plot_action = QAction("📈 MA Plot", self)
        self.ma_plot_action.triggered.connect(lambda: self._on_atac_visualization("ma_plot"))
        self.ma_plot_action.setEnabled(False)
        atac_menu.addAction(self.ma_plot_action)

        self.motif_enrichment_action = QAction("🔡 TF Motif Enrichment Plot", self)
        self.motif_enrichment_action.triggered.connect(self._on_motif_enrichment_requested)
        self.motif_enrichment_action.setEnabled(False)
        atac_menu.addAction(self.motif_enrichment_action)

        self.tf_footprint_action = QAction("👣 TF Activity Plot (Footprint)", self)
        self.tf_footprint_action.triggered.connect(self._on_tf_footprint_requested)
        self.tf_footprint_action.setEnabled(False)
        atac_menu.addAction(self.tf_footprint_action)

        self.chromvar_action = QAction("🧬 chromVAR TF Activity Plot", self)
        self.chromvar_action.triggered.connect(self._on_chromvar_requested)
        self.chromvar_action.setEnabled(False)
        atac_menu.addAction(self.chromvar_action)

        viz_menu.addSeparator()

        # Cross-Dataset Comparison 서브메뉴 — 여러 데이터셋을 모아 비교/집계하는 그림.
        # 모두 항상 활성화 — 대상 데이터셋 수·타입은 각 핸들러에서 선택·검증.
        cross_menu = viz_menu.addMenu("🧩 Cross-Dataset Comparison")

        self.dotplot_action = QAction("⚫ Dot Plot (Comparison sheet)", self)
        self.dotplot_action.triggered.connect(self._on_dotplot_requested)
        cross_menu.addAction(self.dotplot_action)

        self.venn_action = QAction("⭕ Venn Diagram (Comparison sheet)", self)
        self.venn_action.triggered.connect(self._on_venn_diagram)
        cross_menu.addAction(self.venn_action)

        cross_menu.addSeparator()

        self.da_peak_overlap_action = QAction("🔗 DA Peak Overlap (ATAC-seq)...", self)
        self.da_peak_overlap_action.triggered.connect(self._on_da_peak_overlap)
        cross_menu.addAction(self.da_peak_overlap_action)

        self.count_summary_action = QAction("📊 DE/DA Count Summary (stacked)...", self)
        self.count_summary_action.triggered.connect(self._on_count_summary_requested)
        cross_menu.addAction(self.count_summary_action)

        self.annotation_compare_action = QAction("🧬 Genomic Annotation Comparison (ATAC-seq)...", self)
        self.annotation_compare_action.triggered.connect(self._on_annotation_comparison_requested)
        cross_menu.addAction(self.annotation_compare_action)

        self.meta_volcano_action = QAction("🌋 Meta Volcano Plot (Meta-analysis sheet)", self)
        self.meta_volcano_action.triggered.connect(self._on_meta_volcano_requested)
        cross_menu.addAction(self.meta_volcano_action)

        self.meta_forest_action = QAction("🌲 Forest Plot of a Gene (Meta-analysis sheet)", self)
        self.meta_forest_action.triggered.connect(self._on_meta_forest_requested)
        cross_menu.addAction(self.meta_forest_action)

        viz_menu.addSeparator()

        # RNA-ATAC Integration 서브메뉴 (구 Multi-Omics; MULTI_OMICS 탭 활성 시에만 활성화)
        integ_menu = viz_menu.addMenu("🔗 RNA-ATAC Integration")

        self.quadrant_plot_action = QAction("◈ Quadrant Plot", self)
        self.quadrant_plot_action.triggered.connect(
            lambda: self._on_multi_omics_visualization("quadrant")
        )
        self.quadrant_plot_action.setEnabled(False)
        integ_menu.addAction(self.quadrant_plot_action)

        self.concordance_heatmap_action = QAction("🔥 Concordance Heatmap", self)
        self.concordance_heatmap_action.triggered.connect(
            lambda: self._on_multi_omics_visualization("heatmap")
        )
        self.concordance_heatmap_action.setEnabled(False)
        integ_menu.addAction(self.concordance_heatmap_action)

        self.concordance_summary_action = QAction("📊 Concordance Bar Chart", self)
        self.concordance_summary_action.triggered.connect(
            lambda: self._on_multi_omics_visualization("summary")
        )
        self.concordance_summary_action.setEnabled(False)
        integ_menu.addAction(self.concordance_summary_action)

        self.integrated_volcano_action = QAction("🌋 Integrated Volcano Plot", self)
        self.integrated_volcano_action.triggered.connect(
            lambda: self._on_multi_omics_visualization("integrated_volcano")
        )
        self.integrated_volcano_action.setEnabled(False)
        integ_menu.addAction(self.integrated_volcano_action)

        self.da_deg_association_action = QAction("⚖ DA–DEG Association", self)
        self.da_deg_association_action.setToolTip(
            "Do genes near changed chromatin change in expression more often than chance?")
        self.da_deg_association_action.triggered.connect(
            lambda: self._on_multi_omics_visualization("association")
        )
        self.da_deg_association_action.setEnabled(False)
        integ_menu.addAction(self.da_deg_association_action)

        self.tf_plot_action = QAction("🧬 TF Activity Plot", self)
        self.tf_plot_action.triggered.connect(lambda _checked=False: self._on_tf_plot())
        self.tf_plot_action.setEnabled(False)
        integ_menu.addAction(self.tf_plot_action)

        # Help 메뉴
        help_menu = menubar.addMenu("&Help")
        
        help_doc_action = QAction("📖 &Documentation", self)
        help_doc_action.setShortcut("F1")
        help_doc_action.triggered.connect(self._on_help_documentation)
        help_menu.addAction(help_doc_action)

        self.available_analyses_action = QAction("🧭 Available Analyses...", self)
        self.available_analyses_action.setToolTip(
            "Which analyses the loaded data allows, and what is missing for the others")
        self.available_analyses_action.triggered.connect(self._on_available_analyses)
        help_menu.addAction(self.available_analyses_action)

        help_menu.addSeparator()

        # every menu shows its actions' tooltips: a disabled action says what it needs
        for menu in menubar.findChildren(QMenu):
            menu.setToolTipsVisible(True)
        for menu in (analysis_menu, viz_menu):          # judged again as it opens
            menu.aboutToShow.connect(self._refresh_capabilities)
        
        about_action = QAction("&About", self)
        about_action.triggered.connect(self._on_about)
        help_menu.addAction(about_action)
    
        # WSLg: 혼합 DPI에서 메뉴 팝업이 엉뚱한 위치에 뜨는 문제 보정.
        # 기본적으로는 Qt의 표준 메뉴 위치 계산을 사용한다. WSLg/혼합 DPI에서
        # 여전히 팝업이 어긋나는 경우에만 환경변수로 cursor-anchor 보정을 켠다.
        # (강제 보정은 팝업을 커서 바로 아래로 옮겨 메뉴가 일찍 닫히는 부작용이
        #  있을 수 있어 opt-in으로 둔다.)
        if (QGuiApplication.platformName() in ('wayland', 'xcb')
                and os.environ.get('CMG_MENU_CURSOR_ANCHOR') == '1'):
            self.logger.warning(
                "Cursor-anchored menu workaround enabled "
                "(CMG_MENU_CURSOR_ANCHOR=1).")
            self._cursor_menu_anchor = _CursorMenuAnchorFilter(menubar)
            for action in menubar.actions():
                menu = action.menu()
                if menu is not None:
                    menu.installEventFilter(self._cursor_menu_anchor)


    def _create_tool_bar(self):
        """툴바 생성"""
        toolbar = QToolBar("Main Toolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        
        # Open 버튼
        open_btn = QAction("📂 Open", self)
        open_btn.triggered.connect(self._on_open_dataset)
        toolbar.addAction(open_btn)
        
        toolbar.addSeparator()
        
        # Filter 버튼
        filter_btn = QAction("🔍 Filter", self)
        filter_btn.triggered.connect(self._on_filter_requested)
        toolbar.addAction(filter_btn)
        
        # Analysis 버튼
        analysis_btn = QAction("📊 Analysis", self)
        analysis_btn.triggered.connect(lambda: self._on_analysis_requested("fisher"))
        toolbar.addAction(analysis_btn)
        
        toolbar.addSeparator()
        
        # Export 버튼
        export_btn = QAction("💾 Export", self)
        export_btn.triggered.connect(self._on_export_data)
        toolbar.addAction(export_btn)
    
    def _create_status_bar(self):
        """상태바 생성"""
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        # 상태 라벨
        self.status_label = QLabel("Ready")
        self.status_bar.addWidget(self.status_label)
        
        # Progress Bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.hide()
        self.status_bar.addPermanentWidget(self.progress_bar)
        
        # FSM 상태 라벨
        self.fsm_state_label = QLabel(f"State: {self.presenter.fsm.current_state.name}")
        self.status_bar.addPermanentWidget(self.fsm_state_label)
    
    def _setup_logging(self):
        """로그 핸들러 설정"""
        self.qt_log_handler = QtLogHandler()
        self.qt_log_handler.log_signal.connect(self._on_log_message)
        
        # 루트 로거에 핸들러 추가
        root_logger = logging.getLogger()
        root_logger.addHandler(self.qt_log_handler)
    
    def _create_data_tab(self, tab_name: str, sheet_type: str = 'whole',
                         parent_dataset: str = None) -> QTableView:
        """새 데이터 탭 생성"""
        table = QTableView()
        table.setAlternatingRowColors(True)
        # 셀 단위 선택으로 변경 (기존: SelectRows)
        table.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)  # 다중 선택 가능
        table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)  # 편집 불가 (read-only)
        # setSortingEnabled(True)를 쓰지 않음: 모델 세팅 시 Qt가 자동으로 0열 정렬을
        # 유발해 원본 행 순서가 깨진다. sectionClicked → model.sort()로 수동 정렬한다.
        table.setSortingEnabled(False)

        # 선택 색상을 연한 파란색으로 설정
        table.setStyleSheet("""
            QTableView::item:selected {
                background-color: #ADD8E6;  /* 연한 파란색 */
                color: black;
            }
        """)
        
        # 키보드 이벤트 핸들러 연결 (Ctrl+C/Ctrl+V)
        table.keyPressEvent = lambda event: self._handle_table_key_press(event, table)
        
        # 컨텍스트 메뉴 활성화
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(lambda pos: self._show_table_context_menu(table, pos))
        
        # 헤더 클릭으로 정렬 가능하도록 설정
        table.horizontalHeader().setSectionsClickable(True)
        table.horizontalHeader().sectionClicked.connect(
            lambda col, t=table: self._sort_table_by_column(t, col)
        )
        table.horizontalHeader().setStyleSheet("""
            QHeaderView::section {
                background-color: #f0f0f0;
                padding: 4px;
                border: 1px solid #d0d0d0;
                font-weight: bold;
            }
            QHeaderView::section:hover {
                background-color: #e0e0e0;
            }
        """)
        
        self.data_tabs.addTab(table, tab_name)

        # tab_data 사전 등록 (아직 없을 때만)
        new_idx = self.data_tabs.indexOf(table)
        if new_idx >= 0 and new_idx not in self.tab_data:
            self.tab_data[new_idx] = {
                'dataframe': None,
                'dataset': None,
                'parent_dataset': parent_dataset,
                'sheet_type': sheet_type,
                'sheet_label': tab_name,
                'filter_params': None,
                'comparison_params': None,
            }
            # 재생성 레시피 stamp: comparison/clustered/integration 시트는 프로젝트 저장 시
            # 이 레시피로 복원(replay)된다. 생성 핸들러가 _pending_sheet_recipe 를 설정해 둔다.
            if sheet_type in ('comparison', 'clustered', 'integration'):
                recipe = getattr(self, '_pending_sheet_recipe', None)
                if recipe:
                    self.tab_data[new_idx]['comparison_params'] = dict(recipe)
        # 비-whole 시트는 parent_dataset이 있으면 즉시 트리에 등록
        if parent_dataset and sheet_type != 'whole':
            self.dataset_manager.add_sheet(parent_dataset, new_idx, tab_name, sheet_type)
        # 단일 부모가 없는 결과 시트(비교/클러스터)는 'Cross-Dataset Results' 그룹에 등록
        elif not parent_dataset and sheet_type in ('comparison', 'clustered'):
            self.dataset_manager.add_result_sheet(new_idx, tab_name, sheet_type)

        return table

    def populate_table(self, table: QTableView, dataframe: pd.DataFrame, dataset=None):
        """
        테이블에 데이터 채우기 (컬럼 레벨 및 정밀도 적용)

        Args:
            table: QTableView
            dataframe: 표시할 DataFrame
            dataset: Dataset 객체 (컬럼 매핑 정보 포함, optional)
        """
        if dataframe is None or dataframe.empty:
            return
        
        # 탭 인덱스 찾기 및 원본 데이터 저장 (시각화를 위해 항상 전체 데이터 저장)
        tab_index = self.data_tabs.indexOf(table)
        if tab_index >= 0:
            if tab_index in self.tab_data:
                self.tab_data[tab_index]['dataframe'] = dataframe
                self.tab_data[tab_index]['dataset'] = dataset
                # 'whole' 시트("Whole Dataset" 탭)는 데이터셋을 전환하며 재사용되므로,
                # parent_dataset 을 '지금 표시 중인 데이터셋'으로 항상 동기화한다.
                # (예전엔 None 일 때만 채워서 처음 로드한 데이터셋 이름이 계속 남았고,
                #  그 결과 다른 데이터셋에서 만든 필터/플롯이 엉뚱한 부모로 저장됐다.)
                if (dataset is not None
                        and self.tab_data[tab_index].get('sheet_type') == 'whole'):
                    self.tab_data[tab_index]['parent_dataset'] = dataset.name
            else:
                self.tab_data[tab_index] = {
                    'dataframe': dataframe,
                    'dataset': dataset,
                    'parent_dataset': dataset.name if dataset else None,
                    'sheet_type': 'whole',
                    'sheet_label': '',
                    'filter_params': None,
                    'comparison_params': None,
                }
        
        # 컬럼 필터링 (테이블 표시용 - dataset이 있으면 필터링)
        if dataset:
            # Dataset 객체가 있으면 column_display_level에 따라 필터링
            columns = self._filter_columns(dataframe.columns.tolist(), dataset)
            filtered_df = dataframe[columns]
        else:
            # Comparison 결과 등 dataset이 None인 경우만 그대로 사용
            columns = dataframe.columns.tolist()
            filtered_df = dataframe
        
        # FDR, adj-pvalue 등 scientific notation 필요한 컬럼명 확인
        from models.standard_columns import StandardColumns
        scientific_columns = {
            StandardColumns.FDR, StandardColumns.ADJ_PVALUE,
            StandardColumns.PVALUE, StandardColumns.PVALUE_GO,
            StandardColumns.QVALUE
        }
        # p-value 계열은 매우 작은 값이 많아 scientific notation으로 표시.
        # Comparison 시트의 {DS}_padj / meta_pvalue_* 컬럼도 포함.
        scientific_col_names = {
            col for col in columns
            if col in scientific_columns
            or col.startswith('meta_pvalue') or col.startswith('meta_fdr')
            or col.endswith('_padj') or col.endswith('_pvalue') or col.endswith('_fdr')
        }

        # 모델 세팅 — 셀 객체를 만들지 않고 DataFrame을 직접 백엔드로 사용 (가상화)
        model = DataFrameTableModel(filtered_df, self.decimal_precision, scientific_col_names)
        table.setModel(model)

        # 정렬 인디케이터 초기화 (화살표 없음)
        table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)

        # 저장된 컬럼 너비 복원
        self._restore_table_column_widths(table)

        # 컬럼 크기 자동 조정 — 전체 행 스캔은 비용이 크므로 앞쪽 표본만 사용
        table.horizontalHeader().setResizeContentsPrecision(200)
        table.resizeColumnsToContents()

        # gene_symbols 열 너비 제한 (너무 넓지 않게)
        for i, col in enumerate(columns):
            if col == StandardColumns.GENE_SYMBOLS or col.lower() == 'gene_symbols':
                table.setColumnWidth(i, 150)  # 초기 너비를 150px로 제한
                break

        # 새 탭은 비어 있을 때 currentChanged가 먼저 나온다: 내용이 들어온 지금 다시 판정
        self._refresh_capabilities()

    def _sort_table_by_column(self, table: QTableView, col: int):
        """헤더 클릭 시 수동 정렬 (setSortingEnabled 미사용)

        QHeaderView.setSectionsClickable(True)를 켜면 setSortingEnabled 여부와
        무관하게 Qt가 sectionClicked를 emit하기 *전에* 내부적으로 sort indicator를
        이미 올바른 방향으로 토글해 둔다(Qt 자체 동작). Qt가 정해 둔 현재 indicator
        값을 그대로 사용해 모델에 정렬을 위임한다 (DataFrame dtype 기준 수치 정렬).
        """
        model = table.model()
        if model is None:
            return
        header = table.horizontalHeader()
        model.sort(header.sortIndicatorSection(), header.sortIndicatorOrder())
    
    def _filter_columns(self, all_columns: List[str], dataset=None) -> List[str]:
        """
        컬럼 표시 레벨에 따라 표시할 컬럼 필터링
        
        Args:
            all_columns: 전체 컬럼 리스트 (표준 컬럼명 사용)
            dataset: Dataset 객체 (데이터셋 타입 확인용)
            
        Returns:
            필터링된 컬럼 리스트
        """
        from models.standard_columns import StandardColumns
        from models.data_models import DatasetType
        
        # 항상 제거할 내부 처리용 컬럼
        # gene_set은 GO 필터링에 필요하므로 유지, direction은 제거
        internal_columns = {'_gene_set', 'Value', StandardColumns.DIRECTION}
        
        # GO/KEGG 데이터인 경우 - 지정된 순서로 표시
        if dataset and dataset.dataset_type == DatasetType.GO_ANALYSIS:
            # 고정 앞부분: ID / 설명
            prefix_order = [
                StandardColumns.ONTOLOGY,
                StandardColumns.GENE_SET,
                StandardColumns.TERM_ID,
                StandardColumns.DESCRIPTION,
            ]
            # 고정 통계 순서 (gene_count 제외 - gene_ratio 분자와 중복)
            stat_order = [
                StandardColumns.GENE_RATIO,
                StandardColumns.BG_RATIO,
                StandardColumns.FOLD_ENRICHMENT,
                StandardColumns.PVALUE_GO,
                StandardColumns.FDR,
                StandardColumns.QVALUE,
                StandardColumns.GENE_SYMBOLS,
            ]
            # 위 순서에 포함되지 않은 나머지 컬럼 (예상 외 컬럼 보존)
            ordered = []
            seen = set()
            for col in prefix_order + stat_order:
                if col in all_columns and col not in internal_columns and col not in seen:
                    ordered.append(col)
                    seen.add(col)
            # 나머지 컬럼 뒤에 추가 (gene_count 포함 중복 컬럼은 제외)
            skip_cols = internal_columns | {StandardColumns.GENE_COUNT}
            for col in all_columns:
                if col not in seen and col not in skip_cols:
                    ordered.append(col)
                    seen.add(col)
            return ordered
        
        # ATAC-seq 데이터인 경우
        if dataset and dataset.dataset_type == DatasetType.ATAC_SEQ:
            if self.column_display_level == "full":
                level_cols = StandardColumns.get_atac_all()
            elif self.column_display_level == "de":   # 'de' 레벨 → ATAC의 stat 수준
                level_cols = StandardColumns.get_atac_stat()
            else:  # "basic"
                level_cols = StandardColumns.get_atac_basic()

            # 정의된 순서 우선, 나머지 컬럼은 full에만 추가
            ordered = []
            seen = set()
            for col in level_cols:
                if col in all_columns and col not in internal_columns:
                    ordered.append(col)
                    seen.add(col)
            if self.column_display_level == "full":
                for col in all_columns:
                    if col not in seen and col not in internal_columns:
                        ordered.append(col)
            return ordered if ordered else [col for col in all_columns if col not in internal_columns]

        # DE 데이터인 경우 (기존 로직)
        if self.column_display_level == "full":
            return [col for col in all_columns if col not in internal_columns]

        columns_to_show = []

        # Basic 레벨: gene_id + symbol + base_mean + 샘플 count 컬럼만
        if self.column_display_level == "basic":
            # 1. 기본 컬럼 추가 (gene_id, symbol, base_mean)
            for col in StandardColumns.get_de_basic():
                if col in all_columns:
                    columns_to_show.append(col)
            
            # 2. 샘플 카운트 컬럼 추가 (표준 DE 컬럼이 아닌 것들)
            standard_de_cols = set(StandardColumns.get_de_all())
            for col in all_columns:
                if col not in standard_de_cols and col not in columns_to_show and col not in internal_columns:
                    columns_to_show.append(col)
            
            return columns_to_show if columns_to_show else [col for col in all_columns if col not in internal_columns]
        
        # DE 레벨: gene_id, base_mean + 모든 DE 통계 컬럼
        if self.column_display_level == "de":
            # 기본 컬럼 (gene_id, base_mean)
            for col in StandardColumns.get_de_basic():
                if col in all_columns:
                    columns_to_show.append(col)
            
            # DE 통계 컬럼 (log2fc, lfcse, stat, pvalue, adj_pvalue)
            for col in StandardColumns.get_de_statistics():
                if col in all_columns:
                    columns_to_show.append(col)
            
            return columns_to_show if columns_to_show else [col for col in all_columns if col not in internal_columns]
        
        return [col for col in all_columns if col not in internal_columns]
    
    def _on_state_changed(self, old_state: State, new_state: State):
        """FSM 상태 변경 시 UI 업데이트"""
        self.fsm_state_label.setText(f"State: {new_state.name}")
        
        # 상태에 따른 UI 활성화/비활성화
        if new_state in [State.LOADING_DATA, State.FILTERING, State.ANALYZING]:
            self.progress_bar.show()
            self.status_label.setText(f"{new_state.name}...")
        else:
            self.progress_bar.hide()
            self.status_label.setText("Ready")
        
        # 메뉴 항목 활성화/비활성화
        self._update_menu_states(new_state)
    
    def _update_menu_states(self, state: State):
        """FSM 상태에 따라 메뉴 항목 enable/disable - 모두 활성화 상태 유지"""
        # 모든 메뉴를 항상 활성화 상태로 유지
        # 잘못된 상황에서 클릭 시 각 기능에서 에러 메시지 표시
        pass
    
    def _on_log_message(self, message: str, level: int):
        """로그 메시지 표시"""
        # 로그 버퍼에 추가
        self.log_buffer.add(message, level)
        
        # 터미널에 표시
        color = self._get_log_color(level)
        html_message = f'<span style="color: {color};">{message}</span>'
        self.log_terminal.append(html_message)
        
        # 자동 스크롤
        scrollbar = self.log_terminal.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def _get_log_color(self, level: int) -> str:
        """로그 레벨에 따른 색상 반환"""
        if level >= logging.ERROR:
            return "#f48771"  # 빨강
        elif level >= logging.WARNING:
            return "#dcdcaa"  # 노랑
        elif level >= logging.INFO:
            return "#4ec9b0"  # 청록
        else:
            return "#d4d4d4"  # 회색
    
    # Slot 메서드들
    def _on_open_dataset(self):
        """데이터셋 열기"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Dataset", "", DATA_FILE_FILTER
        )
        
        if file_path:
            # 기본 파일명 추출
            default_name = Path(file_path).stem
            
            # 사용자에게 별명 입력 요청
            dataset_name, ok = QInputDialog.getText(
                self, 
                "Dataset Name", 
                "Enter a name for this dataset:",
                QLineEdit.EchoMode.Normal,
                default_name
            )
            
            if ok and dataset_name:
                # 별명과 함께 데이터셋 로드
                self.presenter.load_dataset(Path(file_path), custom_name=dataset_name.strip())
                # 최근 파일에 추가
                self._add_recent_file(file_path)
            elif ok:
                # 빈 이름인 경우 기본 이름 사용
                self.presenter.load_dataset(Path(file_path))
                # 최근 파일에 추가
                self._add_recent_file(file_path)
            # Cancel 버튼 누르면 아무것도 안함
    
    def _on_open_atac_dataset(self):
        """ATAC-seq DA 데이터셋 열기"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open ATAC-seq Dataset", "",
            DATA_FILE_FILTER
        )
        if not file_path:
            return

        default_name = Path(file_path).stem
        dataset_name, ok = QInputDialog.getText(
            self, "Dataset Name", "Enter a name for this ATAC-seq dataset:",
            QLineEdit.EchoMode.Normal, default_name
        )
        if not ok:
            return

        name = dataset_name.strip() or default_name
        self._add_recent_file(file_path)
        from models.data_models import DatasetType
        self.presenter.load_dataset(Path(file_path), custom_name=name,
                                    dataset_type_hint=DatasetType.ATAC_SEQ)

    def _on_open_motif_results(self):
        """HOMER knownResults.txt 또는 MEME AME ame.tsv 열기."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open TF Motif Results", "",
            "Motif Files (*.txt *.tsv);;HOMER knownResults (knownResults.txt);;AME results (ame.tsv);;All Files (*)"
        )
        if not file_path:
            return

        default_name = Path(file_path).stem
        dataset_name, ok = QInputDialog.getText(
            self, "Dataset Name", "Enter a name for this motif dataset:",
            QLineEdit.EchoMode.Normal, default_name
        )
        if not ok:
            return

        name = dataset_name.strip() or default_name
        self._add_recent_file(file_path)
        self.presenter.load_dataset(Path(file_path), custom_name=name)

    def _on_open_footprint_results(self):
        """TOBIAS bindetect_results.txt 열기."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open TF Footprint Results", "",
            "BINDetect Results (bindetect_results.txt *.txt);;All Files (*)"
        )
        if not file_path:
            return

        default_name = Path(file_path).stem
        dataset_name, ok = QInputDialog.getText(
            self, "Dataset Name", "Enter a name for this footprint dataset:",
            QLineEdit.EchoMode.Normal, default_name
        )
        if not ok:
            return

        name = dataset_name.strip() or default_name
        self._add_recent_file(file_path)
        self.presenter.load_dataset(Path(file_path), custom_name=name)

    def _on_add_dataset(self):
        """추가 데이터셋 로드"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Add Dataset", "", DATA_FILE_FILTER
        )
        
        if file_path:
            self._load_dataset_with_name(file_path)
    
    def _data_tabs_drag_enter(self, event):
        """Data tabs 드래그 진입 이벤트"""
        from PyQt6.QtGui import QDragEnterEvent
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                if file_path.lower().endswith(DATA_FILE_SUFFIXES):
                    event.accept()
                    return
        event.ignore()
    
    def _data_tabs_drop(self, event):
        """Data tabs 드롭 이벤트"""
        from PyQt6.QtGui import QDropEvent
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                if file_path.lower().endswith(DATA_FILE_SUFFIXES):
                    self._load_dataset_with_name(file_path)
                    event.accept()
                    return
        event.ignore()
    
    def _load_dataset_with_name(self, file_path: str):
        """파일 경로로 데이터셋 로드 (이름 입력 포함)"""
        # 기본 파일명 추출
        default_name = Path(file_path).stem
        
        # 사용자에게 별명 입력 요청
        dataset_name, ok = QInputDialog.getText(
            self, 
            "Dataset Name", 
            "Enter a name for this dataset:",
            QLineEdit.EchoMode.Normal,
            default_name
        )
        
        if ok and dataset_name:
            # 별명과 함께 데이터셋 로드
            self.presenter.load_dataset(Path(file_path), custom_name=dataset_name.strip())
            # 최근 파일에 추가
            self._add_recent_file(file_path)
        elif ok:
            # 빈 이름인 경우 기본 이름 사용
            self.presenter.load_dataset(Path(file_path))
            # 최근 파일에 추가
            self._add_recent_file(file_path)
        # Cancel 버튼 누르면 아무것도 안함
    
    def _on_open_gene_list(self):
        """유전자 리스트 파일 열기"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Gene List", "", "Text Files (*.txt);;All Files (*)"
        )
        
        if file_path:
            self.presenter.load_gene_list(Path(file_path))
    
    def _on_dataset_selected(self, dataset_name: str):
        """데이터셋 선택 → 해당 데이터로 전환하고 공유 'Whole Dataset' 탭으로 이동.

        'Whole Dataset' 탭은 데이터셋마다 따로 있지 않고 하나를 공유한다
        (switch_dataset → _update_view_with_dataset가 현재 데이터로 다시 채움).
        루트 클릭 시 그 공유 탭으로 활성 탭을 전환해 데이터를 바로 보여준다.
        """
        self.presenter.switch_dataset(dataset_name)
        for i in range(self.data_tabs.count()):
            if self.data_tabs.tabText(i) == "Whole Dataset":
                self.data_tabs.setCurrentIndex(i)
                break
        self._update_enrichment_action()
    
    def _on_dataset_removed(self, dataset_name: str):
        """데이터셋 제거"""
        if dataset_name in self.presenter.datasets:
            del self.presenter.datasets[dataset_name]
            self.logger.info(f"Dataset removed: {dataset_name}")
        # 삭제 시점과 무관하게 항상 갱신 (DE 존재 여부 재평가)
        self._update_enrichment_action()

        # 현재 데이터셋이 제거되었다면 다른 데이터셋으로 전환
        if self.presenter.current_dataset and self.presenter.current_dataset.name == dataset_name:
            remaining = self.dataset_manager.get_all_datasets()
            if remaining:
                self.presenter.switch_dataset(remaining[0])
            else:
                self.presenter.current_dataset = None
    
    def _on_dataset_renamed(self, old_name: str, new_name: str):
        """데이터셋 이름 변경"""
        if old_name in self.presenter.datasets:
            # Dataset 객체의 이름 변경
            dataset = self.presenter.datasets[old_name]
            dataset.name = new_name
            
            # 딕셔너리 키 변경
            self.presenter.datasets[new_name] = self.presenter.datasets.pop(old_name)
            
            # 현재 데이터셋이 변경된 경우 업데이트
            if self.presenter.current_dataset and self.presenter.current_dataset.name == old_name:
                self.presenter.current_dataset.name = new_name
            
            # 탭 이름 업데이트
            for i in range(self.data_tabs.count()):
                tab_name = self.data_tabs.tabText(i)
                if tab_name == f"Whole Dataset: {old_name}":
                    self.data_tabs.setTabText(i, f"Whole Dataset: {new_name}")
                elif tab_name.startswith(f"Filtered: {old_name}"):
                    # Filtered 탭은 "Filtered: dataset_name (criteria)" 형식
                    new_tab_name = tab_name.replace(f"Filtered: {old_name}", f"Filtered: {new_name}")
                    self.data_tabs.setTabText(i, new_tab_name)
            

            # ── 이름을 '키'로 참조하는 모든 곳을 연쇄 갱신 ──
            # (이걸 빼면 자식 시트가 옛 이름을 부모로 가리켜 고아가 되고, 저장 시 phantom
            #  root 가 생기며, 비교/통합 결과의 복원 replay 가 깨진다.)
            for entry in self.tab_data.values():
                # 1) 자식 시트(filtered/plot/컬럼-subset 등)의 부모 참조
                if entry.get('parent_dataset') == old_name:
                    entry['parent_dataset'] = new_name
                # 2) 비교 시트 레시피의 소스 데이터셋 이름
                cp = entry.get('comparison_params')
                if isinstance(cp, dict) and isinstance(cp.get('dataset_names'), list):
                    cp['dataset_names'] = [
                        new_name if n == old_name else n for n in cp['dataset_names']]
            # 3) 통합 결과 metadata 의 소스 이름(rna_name/atac_name)
            for ds in self.presenter.datasets.values():
                meta = getattr(ds, 'metadata', None)
                recipe = meta.get('integration_recipe') if isinstance(meta, dict) else None
                if isinstance(recipe, dict):
                    if recipe.get('rna_name') == old_name:
                        recipe['rna_name'] = new_name
                    if recipe.get('atac_name') == old_name:
                        recipe['atac_name'] = new_name

            self.logger.info(f"Dataset renamed: {old_name} -> {new_name}")

    def _on_sheet_renamed(self, tab_index: int, new_label: str):
        """child 시트(필터/비교/클러스터 탭) 이름 변경을 탭/데이터에 반영"""
        if not (0 <= tab_index < self.data_tabs.count()):
            return
        # 탭 텍스트 변경
        self.data_tabs.setTabText(tab_index, new_label)
        # tab_data의 라벨과 Dataset 객체 이름 동기화
        entry = self.tab_data.get(tab_index)
        if entry is not None:
            entry['sheet_label'] = new_label
            ds = entry.get('dataset')
            if ds is not None:
                ds.name = new_label
        self.logger.info(f"Sheet renamed: tab {tab_index} -> {new_label}")

    def _on_filter_requested(self):
        """필터링 요청"""
        criteria = self.filter_panel.get_filter_criteria()
        
        # 현재 dataset type 확인 및 로깅
        dataset_type = self.presenter.current_dataset.dataset_type if self.presenter.current_dataset else None
        self.logger.info(f"Filter requested: dataset_type={dataset_type}, criteria={criteria.to_dict()}")
        
        # 현재 활성화된 탭 확인
        current_tab_name = self.data_tabs.tabText(self.data_tabs.currentIndex())
        current_table = self.data_tabs.currentWidget()
        
        from models.data_models import FilterMode, DatasetType
        import re

        # Gene List 필터는 항상 원본 데이터셋(presenter)에서 필터링
        if criteria.mode == FilterMode.GENE_LIST:
            # GO_ANALYSIS + Gene Symbol 모드인데 입력이 GO/KEGG ID 패턴이면 경고
            if (dataset_type == DatasetType.GO_ANALYSIS
                    and criteria.gene_list
                    and not criteria.term_id_list):
                term_id_pattern = re.compile(
                    r'^GO:\d+$|^R-[A-Z]+-\d+$|^[a-z]{3}\d+$|^path:[a-z]{3}\d+$',
                    re.IGNORECASE
                )
                matches = sum(1 for g in criteria.gene_list if term_id_pattern.match(g.strip()))
                if matches >= max(1, len(criteria.gene_list) // 2):
                    QMessageBox.warning(
                        self,
                        "GO Term ID Detected",
                        "입력값이 GO/KEGG Term ID 패턴(GO:XXXXXXX)으로 보입니다.\n\n"
                        "Gene Symbol 모드에서는 GO term의 gene_symbols 컬럼을 검색합니다.\n\n"
                        "GO Term ID로 검색하려면:\n"
                        "  ● Gene Symbol → ○ GO Term ID 를 선택하고 다시 Apply Filter를 눌러주세요."
                    )
                    return

            self.presenter.apply_filter(criteria)
            return
        
        # Statistical 필터: 현재 탭이 Filtered 또는 Comparison 탭이면 해당 데이터를 필터링
        if current_tab_name.startswith(("Filtered:", "Comparison:", "Meta-analysis:")):
            self._filter_current_tab(criteria, current_tab_name, current_table)
        else:
            # Whole Dataset 탭인 경우 기존 방식 사용
            self.presenter.apply_filter(criteria)
    
    def _filter_current_tab(self, criteria, tab_name, table):
        """현재 탭의 데이터를 필터링"""
        try:
            model = table.model()
            row_count = model.rowCount() if model else 0
            if row_count == 0:
                QMessageBox.warning(self, "No Data", "Current tab is empty.")
                return

            # tab_data에서 전체 DataFrame 사용 (column display level과 무관하게 모든 컬럼 접근 가능)
            current_index = self.data_tabs.currentIndex()
            _entry = self.tab_data.get(current_index)
            stored_df = _entry['dataframe'] if _entry else None
            tab_dataset = _entry['dataset'] if _entry else None

            if stored_df is not None and not stored_df.empty:
                df = stored_df.copy()
            else:
                # fallback: 모델의 표시용 DataFrame 사용 (dtype 보존)
                df = model.dataframe().copy() if isinstance(model, DataFrameTableModel) else pd.DataFrame()
                tab_dataset = None
            
            # 필터 적용
            if criteria.mode == FilterMode.GENE_LIST:
                # Gene list 필터
                if not criteria.gene_list:
                    QMessageBox.warning(self, "Empty Gene List", "Please enter genes to filter.")
                    return

                tab_dataset_type = tab_dataset.dataset_type if tab_dataset else None

                if tab_dataset_type == DatasetType.GO_ANALYSIS:
                    # GO 데이터: gene_symbols 컬럼에서 부분 포함 검색
                    import re
                    from models.standard_columns import StandardColumns
                    gs_col = StandardColumns.GENE_SYMBOLS
                    if gs_col not in df.columns:
                        QMessageBox.warning(self, "No gene_symbols Column",
                                            "This GO dataset has no 'gene_symbols' column.")
                        return

                    query_set = {g.strip().upper() for g in criteria.gene_list if g.strip()}

                    def _count_hits(cell):
                        if not isinstance(cell, str) or not cell.strip():
                            return 0
                        syms = {s.strip().upper() for s in re.split(r'[,;/\s]+', cell) if s.strip()}
                        return len(syms & query_set)

                    hit_counts = df[gs_col].apply(_count_hits)
                    filtered_df = df[hit_counts > 0].copy()
                    filtered_df['_hit'] = hit_counts[hit_counts > 0]
                    filtered_df = filtered_df.sort_values('_hit', ascending=False).drop(columns='_hit')
                    new_tab_name = f"Filtered: {tab_name} - Gene Symbols ({len(criteria.gene_list)} genes)"

                else:
                    # DE 데이터: gene_id 또는 symbol 컬럼 완전 일치 검색
                    gene_col = None
                    if 'symbol' in df.columns:
                        gene_col = 'symbol'
                    elif 'gene_id' in df.columns:
                        gene_col = 'gene_id'
                    else:
                        QMessageBox.warning(self, "No Gene Column", "No gene identifier column found.")
                        return

                    # 필터링 (gene list 입력 순서 유지)
                    gene_order = {g.upper(): i for i, g in enumerate(criteria.gene_list)}
                    mask = df[gene_col].astype(str).str.upper().isin(gene_order)
                    filtered_df = (
                        df[mask]
                        .assign(_sort_key=df.loc[mask, gene_col].astype(str).str.upper().map(gene_order))
                        .sort_values('_sort_key')
                        .drop(columns='_sort_key')
                    )
                    new_tab_name = f"Filtered: {tab_name} - Gene List ({len(criteria.gene_list)} genes)"
                
            else:  # Statistical filter
                dataset_type = tab_dataset.dataset_type if tab_dataset else None
                filtered_df = df.copy()
                
                if dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
                    # DE 데이터 필터링
                    regulation_direction = getattr(criteria, 'regulation_direction', 'both')
                    
                    # log2FC 필터
                    fc_cols = [col for col in df.columns if 'log2FC' in col or 'log2FoldChange' in col or 'log2fc' in col]
                    if fc_cols:
                        fc_mask = pd.Series([False] * len(filtered_df), index=filtered_df.index)
                        for fc_col in fc_cols:
                            fc_values = filtered_df[fc_col].astype(float, errors='ignore')
                            
                            if regulation_direction == "up":
                                fc_mask |= fc_values >= criteria.log2fc_min
                            elif regulation_direction == "down":
                                fc_mask |= fc_values <= -criteria.log2fc_min
                            else:  # both
                                fc_mask |= abs(fc_values) >= criteria.log2fc_min
                        
                        filtered_df = filtered_df[fc_mask]
                    
                    # padj 필터
                    padj_cols = [col for col in df.columns if 'padj' in col or 'Padj' in col or 'adj_pvalue' in col]
                    if padj_cols:
                        padj_mask = pd.Series([False] * len(filtered_df), index=filtered_df.index)
                        for padj_col in padj_cols:
                            padj_mask |= filtered_df[padj_col].astype(float, errors='ignore') <= criteria.adj_pvalue_max
                        filtered_df = filtered_df[padj_mask]
                    
                    direction_str = ""
                    if regulation_direction == "up":
                        direction_str = " (Up)"
                    elif regulation_direction == "down":
                        direction_str = " (Down)"
                    
                    new_tab_name = f"Filtered: {tab_name} - p≤{criteria.adj_pvalue_max}, |FC|≥{criteria.log2fc_min}{direction_str}"
                
                elif dataset_type == DatasetType.MULTI_OMICS:
                    # RNA-ATAC 통합 시트: concordance 범주 (presenter 와 같은 엔진)
                    from models.data_models import Dataset as _Dataset
                    from models.multi_omics_dataset import CONCORDANCE_FILTERS
                    key = getattr(criteria, 'mo_concordance', 'All') or 'All'
                    filtered_df = self.presenter.filter_engine.filter_multi_omics_by_concordance(
                        _Dataset(name=tab_name, dataset_type=DatasetType.MULTI_OMICS,
                                 dataframe=filtered_df), key)
                    new_tab_name = (f"Filtered: {tab_name} - "
                                    f"{dict(CONCORDANCE_FILTERS).get(key, key)}")

                elif dataset_type == DatasetType.COMPOSITION:
                    # Cell-type composition: FDR 기준
                    stat_col = 'fdr' if 'fdr' in filtered_df.columns else (
                        'pvalue' if 'pvalue' in filtered_df.columns else None)
                    if stat_col:
                        vals = pd.to_numeric(filtered_df[stat_col], errors='coerce')
                        filtered_df = filtered_df[vals <= criteria.fdr_max]
                    new_tab_name = f"Filtered: {tab_name} - FDR≤{criteria.fdr_max:.3g}"

                elif dataset_type == DatasetType.EXPRESSION_SUMMARY:
                    QMessageBox.information(
                        self, "Expression summary",
                        "Expression summary supports Gene List / Keyword filtering only.\n"
                        "Use the Gene List tab or the expression dialog's own filters.")
                    return

                elif dataset_type == DatasetType.EXPRESSION_DISTRIBUTION:
                    QMessageBox.information(
                        self, "Expression distribution",
                        "Expression distribution supports Gene List / Keyword "
                        "filtering only.\nUse the Gene List tab or the distribution "
                        "dialog's own filters.")
                    return

                elif dataset_type == DatasetType.GO_ANALYSIS:
                    # GO 데이터 필터링
                    from models.standard_columns import StandardColumns
                    
                    # FDR 필터
                    if StandardColumns.FDR in filtered_df.columns:
                        fdr_values = pd.to_numeric(filtered_df[StandardColumns.FDR], errors='coerce')
                        filtered_df = filtered_df[fdr_values <= criteria.fdr_max]
                    
                    # Fold Enrichment 필터
                    fe_min = getattr(criteria, 'fold_enrichment_min', 0.0)
                    if fe_min > 0 and StandardColumns.FOLD_ENRICHMENT in filtered_df.columns:
                        fe_values = pd.to_numeric(filtered_df[StandardColumns.FOLD_ENRICHMENT], errors='coerce')
                        filtered_df = filtered_df[fe_values >= fe_min]

                    # Count(내 리스트 ∩ term) 최소값 필터
                    min_count = getattr(criteria, 'go_min_gene_count', 0)
                    if min_count > 0 and StandardColumns.GENE_COUNT in filtered_df.columns:
                        gc_values = pd.to_numeric(filtered_df[StandardColumns.GENE_COUNT], errors='coerce')
                        filtered_df = filtered_df[gc_values >= min_count]

                    # Ontology 필터
                    if criteria.ontology != "All" and StandardColumns.ONTOLOGY in filtered_df.columns:
                        filtered_df = filtered_df[filtered_df[StandardColumns.ONTOLOGY] == criteria.ontology]
                    
                    # Gene Set 필터 (UP/DOWN/TOTAL DEG로 분석한 결과)
                    # gene_set 컬럼 우선, 없으면 direction 컬럼으로 fallback
                    if criteria.go_direction != "All":
                        if StandardColumns.GENE_SET in filtered_df.columns:
                            filtered_df = filtered_df[
                                filtered_df[StandardColumns.GENE_SET].str.upper() == criteria.go_direction.upper()
                            ]
                        elif StandardColumns.DIRECTION in filtered_df.columns:
                            filtered_df = filtered_df[
                                filtered_df[StandardColumns.DIRECTION].str.upper() == criteria.go_direction.upper()
                            ]
                    
                    # 탭 이름 생성
                    filters = []
                    if criteria.fdr_max < 0.001:
                        filters.append(f"FDR≤{criteria.fdr_max:.1e}")
                    else:
                        filters.append(f"FDR≤{criteria.fdr_max:.3f}")
                    fe_min = getattr(criteria, 'fold_enrichment_min', 0.0)
                    if fe_min > 0:
                        filters.append(f"FE≥{fe_min:.1f}")
                    min_count = getattr(criteria, 'go_min_gene_count', 0)
                    if min_count > 0:
                        filters.append(f"Count≥{min_count}")
                    if criteria.ontology != "All":
                        filters.append(criteria.ontology)
                    if criteria.go_direction != "All":
                        filters.append(criteria.go_direction)
                    
                    new_tab_name = f"Filtered: {tab_name} - {', '.join(filters)}"
                
                else:
                    # Unknown dataset type - 일반 필터링 시도
                    regulation_direction = getattr(criteria, 'regulation_direction', 'both')
                    
                    # log2FC 필터 (여러 데이터셋 컬럼 지원)
                    fc_cols = [col for col in df.columns if 'log2FC' in col or 'log2FoldChange' in col]
                    if fc_cols:
                        # 모든 log2FC 컬럼 중 하나라도 조건을 만족하면 포함
                        fc_mask = pd.Series([False] * len(filtered_df), index=filtered_df.index)
                        for fc_col in fc_cols:
                            fc_values = filtered_df[fc_col].astype(float, errors='ignore')
                            
                            # Regulation direction 적용
                            if regulation_direction == "up":
                                # Up-regulated: log2FC >= log2fc_min (양수)
                                fc_mask |= fc_values >= criteria.log2fc_min
                            elif regulation_direction == "down":
                                # Down-regulated: log2FC <= -log2fc_min (음수)
                                fc_mask |= fc_values <= -criteria.log2fc_min
                            else:  # both
                                # Both: |log2FC| >= log2fc_min
                                fc_mask |= abs(fc_values) >= criteria.log2fc_min
                        
                        filtered_df = filtered_df[fc_mask]
                    
                    # padj 필터
                    padj_cols = [col for col in df.columns if 'padj' in col or 'Padj' in col]
                    if padj_cols:
                        # 모든 padj 컬럼 중 하나라도 조건을 만족하면 포함
                        padj_mask = pd.Series([False] * len(filtered_df), index=filtered_df.index)
                        for padj_col in padj_cols:
                            padj_mask |= filtered_df[padj_col].astype(float, errors='ignore') <= criteria.adj_pvalue_max
                        filtered_df = filtered_df[padj_mask]
                    
                    # Tab 이름에 regulation direction 표시
                    direction_str = ""
                    if regulation_direction == "up":
                        direction_str = " (Up)"
                    elif regulation_direction == "down":
                        direction_str = " (Down)"
                    
                    new_tab_name = f"Filtered: {tab_name} - p≤{criteria.adj_pvalue_max}, |FC|≥{criteria.log2fc_min}{direction_str}"
            
            if filtered_df.empty:
                QMessageBox.information(self, "No Results", "No data matches the filter criteria.")
                return
            
            # 현재 탭의 dataset 정보 가져오기 (GO visualization 등에서 dataset type 필요)
            current_index = self.data_tabs.currentIndex()
            _entry = self.tab_data.get(current_index)
            current_dataset = _entry['dataset'] if _entry else None
            
            # 필터링된 데이터로 Dataset 객체 생성
            from models.data_models import Dataset
            if current_dataset is not None:
                filtered_dataset = Dataset(
                    name=new_tab_name,
                    dataset_type=current_dataset.dataset_type,
                    dataframe=filtered_df,
                    original_columns=current_dataset.original_columns,
                    metadata=current_dataset.metadata.copy() if current_dataset.metadata else {}
                )
            else:
                filtered_dataset = None
            
            # 새 탭 생성
            _cur_entry = self.tab_data.get(self.data_tabs.currentIndex())
            parent_root = (_cur_entry.get('parent_dataset') if _cur_entry else None) \
                or (current_dataset.name if current_dataset else None)
            new_table = self._create_data_tab(new_tab_name,
                                              sheet_type='filtered',
                                              parent_dataset=parent_root)
            self.populate_table(new_table, filtered_df, filtered_dataset)
            self.logger.info(f"Filtered current tab: {len(filtered_df)} rows from {row_count} rows")
            
        except Exception as e:
            self.logger.error(f"Filter current tab failed: {e}", exc_info=True)
            QMessageBox.critical(self, "Filter Error", f"Failed to filter current tab:\n{str(e)}")

    
    def _replay_comparison(self, dataset_names, comparison_type, recipe=None):
        """프로젝트 복원 시 저장된 레시피로 비교/meta 시트를 재생성."""
        names = list(dataset_names)
        recipe = recipe or {}
        if comparison_type in ('meta_genes', 'meta_terms'):
            self._run_meta_analysis(names, dict(recipe.get('meta_params') or {}))
            return
        if comparison_type == 'link':
            self._run_link(dict(recipe.get('link_params') or {}), quiet=True)
            return
        if comparison_type == 'tf_integration':
            self._run_tf_integration(dict(recipe.get('tf_params') or {}), quiet=True)
            return
        if comparison_type == 'module_list':
            self.open_module_list(names[0], recipe.get('module_column'))
            return
        compare_params = recipe.get('compare_params')
        if comparison_type in ('statistics', 'go_term') and recipe and 'meta_stats' not in recipe:
            # 예전 프로젝트: Statistics/GO Term 비교가 meta 컬럼을 함께 만들던 시절의 시트.
            # 내용이 바뀌지 않도록 meta 분석으로 복원한다 (현재 필터 값 사용 — 예전과 동일).
            self._run_meta_analysis(names, self._legacy_meta_params(comparison_type))
            return
        self._perform_basic_comparison(names, comparison_type, compare_params)

    def open_module_list(self, dataset_name: str, column: Optional[str] = None):
        """'Modules: …' 시트 — Multi-Group 결과의 module 목록 (크기·대표 패턴, P5b).

        GO/KEGG Enrichment → Multi-Group 탭의 "Open as Sheet"가 부른다. 프로젝트 저장 시
        recipe(module_list)로 다시 만든다."""
        from services.module_service import module_column, module_summary
        ds = self.presenter.datasets.get(dataset_name)
        if ds is None or ds.dataframe is None:
            return None
        column = column or module_column(ds.dataframe)
        table_df = module_summary(ds, column)
        if column is None or table_df.empty:
            QMessageBox.information(self, "Module List",
                                    f"'{dataset_name}' has no module / cluster column.")
            return None
        self._pending_sheet_recipe = {
            'kind': 'comparison', 'dataset_names': [dataset_name],
            'comparison_type': 'module_list', 'module_column': column,
        }
        try:
            table = self._create_data_tab(f"Modules: {dataset_name}", sheet_type='comparison')
            self.populate_table(table, table_df)
        finally:
            self._pending_sheet_recipe = None
        idx = self.data_tabs.indexOf(table)
        if idx >= 0:
            self.data_tabs.setCurrentIndex(idx)
        return table

    def _legacy_meta_params(self, comparison_type):
        from services.meta_analysis_service import MetaAnalysisService
        criteria = self.filter_panel.get_filter_criteria()
        if comparison_type == 'go_term':
            # pre-P4 sheets combined every GO list; keep that so content does not change
            return {'level': 'terms', 'include_truncated': True,
                    'term_ids': MetaAnalysisService.resolve_term_ids(
                        criteria.term_id_list, criteria.gene_list)}
        # the Compare options these sheets were made with were not saved; use the
        # Compare defaults (union, no cross-species) with the current thresholds
        from gui.compare_dialog import DEFAULTS
        return {'level': 'genes', 'log2fc_min': criteria.log2fc_min,
                'adj_pvalue_max': criteria.adj_pvalue_max,
                'common_only': DEFAULTS['common_only'],
                'include_unique': DEFAULTS['include_unique'],
                'cross_species': DEFAULTS['cross_species']}

    def _on_meta_analysis(self):
        """Analysis → Meta-analysis: 설정 대화상자 → 실험 간 meta 분석 시트."""
        from gui.meta_analysis_dialog import MetaAnalysisDialog
        # every gene by default: the cutoffs only choose the listed rows (the meta
        # FDR always uses every measured gene), so the DE filter is not carried over
        dialog = MetaAnalysisDialog(self.presenter.datasets, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._run_meta_analysis(dialog.selected_names(), dialog.params())

    def _link_candidates(self):
        """(dataset, is_sheet) inputs for Link Results: open Meta-analysis: Genes sheets
        and loaded Multi-Group / DE / saved meta-table datasets."""
        from models.data_models import Dataset
        from services.link_service import layer_kind
        out = []
        for i in range(self.data_tabs.count()):
            title = self.data_tabs.tabText(i)
            if not title.startswith("Meta-analysis: Genes"):
                continue
            widget = self.data_tabs.widget(i)
            model = widget.model() if isinstance(widget, QTableView) else None
            if isinstance(model, DataFrameTableModel) and model.dataframe() is not None:
                ds = Dataset(name=title, dataset_type=DatasetType.UNKNOWN,
                             dataframe=model.dataframe())
                if layer_kind(ds):
                    out.append((ds, True))
        for ds in self.presenter.datasets.values():
            if ds.dataframe is not None and layer_kind(ds):
                out.append((ds, False))
        return out

    def _on_link_results(self):
        """Analysis → Link Results: 결과 선택 + 조건식 → 'Linked: …' 시트."""
        from gui.link_results_dialog import LinkResultsDialog
        candidates = self._link_candidates()
        if not candidates:
            QMessageBox.information(
                self, "Link Results",
                "No linkable results are open.\n\nRun Analysis → Meta-analysis, or load a "
                "Multi-Group (LRT / time-series / module) or DE dataset first.")
            return
        current = self.data_tabs.tabText(self.data_tabs.currentIndex())
        current_ds = getattr(self.presenter.current_dataset, "name", None)
        dialog = LinkResultsDialog(candidates, self,
                                   preselect=[n for n in (current, current_ds) if n])
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._run_link(dialog.params())

    def _run_link(self, params, quiet=False):
        """params: LinkResultsDialog.params(). 시트 입력은 탭 제목, 데이터셋은 이름으로 찾는다."""
        from services.link_service import LinkError, default_title, link_datasets
        by_name = {ds.name: ds for ds, _ in self._link_candidates()}
        inputs = list(params.get('inputs') or [])
        missing = [i['source'] for i in inputs if i['source'] not in by_name]
        if missing or not inputs:
            msg = f"Link Results: inputs not open: {missing}"
            if quiet:
                self.logger.warning(msg)
            else:
                QMessageBox.warning(self, "Link Results", msg)
            return
        try:
            result = link_datasets([by_name[i['source']] for i in inputs],
                                   [i['label'] for i in inputs],
                                   where=params.get('where') or None,
                                   common_only=bool(params.get('common_only', False)),
                                   logger=self.logger)
        except LinkError as e:
            if quiet:
                self.logger.warning(f"Link Results: {e}")
            else:
                QMessageBox.warning(self, "Link Results", str(e))
            return
        for note in result.notices:
            self.logger.info(f"Link Results: {note}")
        self._pending_sheet_recipe = {
            'kind': 'comparison',
            'comparison_type': 'link',
            'dataset_names': [i['source'] for i in inputs if not i.get('sheet')],
            'link_params': dict(params),
        }
        try:
            table = self._create_data_tab(default_title(result), sheet_type='comparison')
            self.populate_table(table, result.table)
        finally:
            self._pending_sheet_recipe = None
        idx = self.data_tabs.indexOf(table)
        if idx >= 0:
            self.data_tabs.setCurrentIndex(idx)
        self.statusBar().showMessage(
            f"Linked {result.n_selected:,} of {result.n_universe:,} genes — "
            + " ".join(result.notices[:1]), 8000)

    def _run_meta_analysis(self, dataset_names, params):
        """MetaAnalysisService 로 meta 분석을 돌려 'Meta-analysis: …' 시트를 만든다.

        params: MetaAnalysisDialog.params() — level 'genes' | 'terms' + 옵션.
        공유 Control·실험 수·잘린 GO 목록 안내는 대화상자에서 이미 보여 주므로 다시 띄우지 않는다.
        """
        from services.meta_analysis_service import (
            FEW_EXPERIMENTS_TITLE, ONE_PER_EXPERIMENT_TITLE, SHARED_CONTROL_TITLE,
            TRUNCATED_GO_TITLE, MetaAnalysisError, MetaAnalysisService, select_term_ids)
        datasets = [self.presenter.datasets[n] for n in dataset_names
                    if n in self.presenter.datasets]
        if len(datasets) < 2:
            QMessageBox.warning(self, "Meta-analysis",
                                "At least 2 loaded datasets are required.")
            return
        level = params.get('level', 'genes')
        # projects saved before these options existed have none: the defaults apply
        weighting = {'stouffer_weights': params.get('stouffer_weights', 'equal'),
                     'sample_sizes': params.get('sample_sizes') or None}
        service = MetaAnalysisService(logger=self.logger)
        try:
            if level == 'terms':
                ids = params.get('term_ids') or select_term_ids(
                    datasets, fdr_max=float(params.get('term_fdr_max', 0.05)))
                result = service.term_meta(
                    datasets, ids,
                    representatives=params.get('representatives') or None,
                    include_truncated=bool(params.get('include_truncated', False)),
                    **weighting)
            else:
                result = service.gene_meta(
                    datasets,
                    log2fc_min=float(params.get('log2fc_min', 1.0)),
                    adj_pvalue_max=float(params.get('adj_pvalue_max', 0.05)),
                    common_only=bool(params.get('common_only', False)),
                    include_unique=bool(params.get('include_unique', True)),
                    cross_species=bool(params.get('cross_species', False)),
                    representatives=params.get('representatives') or None,
                    tau2_method=params.get('tau2_method', 'DL'),
                    ci_method=params.get('ci_method', 'wald'),
                    prediction_interval=bool(params.get('prediction_interval', False)),
                    **weighting,
                )
        except MetaAnalysisError as e:
            self._show_meta_notice(e.level, e.title, e.text)
            return
        # the dialog already showed these before the run
        shown_in_dialog = {SHARED_CONTROL_TITLE, ONE_PER_EXPERIMENT_TITLE,
                           FEW_EXPERIMENTS_TITLE, TRUNCATED_GO_TITLE}
        for n in result.notices:
            if n.title not in shown_in_dialog:
                self._show_meta_notice(n.level, n.title, n.text)

        self._pending_sheet_recipe = {
            'kind': 'comparison',
            'dataset_names': [d.name for d in datasets],
            'comparison_type': 'meta_terms' if level == 'terms' else 'meta_genes',
            'meta_params': dict(params),
        }
        try:
            table = self._create_data_tab(result.title, sheet_type='comparison')
            self.populate_table(table, result.table,
                                result.to_dataset() if level == 'terms' else None)
        finally:
            self._pending_sheet_recipe = None
        idx = self.data_tabs.indexOf(table)
        if idx >= 0:
            # File → Import Current Dataset to Database (Ctrl+I) saves this sheet with
            # its recipe (P5b). The recipe is taken now: inputs' DB IDs/experiment_id
            # and their database files (rows, checksum) as they were when computed.
            from services.meta_recipe import build_recipe
            db = getattr(self, 'db_manager', None)
            if idx in self.tab_data:
                self.tab_data[idx]['meta_result'] = result
                self.tab_data[idx]['analysis_recipe'] = build_recipe(
                    result, datasets, db.input_fingerprint if db is not None else None)
            self.data_tabs.setCurrentIndex(idx)

    def _replay_dataset_sheets(self, loaded_ds_name, sheets):
        """프로젝트 복원: 한 데이터셋의 filtered/plot 하위 시트를 재현한다."""
        from models.data_models import FilterCriteria
        for sheet in sheets:
            stype = sheet.get("type")

            if stype == "filtered":
                fp_dict = sheet.get("filter_params")
                if not fp_dict:
                    continue
                try:
                    criteria = FilterCriteria.from_dict(fp_dict)
                    self.presenter.switch_dataset(loaded_ds_name)
                    self.presenter.apply_filter(criteria)
                except Exception as e:
                    self.logger.warning(f"Failed to replay filter for sheet '{sheet.get('label')}': {e}")

            elif stype == "plot":
                plot_type = sheet.get("plot_type", "")
                plot_params = sheet.get("plot_params") or {}
                label_str = sheet.get("label", "Plot")
                src_filter = sheet.get("source_filter_params")
                try:
                    target_ds = self.presenter.datasets.get(loaded_ds_name)
                    if target_ds is None:
                        raise ValueError(f"Dataset '{loaded_ds_name}' not found")
                    base_df = target_ds.dataframe
                    # plot이 filtered 시트에서 만들어졌으면 그 filter를 재적용해 동일 부분집합 위에 그린다
                    if src_filter:
                        try:
                            criteria = FilterCriteria.from_dict(src_filter)
                            self.presenter.switch_dataset(loaded_ds_name)
                            fdf = self.presenter.compute_filtered_df(criteria)
                            if fdf is not None and not fdf.empty:
                                base_df = fdf
                            else:
                                self.logger.warning(
                                    f"Plot '{label_str}': source filter yielded no rows; using full dataset")
                        except Exception as e:
                            self.logger.warning(
                                f"Plot '{label_str}': failed to reapply source filter ({e}); using full dataset")
                    # Rename standardized columns to visualization names
                    from models.standard_columns import StandardColumns
                    _rename_map = {
                        StandardColumns.LOG2FC: 'log2FC',
                        StandardColumns.ADJ_PVALUE: 'padj',
                        StandardColumns.PVALUE: 'pvalue',
                    }
                    df = base_df.rename(columns=_rename_map)
                    if plot_type == "volcano":
                        widget = VolcanoPlotWidget(
                            df, plot_params=plot_params,
                            show_pin_button=False, embed_settings=False
                        )
                        self._pin_plot_to_tab(widget, label_str, "volcano", plot_params,
                                              loaded_ds_name, src_filter)
                    elif plot_type == "heatmap":
                        widget = HeatmapWidget(
                            df, plot_params=plot_params,
                            show_pin_button=False, embed_settings=False
                        )
                        self._pin_plot_to_tab(widget, label_str, "heatmap", plot_params,
                                              loaded_ds_name, src_filter)
                    else:
                        # 그 외 pinned 플롯: 레지스트리로 재렌더한다. 단, df 가 별도로
                        # 가공된 표(멤버십·비교 결과 등)인 플롯은 부모 데이터셋만으로
                        # 복원할 수 없으므로 건너뛰고 알린다.
                        from plots.registry import is_supported, restorable_from_dataset
                        if not is_supported(plot_type):
                            self.logger.warning(
                                f"Plot '{label_str}': unknown plot type '{plot_type}'; skipped.")
                        elif not restorable_from_dataset(plot_type):
                            self.logger.warning(
                                f"Plot '{label_str}' ({plot_type}) uses a derived table; "
                                "cannot be rebuilt from the parent dataset — skipped.")
                        else:
                            from gui.pinned_plot_widget import PinnedPlotWidget
                            widget = PinnedPlotWidget(
                                plot_type, df, plot_params, figure_title=label_str,
                                dataset_name=loaded_ds_name,
                            )
                            self._pin_plot_to_tab(widget, label_str, plot_type, plot_params,
                                                  loaded_ds_name, src_filter)
                except Exception as e:
                    self.logger.warning(f"Failed to restore plot '{label_str}': {e}")
    
    def _perform_basic_comparison(self, dataset_names: List[str], comparison_type: str,
                                  params: Optional[Dict] = None):
        """
        Compare 실행 (Compare Datasets 대화상자 / 프로젝트 복원).

        Args:
            dataset_names: 비교할 데이터셋 이름 리스트
            comparison_type: 'gene_list' | 'statistics' | 'go_term'
            params: CompareDialog.params() — 없으면(예전 프로젝트) Filter 패널 값 + 기본 옵션
        """
        try:
            # 데이터셋 가져오기
            datasets = []
            for name in dataset_names:
                if name in self.presenter.datasets:
                    datasets.append(self.presenter.datasets[name])
                else:
                    self.logger.warning(f"Dataset not found: {name}")

            if len(datasets) < 2:
                QMessageBox.warning(self, "Comparison Error",
                                  "At least 2 valid datasets are required for comparison.")
                return

            # 재생성 레시피: 이 비교로 만들어지는 comparison 탭에 stamp 되어 프로젝트에 저장된다.
            self._pending_sheet_recipe = {
                'kind': 'comparison',
                'dataset_names': list(dataset_names),
                'comparison_type': comparison_type,
                # 'meta_stats' 키가 있으면 새 형식(Compare = 병합만). 없으면 meta 컬럼을
                # 같이 만들던 예전 프로젝트 → _replay_comparison 이 meta 분석으로 복원.
                'meta_stats': False,
            }
            if params:
                self._pending_sheet_recipe['compare_params'] = dict(params)
            try:
                # 비교 타입별 처리
                if comparison_type == "gene_list":
                    self._compare_gene_list(datasets, params)
                elif comparison_type == "statistics":
                    self._compare_statistics(datasets, params)
                elif comparison_type == "go_term":
                    self._compare_go_terms(datasets, params)
                else:
                    QMessageBox.information(self, "Feature Moved",
                                          "Visualization features (Venn, Scatter, Heatmap, Correlation) "
                                          "have been moved to the Visualization menu.")
            finally:
                self._pending_sheet_recipe = None

        except Exception as e:
            self.logger.error(f"Comparison failed: {e}")
            QMessageBox.critical(self, "Comparison Error", f"Failed to compare datasets:\n{str(e)}")
    
    def _compare_gene_list(self, datasets, params: Optional[Dict] = None):
        """Gene List 비교 - Wide format. 유전자는 대화상자 값(없으면 Filter 패널 목록)."""
        gene_list = list((params or {}).get('gene_list') or [])
        if not gene_list:
            gene_list = self.filter_panel.get_filter_criteria().gene_list

        if not gene_list:
            QMessageBox.information(self, "Gene List Required",
                                  "Enter the genes to compare in the Compare dialog.")
            return
        
        self.logger.info(f"Comparing {len(datasets)} datasets with {len(gene_list)} genes")
        self.logger.info(f"Gene list: {gene_list[:5]}..." if len(gene_list) > 5 else f"Gene list: {gene_list}")
        
        # 각 데이터셋에서 필터링된 데이터 수집
        dataset_dfs = {}
        for dataset in datasets:
            df = dataset.dataframe.copy()
            
            self.logger.info(f"Dataset '{dataset.name}' columns: {df.columns.tolist()}")
            
            # gene_id 컬럼 찾기 (symbol이 먼저)
            gene_id_col = None
            if 'symbol' in df.columns:
                gene_id_col = 'symbol'
                self.logger.info(f"Using 'symbol' column as gene identifier")
            elif 'gene_id' in df.columns:
                gene_id_col = 'gene_id'
                self.logger.info(f"Using 'gene_id' column as gene identifier")
            else:
                self.logger.warning(f"No gene identifier column found in dataset: {dataset.name}")
                continue
            
            # 디버깅: 첫 5개 gene 값 출력
            self.logger.info(f"First 5 genes in dataset: {df[gene_id_col].head().tolist()}")
            
            # 필터링 (gene list 입력 순서 유지)
            gene_order = {g.upper(): i for i, g in enumerate(gene_list)}
            mask = df[gene_id_col].isin(gene_list)
            
            if not mask.any():
                self.logger.warning(f"No matching genes found in dataset: {dataset.name}")
                # 대소문자 구분 없이 재시도
                mask = df[gene_id_col].str.upper().isin(gene_order)
                if not mask.any():
                    continue
                else:
                    self.logger.debug(f"Found {mask.sum()} genes after case-insensitive matching")
            else:
                self.logger.debug(f"Found {mask.sum()} matching genes in dataset: {dataset.name}")

            filtered_df = (
                df[mask].copy()
                .assign(_sort_key=df.loc[mask, gene_id_col].astype(str).str.upper().map(gene_order))
                .sort_values('_sort_key')
                .drop(columns='_sort_key')
            )
            
            # 필요한 컬럼만 선택
            result_df = pd.DataFrame()
            
            # gene_id와 symbol 구분해서 추출
            if 'gene_id' in filtered_df.columns and 'symbol' in filtered_df.columns:
                # 둘 다 있으면 각각 저장
                result_df['gene_id'] = filtered_df['gene_id']
                result_df['symbol'] = filtered_df['symbol']
            elif 'symbol' in filtered_df.columns:
                # symbol만 있는 경우: ENSMUSG 패턴이면 gene_id로, 아니면 symbol로
                first_value = str(filtered_df['symbol'].iloc[0]) if not filtered_df.empty else ''
                if first_value.startswith('ENSMUSG') or first_value.startswith('ENSG'):
                    # Ensembl ID 패턴이면 gene_id로 취급
                    result_df['gene_id'] = filtered_df['symbol']
                    result_df['symbol'] = ''  # symbol은 비움
                else:
                    # 일반 gene symbol이면 symbol로 취급
                    result_df['gene_id'] = ''
                    result_df['symbol'] = filtered_df['symbol']
            elif 'gene_id' in filtered_df.columns:
                # gene_id만 있으면 gene_id로 사용
                result_df['gene_id'] = filtered_df['gene_id']
                result_df['symbol'] = ''
            
            if 'log2FC' in filtered_df.columns:
                result_df['log2FC'] = filtered_df['log2FC']
            elif 'log2fc' in filtered_df.columns:
                result_df['log2FC'] = filtered_df['log2fc']
            elif 'log2FoldChange' in filtered_df.columns:
                result_df['log2FC'] = filtered_df['log2FoldChange']
            elif 'Log2FoldChange' in filtered_df.columns:
                result_df['log2FC'] = filtered_df['Log2FoldChange']
            
            if 'padj' in filtered_df.columns:
                result_df['padj'] = filtered_df['padj']
            elif 'adj_pvalue' in filtered_df.columns:
                result_df['padj'] = filtered_df['adj_pvalue']
            elif 'Padj' in filtered_df.columns:
                result_df['padj'] = filtered_df['Padj']
            
            if 'regulation' in filtered_df.columns:
                result_df['regulation'] = filtered_df['regulation']
            
            dataset_dfs[dataset.name] = result_df
        
        if not dataset_dfs:
            QMessageBox.warning(self, "No Results", 
                              "No matching genes found in selected datasets.")
            return
        
        # Wide format으로 병합
        # 1. 모든 유전자의 gene_id와 symbol 매핑 수집 (행별 .iterrows() 대신
        #    전체를 한 번에 concat 후 벡터화된 연산으로 처리 — 데이터셋/유전자가
        #    많을수록 체감되는 O(rows) 파이썬 루프를 없앤다)
        combined = pd.concat(
            [df[['gene_id', 'symbol']] for df in dataset_dfs.values()],
            ignore_index=True,
        )
        # 실제로 값이 있는 것을 기준으로 식별자 결정: symbol 우선, 없으면 gene_id
        has_symbol = combined['symbol'].astype(bool)
        combined = combined.assign(
            identifier=combined['symbol'].where(has_symbol, combined['gene_id'])
        )
        combined = combined[combined['identifier'].astype(bool)]
        combined = combined.drop_duplicates(subset='identifier', keep='first')
        gene_mapping = (  # {identifier: {'gene_id': ..., 'symbol': ...}}
            combined.set_index('identifier')[['gene_id', 'symbol']]
            .fillna('')
            .to_dict('index')
        )
        
        # 2. 결과 DataFrame 생성 (gene_list 입력 순서 기준으로 정렬)
        result_rows = []
        # gene_list 입력 순서대로 identifier를 순회
        ordered_identifiers = []
        seen_ids = set()
        for g in gene_list:
            g_upper = g.strip().upper()
            for identifier in gene_mapping:
                if str(identifier).upper() == g_upper and identifier not in seen_ids:
                    ordered_identifiers.append(identifier)
                    seen_ids.add(identifier)
                    break
        # gene_list에 없던 항목은 뒤에 추가 (안전 처리)
        for identifier in gene_mapping:
            if identifier not in seen_ids:
                ordered_identifiers.append(identifier)

        for identifier in ordered_identifiers:
            row = {}
            
            # gene_id와 symbol 설정
            row['gene_id'] = gene_mapping[identifier]['gene_id']
            row['symbol'] = gene_mapping[identifier]['symbol']
            
            # 각 데이터셋의 log2FC, padj 추가
            for dataset_name, df in dataset_dfs.items():
                # identifier로 해당 행 찾기
                gene_data = pd.DataFrame()
                
                if gene_mapping[identifier]['symbol']:
                    gene_data = df[df['symbol'] == gene_mapping[identifier]['symbol']]
                elif gene_mapping[identifier]['gene_id']:
                    gene_data = df[df['gene_id'] == gene_mapping[identifier]['gene_id']]
                
                if not gene_data.empty:
                    if 'log2FC' in gene_data.columns:
                        row[f'{dataset_name}_log2FC'] = gene_data['log2FC'].iloc[0]
                    if 'padj' in gene_data.columns:
                        row[f'{dataset_name}_padj'] = gene_data['padj'].iloc[0]
                    if 'regulation' in gene_data.columns:
                        row[f'{dataset_name}_regulation'] = gene_data['regulation'].iloc[0]
                else:
                    row[f'{dataset_name}_log2FC'] = None
                    row[f'{dataset_name}_padj'] = None
            
            result_rows.append(row)
        
        result_df = pd.DataFrame(result_rows)
        
        # 컬럼 순서 정렬: gene_id, symbol, D1_log2FC, D1_padj, D2_log2FC, D2_padj, ...
        ordered_columns = ['gene_id', 'symbol']
        dataset_names = list(dataset_dfs.keys())
        for dataset_name in dataset_names:
            ordered_columns.append(f'{dataset_name}_log2FC')
            ordered_columns.append(f'{dataset_name}_padj')
            if f'{dataset_name}_regulation' in result_df.columns:
                ordered_columns.append(f'{dataset_name}_regulation')
        
        # 존재하는 컬럼만 선택
        ordered_columns = [col for col in ordered_columns if col in result_df.columns]
        result_df = result_df[ordered_columns]
        
        # 탭 생성
        comparison_tab_name = f"Comparison: Gene List ({len(datasets)} datasets)"
        table = self._create_data_tab(comparison_tab_name, sheet_type='comparison')
        self.populate_table(table, result_df)
        self._show_tab_of(table)
        self.logger.info(f"Gene list comparison completed: {len(result_df)} genes across {len(datasets)} datasets")

    def _show_meta_notice(self, level, title, text):
        """MetaAnalysisService 알림/오류를 GUI 대화상자로 표시."""
        box = {"information": QMessageBox.information,
               "critical": QMessageBox.critical}.get(level, QMessageBox.warning)
        box(self, title, text)

    def _compare_go_terms(self, datasets, params: Optional[Dict] = None):
        """GO Term Comparison — Union 병합 (meta 통계 없음; meta 는 Analysis → Meta-analysis)."""
        from services.meta_analysis_service import MetaAnalysisError, MetaAnalysisService

        if params is not None:
            term_ids = MetaAnalysisService.resolve_term_ids(params.get('term_ids') or None)
            if not term_ids:    # the dialog: "empty compares every term"
                term_ids = MetaAnalysisService.all_term_ids(datasets)
        else:   # 예전 프로젝트: Filter 패널의 term 목록
            criteria = self.filter_panel.get_filter_criteria()
            term_ids = MetaAnalysisService.resolve_term_ids(criteria.term_id_list,
                                                            criteria.gene_list)
        try:
            result = MetaAnalysisService(logger=self.logger).term_meta(
                datasets, term_ids, meta_stats=False)
        except MetaAnalysisError as e:
            self._show_meta_notice(e.level, e.title, e.text)
            return
        for n in result.notices:
            self._show_meta_notice(n.level, n.title, n.text)

        comp_dataset = result.to_dataset()
        table = self._create_data_tab(result.title, sheet_type='comparison')
        self.populate_table(table, result.table, comp_dataset)
        self._show_tab_of(table)

    def _show_tab_of(self, table):
        """Switch to the tab that holds ``table`` (a new comparison sheet)."""
        new_tab_index = self.data_tabs.indexOf(table)
        if new_tab_index >= 0:
            self.data_tabs.setCurrentIndex(new_tab_index)

    def _compare_statistics(self, datasets, params: Optional[Dict] = None):
        """Statistics 비교 — Common/Unique 병합 (meta 통계 없음; meta 는 Analysis → Meta-analysis).

        params: CompareDialog.params(). 없으면(예전 프로젝트) Filter 패널 기준값 + 기본 옵션.
        """
        from gui.compare_dialog import DEFAULTS
        from services.meta_analysis_service import MetaAnalysisError, MetaAnalysisService

        if params is None:
            criteria = self.filter_panel.get_filter_criteria()
            params = {**DEFAULTS, 'log2fc_min': criteria.log2fc_min,
                      'adj_pvalue_max': criteria.adj_pvalue_max}
        p = {**DEFAULTS, **params}
        try:
            result = MetaAnalysisService(logger=self.logger).gene_meta(
                datasets,
                log2fc_min=float(p['log2fc_min']),
                adj_pvalue_max=float(p['adj_pvalue_max']),
                common_only=bool(p['common_only']),
                include_unique=bool(p['include_unique']),
                cross_species=bool(p['cross_species']),
                meta_stats=False,
            )
        except MetaAnalysisError as e:
            self._show_meta_notice(e.level, e.title, e.text)
            return
        for n in result.notices:
            self._show_meta_notice(n.level, n.title, n.text)

        table = self._create_data_tab(result.title, sheet_type='comparison')
        self.populate_table(table, result.table)
        self._show_tab_of(table)

    def _update_comparison_panel_datasets(self):
        """데이터셋 목록이 바뀔 때 presenter가 부르는 훅.

        Compare / Integrate RNA + ATAC 는 대화상자를 열 때마다 현재 데이터셋을 읽으므로
        지금은 갱신할 패널 목록이 없다 (호출부 호환을 위해 남겨 둔다)."""


    
    def _on_analysis_requested(self, analysis_type: str):
        """분석 요청"""
        # GO Advanced Filter 요청인 경우
        if analysis_type == "go_advanced_filter":
            self._on_filter_go_results()
            return
        
        # Comparison 요청인 경우
        if analysis_type == "comparison":
            self._on_compare_datasets()
            return
        
        # 기존 분석 요청 (fisher, gsea 등)
        gene_list = self.filter_panel.get_gene_list()
        
        # Statistical filter 설정값 가져오기
        adj_pvalue_cutoff = self.filter_panel.adj_pvalue_input.value()
        log2fc_cutoff = self.filter_panel.log2fc_input.value()
        
        self.presenter.run_analysis(analysis_type, gene_list, adj_pvalue_cutoff, log2fc_cutoff)
    
    def _compare_preselect(self) -> List[str]:
        """Compare 대화상자에 미리 체크할 데이터셋: 트리에서 고른 것, 없으면 현재 데이터셋."""
        chosen = self.dataset_manager.selected_root_datasets()
        if len(chosen) >= 2:
            return chosen
        current = getattr(self.presenter.current_dataset, "name", None)
        return [current] if current else chosen

    def _compare_dialog_defaults(self) -> Dict:
        """기준값·유전자/term 목록은 Filter 패널 값으로 채우고, 옵션은 마지막 사용값."""
        criteria = self.filter_panel.get_filter_criteria()
        last = dict(getattr(self, '_last_compare_params', None) or {})
        out = {k: last[k] for k in ('common_only', 'include_unique', 'cross_species')
               if k in last}
        out['log2fc_min'] = criteria.log2fc_min
        out['adj_pvalue_max'] = criteria.adj_pvalue_max
        out['gene_list'] = list(criteria.gene_list or last.get('gene_list') or [])
        out['term_ids'] = list(criteria.term_id_list or last.get('term_ids') or [])
        return out

    def _on_compare_datasets(self, preselect: Optional[List[str]] = None):
        """Analysis → Compare Datasets / ▶ Compare… / 트리 'Compare selected…':
        대화상자에서 데이터셋·종류·옵션을 고른 뒤 'Comparison: …' 시트를 만든다."""
        from gui.compare_dialog import CompareDialog
        if not isinstance(preselect, (list, tuple)):   # e.g. a signal's bool argument
            preselect = None
        dialog = CompareDialog(self.presenter.datasets, self,
                               preselect=preselect if preselect is not None
                               else self._compare_preselect(),
                               defaults=self._compare_dialog_defaults())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        params = dialog.params()
        self._last_compare_params = params
        self._perform_basic_comparison(params['dataset_names'], params['comparison_type'], params)
    
    def _on_export_data(self):
        """데이터 내보내기"""
        file_path, file_filter = remembered_save_path(
            self, "Export Data", "", 
            "Excel Files (*.xlsx);;CSV Files (*.csv);;TSV Files (*.tsv)"
        )
        
        if file_path:
            current_tab = self.data_tabs.currentWidget()
            if isinstance(current_tab, QTableView):
                self.presenter.export_data(Path(file_path), current_tab)

    def _on_export_figure_bundle(self):
        """현재 plot 탭을 figure-atlas bundle로 export."""
        current_tab = self.data_tabs.currentWidget()
        if current_tab is None:
            QMessageBox.information(self, "No plot selected", "Open a plot tab first.")
            return

        if hasattr(current_tab, 'get_bundle_context'):
            context = current_tab.get_bundle_context()
            slug = context.get('figure_slug', 'figure_bundle')
            # 기본 이름 {slug}_bundle 제안, 사용자가 위치·이름 변경 가능
            path, _ = remembered_save_path(
                self, "Export Figure Bundle — choose folder name",
                f"{slug}_bundle", "Figure Bundle Folder (*)",
            )
            if not path:
                return
            try:
                if str(context.get('plot_type', '')).lower() not in FIG_ATLAS_PLOT_TYPES:
                    QMessageBox.information(
                        self, "Not mapped",
                        "This plot type has no fig-atlas contract mapping.")
                    return
                bundle_dir = export_fig_atlas_bundle(
                    context, path, slug, context.get('figure_title', 'Figure'))
                QMessageBox.information(
                    self, "Bundle exported", f"Bundle created at:\n{bundle_dir}")
            except Exception as exc:
                QMessageBox.critical(self, "Bundle export failed", str(exc))
            return

        QMessageBox.information(self, "Unsupported tab", "The current tab does not expose a bundle export context.")
    
    def _remove_tab_safely(self, index: int):
        """
        탭 제거 + tab_data 인덱스 재정렬.

        removeTab()이 currentChanged를 동기적으로 발화하기 때문에,
        tab_data를 먼저 정리한 뒤 실제 탭을 제거해야 _on_tab_changed가
        올바른 데이터를 읽을 수 있다.
        """
        # 1. 트리: 닫히는 시트 노드 제거
        self.dataset_manager.remove_sheet(index)
        # 트리: index보다 큰 child 노드의 tab_index를 1씩 당김
        for key in sorted(self.tab_data.keys()):
            if key > index:
                self.dataset_manager.update_sheet_tab_index(key, key - 1)

        # 2. tab_data: 제거 대상 삭제
        if index in self.tab_data:
            del self.tab_data[index]

        # 3. index보다 큰 키를 1씩 당김 (removeTab 후 탭 shift 반영)
        shifted: dict = {}
        for key, value in self.tab_data.items():
            shifted[key - 1 if key > index else key] = value
        self.tab_data = shifted

        # 4. 실제 탭 제거 (currentChanged 신호 발화)
        self.data_tabs.removeTab(index)

    def pin_plot_from_context(self, context: dict):
        """BasePlotDialog 계열이 호출: get_bundle_context() 로 범용 pinned 탭을 만든다.

        각 플롯 다이얼로그를 임베드 위젯으로 리팩터하지 않고도 plot_type + df + params
        만으로 재렌더되는 스냅샷 탭을 만든다(src/plots/registry.py).
        """
        from gui.pinned_plot_widget import PinnedPlotWidget

        cur = self.tab_data.get(self.data_tabs.currentIndex(), {})
        parent_ds = cur.get('parent_dataset')
        src_filter = (cur.get('filter_params')
                      if cur.get('sheet_type') == 'filtered' else None)

        plot_type = context.get('plot_type', '')
        params = context.get('plot_params') or {}
        label = context.get('figure_title') or context.get('figure_slug') or 'Plot'
        widget = PinnedPlotWidget(
            plot_type, context.get('dataframe'), params,
            figure_title=label, dataset_name=context.get('dataset_name', ''),
        )
        self._pin_plot_to_tab(widget, label, plot_type, params, parent_ds, src_filter)

    def _pin_plot_to_tab(self, widget, label: str, plot_type: str,
                          plot_params: dict, parent_dataset: str = None,
                          source_filter_params: dict = None):
        """Plot widget을 새 탭으로 고정.

        source_filter_params: plot이 filtered 시트에서 만들어졌으면 그 filter (복원 시
        부모 데이터셋에 재적용해 동일한 부분집합 위에 plot을 다시 그린다).
        """
        tab_index = self.data_tabs.addTab(widget, f"📈 {label}")
        # tab_data를 setCurrentIndex 전에 설정해야 _on_tab_changed에서 dock을 바로 업데이트할 수 있음
        self.tab_data[tab_index] = {
            'dataframe': None,
            'dataset': None,
            'parent_dataset': parent_dataset,
            'sheet_type': 'plot',
            'sheet_label': label,
            'filter_params': None,
            'comparison_params': None,
            'plot_type': plot_type,
            'plot_params': plot_params,
            'source_filter_params': source_filter_params,
            'plot_widget': widget,
        }
        self.data_tabs.setCurrentIndex(tab_index)
        if parent_dataset and hasattr(self, 'dataset_manager'):
            self.dataset_manager.add_sheet(parent_dataset, tab_index, label, 'plot')
        self.logger.info(f"Plot pinned to tab: {label} (type={plot_type})")

    def _on_tab_close_requested(self, index: int):
        """탭 닫기 요청"""
        if index > 0:  # 첫 번째 탭(Whole Dataset)은 닫지 않음
            self._remove_tab_safely(index)
            self._update_menu_states(self.presenter.fsm.current_state)
    
    # ── Keyword search (compact find bar) ──────────────────────────────────

    def _build_search_bar(self):
        """탭 바 우측 돋보기 + 접히는 라이브 키워드 검색 바를 구성한다."""
        self._search_bar = QFrame()
        self._search_bar.setFrameShape(QFrame.Shape.StyledPanel)
        self._search_bar.setVisible(False)
        h = QHBoxLayout(self._search_bar)
        h.setContentsMargins(6, 3, 6, 3)
        h.setSpacing(6)
        h.addWidget(QLabel("🔍"))
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText(
            "Find in this sheet — symbol / description…  (substring, case-insensitive)")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(lambda _t: self._search_debounce.start())
        h.addWidget(self._search_input, 1)
        self._search_count = QLabel("")
        self._search_count.setStyleSheet("color:#666;")
        h.addWidget(self._search_count)
        self._search_to_sheet_btn = QPushButton("→ Sheet")
        self._search_to_sheet_btn.setToolTip("Create a child sheet from the current matches")
        self._search_to_sheet_btn.clicked.connect(self._on_search_to_sheet)
        h.addWidget(self._search_to_sheet_btn)
        close_btn = QToolButton()
        close_btn.setText("✕")
        close_btn.setToolTip("Close (Esc)")
        close_btn.clicked.connect(self._close_search)
        h.addWidget(close_btn)

        self._search_hidden_table = None   # 현재 행 숨김이 적용된 QTableView
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(150)
        self._search_debounce.timeout.connect(self._apply_live_search)

        self._search_toggle_btn = QToolButton()
        self._search_toggle_btn.setText("🔍")
        self._search_toggle_btn.setCheckable(True)
        self._search_toggle_btn.setToolTip("Find in this sheet (Ctrl+F)")
        self._search_toggle_btn.clicked.connect(lambda: self._toggle_search())
        self.data_tabs.setCornerWidget(self._search_toggle_btn, Qt.Corner.TopRightCorner)

        self._find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        # 앱 전역: 어떤 위젯에 포커스가 있어도(테이블/필터 패널 등) Ctrl+F 가 검색을 연다.
        self._find_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._find_shortcut.activated.connect(lambda: self._toggle_search(True))
        esc_sc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self._search_input)
        esc_sc.activated.connect(self._close_search)

    def _search_table_and_col(self):
        """활성 탭이 데이터 테이블이면 (table, model, dataframe, 검색컬럼명), 아니면 None."""
        w = self.data_tabs.currentWidget()
        if not isinstance(w, QTableView):
            return None
        model = w.model()
        if model is None or not hasattr(model, 'dataframe'):
            return None
        df = model.dataframe()
        if df is None or df.shape[1] == 0:
            return None
        cols = list(df.columns)
        # 데이터셋 타입에 맞춘 검색 대상 컬럼 (프리젠터 _keyword_search_column 과 동일 방침):
        # GO/KEGG → term description, 그 외(DE·ATAC) → gene symbol 이 실용적 (gene_id 보다 우선).
        dt = getattr(self.presenter.current_dataset, 'dataset_type', None)
        # 심볼 컬럼은 데이터셋마다 'symbol' 또는 'gene_symbol'/'gene_name' 등으로 다르다.
        if dt == DatasetType.GO_ANALYSIS:
            prefer = ('description', 'term_id', 'symbol', 'gene_symbol', 'gene_name', 'gene_id')
        else:
            prefer = ('symbol', 'gene_symbol', 'gene_name', 'gene_id', 'description', 'term_id')
        col = next((c for c in prefer if c in cols), None)
        if col is None:
            col = next((c for c in cols if df[c].dtype == object), cols[0])
        return (w, model, df, col)

    def _toggle_search(self, show=None):
        want = (not self._search_bar.isVisible()) if show is None else bool(show)
        (self._open_search if want else self._close_search)()

    def _open_search(self):
        self._search_bar.setVisible(True)
        self._search_toggle_btn.setChecked(True)
        self._search_input.setFocus()
        self._search_input.selectAll()
        self._apply_live_search()

    def _close_search(self):
        self._reset_hidden_rows()
        self._search_bar.setVisible(False)
        self._search_toggle_btn.setChecked(False)

    def _reset_hidden_rows(self):
        t = self._search_hidden_table
        if isinstance(t, QTableView) and t.model() is not None:
            t.setUpdatesEnabled(False)
            for r in range(t.model().rowCount()):
                if t.isRowHidden(r):
                    t.setRowHidden(r, False)
            t.setUpdatesEnabled(True)
        self._search_hidden_table = None

    def _apply_live_search(self):
        """활성 테이블에서 검색어에 맞지 않는 행을 숨긴다(모델은 그대로 유지)."""
        if not self._search_bar.isVisible():
            return
        target = self._search_table_and_col()
        if target is None:
            self._reset_hidden_rows()
            self._search_count.setText("(not a table)")
            self._search_to_sheet_btn.setEnabled(False)
            return
        table, model, df, col = target
        if self._search_hidden_table is not None and self._search_hidden_table is not table:
            self._reset_hidden_rows()
        text = self._search_input.text().strip()
        total = len(df)
        table.setUpdatesEnabled(False)
        if not text:
            for r in range(total):
                if table.isRowHidden(r):
                    table.setRowHidden(r, False)
            n = total
        else:
            mask = df[col].astype(str).str.contains(
                text, case=False, na=False, regex=False).to_numpy()
            for r in range(total):
                table.setRowHidden(r, not mask[r])
            n = int(mask.sum())
        table.setUpdatesEnabled(True)
        self._search_hidden_table = table
        self._search_count.setText(f"{n:,} / {total:,}  ·  {col}")
        self._search_to_sheet_btn.setEnabled(bool(text) and n > 0)

    def _on_search_to_sheet(self):
        """현재 검색 결과를 keyword 레시피로 child sheet 생성(프로젝트 복원 지원)."""
        target = self._search_table_and_col()
        kw = self._search_input.text().strip()
        if target is None or not kw:
            return
        _t, _m, _df, col = target
        from models.data_models import FilterCriteria, FilterMode
        try:
            self.presenter.apply_filter(
                FilterCriteria(mode=FilterMode.KEYWORD, search_keyword=kw, search_column=col))
            self._close_search()  # 새 시트 탭으로 전환됨
        except Exception as e:
            QMessageBox.critical(self, "Search", f"Failed to create sheet:\n{e}")

    def _on_tab_changed(self, index: int):
        """탭 변경 시 메뉴 상태 및 current_dataset 업데이트"""
        # 검색 바가 열려 있으면 이전 탭의 행 숨김을 해제하고 닫는다 (탭마다 별도 검색)
        if getattr(self, '_search_bar', None) is not None and self._search_bar.isVisible():
            self._close_search()

        # 메뉴가 생성되었는지 확인
        if not hasattr(self, 'export_action'):
            return
        
        self._update_filter_target(index)
        if index >= 0:
            self._update_menu_states(self.presenter.fsm.current_state)
            
            # 탭에 저장된 dataset으로 current_dataset 업데이트
            if index in self.tab_data:
                dataset = self.tab_data[index]['dataset']
                if dataset is not None:
                    self.presenter.current_dataset = dataset
                    self.logger.info(f"Tab changed to index {index}: current_dataset updated to '{dataset.name}'")

            # 필터 패널 동적 섹션 + 시각화 메뉴 업데이트 (DatasetType 분기는 _update_atac_ui에서 통합)
            self._update_atac_ui(index)

            # 트리 선택 동기화
            self.dataset_manager.sync_selection(index)

            # ── Plot Settings Dock 업데이트 ────────────────────────────
            self._update_plot_settings_dock(index)

    def _update_filter_target(self, index: int):
        """Filter 패널의 'Applies to: 데이터셋 › 시트' 줄을 현재 탭으로 맞춘다."""
        if not hasattr(self, 'filter_panel'):
            return
        if index < 0:
            self.filter_panel.set_target(None)
            return
        sheet = self.data_tabs.tabText(index)
        dataset = (self.tab_data.get(index) or {}).get('dataset')
        name = getattr(dataset, 'name', None)
        self.filter_panel.set_target(f"{name} › {sheet}" if name and name != sheet else sheet)

    def _update_plot_settings_dock(self, index: int):
        """현재 탭이 plot 탭이면 우측 Settings Dock에 해당 위젯의 설정 패널을 표시"""
        if not hasattr(self, 'plot_settings_dock'):
            return

        entry = self.tab_data.get(index, {})
        if entry.get('sheet_type') == 'plot':
            plot_widget = entry.get('plot_widget')
            if plot_widget and hasattr(plot_widget, 'get_settings_panel'):
                new_panel = plot_widget.get_settings_panel()
                if new_panel is not None and new_panel is not self._current_settings_widget:
                    self.plot_settings_dock.setWidget(new_panel)
                    self._current_settings_widget = new_panel
                    # dock 제목을 plot 타입에 맞게 업데이트
                    plot_type = entry.get('plot_type', 'Plot')
                    self.plot_settings_dock.setWindowTitle(
                        f"{plot_type.capitalize()} Settings" if plot_type else "Plot Settings"
                    )
                if not self.plot_settings_dock.isVisible():
                    self.plot_settings_dock.show()
                return
        # 비-plot 탭 → dock 숨김
        self.plot_settings_dock.hide()
        self._current_settings_widget = None

    # ── Activity Bar ─────────────────────────────────────────────────

    def _build_activity_bar(self) -> QWidget:
        """Activity Bar 위젯 생성 (좌측 세로 아이콘 바)"""
        bar = QWidget()
        bar.setObjectName("ActivityBar")
        bar.setFixedWidth(44)
        bar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        bar.setStyleSheet("""
            QWidget#ActivityBar {
                background: #ebebeb;
                border-right: 1px solid #ccc;
            }
            QToolButton {
                background: transparent;
                border: none;
                color: #555;
                font-size: %spx;
                border-radius: 4px;
                padding: 6px 4px;
            }
            QToolButton:hover {
                background: #d6d6d6;
                color: #222;
            }
            QToolButton:checked {
                background: #cde4f5;
                color: #005a9e;
                border-left: 2px solid #0078d4;
            }
        """ % ACTIVITY_BAR_ICON_PX)
        bar_layout = QVBoxLayout(bar)
        bar_layout.setContentsMargins(2, 6, 2, 6)
        bar_layout.setSpacing(4)

        self._act_dataset_btn = QToolButton()
        self._act_dataset_btn.setText("≡")
        self._act_dataset_btn.setToolTip("Datasets")
        self._act_dataset_btn.setFixedSize(40, 40)
        self._act_dataset_btn.setCheckable(True)
        self._act_dataset_btn.setChecked(False)
        self._act_dataset_btn.clicked.connect(self._on_act_dataset_clicked)
        bar_layout.addWidget(self._act_dataset_btn)

        self._act_filter_btn = QToolButton()
        self._act_filter_btn.setText("⊟")
        self._act_filter_btn.setToolTip("Filter")
        self._act_filter_btn.setFixedSize(40, 40)
        self._act_filter_btn.setCheckable(True)
        self._act_filter_btn.setChecked(True)
        self._act_filter_btn.clicked.connect(self._on_act_filter_clicked)
        bar_layout.addWidget(self._act_filter_btn)

        bar_layout.addStretch()

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #ccc;")
        bar_layout.addWidget(sep)

        self._act_split_btn = QToolButton()
        self._act_split_btn.setText("∥")
        self._act_split_btn.setToolTip("Split View — show both panels")
        self._act_split_btn.setFixedSize(40, 40)
        self._act_split_btn.setCheckable(True)
        self._act_split_btn.setChecked(False)
        self._act_split_btn.clicked.connect(self._on_act_split_toggled)
        bar_layout.addWidget(self._act_split_btn)

        return bar

    def _on_act_dataset_clicked(self, checked: bool):
        """Datasets 패널 토글 (비분할 모드에서는 Filter와 상호 배타)"""
        if checked and not self._split_view_active:
            self._set_panel_visible(self.func_container, False, is_func=True)
            self._act_filter_btn.setChecked(False)
            self._menu_filter_action.setChecked(False)
        self._set_panel_visible(self.tree_container, checked, is_func=False)
        self._menu_datasets_action.setChecked(checked)

    def _on_act_filter_clicked(self, checked: bool):
        """Filter 패널 토글 (비분할 모드에서는 Datasets와 상호 배타)"""
        if checked and not self._split_view_active:
            self._set_panel_visible(self.tree_container, False, is_func=False)
            self._act_dataset_btn.setChecked(False)
            self._menu_datasets_action.setChecked(False)
        self._set_panel_visible(self.func_container, checked, is_func=True)
        self._menu_filter_action.setChecked(checked)

    def _on_act_split_toggled(self, checked: bool):
        """Split View 토글: 두 패널 동시 표시 ↔ 단일 패널"""
        self._split_view_active = checked
        self._menu_split_action.setChecked(checked)
        if checked:
            self._set_panel_visible(self.tree_container, True, is_func=False)
            self._set_panel_visible(self.func_container, True, is_func=True)
            self._act_dataset_btn.setChecked(True)
            self._act_filter_btn.setChecked(True)
            self._menu_datasets_action.setChecked(True)
            self._menu_filter_action.setChecked(True)
        else:
            # Filter만 유지, 트리 숨김
            self._set_panel_visible(self.tree_container, False, is_func=False)
            self._act_dataset_btn.setChecked(False)
            self._menu_datasets_action.setChecked(False)

    # ── View 메뉴 핸들러 ───────────────────────────────────────

    def _on_menu_datasets_toggled(self, checked: bool):
        """View > Panels > Datasets 메뉴 → activity bar로 위임"""
        self._act_dataset_btn.setChecked(checked)
        self._on_act_dataset_clicked(checked)

    def _on_menu_filter_toggled(self, checked: bool):
        """View > Panels > Filter 메뉴 → activity bar로 위임"""
        self._act_filter_btn.setChecked(checked)
        self._on_act_filter_clicked(checked)

    def _on_menu_split_toggled(self, checked: bool):
        """View > Panels > Split View 메뉴 → activity bar로 위임"""
        self._act_split_btn.setChecked(checked)
        self._on_act_split_toggled(checked)

    def _set_panel_visible(self, panel: QWidget, visible: bool, *, is_func: bool):
        """패널 표시/숨김 + splitter 크기 복원"""
        if visible == panel.isVisible():
            return
        if visible:
            sizes = self.main_splitter.sizes()
            panel.setVisible(True)
            width = (self._func_panel_width if is_func else self._tree_panel_width) or (280 if is_func else 200)
            idx = 1 if is_func else 0
            new_sizes = list(sizes)
            new_sizes[idx] = width
            new_sizes[2] = max(new_sizes[2] - width, 300)
            self.main_splitter.setSizes(new_sizes)
        else:
            sizes = self.main_splitter.sizes()
            idx = 1 if is_func else 0
            if sizes[idx] > 0:
                if is_func:
                    self._func_panel_width = sizes[idx]
                else:
                    self._tree_panel_width = sizes[idx]
            panel.setVisible(False)

    def _toggle_tree_panel(self):
        """레거시 호환 — activity bar로 위임"""
        checked = not self.tree_container.isVisible()
        self._act_dataset_btn.setChecked(checked)
        self._on_act_dataset_clicked(checked)

    def _toggle_func_panel(self):
        """레거시 호환 — activity bar로 위임"""
        checked = not self.func_container.isVisible()
        self._act_filter_btn.setChecked(checked)
        self._on_act_filter_clicked(checked)

    def _on_tree_sheet_selected(self, tab_index: int):
        """트리에서 시트 클릭 → 탭 활성화"""
        if 0 <= tab_index < self.data_tabs.count():
            self.data_tabs.setCurrentIndex(tab_index)

    def _on_file_dropped(self, file_path: str):
        """DatasetTreePanel 드롭 → 파일 로드"""
        self._load_dataset_with_name(file_path)

    def _on_dataset_tree_root_added(self, dataset_name: str):
        """루트 노드 추가 후 해당 dataset의 whole 시트를 트리에 등록"""
        self._update_enrichment_action()
        for tab_index, entry in self.tab_data.items():
            if (entry.get('sheet_type') == 'whole'
                    and entry.get('parent_dataset') == dataset_name
                    and self.dataset_manager._find_child_by_tab(tab_index) is None):
                sheet_label = self.data_tabs.tabText(tab_index)
                self.dataset_manager.add_sheet(dataset_name, tab_index, sheet_label, 'whole')

    def _update_atac_ui(self, tab_index: int):
        """
        현재 탭이 ATAC_SEQ 데이터셋이면:
          - FilterPanel의 ATAC 섹션 표시 및 annotation 드롭다운 갱신
          - Visualization 메뉴의 ATAC 전용 항목 활성화
        그 외에는 ATAC 섹션을 숨기고 메뉴 비활성화.
        """
        from models.data_models import DatasetType
        dataset = None
        if tab_index in self.tab_data:
            dataset = self.tab_data[tab_index]['dataset']

        # FilterPanel 갱신 (dataset type에 따라 섹션 동적 표시/숨김)
        if hasattr(self.filter_panel, 'update_for_dataset'):
            self.filter_panel.update_for_dataset(dataset)
        # 'Applies to:' — 데이터셋을 열거나 바꿔도 탭 자체는 그대로일 수 있어 여기서도 갱신
        self._update_filter_target(tab_index)

        # 메뉴 활성화와 툴팁은 services/capabilities.py가 한 곳에서 정한다
        self._refresh_capabilities()

    def _on_clear_log(self):
        """로그 지우기"""
        self.log_terminal.clear()
        self.log_buffer.clear()
    
    def _on_column_level_changed(self, level: str):
        """컬럼 표시 레벨 변경 - 모든 탭에 즉시 적용 (Comparison 탭 제외)"""
        self.column_display_level = level
        self.logger.info(f"Column display level changed to: {level}")
        
        # 모든 탭의 데이터를 다시 표시
        for tab_index in range(self.data_tabs.count()):
            # Comparison 탭은 건너뛰기
            tab_name = self.data_tabs.tabText(tab_index)
            if tab_name.startswith(("Comparison:", "Meta-analysis:")):
                continue
            
            if tab_index in self.tab_data:
                dataframe = self.tab_data[tab_index]['dataframe']
                dataset = self.tab_data[tab_index]['dataset']
                table = self.data_tabs.widget(tab_index)
                if isinstance(table, QTableView):
                    # 테이블 재구성
                    self._refresh_table(table, dataframe, dataset)
        
        self.status_label.setText(f"Column level: {level}")
    
    def _on_precision_changed(self, precision: int):
        """유효숫자 변경 - 모든 탭에 즉시 적용"""
        self.decimal_precision = precision
        self.logger.info(f"Decimal precision changed to: {precision}")
        
        # 모든 탭의 데이터를 다시 표시
        for tab_index in range(self.data_tabs.count()):
            if tab_index in self.tab_data:
                dataframe = self.tab_data[tab_index]['dataframe']
                dataset = self.tab_data[tab_index]['dataset']
                table = self.data_tabs.widget(tab_index)
                if isinstance(table, QTableView):
                    # 테이블 재구성
                    self._refresh_table(table, dataframe, dataset)
        
        self.status_label.setText(f"Precision: {precision} decimals")
    
    def _refresh_table(self, table: QTableView, dataframe: pd.DataFrame, dataset=None):
        """
        테이블 새로고침 (컬럼 레벨 및 정밀도 재적용)

        Args:
            table: QTableView
            dataframe: 원본 DataFrame
            dataset: Dataset 객체
        """
        if dataframe is None or dataframe.empty:
            return

        # 컬럼 필터링
        columns = self._filter_columns(dataframe.columns.tolist(), dataset)
        filtered_df = dataframe[columns]

        from models.standard_columns import StandardColumns
        scientific_columns = {
            StandardColumns.FDR, StandardColumns.ADJ_PVALUE,
            StandardColumns.PVALUE, StandardColumns.PVALUE_GO,
            StandardColumns.QVALUE
        }
        scientific_col_names = {col for col in columns if col in scientific_columns}

        model = table.model()
        # 컬럼 세트가 동일하면 포맷만 갱신(정밀도 변경), 다르면 모델 교체(컬럼레벨 변경)
        if (isinstance(model, DataFrameTableModel)
                and list(model.dataframe().columns) == list(columns)):
            model.set_params(self.decimal_precision, scientific_col_names)
        else:
            new_model = DataFrameTableModel(filtered_df, self.decimal_precision,
                                            scientific_col_names)
            table.setModel(new_model)
            table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
            table.horizontalHeader().setResizeContentsPrecision(200)
            table.resizeColumnsToContents()
    
    def _on_about(self):
        """About 다이얼로그"""
        dlg = QDialog(self)
        dlg.setWindowTitle("About CMG-SeqViewer")
        dlg.setWindowFlags(
            dlg.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        dlg.resize(520, 520)
        from utils.dialog_geometry import remember_geometry
        remember_geometry(dlg, "AboutDialog")

        root = QVBoxLayout(dlg)
        root.setContentsMargins(24, 24, 24, 16)
        root.setSpacing(12)

        # --- logo + title row ---
        top_row = QHBoxLayout()
        top_row.setSpacing(16)

        logo_label = QLabel()
        logo_path = Path(__file__).parent.parent.parent / "CMG.png"
        if logo_path.exists():
            pm = QPixmap(str(logo_path)).scaledToHeight(
                90, Qt.TransformationMode.SmoothTransformation
            )
            logo_label.setPixmap(pm)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter)
        top_row.addWidget(logo_label)

        title_label = QLabel(
            "<h2 style='margin:0;'>CMG-SeqViewer</h2>"
            f"<p style='margin:2px 0;'><b>Version {APP_VERSION}</b></p>"
            "<p style='margin:2px 0; color:#555;'>RNA-Seq Data Analysis &amp; Visualization</p>"
        )
        title_label.setWordWrap(True)
        title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(title_label, 1)
        root.addLayout(top_row)

        # --- feature text ---
        from PyQt6.QtWidgets import QTextBrowser
        body = QTextBrowser()
        body.setOpenExternalLinks(True)
        body.setReadOnly(True)
        body.setHtml(
            "<p><b>Key Features:</b></p>"
            "<ul>"
            "<li><b>Data Management:</b> Multi-dataset loading, Parquet database, Import Folder</li>"
            "<li><b>Filtering:</b> Gene list and statistical filtering with active tab support</li>"
            "<li><b>Statistical Analysis:</b> Fisher's Exact Test, GSEA Lite</li>"
            "<li><b>Visualizations:</b> Volcano plots, Heatmaps, PCA Plot, P-adj Histograms</li>"
            "<li><b>Comparison Tools:</b> Venn diagrams (2-3 datasets), Dataset statistics comparison</li>"
            "<li><b>🌡️ Multi-Group Heatmap:</b> LRT omnibus result → Z-score clustermap with "
            "group colour bars, gene cluster cutting, and CSV/Parquet export</li>"
            "</ul>"
            "<p><b>Advanced Features:</b></p>"
            "<ul>"
            "<li>Multi-Group: auto-detected from LRT CSV; gene-list filtering creates child sheets "
            "passable directly into the heatmap dialog</li>"
            "<li>PCA Plot — sample-level expression PCA (Ctrl+P)</li>"
            "<li>Import Folder — one-click pipeline output merging</li>"
            "<li>merge_db.py — CLI batch-merge tool</li>"
            "<li>Sig. Genes: padj &lt; 0.05 AND |log2FC| &gt; 1</li>"
            "<li>GO Clustering — grid-cell layout for readability</li>"
            "<li>Interactive tooltips with boundary detection</li>"
            "<li>Cell-level selection and clipboard support (Ctrl+C/V)</li>"
            "<li>Column display levels (Basic, DE Analysis, Full)</li>"
            "</ul>"
            "<p><b>Developed with:</b> Python, PyQt6, Pandas, Matplotlib, Seaborn, SciPy, NumPy</p>"
            "<p style='color:#777;'>&copy; 2025 ibs CMG NGS core</p>"
        )
        root.addWidget(body)

        # --- close button ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setFixedWidth(80)
        close_btn.clicked.connect(dlg.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

        dlg.exec()
    
    def _on_help_documentation(self):
        """Help documentation dialog"""
        dialog = HelpDialog(self)
        dialog.exec()
    
    def _on_visualization_requested(self, viz_type: str):
        """시각화 요청 처리"""
        try:
            # 현재 탭 확인
            current_index = self.data_tabs.currentIndex()
            if current_index < 0:
                QMessageBox.warning(self, "No Data", 
                                  "Please load a dataset first.")
                return
            
            # 현재 탭의 데이터 가져오기
            if current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", 
                                  "No data available in current tab.")
                return
            
            dataframe = self.tab_data[current_index]['dataframe']
            dataset = self.tab_data[current_index]['dataset']
            
            # Comparison 결과인지 확인 (dataset이 None인 경우)
            if dataset is None:
                QMessageBox.warning(self, "Invalid Data", 
                                  "Visualization is not available for comparison results.\n"
                                  "Please select a single dataset tab.")
                return
            
            # 필요한 컬럼 확인
            if viz_type == "volcano":
                required_cols = ['log2FC', 'padj']
            elif viz_type == "histogram":
                required_cols = ['padj']
            elif viz_type == "heatmap":
                required_cols = []  # Heatmap은 샘플 발현 데이터 자동 탐지
            elif viz_type == "pca":
                # PCA: per-sample 발현 컬럼이 있는 데이터셋이면 가능(DE + Multi-Group).
                # Multi-Group 은 metadata 의 sample_columns/sample_groups 를 넘겨
                # authoritative 샘플 선택 + 그룹별 색상을 쓴다.
                from models.data_models import DatasetType as _DT
                meta = getattr(dataset, 'metadata', {}) or {}
                allowed = dataset.dataset_type in (_DT.DIFFERENTIAL_EXPRESSION, _DT.MULTI_GROUP)
                if not allowed:
                    QMessageBox.warning(
                        self, "PCA — Unsupported Dataset",
                        "PCA Plot needs per-sample expression data.\n"
                        "Use a Differential Expression or Multi-Group dataset."
                    )
                    return
                dataset_name = dataset.name if hasattr(dataset, 'name') else ""
                dialog = PCADialog(
                    dataframe, dataset_name=dataset_name, parent=self,
                    sample_columns=meta.get('sample_columns'),
                    sample_groups=meta.get('sample_groups'),
                )
                dialog.exec()
                self.logger.info("Visualization opened: pca")
                return
            else:
                QMessageBox.warning(self, "Unknown Visualization", 
                                  f"Unknown visualization type: {viz_type}")
                return
            
            # DataFrame은 이미 표준 컬럼명을 사용하고 있음
            # 시각화 다이얼로그용으로 일부 컬럼명만 변경
            from models.standard_columns import StandardColumns
            
            df = dataframe.copy()
            rename_map = {
                StandardColumns.LOG2FC: 'log2FC',
                StandardColumns.ADJ_PVALUE: 'padj',
                StandardColumns.PVALUE: 'pvalue',
            }
            
            # 표준 컬럼명을 시각화용 이름으로 변경
            df = df.rename(columns=rename_map)
            
            # 필수 컬럼 확인 (heatmap 제외)
            if required_cols:
                missing_cols = [col for col in required_cols if col not in df.columns]
                if missing_cols:
                    # 디버깅: 사용 가능한 컬럼 표시
                    available = ', '.join(df.columns.tolist()[:10])  # 처음 10개만
                    QMessageBox.warning(self, "Missing Columns", 
                                      f"Required columns not found: {', '.join(missing_cols)}\n\n"
                                      f"Available columns: {available}...\n\n"
                                      "This dataset may not support this visualization.")
                    return
            
            # 현재 탭이 filtered 시트이면 그 filter 를 plot 원본으로 기록(복원 시 재적용)
            _cur_entry = self.tab_data.get(self.data_tabs.currentIndex(), {})
            _parent_ds = _cur_entry.get('parent_dataset')
            _src_filter = (_cur_entry.get('filter_params')
                           if _cur_entry.get('sheet_type') == 'filtered' else None)

            # 시각화 다이얼로그 열기
            if viz_type == "volcano":
                dialog = VolcanoPlotDialog(df, self)
                dialog.plot_pinned.connect(
                    lambda w, lbl, pt, pp, _pd=_parent_ds, _sf=_src_filter:
                        self._pin_plot_to_tab(w, lbl, pt, pp, _pd, _sf)
                )
                dialog.exec()
            elif viz_type == "histogram":
                dialog = PadjHistogramDialog(df, self)
                dialog.exec()
            elif viz_type == "heatmap":
                dialog = HeatmapDialog(df, self)
                dialog.plot_pinned.connect(
                    lambda w, lbl, pt, pp, _pd=_parent_ds, _sf=_src_filter:
                        self._pin_plot_to_tab(w, lbl, pt, pp, _pd, _sf)
                )
                dialog.exec()
            
            self.logger.info(f"Visualization opened: {viz_type}")
            
        except Exception as e:
            self.logger.error(f"Visualization failed: {e}")
            QMessageBox.critical(self, "Visualization Error", 
                               f"Failed to create visualization:\n{str(e)}")
    
    def _on_multi_group_heatmap(self):
        """Multi-Group Heatmap 다이얼로그 열기"""
        try:
            current_index = self.data_tabs.currentIndex()
            if current_index < 0 or current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", "Please load a dataset first.")
                return
            dataset = self.tab_data[current_index]['dataset']
            from models.data_models import DatasetType as _DT
            if dataset is None or dataset.dataset_type != _DT.MULTI_GROUP:
                QMessageBox.warning(
                    self, "Multi-Group Dataset Required",
                    "Multi-Group Heatmap is only available for Multi-Group datasets.\n"
                    "Load a multi_group_result.csv (LRT omnibus result) file first."
                )
                return
            from gui.multi_group_heatmap_dialog import MultiGroupHeatmapDialog
            dialog = MultiGroupHeatmapDialog(dataset, parent=self)
            dialog.exec()
            self.logger.info("Visualization opened: multi_heatmap")
        except Exception as e:
            self.logger.error(f"Multi-Group Heatmap failed: {e}")
            QMessageBox.critical(self, "Error", f"Failed to open Multi-Group Heatmap:\n{str(e)}")

    def _on_composition_plot(self):
        """Cell-Type Composition 다이얼로그 열기."""
        try:
            current_index = self.data_tabs.currentIndex()
            if current_index < 0 or current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", "Please load a dataset first.")
                return
            dataset = self.tab_data[current_index]['dataset']
            from models.data_models import DatasetType as _DT
            if dataset is None or dataset.dataset_type != _DT.COMPOSITION:
                QMessageBox.warning(
                    self, "Composition Dataset Required",
                    "Cell-Type Composition is only available for composition datasets.\n"
                    "Load a propeller/limma result containing cell_type, "
                    "PropMean.<condition>, PropRatio and FDR."
                )
                return
            from gui.composition_dialog import CompositionDialog
            dialog = CompositionDialog(dataset, parent=self)
            dialog.exec()
            self.logger.info("Visualization opened: composition")
        except Exception as e:
            self.logger.error(f"Cell-Type Composition failed: {e}")
            QMessageBox.critical(self, "Error", f"Failed to open Cell-Type Composition:\n{str(e)}")

    def _on_expression_summary(self):
        """Gene × Cell-Type Expression 다이얼로그 열기."""
        try:
            current_index = self.data_tabs.currentIndex()
            if current_index < 0 or current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", "Please load a dataset first.")
                return
            entry = self.tab_data.get(current_index, {})
            dataset = entry.get('dataset')
            from models.data_models import DatasetType as _DT
            if dataset is None or dataset.dataset_type != _DT.EXPRESSION_SUMMARY:
                QMessageBox.warning(
                    self, "Expression Summary Required",
                    "Gene × Cell-Type Expression is only available for expression_summary "
                    "datasets.\nImport a HypoMap-style wide mean/pct bundle via the "
                    "database (manifest dataset_type: expression_summary)."
                )
                return

            # 필터 시트에서 열면 루트의 full matrix를 쓰되, gene 추가/검색 범위는
            # 현재 필터 시트의 gene 목록으로 제한한다.
            root_name = entry.get('parent_dataset')
            source_dataset = self.presenter.datasets.get(root_name) if root_name else None
            if source_dataset is None:
                source_dataset = dataset
            initial_genes = None
            allowed_genes = None
            if entry.get('sheet_type') == 'filtered' and dataset.dataframe is not None:
                df = dataset.dataframe
                gid_col = 'gene_id' if 'gene_id' in df.columns else None
                if gid_col:
                    vals = [str(v).strip() for v in df[gid_col].dropna().unique()]
                    vals = [v for v in vals if v and v.lower() != 'nan']
                    if vals:
                        allowed_genes = vals
                        initial_genes = vals

            from gui.expression_summary_dialog import ExpressionSummaryDialog
            dialog = ExpressionSummaryDialog(
                dataset, parent=self, source_dataset=source_dataset,
                initial_genes=initial_genes, allowed_genes=allowed_genes)
            dialog.exec()
            self.logger.info("Visualization opened: expression_summary")
        except Exception as e:
            self.logger.error(f"Expression Summary failed: {e}")
            QMessageBox.critical(self, "Error", f"Failed to open Expression Summary:\n{str(e)}")

    def _on_expression_distribution(self):
        """Gene Expression Distribution (violin/box) 다이얼로그 열기."""
        try:
            current_index = self.data_tabs.currentIndex()
            if current_index < 0 or current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", "Please load a dataset first.")
                return
            dataset = self.tab_data[current_index].get('dataset')
            from models.data_models import DatasetType as _DT
            if dataset is None or dataset.dataset_type != _DT.EXPRESSION_DISTRIBUTION:
                QMessageBox.warning(
                    self, "Expression Distribution Required",
                    "Gene Expression Distribution is only available for "
                    "expression_distribution datasets.\nImport a pseudobulk/quantile "
                    "bundle (manifest dataset_type: expression_distribution)."
                )
                return
            from gui.expression_distribution_dialog import ExpressionDistributionDialog
            dialog = ExpressionDistributionDialog(dataset, parent=self)
            dialog.exec()
            self.logger.info("Visualization opened: expression_distribution")
        except Exception as e:
            self.logger.error(f"Expression Distribution failed: {e}")
            QMessageBox.critical(
                self, "Error", f"Failed to open Expression Distribution:\n{str(e)}")

    def _on_gene_expression_bar(self):
        """Gene Expression Bar+Scatter (Grouped) 다이얼로그 열기.

        현재 탭의 데이터셋에 샘플별 발현 컬럼이 있어야 한다. filtered DE 시트에서
        소수 유전자를 그룹별 막대(mean)+개별 점으로 비교하는 데 가장 유용하다.
        """
        try:
            current_index = self.data_tabs.currentIndex()
            if current_index < 0 or current_index not in self.tab_data:
                QMessageBox.warning(self, "No Data", "Please open a dataset tab first.")
                return
            dataset = self.tab_data[current_index]['dataset']
            if dataset is None or dataset.dataframe is None or dataset.dataframe.empty:
                QMessageBox.warning(self, "No Data", "The current tab has no data.")
                return

            from gui.gene_expression_bar_dialog import GeneExpressionBarDialog
            # 부모 데이터셋 이름("CTX200A vs CTX0A DE")을 그룹 라벨 시드 힌트로 전달
            # (filtered 시트는 자기 이름에 그룹 정보가 없으므로 부모 이름이 핵심 단서)
            name_hint = self.tab_data[current_index].get('parent_dataset') or dataset.name
            dialog = GeneExpressionBarDialog(dataset, parent=self, name_hint=name_hint)
            if not dialog.has_data:
                QMessageBox.warning(
                    self, "No Sample Columns",
                    "This plot needs per-sample expression columns "
                    "(e.g. Ctrl_1, Ctrl_2, Treat_1 ...).\n\n"
                    "The current dataset has none that could be detected. "
                    "Open a DE dataset (or its Filtered sheet) that keeps sample-level counts."
                )
                return
            dialog.exec()
            self.logger.info("Visualization opened: gene_expression_bar")
        except Exception as e:
            self.logger.error(f"Gene Expression Bar failed: {e}", exc_info=True)
            QMessageBox.critical(self, "Error", f"Failed to open Gene Expression Bar plot:\n{str(e)}")

    def _on_dotplot_requested(self):
        """Dot Plot 시각화 (Comparison Data)"""
        # 현재 탭이 Comparison sheet인지 확인
        current_index = self.data_tabs.currentIndex()
        current_tab_name = self.data_tabs.tabText(current_index)

        # GO Term Comparison 탭이면 GO/KEGG Dot Plot으로 안내
        if current_tab_name.startswith(("Comparison: GO Terms", "Meta-analysis: GO Terms")):
            QMessageBox.information(
                self,
                "Use GO/KEGG Dot Plot",
                "This tab contains GO Term Comparison data.\n\n"
                "Please use:  Visualization → 🧬 GO/KEGG Dot Plot"
            )
            return
        
        if not current_tab_name.startswith(("Comparison: Statistics", "Comparison: Gene List",
                                            "Meta-analysis: Genes")):
            QMessageBox.warning(self, "Invalid Tab", 
                              "Please open a Comparison sheet (Statistics or Gene List) to create a Dot Plot.")
            return
        
        # 현재 탭에서 DataFrame 가져오기
        try:
            current_table = self.data_tabs.widget(current_index)
            model = current_table.model() if isinstance(current_table, QTableView) else None
            if not isinstance(model, DataFrameTableModel):
                return

            # 모델의 표시용 DataFrame 사용 (dtype 보존)
            comparison_df = model.dataframe().copy()

            # Dot Plot dialog 생성
            dialog = DotPlotDialog(comparison_df, self)
            dialog.exec()
            
        except Exception as e:
            self.logger.error(f"Failed to create Dot Plot: {e}", exc_info=True)
            QMessageBox.critical(self, "Error", 
                               f"Failed to create Dot Plot:\n{str(e)}")
    
    def _on_venn_diagram(self):
        """Venn Diagram 시각화"""
        # 현재 탭 이름 확인
        current_tab_name = self.data_tabs.tabText(self.data_tabs.currentIndex())
        
        # Comparison sheet인 경우
        if current_tab_name.startswith(("Comparison: Statistics", "Meta-analysis: Genes")):
            self._create_venn_from_comparison_sheet()
            return
        
        # 일반적인 경우: 2-3개 데이터셋 선택
        all_datasets = list(self.presenter.datasets.values())
        
        if len(all_datasets) < 2:
            QMessageBox.warning(self, "Insufficient Datasets", 
                              "Please load at least 2 datasets to create a Venn diagram.")
            return
        
        if len(all_datasets) > 3:
            # 사용자에게 선택하도록 요청
            from PyQt6.QtWidgets import QDialog, QVBoxLayout, QListWidget, QDialogButtonBox
            
            dialog = QDialog(self)
            dialog.setWindowTitle("Select Datasets for Venn Diagram")
            dialog.setWindowFlags(
                dialog.windowFlags()
                | Qt.WindowType.WindowMaximizeButtonHint
                | Qt.WindowType.WindowMinimizeButtonHint
            )
            dialog.setMinimumWidth(400)
            from utils.dialog_geometry import remember_geometry
            remember_geometry(dialog, "VennDatasetSelect")

            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Select 2 or 3 datasets to compare:"))
            
            list_widget = QListWidget()
            list_widget.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
            for ds in all_datasets:
                list_widget.addItem(ds.name)
            layout.addWidget(list_widget)
            
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            
            if dialog.exec() == QDialog.DialogCode.Accepted:
                selected_indices = [list_widget.row(item) for item in list_widget.selectedItems()]
                
                if len(selected_indices) < 2 or len(selected_indices) > 3:
                    QMessageBox.warning(self, "Invalid Selection", 
                                      "Please select 2 or 3 datasets.")
                    return
                
                selected_datasets = [all_datasets[i] for i in selected_indices]
            else:
                return
        else:
            selected_datasets = all_datasets[:3] if len(all_datasets) == 3 else all_datasets
        
        try:
            dialog = VennDiagramDialog(selected_datasets, self)
            dialog.exec()
        except Exception as e:
            self.logger.error(f"Failed to create Venn diagram: {e}")
            QMessageBox.critical(self, "Venn Diagram Error",
                               f"Failed to create Venn diagram:\n{str(e)}")

    def _prompt_dataset_selection(self, datasets, title, prompt, min_count=2):
        """다중 데이터셋 선택 팝업. 선택된 Dataset 리스트 반환, 취소/미달 시 None.

        Args:
            datasets: 선택 후보 Dataset 리스트
            title: 다이얼로그 제목
            prompt: 안내 문구
            min_count: 최소 선택 개수
        """
        from PyQt6.QtWidgets import QDialog, QListWidget, QDialogButtonBox

        select_dialog = QDialog(self)
        select_dialog.setWindowTitle(title)
        select_dialog.setWindowFlags(
            select_dialog.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        select_dialog.setMinimumWidth(420)
        from utils.dialog_geometry import remember_geometry
        remember_geometry(select_dialog, f"DatasetSelectPrompt/{title}")

        layout = QVBoxLayout(select_dialog)
        layout.addWidget(QLabel(prompt))

        list_widget = QListWidget()
        list_widget.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        for ds in datasets:
            list_widget.addItem(ds.name)
        for i in range(list_widget.count()):
            list_widget.item(i).setSelected(True)
        layout.addWidget(list_widget)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(select_dialog.accept)
        buttons.rejected.connect(select_dialog.reject)
        layout.addWidget(buttons)

        if select_dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        selected_indices = [list_widget.row(item) for item in list_widget.selectedItems()]
        if len(selected_indices) < min_count:
            QMessageBox.warning(self, "Invalid Selection",
                                f"{min_count}개 이상의 데이터셋을 선택하세요.")
            return None

        return [datasets[i] for i in selected_indices]

    def _on_da_peak_overlap(self):
        """ATAC-seq DA 데이터셋 간 peak_id(좌표) 기반 overlap 분석.

        2-3개 → Venn Diagram(peak_id 키), 4개 이상 → UpSet Plot.
        전제: 비교 대상 데이터셋들이 같은 consensus peak set에서 나와야 유효함.
        """
        atac_datasets = [
            ds for ds in self.presenter.datasets.values()
            if ds.dataset_type == DatasetType.ATAC_SEQ
        ]

        if len(atac_datasets) < 2:
            QMessageBox.warning(
                self, "Insufficient Datasets",
                "DA Peak Overlap 분석에는 ATAC-seq 데이터셋이 2개 이상 필요합니다.\n"
                "(현재 로드된 ATAC-seq 데이터셋: "
                f"{len(atac_datasets)}개)"
            )
            return

        selected_datasets = self._prompt_dataset_selection(
            atac_datasets,
            "Select ATAC-seq Datasets for Peak Overlap",
            "비교할 ATAC-seq 데이터셋을 2개 이상 선택하세요.\n"
            "(같은 peak set/consensus peak에서 나온 결과여야 비교가 유효합니다)",
        )
        if selected_datasets is None:
            return

        try:
            if len(selected_datasets) <= 3:
                dialog = VennDiagramDialog(selected_datasets, self)
            else:
                dialog = UpsetPlotDialog(selected_datasets, self)
            dialog.exec()
        except Exception as e:
            self.logger.error(f"Failed to create DA peak overlap plot: {e}")
            QMessageBox.critical(self, "DA Peak Overlap Error",
                               f"Failed to create overlap plot:\n{str(e)}")

    def _on_count_summary_requested(self):
        """여러 DE/DA 데이터셋의 유의 up/down 개수를 누적 막대로 집계."""
        from models.standard_columns import StandardColumns
        candidates = [
            ds for ds in self.presenter.datasets.values()
            if ds.dataset_type in (DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.ATAC_SEQ)
            and ds.dataframe is not None
            and StandardColumns.LOG2FC in ds.dataframe.columns
            and StandardColumns.ADJ_PVALUE in ds.dataframe.columns
        ]
        if len(candidates) < 2:
            QMessageBox.warning(
                self, "Insufficient Datasets",
                "Count Summary에는 log2FC·adj_pvalue를 가진 DE/DA 데이터셋이 "
                f"2개 이상 필요합니다. (현재: {len(candidates)}개)"
            )
            return

        selected = self._prompt_dataset_selection(
            candidates,
            "Select DE/DA Datasets for Count Summary",
            "집계할 DE/DA 데이터셋을 2개 이상 선택하세요.",
        )
        if selected is None:
            return

        try:
            from gui.count_summary_dialog import CountSummaryDialog
            CountSummaryDialog(selected, self).exec()
        except Exception as e:
            self.logger.error(f"Failed to create count summary plot: {e}", exc_info=True)
            QMessageBox.critical(self, "Count Summary Error",
                               f"Failed to create count summary:\n{str(e)}")

    def _on_annotation_comparison_requested(self):
        """여러 ATAC 데이터셋의 annotation 분포를 누적 막대로 비교."""
        from models.standard_columns import StandardColumns
        candidates = [
            ds for ds in self.presenter.datasets.values()
            if ds.dataset_type == DatasetType.ATAC_SEQ
            and ds.dataframe is not None
            and StandardColumns.ANNOTATION in ds.dataframe.columns
            and not ds.dataframe[StandardColumns.ANNOTATION].isna().all()
        ]
        if len(candidates) < 2:
            QMessageBox.warning(
                self, "Insufficient Datasets",
                "Annotation Comparison에는 'annotation' 컬럼을 가진 ATAC-seq 데이터셋이 "
                f"2개 이상 필요합니다. (현재: {len(candidates)}개)"
            )
            return

        selected = self._prompt_dataset_selection(
            candidates,
            "Select ATAC-seq Datasets for Annotation Comparison",
            "비교할 ATAC-seq 데이터셋을 2개 이상 선택하세요.",
        )
        if selected is None:
            return

        try:
            from gui.annotation_comparison_dialog import AnnotationComparisonDialog
            AnnotationComparisonDialog(selected, self).exec()
        except Exception as e:
            self.logger.error(f"Failed to create annotation comparison plot: {e}", exc_info=True)
            QMessageBox.critical(self, "Annotation Comparison Error",
                               f"Failed to create annotation comparison:\n{str(e)}")

    def _update_enrichment_action(self):
        """P2-1: DE 데이터셋이 하나라도 있으면 enrichment 메뉴 활성.

        다이얼로그의 소스 ① 탭이 presenter.datasets의 모든 DE를 나열하므로
        현재-데이터셋 타입이 아니라 DE 존재 여부 기준으로 활성화한다.
        로드/등록/제거 시 각각 갱신된다 (dataset_loaded 시그널 + 트리 이벤트).
        """
        self._refresh_capabilities()

    # action attribute → services.capabilities key
    _CAPABILITY_ACTIONS = {
        "enrichment_action": "enrichment", "compare_action": "compare",
        "meta_analysis_action": "meta_analysis", "cluster_go_action": "cluster_go",
        "filter_go_action": "filter_go", "integrate_action": "integrate",
        "volcano_action": "volcano", "histogram_action": "histogram",
        "heatmap_action": "heatmap", "pca_action": "pca",
        "multi_heatmap_action": "multi_group_heatmap",
        "composition_action": "composition",
        "expression_summary_action": "expression_summary",
        "expression_distribution_action": "expression_distribution",
        "go_dotplot_action": "go_dotplot", "go_barplot_action": "go_barplot",
        "go_network_action": "go_cluster_dot",
        "genomic_dist_action": "genomic_distribution",
        "tss_distance_action": "tss_distance", "ma_plot_action": "ma_plot",
        "motif_enrichment_action": "motif_plot", "tf_footprint_action": "footprint_plot",
        "chromvar_action": "chromvar_plot", "dotplot_action": "comparison_dot",
        "venn_action": "venn", "da_peak_overlap_action": "da_peak_overlap",
        "count_summary_action": "count_summary",
        "annotation_compare_action": "annotation_compare",
        "meta_volcano_action": "meta_volcano", "meta_forest_action": "meta_forest",
        "quadrant_plot_action": "quadrant_plot",
        "concordance_heatmap_action": "concordance_heatmap",
        "concordance_summary_action": "concordance_summary",
        "integrated_volcano_action": "integrated_volcano",
        "da_deg_association_action": "da_deg_association",
        "tf_integration_action": "tf_integration", "tf_plot_action": "tf_plot",
    }

    def _capability_context(self):
        """What services.capabilities judges: the open tab and every loaded dataset."""
        from services.capabilities import Context
        # self.__dict__, not hasattr: this also runs while the window is being built
        tabs = self.__dict__.get("data_tabs")
        index = tabs.currentIndex() if tabs is not None else -1
        entry = self.__dict__.get("tab_data", {}).get(index, {}) if index >= 0 else {}
        columns = ()
        widget = self.data_tabs.widget(index) if index >= 0 else None
        model = widget.model() if isinstance(widget, QTableView) else None
        if isinstance(model, DataFrameTableModel) and model.dataframe() is not None:
            columns = tuple(str(c) for c in model.dataframe().columns)
        full = entry.get("dataframe")          # the shown table may hide columns
        if full is not None:
            columns += tuple(str(c) for c in full.columns if str(c) not in columns)
        return Context(current=entry.get("dataset"), current_columns=columns,
                       tab_title=tabs.tabText(index) if index >= 0 else "",
                       loaded=tuple(self.presenter.datasets.values()))

    def _refresh_capabilities(self):
        """Enable each analysis action the data allows; a disabled one says why."""
        actions = {a: self.__dict__[a] for a in self._CAPABILITY_ACTIONS if a in self.__dict__}
        if not actions:
            return                                  # the menus are not built yet
        from services.capabilities import LIMITED, capabilities
        caps = {c.key: c for c in capabilities(self._capability_context())}
        originals = self.__dict__.setdefault("_capability_tooltips", {})
        for attr, key in self._CAPABILITY_ACTIONS.items():
            action = actions.get(attr)
            cap = caps.get(key)
            if action is None or cap is None:
                continue
            if attr not in originals:
                tip = action.toolTip()       # Qt's default tooltip is the action's text
                plain = action.text().replace("&", "").replace("...", "").strip()
                originals[attr] = "" if tip.replace("...", "").strip() == plain else tip
            action.setEnabled(cap.available)
            if not cap.available:
                tip = "Not available: " + " ".join(cap.reasons)
            elif cap.state == LIMITED:
                tip = "\n".join(filter(None, [originals[attr], "Limited: " + " ".join(cap.reasons)]))
            else:
                tip = originals[attr]
            action.setToolTip(tip)

    def _on_available_analyses(self):
        """Help → Available Analyses: every analysis, what it needs, and why not."""
        from gui.available_analyses_dialog import AvailableAnalysesDialog
        from services.capabilities import capabilities
        AvailableAnalysesDialog(capabilities(self._capability_context()), self).exec()

    def _on_enrichment_analysis(self):
        """GO/KEGG Enrichment Analysis 다이얼로그 (plan §10-2)."""
        try:
            from gui.enrichment_analysis_dialog import EnrichmentAnalysisDialog
            dlg = EnrichmentAnalysisDialog(self, parent=self)
            dlg.exec()
        except Exception as e:
            self.logger.error(f"Enrichment analysis failed to open: {e}", exc_info=True)
            QMessageBox.warning(self, "GO/KEGG Enrichment",
                                f"Failed to open the analysis dialog:\n{str(e)}")

    def _on_meta_volcano_requested(self):
        """현재 Meta-analysis 시트의 메타 통계로 Meta Volcano 생성."""
        current = self.data_tabs.currentWidget()
        model = current.model() if isinstance(current, QTableView) else None
        df = model.dataframe() if isinstance(model, DataFrameTableModel) else None
        if df is None or 'meta_pvalue_fisher' not in df.columns:
            QMessageBox.warning(
                self, "No Meta-Analysis Data",
                "Meta Volcano runs on a 'Meta-analysis' sheet (meta statistics columns).\n"
                "Run Analysis → Meta-analysis (across experiments) on 2 or more datasets first."
            )
            return
        try:
            from gui.meta_volcano_dialog import MetaVolcanoDialog
            MetaVolcanoDialog(df, self).exec()
        except Exception as e:
            self.logger.error(f"Failed to create meta volcano plot: {e}", exc_info=True)
            QMessageBox.critical(self, "Meta Volcano Error",
                               f"Failed to create meta volcano:\n{str(e)}")

    def _on_meta_forest_requested(self):
        """현재 Meta-analysis: Genes 시트에서 선택한(없으면 가장 유의한) 유전자의 forest plot."""
        current = self.data_tabs.currentWidget()
        model = current.model() if isinstance(current, QTableView) else None
        df = model.dataframe() if isinstance(model, DataFrameTableModel) else None
        if (df is None or 'meta_pvalue_fisher' not in df.columns
                or not any(str(c).endswith('_log2FC') for c in df.columns)):
            QMessageBox.warning(
                self, "No Meta-Analysis Data",
                "The forest plot runs on a 'Meta-analysis: Genes' sheet.\n"
                "Run Analysis → Meta-analysis (across experiments) on 2 or more DE "
                "datasets first.")
            return
        gene = ""
        index = current.currentIndex()
        if index.isValid() and 0 <= index.row() < len(df):
            row = df.iloc[index.row()]
            gene = str(row.get('symbol') if pd.notna(row.get('symbol', None))
                       else row.get('gene_id', '') or '')
        td = self.tab_data.get(self.data_tabs.currentIndex()) or {}
        dataset = td.get('dataset')
        recipe = (td.get('analysis_recipe')
                  or (getattr(dataset, 'metadata', None) or {}).get('meta_recipe')
                  or (getattr(dataset, 'metadata', None) or {}).get('analysis_recipe') or {})
        try:
            from gui.meta_forest_dialog import MetaForestDialog, not_combined_datasets
            MetaForestDialog(df, self, gene=gene,
                             not_combined=not_combined_datasets(recipe)).exec()
        except Exception as e:
            self.logger.error(f"Failed to create forest plot: {e}", exc_info=True)
            QMessageBox.critical(self, "Forest Plot Error",
                                 f"Failed to create the forest plot:\n{str(e)}")

    def _create_venn_from_comparison_sheet(self):
        """Comparison sheet에서 Venn diagram 생성"""
        try:
            # 현재 테이블에서 데이터 가져오기
            current_table = self.data_tabs.currentWidget()
            model = current_table.model() if isinstance(current_table, QTableView) else None
            if not isinstance(model, DataFrameTableModel):
                QMessageBox.warning(self, "No Data", "No comparison data available.")
                return

            if model.rowCount() == 0:
                QMessageBox.warning(self, "No Data", "Comparison sheet is empty.")
                return

            # 모델의 표시용 DataFrame 사용 (dtype 보존)
            comparison_df = model.dataframe().copy()

            # Venn dialog 생성
            dialog = VennDiagramFromComparisonDialog(comparison_df, self)
            dialog.exec()
            
        except Exception as e:
            self.logger.error(f"Failed to create Venn diagram from comparison sheet: {e}", exc_info=True)
            QMessageBox.critical(self, "Error", 
                               f"Failed to create Venn diagram:\n{str(e)}")
    
    def _handle_table_key_press(self, event, table):
        """테이블에서 Ctrl+C (복사) 및 Ctrl+V (붙여넣기) 처리"""
        from PyQt6.QtGui import QKeyEvent, QClipboard
        from PyQt6.QtCore import Qt
        
        # Ctrl+C: 복사
        if event.key() == Qt.Key.Key_C and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self._copy_selection(table)
        # Ctrl+V: 붙여넣기
        elif event.key() == Qt.Key.Key_V and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self._paste_selection(table)
        else:
            # 기본 동작 수행
            QTableView.keyPressEvent(table, event)

    def _copy_selection(self, table):
        """선택된 셀들을 클립보드에 복사 (Excel 형식)"""
        model = table.model()
        sel_model = table.selectionModel()
        if model is None or sel_model is None:
            return
        indexes = sel_model.selectedIndexes()
        if not indexes:
            return

        # 선택된 셀을 (행, 열)로 그룹핑 — selectedIndexes()는 순서를 보장하지 않음
        cells = {}
        for idx in indexes:
            cells.setdefault(idx.row(), {})[idx.column()] = \
                model.data(idx, Qt.ItemDataRole.DisplayRole) or ""

        copied_data = []
        for row in sorted(cells):
            row_cells = cells[row]
            row_data = [str(row_cells[col]) for col in sorted(row_cells)]
            copied_data.append("\t".join(row_data))

        # 클립보드에 복사 (탭으로 열 구분, 줄바꿈으로 행 구분)
        clipboard_text = "\n".join(copied_data)
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(clipboard_text)

        self.logger.info(f"Copied {len(copied_data)} rows to clipboard")
    
    def _paste_selection(self, table):
        """클립보드 내용을 gene list 입력란에 붙여넣기"""
        from PyQt6.QtWidgets import QApplication
        
        clipboard_text = QApplication.clipboard().text()
        if not clipboard_text:
            return
        
        # Gene list로 추정되는 경우 filter panel의 gene list에 추가
        # 줄바꿈 또는 탭으로 구분된 텍스트
        genes = []
        for line in clipboard_text.split('\n'):
            # 탭으로 구분된 경우 첫 번째 열만 사용 (gene_id 또는 symbol)
            parts = line.strip().split('\t')
            if parts and parts[0]:
                genes.append(parts[0])
        
        if genes:
            # FilterPanel의 gene list에 추가
            current_text = self.filter_panel.gene_input.toPlainText()
            if current_text:
                new_text = current_text + '\n' + '\n'.join(genes)
            else:
                new_text = '\n'.join(genes)
            
            self.filter_panel.gene_input.setPlainText(new_text)
            self.logger.info(f"Pasted {len(genes)} genes to filter panel")
            QMessageBox.information(self, "Paste Complete", 
                                  f"{len(genes)} genes pasted to Gene List input")
    
    def _load_recent_files(self):
        """최근 파일 히스토리 로드"""
        try:
            import json
            import os
            config_path = os.path.join(os.path.expanduser("~"), ".rna_seq_viewer_recent.json")
            if os.path.exists(config_path):
                with open(config_path, 'r', encoding='utf-8') as f:
                    self.recent_files = json.load(f)
                    # 최대 개수 제한
                    self.recent_files = self.recent_files[:self.max_recent_files]
        except Exception as e:
            self.logger.warning(f"Failed to load recent files: {e}")
            self.recent_files = []
    
    def _save_recent_files(self):
        """최근 파일 히스토리 저장"""
        try:
            import json
            import os
            config_path = os.path.join(os.path.expanduser("~"), ".rna_seq_viewer_recent.json")
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(self.recent_files, f, indent=2)
        except Exception as e:
            self.logger.warning(f"Failed to save recent files: {e}")
    
    def _add_recent_file(self, file_path):
        """최근 파일에 추가"""
        import os
        # 절대 경로로 변환
        file_path = os.path.abspath(file_path)
        
        # 이미 있으면 제거
        if file_path in self.recent_files:
            self.recent_files.remove(file_path)
        
        # 맨 앞에 추가
        self.recent_files.insert(0, file_path)
        
        # 최대 개수 제한
        self.recent_files = self.recent_files[:self.max_recent_files]
        
        # 저장 및 메뉴 업데이트
        self._save_recent_files()
        self._update_recent_files_menu()
    
    def _update_recent_files_menu(self):
        """최근 파일 메뉴 업데이트"""
        self.recent_menu.clear()
        
        if not self.recent_files:
            action = QAction("(No recent files)", self)
            action.setEnabled(False)
            self.recent_menu.addAction(action)
        else:
            import os
            for i, file_path in enumerate(self.recent_files):
                # 경로의 마지막 2-3 레벨 표시
                path_parts = file_path.replace('\\', '/').split('/')
                if len(path_parts) >= 3:
                    # 마지막 3개 레벨 표시: parent_dir/sub_dir/filename.xlsx
                    display_name = '/'.join(path_parts[-3:])
                elif len(path_parts) >= 2:
                    # 마지막 2개 레벨 표시: dir/filename.xlsx
                    display_name = '/'.join(path_parts[-2:])
                else:
                    # 파일명만
                    display_name = os.path.basename(file_path)
                
                action = QAction(f"{i+1}. {display_name}", self)
                action.setToolTip(file_path)  # 전체 경로는 툴팁으로
                action.triggered.connect(lambda checked, path=file_path: self._open_recent_file(path))
                self.recent_menu.addAction(action)
            
            # Clear 옵션 추가
            self.recent_menu.addSeparator()
            clear_action = QAction("Clear Recent Files", self)
            clear_action.triggered.connect(self._clear_recent_files)
            self.recent_menu.addAction(clear_action)
    
    def _open_recent_file(self, file_path):
        """최근 파일 열기"""
        import os
        if not os.path.exists(file_path):
            QMessageBox.warning(self, "File Not Found", 
                              f"The file no longer exists:\n{file_path}")
            # 목록에서 제거
            self.recent_files.remove(file_path)
            self._save_recent_files()
            self._update_recent_files_menu()
            return
        
        # 파일 열기 (이름 지정 과정 포함)
        self._load_dataset_with_name(file_path)
    
    def _clear_recent_files(self):
        """최근 파일 히스토리 지우기"""
        reply = QMessageBox.question(self, "Clear Recent Files", 
                                     "Are you sure you want to clear the recent files list?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.recent_files = []
            self._save_recent_files()
            self._update_recent_files_menu()

    # ── Project Save / Load ──────────────────────────────────────────

    def _load_recent_projects(self):
        """최근 프로젝트 히스토리 로드"""
        try:
            import json
            import os
            config_path = os.path.join(os.path.expanduser("~"), ".rna_seq_viewer_recent_projects.json")
            if os.path.exists(config_path):
                with open(config_path, "r", encoding="utf-8") as f:
                    self.recent_projects = json.load(f)
                    self.recent_projects = self.recent_projects[:self.max_recent_files]
        except Exception as e:
            self.logger.warning(f"Failed to load recent projects: {e}")
            self.recent_projects = []

    def _save_recent_projects(self):
        """최근 프로젝트 히스토리 저장"""
        try:
            import json
            import os
            config_path = os.path.join(os.path.expanduser("~"), ".rna_seq_viewer_recent_projects.json")
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(self.recent_projects, f, indent=2)
        except Exception as e:
            self.logger.warning(f"Failed to save recent projects: {e}")

    def _add_recent_project(self, project_path: str):
        """최근 프로젝트 목록에 추가"""
        import os
        project_path = os.path.abspath(project_path)
        if project_path in self.recent_projects:
            self.recent_projects.remove(project_path)
        self.recent_projects.insert(0, project_path)
        self.recent_projects = self.recent_projects[:self.max_recent_files]
        self._save_recent_projects()
        self._update_recent_projects_menu()

    def _update_recent_projects_menu(self):
        """최근 프로젝트 메뉴 업데이트"""
        import os
        self.recent_projects_menu.clear()
        if not self.recent_projects:
            action = QAction("(No recent projects)", self)
            action.setEnabled(False)
            self.recent_projects_menu.addAction(action)
        else:
            for i, proj_path in enumerate(self.recent_projects):
                display = os.path.basename(proj_path)
                action = QAction(f"{i+1}. {display}", self)
                action.setToolTip(proj_path)
                action.triggered.connect(lambda checked, p=proj_path: self._open_project_path(p))
                self.recent_projects_menu.addAction(action)
            self.recent_projects_menu.addSeparator()
            clear_action = QAction("Clear Recent Projects", self)
            clear_action.triggered.connect(lambda: self._clear_recent_projects())
            self.recent_projects_menu.addAction(clear_action)

    def _clear_recent_projects(self):
        """최근 프로젝트 목록 지우기"""
        reply = QMessageBox.question(
            self, "Clear Recent Projects",
            "Are you sure you want to clear the recent projects list?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.recent_projects = []
            self._save_recent_projects()
            self._update_recent_projects_menu()

    def _on_save_project(self) -> bool:
        """현재 분석 세션 저장.

        이미 연/저장한 프로젝트가 있으면(상용 프로그램처럼) 대화상자 없이 그 경로에 바로
        덮어쓴다. 아직 없는 새 세션이면 Save As 와 동일하게 대화상자로 경로를 받는다.
        반환값: 실제로 저장이 완료됐으면 True(취소/실패면 False) — 다른 흐름(예: 새
        프로젝트를 열기 전 '저장 후 진행')이 성공 여부를 보고 이어갈지 판단하는 데 쓴다.
        """
        if not self.tab_data:
            QMessageBox.information(self, "Save Project", "There are no datasets to save.")
            return False
        if self._current_project_path:
            return self._write_project_to_path(self._current_project_path)
        return self._on_save_project_as()

    def _on_save_project_as(self) -> bool:
        """항상 대화상자를 띄워 (새) 경로로 저장하고, 이후 Save 의 대상 경로로 기억한다."""
        import os
        if not self.tab_data:
            QMessageBox.information(self, "Save Project", "There are no datasets to save.")
            return False

        if self._current_project_path:
            start_dir = os.path.dirname(self._current_project_path)
        else:
            start_dir = os.path.expanduser("~")
        path, _ = remembered_save_path(
            self,
            "Save Project As",
            start_dir,
            "SeqViewer Project (*.seqproj);;All Files (*)",
        )
        if not path:
            return False
        if not path.endswith(".seqproj"):
            path += ".seqproj"
        return self._write_project_to_path(path)

    def _write_project_to_path(self, path: str) -> bool:
        """spec 을 빌드해 path 에 실제로 기록한다(Save/Save As 공용 본체). 성공 시 True."""
        import os
        from utils.project_io import ProjectIO

        try:
            # 데이터셋 파일 경로 / 타입 맵 구성
            dataset_file_map: dict = {}
            dataset_type_map: dict = {}
            dataset_source_map: dict = {}  # "file" | "database" | "integration"
            dataset_db_id_map: dict = {}   # db_dataset_id (database source 전용)
            dataset_integration_map: dict = {}  # integration_recipe (integration source 전용)

            # presenter.datasets 에 더해, tab_data 에만 존재하는 '생성 루트' 데이터셋(예: GO
            # 클러스터링 결과는 새 탭으로만 표시되고 presenter.datasets 에는 등록되지 않는다)도
            # 포함해야 사이드카 저장 대상에 잡히고, 그 하위 시트까지 복원된다.
            # 단, filtered/plot/comparison 자식 시트는 레시피 replay 로 복원되므로 여기서 독립
            # 데이터셋으로 수집하면 안 된다(그러면 복원 시 최상위 중복 시트가 생긴다).
            _REPLAYABLE_SHEETS = {"whole", "filtered", "plot", "comparison"}
            all_datasets: dict = dict(self.presenter.datasets)
            for entry in self.tab_data.values():
                if entry.get("sheet_type") in _REPLAYABLE_SHEETS:
                    continue
                _ds = entry.get("dataset")
                _nm = getattr(_ds, "name", None)
                if _nm and _nm not in all_datasets:
                    all_datasets[_nm] = _ds

            for name, ds in all_datasets.items():
                fp = getattr(ds, "file_path", None) or ""
                dataset_file_map[name] = str(fp)
                dt = getattr(ds, "dataset_type", None)
                dataset_type_map[name] = dt.value if dt else ""
                meta = ds.metadata if hasattr(ds, "metadata") and ds.metadata else {}
                db_id = meta.get("db_dataset_id", "")
                integ = meta.get("integration_recipe")
                if meta.get("is_generated"):
                    # 앱 생성 결과(GO 클러스터링 등) — 부모에게서 물려받은 db/integration id가
                    # 남아 있어도 무시하고 파일(=사이드카 generated) 소스로 저장한다.
                    dataset_source_map[name] = "file"
                elif integ:
                    # 파일 없는 통합 결과 — 복원 시 레시피로 replay
                    dataset_source_map[name] = "integration"
                    dataset_integration_map[name] = integ
                elif db_id:
                    dataset_source_map[name] = "database"
                    dataset_db_id_map[name] = db_id
                else:
                    dataset_source_map[name] = "file"

            # ── 앱에서 생성된 파생 데이터셋(원본 파일 없음: GO 클러스터링 / cross-species
            #    harmonized / meta 결과 등)은 프로젝트 옆 사이드카 폴더에 parquet로 저장한다.
            #    이래야 복원 시 그 데이터셋 자체는 물론, 그것을 부모로 하는 하위 시트(이후에
            #    만든 필터/플롯 '일반 탭')까지 함께 복원된다. 저장 실패해도 기존 동작으로 폴백. ──
            import re as _re
            from pathlib import Path as _Path
            assets_dir = _Path(str(_Path(path).with_suffix("")) + "_assets")
            generated_names: set = set()  # 사이드카로 저장한 파생 데이터셋(복원 시 raw 로드)
            for name, ds in all_datasets.items():
                if dataset_source_map.get(name) != "file":
                    continue
                _meta = getattr(ds, "metadata", None) or {}
                _is_gen = bool(_meta.get("is_generated"))
                fp = dataset_file_map.get(name, "")
                # 원본 파일이 있으면 스킵. 단, 복원된 generated 데이터셋(is_generated)은
                # 사이드카 경로가 있어도 항상 새 위치로 재저장하고 generated 로 다시 표시한다.
                if fp and os.path.exists(fp) and not _is_gen:
                    continue
                df = getattr(ds, "dataframe", None)
                if df is None or getattr(df, "empty", True):
                    continue
                try:
                    assets_dir.mkdir(exist_ok=True)
                    safe = _re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:80] or "dataset"
                    out = assets_dir / f"{safe}.parquet"
                    df_save = df.copy()
                    # set/frozenset 셀(예: GO 클러스터링 _gene_set)은 parquet 비직렬화 →
                    # 정렬 리스트로 변환해 저장 (복원 후 다운스트림 시트에는 영향 없음).
                    for col in df_save.columns:
                        if df_save[col].map(lambda v: isinstance(v, (set, frozenset))).any():
                            df_save[col] = df_save[col].map(
                                lambda v: sorted(v) if isinstance(v, (set, frozenset)) else v)
                    df_save.to_parquet(out, index=False)
                    dataset_file_map[name] = str(out)
                    generated_names.add(name)
                    self.logger.info(f"Persisted generated dataset '{name}' → {out}")
                except Exception as e:
                    self.logger.warning(f"Could not persist generated dataset '{name}': {e}")

            # 트리에서 펼쳐진 루트 항목 수집
            tree_expanded: list = []
            if hasattr(self, "dataset_manager"):
                root = self.dataset_manager.dataset_tree.invisibleRootItem()
                for i in range(root.childCount()):
                    item = root.child(i)
                    if item.isExpanded():
                        tree_expanded.append(item.text(0))

            spec = ProjectIO.build_spec(
                tab_data=self.tab_data,
                dataset_file_map=dataset_file_map,
                dataset_type_map=dataset_type_map,
                active_tab_index=self.data_tabs.currentIndex(),
                tree_expanded=tree_expanded,
                project_path=None,
            )
            # source / db_dataset_id 주입 + 파일 경로 상대화
            from pathlib import Path as _Path
            project_dir = _Path(path).parent
            for ds_spec in spec.get("datasets", []):
                ds_name = ds_spec.get("name", "")
                source = dataset_source_map.get(ds_name, "file")
                # 사이드카로 저장한 파생 데이터셋은 'generated' 소스로 표시한다. 복원 시
                # 일반 load_dataset(=GO 표준화 등 재추론)을 거치지 않고 parquet 를 raw 로 읽어
                # cluster_id 등 생성 컬럼을 보존한다.
                if ds_name in generated_names:
                    source = "generated"
                ds_spec["source"] = source
                if source == "integration":
                    ds_spec["integration_recipe"] = dataset_integration_map.get(ds_name, {})
                    ds_spec["file_path"] = ""  # 파일 없음 — 레시피로 재생성
                elif source == "database":
                    ds_spec["db_dataset_id"] = dataset_db_id_map.get(ds_name, "")
                    ds_spec["file_path"] = ""  # 파일 경로 불필요
                else:
                    # file / generated — 사이드카/원본 경로를 상대화
                    fp = ds_spec.get("file_path", "")
                    if fp and os.path.isabs(fp):
                        try:
                            ds_spec["file_path"] = os.path.relpath(fp, start=project_dir)
                        except ValueError:
                            pass

            ProjectIO.save(path, spec)
            self._add_recent_project(path)
            self._set_current_project_path(path)  # 이후 Save 의 대상 경로로 기억 + 창 제목 갱신
            self.logger.info(f"Project saved: {path}")
            QMessageBox.information(self, "Save Project", f"Project saved successfully:\n{path}")
            return True

        except Exception as e:
            self.logger.error(f"Failed to save project: {e}", exc_info=True)
            QMessageBox.critical(self, "Save Project Failed", f"Could not save project:\n{e}")
            return False

    def _on_open_project(self):
        """파일 대화상자로 .seqproj 프로젝트 열기"""
        import os
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Project",
            os.path.expanduser("~"),
            "SeqViewer Project (*.seqproj);;All Files (*)",
        )
        if path:
            self._open_project_path(path)

    def _confirm_and_clear_session_for_open(self) -> bool:
        """새 프로젝트를 열기 전 기존 세션 처리를 확인받고 비운다.

        세션이 비어 있으면(아무것도 로드 안 됨) 물어볼 필요 없이 바로 진행.
        그 외엔 Save/Discard/Cancel 3지선다 — Cancel 이면 호출부(프로젝트 열기)가 중단돼야
        하므로 False 를 반환한다. Save 를 골랐는데 저장이 실패/취소되면 역시 전체를 중단한다
        (사용자가 지키고 싶어한 데이터를 못 지켰는데 그냥 밀어버리면 안 되므로).
        """
        if not self.tab_data:
            return True

        buttons = (QMessageBox.StandardButton.Save
                  | QMessageBox.StandardButton.Discard
                  | QMessageBox.StandardButton.Cancel)
        reply = QMessageBox.question(
            self, "Open Project",
            "Opening a project starts a new session — the current one will be closed.\n\n"
            "Save changes to the current session first?",
            buttons, QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False
        if reply == QMessageBox.StandardButton.Save:
            if not self._on_save_project():
                return False  # 저장 대화상자 취소/실패 — 세션을 비우지 않고 전체 중단
        self._clear_session()
        return True

    def _clear_session(self):
        """현재 세션의 모든 데이터셋/탭/트리/비교 상태를 비운다(새 프로젝트를 열기 전 등).

        새 프로젝트 로드가 바로 뒤따르므로 _current_project_path 도 여기서 초기화한다
        (그래야 로드 도중 실패해도 엉뚱한 이전 경로가 '현재 프로젝트'로 남지 않는다).
        """
        while self.data_tabs.count():
            w = self.data_tabs.widget(0)
            self.data_tabs.removeTab(0)
            if w is not None:
                w.deleteLater()
        self.tab_data = {}

        self.presenter.datasets = {}
        self.presenter.current_dataset = None

        self.dataset_manager.dataset_tree.clear()
        self.dataset_manager._dataset_metadata.clear()
        self.dataset_manager._update_info()

        # 공유 "Whole Dataset" 탭은 앱 시작 시(_init_ui) 딱 한 번만 만들어지고, 이후
        # 데이터셋 전환 시 내용만 갈아끼우는 구조다(존재를 전제로 여러 곳이 동작 —
        # 예: MainPresenter._update_view_with_dataset 는 이 이름의 탭을 찾아 채우고,
        # 없으면 index 0 탭에 폴백하는데 탭이 0개면 그마저 조용히 no-op). 방금 전부 지웠으니
        # 여기서 다시 만들어 두지 않으면 새 프로젝트를 로드해도 Whole Dataset 탭이 안 뜬다.
        self._create_data_tab("Whole Dataset")

        self._update_comparison_panel_datasets()
        self._set_current_project_path(None)
        self.logger.info("Session cleared (opening a new project)")

    def _open_project_path(self, path: str):
        """지정된 .seqproj 경로의 프로젝트 복원"""
        import os
        from utils.project_io import ProjectIO
        from models.data_models import FilterCriteria, FilterMode

        if not os.path.exists(path):
            QMessageBox.warning(self, "File Not Found", f"Project file not found:\n{path}")
            if path in self.recent_projects:
                self.recent_projects.remove(path)
                self._save_recent_projects()
                self._update_recent_projects_menu()
            return

        # 프로젝트를 열면 새 세션으로 시작한다(상용 프로그램의 표준 동작) — 지금 로드된
        # 것 위에 그냥 얹으면 두 프로젝트가 뒤섞이고, 이후 Save 가 둘을 합쳐 저장해버린다.
        # 진행 전에 기존 세션 저장 여부를 확인한다(취소하면 열기 자체를 중단).
        if not self._confirm_and_clear_session_for_open():
            return

        try:
            spec = ProjectIO.load(path)
        except Exception as e:
            QMessageBox.critical(self, "Open Project Failed", f"Could not read project file:\n{e}")
            return

        missing_files: list = []
        unrestorable_generated: list = []  # 레시피 없는 생성 결과(클러스터링 등)
        loaded_count = 0
        deferred_integration: list = []  # 파일 없는 통합 결과 — 소스 로드 후 replay

        for ds_spec in spec.get("datasets", []):
            ds_name = ds_spec.get("name", "")
            ds_file = ds_spec.get("file_path", "")
            ds_type = ds_spec.get("type", "")
            source = ds_spec.get("source", "file")
            sheets = ds_spec.get("sheets", [])
            loaded_ds_name = ds_name  # 실제 presenter.datasets 키 (unique_name 적용 시 갱신)

            # ── 통합 결과 소스: 소스 RNA/ATAC 로드 후 replay 하도록 뒤로 미룸 ──
            if source == "integration":
                deferred_integration.append(ds_spec)
                continue

            # ── 생성(사이드카) 소스: GO 클러스터링 등 파생 결과. parquet 를 raw 로 읽어
            #    표준화/재추론 없이 직접 등록한다(cluster_id 등 생성 컬럼 보존). ──
            if source == "generated":
                try:
                    import pandas as pd
                    from models.data_models import Dataset, DatasetType
                    if not ds_file or not os.path.exists(ds_file):
                        raise FileNotFoundError(ds_file or ds_name)
                    gdf = pd.read_parquet(ds_file)
                    try:
                        dtype = DatasetType(ds_type) if ds_type else DatasetType.GO_ANALYSIS
                    except ValueError:
                        dtype = DatasetType.GO_ANALYSIS
                    unique_name = self.dataset_manager._generate_unique_name(ds_name)
                    # is_generated 플래그를 남겨, 이 데이터셋을 다시 저장할 때도 generated 로
                    # 취급(표준화 없는 raw 사이드카)하도록 한다 → 재저장 사이클에서도 컬럼 보존.
                    dataset = Dataset(name=unique_name, dataset_type=dtype,
                                      dataframe=gdf, original_columns={},
                                      metadata={'is_generated': True})
                    self.presenter.datasets[unique_name] = dataset
                    self.dataset_manager.add_dataset(unique_name, metadata={
                        'file_path': ds_file,
                        'dataset_type': dtype.value,
                        'row_count': len(gdf),
                        'column_count': len(gdf.columns),
                    })
                    self.presenter.current_dataset = dataset
                    self.presenter._update_view_with_dataset(dataset, add_to_manager=False)
                    self._update_comparison_panel_datasets()
                    loaded_ds_name = unique_name
                    loaded_count += 1
                except Exception as e:
                    self.logger.warning(f"Failed to load generated dataset '{ds_name}': {e}")
                    unrestorable_generated.append(ds_name)
                    continue
                self._replay_dataset_sheets(loaded_ds_name, sheets)
                continue

            # ── 데이터베이스 소스 ──
            if source == "database":
                db_id = ds_spec.get("db_dataset_id", "")
                try:
                    dataset = self._load_db_dataset(db_id or ds_name)
                    if dataset is None:
                        raise ValueError(f"Not found in database: {db_id or ds_name}")
                    unique_name = self.dataset_manager._generate_unique_name(ds_name)
                    dataset.name = unique_name
                    dataset.metadata['db_dataset_id'] = db_id
                    self.presenter.datasets[unique_name] = dataset
                    meta = {
                        'file_path': 'database',
                        'dataset_type': dataset.dataset_type.value,
                        'row_count': len(dataset.dataframe),
                        'column_count': len(dataset.dataframe.columns),
                    }
                    self.dataset_manager.add_dataset(unique_name, metadata=meta)
                    self.presenter.current_dataset = dataset
                    self.presenter._update_view_with_dataset(dataset, add_to_manager=False)
                    self._update_comparison_panel_datasets()
                    loaded_ds_name = unique_name  # DB는 unique_name으로 저장됨
                    loaded_count += 1
                except Exception as e:
                    self.logger.warning(f"Failed to load DB dataset '{ds_name}': {e}")
                    missing_files.append(ds_name)
                    continue

            # ── 파일 소스 ──
            else:
                # 파일 경로가 없거나 존재하지 않으면 DB에서 이름으로 fallback 시도
                if not ds_file or not os.path.exists(ds_file):
                    db_meta = next(
                        (m for m in self.db_manager.get_all_metadata() if m.alias == ds_name),
                        None,
                    )
                    if db_meta:
                        # DB fallback 성공 → database 소스로 처리
                        try:
                            dataset = self._load_db_dataset(db_meta.dataset_id)
                            if dataset is None:
                                raise ValueError(f"DB load returned None for {db_meta.dataset_id}")
                            unique_name = self.dataset_manager._generate_unique_name(ds_name)
                            dataset.name = unique_name
                            dataset.metadata['db_dataset_id'] = db_meta.dataset_id
                            self.presenter.datasets[unique_name] = dataset
                            meta = {
                                'file_path': 'database',
                                'dataset_type': dataset.dataset_type.value,
                                'row_count': len(dataset.dataframe),
                                'column_count': len(dataset.dataframe.columns),
                            }
                            self.dataset_manager.add_dataset(unique_name, metadata=meta)
                            self.presenter.current_dataset = dataset
                            self.presenter._update_view_with_dataset(dataset, add_to_manager=False)
                            self._update_comparison_panel_datasets()
                            loaded_ds_name = unique_name  # DB fallback도 unique_name 사용
                            loaded_count += 1
                        except Exception as e:
                            self.logger.warning(f"DB fallback failed for '{ds_name}': {e}")
                            missing_files.append(ds_name)
                            continue
                    elif not ds_file:
                        # 파일 경로가 애초에 없음 = 앱에서 생성된 파생 결과
                        # (예: GO 클러스터링, cross-species harmonized, meta 결과).
                        # 아직 재생성 레시피가 없어 자동 복원 불가 — 명시적으로 안내한다.
                        unrestorable_generated.append(ds_name)
                        continue
                    else:
                        missing_files.append(ds_file or ds_name)
                        continue
                else:
                    try:
                        self.presenter.load_dataset(
                            Path(ds_file),
                            custom_name=ds_name if ds_name else None,
                        )
                        loaded_count += 1
                    except Exception as e:
                        self.logger.warning(f"Failed to load dataset '{ds_name}': {e}")
                        missing_files.append(ds_file)
                        continue

            # sheets 재현 (filtered + plot)
            self._replay_dataset_sheets(loaded_ds_name, sheets)

        # ── 통합 결과 재생성 (소스 데이터셋 로드 후) ──
        for ds_spec in deferred_integration:
            recipe = ds_spec.get("integration_recipe") or {}
            rna = recipe.get("rna_name")
            atac = recipe.get("atac_name")
            ds_label = ds_spec.get("name", "integration")
            if not recipe or rna not in self.presenter.datasets or atac not in self.presenter.datasets:
                miss = [n for n in (rna, atac) if n not in self.presenter.datasets]
                self.logger.warning(
                    f"Integration '{ds_label}' skipped — source datasets not loaded: {miss}")
                missing_files.append(ds_label)
                continue
            try:
                self.presenter.integrate_datasets(**recipe)
                loaded_count += 1
                # 통합 결과의 실제 이름(현재 current_dataset)으로 하위 시트 replay
                integ_name = getattr(self.presenter.current_dataset, "name", ds_label)
                self._replay_dataset_sheets(integ_name, ds_spec.get("sheets", []))
            except Exception as e:
                self.logger.warning(f"Failed to replay integration '{ds_label}': {e}")

        # ── 파생 결과 시트 재생성 (모든 소스 데이터셋 로드 후) ──
        # comparison: 저장된 레시피(dataset_names + comparison_type)로 재실행
        for comp in spec.get("comparisons", []):
            recipe = comp.get("comparison_params") or {}
            names = recipe.get("dataset_names") or []
            ctype = recipe.get("comparison_type")
            label = comp.get("label", "Comparison")
            if not ctype or (not names and ctype != 'link'):
                self.logger.warning(
                    f"Comparison '{label}' has no replay recipe (older project?); skipped.")
                continue
            missing = [n for n in names if n not in self.presenter.datasets]
            if missing:
                self.logger.warning(
                    f"Comparison '{label}' skipped — source datasets not loaded: {missing}")
                continue
            try:
                self._replay_comparison(names, ctype, recipe)
            except Exception as e:
                self.logger.warning(f"Failed to replay comparison '{label}': {e}")

        # 마지막 활성 탭 복원
        ui_state = spec.get("ui_state", {})
        active_idx = ui_state.get("active_tab_index", 0)
        if 0 <= active_idx < self.data_tabs.count():
            self.data_tabs.setCurrentIndex(active_idx)

        self._add_recent_project(path)
        self._set_current_project_path(path)  # 이후 Save 의 대상 경로로 기억 + 창 제목 갱신

        # 복원 경고: 누락 파일 + 재생성 불가한 파생 결과를 구분해 안내
        warn_parts = []
        if missing_files:
            warn_parts.append(
                "Source files not found (skipped):\n  " + "\n  ".join(missing_files[:10]))
        if unrestorable_generated:
            warn_parts.append(
                "Generated results that must be recreated manually\n"
                "(GO clustering / cross-species / meta results are not yet auto-restored):\n  "
                + "\n  ".join(unrestorable_generated[:10]))
        if warn_parts:
            QMessageBox.warning(self, "Project Restore — Partial",
                                "\n\n".join(warn_parts))

        msg = f"Project opened: {loaded_count} dataset(s) loaded."
        if missing_files:
            msg += f" {len(missing_files)} file(s) skipped."
        if unrestorable_generated:
            msg += f" {len(unrestorable_generated)} generated result(s) not restored."
        self.logger.info(msg)

    def _set_window_icon(self):
        """윈도우 아이콘 설정"""
        from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
        from PyQt6.QtCore import Qt, QRect
        
        # 프로그래밍 방식으로 아이콘 생성 (DNA 이중나선 이미지)
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # 배경 원
        painter.setBrush(QColor(70, 130, 180))  # Steel Blue
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(2, 2, 60, 60)
        
        # DNA 심볼 그리기 (간단한 텍스트)
        painter.setPen(QColor(255, 255, 255))
        font = QFont("Arial", 28, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(QRect(0, 0, 64, 64), Qt.AlignmentFlag.AlignCenter, "🧬")
        
        painter.end()
        
        icon = QIcon(pixmap)
        self.setWindowIcon(icon)
    
    def closeEvent(self, event):
        """창 닫기 이벤트"""
        # 종료 확인 메시지
        reply = QMessageBox.question(
            self,
            "Confirm Exit",
            "Are you sure you want to exit?\n\nAll unsaved work will be lost.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No  # 기본값: No
        )
        
        if reply != QMessageBox.StandardButton.Yes:
            event.ignore()  # 종료 취소
            return
        
        # UI 설정 저장
        self._save_ui_settings()
        
        # Qt 로그 핸들러 제거 전에 마지막 로그 기록
        self.audit_logger.log_action("Application Closed")
        
        # Qt 로그 핸들러 제거 (atexit 에러 방지)
        try:
            root_logger = logging.getLogger()
            if self.qt_log_handler in root_logger.handlers:
                root_logger.removeHandler(self.qt_log_handler)
            self.qt_log_handler.close()
        except Exception:
            pass  # 이미 삭제된 경우 무시
        
        event.accept()
    
    # ==================== Database 기능 ====================
    
    def _on_open_database_browser(self):
        """Database Browser 열기"""
        from gui.database_browser import DatabaseBrowserDialog
        
        dialog = DatabaseBrowserDialog(self.db_manager, self)
        dialog.datasets_selected.connect(self._on_database_datasets_selected)
        dialog.exec()
    
    def _on_database_datasets_selected(self, dataset_ids: List[str]):
        """Database에서 선택된 데이터셋 로드"""
        if not dataset_ids:
            return
        
        try:
            # 다중 선택 시 확인 메시지
            if len(dataset_ids) > 1:
                reply = QMessageBox.question(
                    self,
                    "Load Multiple Datasets",
                    f"Load {len(dataset_ids)} datasets?\n\n"
                    "They will be added to the dataset manager.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes
                )
                
                if reply != QMessageBox.StandardButton.Yes:
                    return
            
            # 데이터셋 로드
            first_dataset = None
            for dataset_id in dataset_ids:
                dataset = self._load_db_dataset(dataset_id)
                if dataset and dataset.dataframe is not None:
                    # 고유 이름 생성 및 추가
                    unique_name = self.dataset_manager._generate_unique_name(dataset.name)
                    dataset.name = unique_name
                    
                    # Presenter에 추가
                    self.presenter.datasets[unique_name] = dataset
                    dataset.metadata['db_dataset_id'] = dataset_id  # 프로젝트 저장/복원용
                    
                    # Dataset Manager에 추가 (metadata와 함께)
                    metadata = {
                        'file_path': 'database',
                        'dataset_type': dataset.dataset_type.value,
                        'row_count': len(dataset.dataframe),
                        'column_count': len(dataset.dataframe.columns)
                    }
                    self.dataset_manager.add_dataset(unique_name, metadata=metadata)
                    
                    # 첫 번째 데이터셋 기억
                    if first_dataset is None:
                        first_dataset = dataset
                    
                    self.logger.info(f"Loaded dataset from database: {dataset.name}")
            
            # 첫 번째 데이터셋을 현재 데이터셋으로 설정하고 GUI 업데이트
            if first_dataset:
                self.presenter.current_dataset = first_dataset
                
                # FSM 상태 전환 (현재 상태에 따라)
                current_state = self.presenter.fsm.current_state
                if current_state == State.IDLE:
                    # IDLE → LOADING_DATA → DATA_LOADED
                    self.presenter.fsm.trigger(Event.LOAD_DATA)
                    self.presenter.fsm.trigger(Event.DATA_LOAD_SUCCESS)
                elif current_state in [State.ERROR, State.FILTER_COMPLETE, State.ANALYSIS_COMPLETE]:
                    # ERROR/COMPLETE → IDLE → LOADING_DATA → DATA_LOADED
                    self.presenter.fsm.trigger(Event.RESET)
                    self.presenter.fsm.trigger(Event.LOAD_DATA)
                    self.presenter.fsm.trigger(Event.DATA_LOAD_SUCCESS)
                # DATA_LOADED 상태면 그대로 유지
                
                # 첫 번째 데이터셋의 basic 정보를 Whole Dataset에 표시 (add_to_manager=False로 중복 방지)
                self.presenter._update_view_with_dataset(first_dataset, add_to_manager=False)
                
                # Comparison panel 업데이트 (모든 데이터셋 표시)
                self._update_comparison_panel_datasets()
                
                # 시그널 발생
                self.presenter.dataset_loaded.emit(first_dataset.name, first_dataset)
            
            QMessageBox.information(
                self,
                "Load Complete",
                f"Successfully loaded {len(dataset_ids)} dataset(s) from database."
            )
            
        except Exception as e:
            self.logger.error(f"Failed to load datasets from database: {e}")
            QMessageBox.critical(
                self,
                "Load Error",
                f"Failed to load datasets from database:\n\n{str(e)}"
            )
    
    def _load_db_dataset(self, dataset_id: str):
        """DatabaseManager.load_dataset + 저장된 meta 결과는 앱에서 여는 형태로 (P5b)."""
        dataset = self.db_manager.load_dataset(dataset_id)
        if dataset is not None:
            from services.meta_recipe import stored_view
            dataset = stored_view(dataset)
        return dataset

    def _import_meta_sheet(self, td: dict):
        """'Meta-analysis: …' 시트를 recipe와 함께 META_ANALYSIS 데이터셋으로 저장."""
        from services.meta_recipe import inputs_not_in_database, meta_dataset
        recipe = td.get('analysis_recipe') or {}
        not_in_db = inputs_not_in_database(recipe)
        if not_in_db:
            reply = QMessageBox.question(
                self, "Save Meta-analysis Result",
                f"{len(not_in_db)} of the input datasets were opened from files, not from "
                "the database:\n  " + "\n  ".join(not_in_db[:8])
                + ("\n  …" if len(not_in_db) > 8 else "")
                + "\n\nThe result and its settings can be saved, but it cannot be "
                "recomputed from the database later (Database Browser → Recompute from "
                "Recipe). Import those inputs to the database first to make it "
                "reproducible.\n\nSave anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return
        dataset = meta_dataset(td['meta_result'], recipe=recipe)
        from gui.dataset_import_dialog import DatasetImportDialog
        dialog = DatasetImportDialog(dataset, self.db_manager, self)
        dialog.import_completed.connect(self._on_dataset_imported)
        dialog.exec()

    def _on_import_to_database(self):
        """현재 데이터셋을 데이터베이스로 임포트.

        현재 시트가 meta-analysis 결과면 그 결과를 recipe와 함께 저장한다. 데이터셋이 아닌
        다른 교차 데이터셋 시트(Compare·Linked·Modules)에서는 엉뚱한 데이터셋을 저장하지
        않도록 막는다.
        """
        td = self.tab_data.get(self.data_tabs.currentIndex()) or {}
        if td.get('meta_result') is not None:
            self._import_meta_sheet(td)
            return
        if td.get('sheet_type') == 'comparison' and not td.get('parent_dataset'):
            QMessageBox.information(
                self, "Import to Database",
                "This sheet is a cross-dataset result, not a dataset, so it cannot be "
                "imported to the database.\n\n"
                "Meta-analysis sheets (Analysis → Meta-analysis) can be saved; to save a "
                "dataset, switch to one of its sheets first.")
            return
        if not self.presenter.current_dataset:
            QMessageBox.warning(
                self,
                "No Dataset",
                "Please load a dataset first before importing to database."
            )
            return
        
        from gui.dataset_import_dialog import DatasetImportDialog
        
        dialog = DatasetImportDialog(
            self.presenter.current_dataset,
            self.db_manager,
            self
        )
        dialog.import_completed.connect(self._on_dataset_imported)
        dialog.exec()
    
    def _on_dataset_imported(self, dataset_id: str):
        """데이터셋 임포트 완료"""
        self.logger.info(f"Dataset imported to database: {dataset_id}")
        
        # 필요 시 추가 작업 수행
    
    # ========== GO/KEGG Analysis Handlers ==========
    
    def _on_open_go_kegg_results(self):
        """GO/KEGG 결과 파일 열기"""
        from PyQt6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
        from pathlib import Path
        
        # 파일 형식 선택
        file_type, ok = QInputDialog.getItem(
            self,
            "Select File Type",
            "Select GO/KEGG file format:",
            ["Excel file (single file with multiple sheets)", 
             "CSV files (multiple files)"],
            0,
            False
        )
        
        if not ok:
            return
        
        is_excel = "Excel" in file_type
        
        if is_excel:
            # Excel 파일 선택
            file_path, _ = QFileDialog.getOpenFileName(
                self,
                "Open GO/KEGG Results (Excel)",
                "",
                "Excel Files (*.xlsx *.xls);;All Files (*)"
            )
            
            if not file_path:
                return
            
            file_paths = [Path(file_path)]
            default_name = Path(file_path).stem
            
        else:
            # 여러 CSV 파일 선택
            file_paths_str, _ = QFileDialog.getOpenFileNames(
                self,
                "Open GO/KEGG Results (CSV files)",
                "",
                "CSV Files (*.csv);;All Files (*)"
            )
            
            if not file_paths_str:
                return
            
            file_paths = [Path(fp) for fp in file_paths_str]
            default_name = "GO/KEGG Analysis"
        
        # 데이터셋 이름 입력
        dataset_name, ok = QInputDialog.getText(
            self,
            "Dataset Name",
            "Enter a name for this GO/KEGG dataset:",
            QLineEdit.EchoMode.Normal,
            default_name
        )
        
        if not ok or not dataset_name.strip():
            dataset_name = default_name
        
        try:
            # Presenter를 통해 로딩
            self.presenter.load_go_kegg_data(
                file_paths=file_paths,
                is_excel=is_excel,
                dataset_name=dataset_name.strip()
            )
            
            self.logger.info(f"GO/KEGG data loading initiated: {len(file_paths)} file(s)")
            
        except Exception as e:
            self.logger.error(f"Failed to load GO/KEGG data: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "Load Error",
                f"Failed to load GO/KEGG data:\n{str(e)}"
            )
    
    def _on_column_subset(self):
        """현재 데이터셋에서 남길 컬럼만 골라 비파괴적 컬럼-subset 자식 시트를 만든다."""
        from PyQt6.QtWidgets import QMessageBox
        from models.data_models import FilterCriteria, FilterMode

        ds = self.presenter.current_dataset
        if ds is None or ds.dataframe is None or ds.dataframe.empty:
            QMessageBox.information(self, "Select Columns", "표시 중인 데이터셋이 없습니다.")
            return

        # 현재 표시 중인(=필터된 표시 컬럼) 목록을 기본 선택값으로 제공
        all_cols = list(ds.dataframe.columns)
        current_tab = self.data_tabs.currentWidget()
        preselected = None
        if isinstance(current_tab, QTableView) and current_tab.model() is not None \
                and hasattr(current_tab.model(), 'dataframe'):
            shown = current_tab.model().dataframe()
            if shown is not None:
                preselected = [c for c in all_cols if c in set(shown.columns)]

        from gui.column_subset_dialog import ColumnSubsetDialog
        dlg = ColumnSubsetDialog(all_cols, preselected=preselected, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        cols = dlg.selected_columns()
        if not cols:
            QMessageBox.information(self, "Select Columns", "남길 컬럼을 하나 이상 선택하세요.")
            return
        try:
            self.presenter.apply_filter(
                FilterCriteria(mode=FilterMode.COLUMN_SUBSET, subset_columns=cols))
        except Exception as e:
            QMessageBox.critical(self, "Select Columns", f"시트 생성 실패:\n{e}")

    def _on_cluster_go_terms(self):
        """GO Term 클러스터링 다이얼로그 열기 (Filtered 탭에서만 가능)"""
        from PyQt6.QtWidgets import QMessageBox
        from models.data_models import DatasetType
        
        # 현재 데이터셋 확인
        if self.presenter.current_dataset is None:
            QMessageBox.warning(
                self,
                "No Dataset",
                "Please load a GO/KEGG dataset first."
            )
            return
        
        if self.presenter.current_dataset.dataset_type != DatasetType.GO_ANALYSIS:
            QMessageBox.warning(
                self,
                "Invalid Dataset",
                "Clustering is only available for GO/KEGG datasets.\n"
                "Please load GO/KEGG results first."
            )
            return
        
        # 현재 선택된 탭 확인 - Filtered 탭만 허용
        current_tab_index = self.data_tabs.currentIndex()
        current_tab_name = self.data_tabs.tabText(current_tab_index)
        
        if not current_tab_name.startswith("Filtered:"):
            QMessageBox.information(
                self,
                "Use Filtered Data",
                "Clustering should be performed on filtered data.\n\n"
                "Please:\n"
                "1. Go to 'Statistical Filter' tab\n"
                "2. Set FDR, Ontology, and Direction filters\n"
                "3. Click 'Apply Filter'\n"
                "4. Select the generated 'Filtered:' tab\n"
                "5. Then try clustering again"
            )
            return
        
        # 현재 탭의 데이터 가져오기 (tab_data에서 직접)
        if current_tab_index not in self.tab_data:
            QMessageBox.warning(
                self,
                "No Data",
                "No data available in current tab."
            )
            return
        
        # tab_data에서 DataFrame과 Dataset 가져오기
        dataframe = self.tab_data[current_tab_index]['dataframe']
        dataset = self.tab_data[current_tab_index]['dataset']
        
        if dataframe is None or dataframe.empty:
            QMessageBox.warning(
                self,
                "No Data",
                "Current tab has no data."
            )
            return
        
        # 임시 Dataset 생성 (filtered 데이터로)
        from models.data_models import Dataset
        filtered_dataset = Dataset(
            name=current_tab_name,
            dataset_type=DatasetType.GO_ANALYSIS,
            dataframe=dataframe.copy(),
            original_columns={},
            metadata=self.presenter.current_dataset.metadata if self.presenter.current_dataset else {}
        )
        
        # 클러스터링 설정 다이얼로그
        from gui.go_clustering_dialog import GOClusteringDialog
        
        dialog = GOClusteringDialog(filtered_dataset, self)
        
        # Connect signal to handle clustered data
        def _on_clustered_data_ready(clustered_data: pd.DataFrame):
            """Handle clustered data from dialog"""
            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"Main window received clustered data: {len(clustered_data)} rows")
            logger.info(f"Clustered data columns: {clustered_data.columns.tolist()}")
            
            # 새로운 데이터셋 생성하여 표시
            from models.data_models import Dataset, DatasetType
            from models.standard_columns import StandardColumns
            
            # cluster_id 열을 가장 왼쪽으로 이동
            if StandardColumns.CLUSTER_ID in clustered_data.columns:
                # 열 순서 재배치: cluster_id를 맨 앞으로
                cols = clustered_data.columns.tolist()
                cols.remove(StandardColumns.CLUSTER_ID)
                cols.insert(0, StandardColumns.CLUSTER_ID)
                clustered_data = clustered_data[cols]
                logger.info(f"Moved cluster_id to first column")
            
            dataset_name = f"Clustered: {filtered_dataset.name}"
            # 메타데이터는 '복사'해서 쓴다(부모의 dict를 공유하면 안 됨). 특히 부모가 DB/통합
            # 데이터셋이면 db_dataset_id/integration_recipe 를 물려받아, 프로젝트 저장 시 이
            # 생성 결과가 'database/integration' 소스로 오분류되어 복원 때 부모 데이터를 대신
            # 불러오는 버그가 생긴다. 그 키들을 제거하고 is_generated 로 명시한다.
            _clu_meta = dict(filtered_dataset.metadata) if filtered_dataset.metadata else {}
            _clu_meta.pop('db_dataset_id', None)
            _clu_meta.pop('integration_recipe', None)
            _clu_meta['is_generated'] = True
            clustered_dataset = Dataset(
                name=dataset_name,
                dataset_type=DatasetType.GO_ANALYSIS,
                dataframe=clustered_data,
                original_columns={},
                metadata=_clu_meta
            )
            
            logger.info(f"Created clustered dataset: {dataset_name}")
            
            # 새 탭 생성 및 데이터 표시
            table = self._create_data_tab(dataset_name, sheet_type='clustered')
            self.populate_table(table, clustered_data, clustered_dataset)
            
            # 탭 데이터 저장
            tab_index = self.data_tabs.count() - 1  # 방금 추가한 탭
            if tab_index in self.tab_data:
                self.tab_data[tab_index]['dataframe'] = clustered_data
                self.tab_data[tab_index]['dataset'] = clustered_dataset
                self.tab_data[tab_index]['sheet_type'] = 'clustered'
            else:
                self.tab_data[tab_index] = {
                    'dataframe': clustered_data,
                    'dataset': clustered_dataset,
                    'parent_dataset': None,
                    'sheet_type': 'clustered',
                    'sheet_label': 'Clustered',
                    'filter_params': None,
                    'comparison_params': None,
                }
            
            # 새 탭으로 전환 (이때 _on_tab_changed가 호출되어 current_dataset 업데이트)
            self.data_tabs.setCurrentIndex(tab_index)
            
            # 명시적으로 current_dataset 설정 (탭 전환 이벤트가 먼저 발생할 수 있음)
            self.presenter.current_dataset = clustered_dataset
            
            logger.info(f"Displayed clustered data in new tab (index {tab_index})")
        
        dialog.clustered_data_ready.connect(_on_clustered_data_ready)
        dialog.exec()
    
    def _on_filter_go_results(self):
        """GO/KEGG 결과 필터링 다이얼로그 열기"""
        from PyQt6.QtWidgets import QMessageBox
        from models.data_models import DatasetType
        
        # 현재 데이터셋 확인
        if self.presenter.current_dataset is None:
            QMessageBox.warning(
                self,
                "No Dataset",
                "Please load a GO/KEGG dataset first."
            )
            return
        
        if self.presenter.current_dataset.dataset_type != DatasetType.GO_ANALYSIS:
            QMessageBox.warning(
                self,
                "Invalid Dataset",
                "Filtering is only available for GO/KEGG datasets.\n"
                "Please load GO/KEGG results first."
            )
            return
        
        # GO/KEGG 필터링 다이얼로그
        from gui.go_filter_dialog import GOFilterDialog
        
        dialog = GOFilterDialog(self.presenter.current_dataset, self)
        dialog.exec()
    
    def _on_atac_visualization(self, plot_type: str):
        """ATAC-seq 전용 시각화"""
        from PyQt6.QtWidgets import QMessageBox
        from models.data_models import DatasetType, Dataset

        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            QMessageBox.warning(self, "No Data", "Please load an ATAC-seq dataset first.")
            return

        dataframe = self.tab_data[current_index]['dataframe']
        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.ATAC_SEQ:
            QMessageBox.warning(self, "Invalid Dataset",
                                "This visualization is only available for ATAC-seq datasets.")
            return

        # 현재 탭의 필터링된 dataframe 사용
        meta_copy = dict(dataset.metadata) if dataset.metadata else {}
        filtered_dataset = Dataset(
            name=dataset.name,
            dataset_type=dataset.dataset_type,
            dataframe=dataframe,
            original_columns=dataset.original_columns,
            metadata=meta_copy,
        )

        if plot_type == "genomic_distribution":
            from gui.genomic_distribution_dialog import GenomicDistributionDialog
            dialog = GenomicDistributionDialog(filtered_dataset, self)
            dialog.exec()
        elif plot_type == "tss_distance":
            from gui.tss_distance_dialog import TSSDistanceDialog
            dialog = TSSDistanceDialog(filtered_dataset, self)
            dialog.exec()
        elif plot_type == "ma_plot":
            from gui.ma_plot_dialog import MAPlotDialog
            dialog = MAPlotDialog(filtered_dataset, self)
            dialog.exec()

    def _on_motif_enrichment_requested(self):
        """TF Motif Enrichment Plot 요청 처리."""
        from models.data_models import DatasetType
        from gui.motif_enrichment_dialog import MotifEnrichmentDialog

        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            return

        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.MOTIF_ENRICHMENT:
            return

        # 같은 프로젝트 내에 두 번째 MOTIF_ENRICHMENT 데이터셋이 있으면 DOWN 후보로 제안
        motif_datasets = [
            ds for ds in self.presenter.datasets.values()
            if ds.dataset_type == DatasetType.MOTIF_ENRICHMENT and ds is not dataset
        ]
        dataset_down = None
        if motif_datasets:
            from PyQt6.QtWidgets import QInputDialog
            names = [ds.name for ds in motif_datasets]
            choice, ok = QInputDialog.getItem(
                self,
                "Compare with another dataset?",
                "Select a second motif dataset to compare (or Cancel for single view):",
                names, 0, False
            )
            if ok:
                dataset_down = next(ds for ds in motif_datasets if ds.name == choice)

        dialog = MotifEnrichmentDialog(dataset, dataset_down=dataset_down, parent=self)
        dialog.resize(1000, 650)
        dialog.exec()

    def _on_open_chromvar_results(self):
        """chromVAR diff_tf CSV 또는 parquet 열기."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open chromVAR Results", "",
            "chromVAR Files (*diff_tf*.csv *chromVAR*.parquet *.csv *.parquet);;All Files (*)"
        )
        if not file_path:
            return
        default_name = Path(file_path).stem
        dataset_name, ok = QInputDialog.getText(
            self, "Dataset Name", "Enter a name for this chromVAR dataset:",
            QLineEdit.EchoMode.Normal, default_name
        )
        if not ok:
            return
        name = dataset_name.strip() or default_name
        self._add_recent_file(file_path)
        self.presenter.load_dataset(Path(file_path), custom_name=name)

    def _on_chromvar_requested(self):
        """chromVAR TF Activity Plot 요청 처리."""
        from models.data_models import DatasetType
        from gui.chromvar_dialog import ChromVARDialog

        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            return
        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.CHROMVAR_DIFF_TF:
            return

        # 같은 프로젝트 내 다른 CHROMVAR_DIFF_TF 데이터셋을 extra로 제공
        extra = [
            ds for ds in self.presenter.datasets.values()
            if ds.dataset_type == DatasetType.CHROMVAR_DIFF_TF and ds is not dataset
        ]
        dialog = ChromVARDialog(dataset, extra_datasets=extra if extra else None, parent=self)
        dialog.resize(950, 720)
        dialog.exec()

    def _on_tf_footprint_requested(self):
        """TF Activity Plot (Footprint) 요청 처리."""
        from models.data_models import DatasetType
        from gui.tf_footprint_dialog import TFFootprintDialog

        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            return

        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.TF_FOOTPRINT:
            return

        dialog = TFFootprintDialog(dataset, parent=self)
        dialog.resize(900, 700)
        dialog.exec()

    # ------------------------------------------------------------------ #
    #  Multi-Omics handlers
    # ------------------------------------------------------------------ #

    def _on_integrate_rna_atac(self):
        """Analysis > Integrate RNA + ATAC... — 데이터셋·방식을 고르는 설정 창, 이어서 워크벤치."""
        from gui.multi_omics_setup_dialog import MultiOmicsSetupDialog
        last = dict(getattr(self, '_last_integration_params', None) or {})
        preselect = list(self.dataset_manager.selected_root_datasets())
        current = getattr(self.presenter.current_dataset, "name", None)
        if current:
            preselect.append(current)
        preselect += [last.get('rna_name'), last.get('atac_name')]
        dialog = MultiOmicsSetupDialog(
            self.presenter.datasets, self, preselect=[p for p in preselect if p],
            method=last.get('method', 'nearest_gene'),
            tss_window=last.get('tss_window', 2000))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        p = dialog.params()
        self._on_integrate_requested(
            p['rna_name'], p['atac_name'], p['method'], p['tss_window'],
            last.get('rna_padj', 0.05), last.get('rna_lfc', 1.0),
            last.get('atac_padj', 0.05), last.get('atac_lfc', 1.0))

    def _on_integrate_requested(
        self,
        rna_name: str,
        atac_name: str,
        method: str,
        tss_window: int,
        rna_padj: float,
        rna_lfc: float,
        atac_padj: float,
        atac_lfc: float,
    ):
        """설정 창(MultiOmicsSetupDialog) 다음 단계 — 워크벤치 다이얼로그를 연다.
        실제 통합/탭 생성은 다이얼로그의 Apply 클릭 시에만 일어난다."""
        self.logger.info(
            f"Integration requested: RNA='{rna_name}' ATAC='{atac_name}' "
            f"method={method}"
        )
        if rna_name not in self.presenter.datasets or atac_name not in self.presenter.datasets:
            QMessageBox.warning(self, "Missing Dataset", "Selected RNA/ATAC dataset not found.")
            return

        from gui.multi_omics_workbench_dialog import MultiOmicsWorkbenchDialog
        dialog = MultiOmicsWorkbenchDialog(
            rna_dataset=self.presenter.datasets[rna_name],
            atac_dataset=self.presenter.datasets[atac_name],
            method=method, tss_window=tss_window,
            rna_padj=rna_padj, rna_lfc=rna_lfc, atac_padj=atac_padj, atac_lfc=atac_lfc,
            parent=self,
        )

        def _on_apply(rna_name_, atac_name_, method_, tss_window_,
                      rna_padj_, rna_lfc_, atac_padj_, atac_lfc_):
            self.presenter.integrate_datasets(
                rna_name=rna_name_, atac_name=atac_name_, method=method_, tss_window=tss_window_,
                rna_padj=rna_padj_, rna_lfc=rna_lfc_, atac_padj=atac_padj_, atac_lfc=atac_lfc_,
            )
            self.status_label.setText(f"Integrated: {rna_name_} + {atac_name_}")
            result = self.presenter.current_dataset
            notices = ((getattr(result, 'metadata', None) or {}).get('integration_notices')
                       if getattr(result, 'dataset_type', None) == DatasetType.MULTI_OMICS else None)
            if notices:
                QMessageBox.warning(self, "RNA + ATAC Integration", "\n\n".join(notices))
            # 다음에 열 때 같은 데이터셋·방식·cutoff로 시작 (세션 동안)
            self._last_integration_params = {
                'rna_name': rna_name_, 'atac_name': atac_name_, 'method': method_,
                'tss_window': tss_window_, 'rna_padj': rna_padj_, 'rna_lfc': rna_lfc_,
                'atac_padj': atac_padj_, 'atac_lfc': atac_lfc_}

        dialog.integration_apply_requested.connect(_on_apply)
        dialog.exec()

    def _on_multi_omics_visualization(self, plot_type: str):
        """Multi-Omics 전용 시각화"""
        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            QMessageBox.warning(self, "No Data",
                                "Please run RNA + ATAC integration first.")
            return

        dataframe = self.tab_data[current_index]['dataframe']
        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.MULTI_OMICS:
            QMessageBox.warning(
                self, "Invalid Dataset",
                "This visualization is only available for Multi-Omics integrated datasets."
            )
            return

        tab_name = self.data_tabs.tabText(current_index)

        if plot_type == "quadrant":
            from gui.quadrant_plot_dialog import QuadrantPlotDialog
            recipe = (dataset.metadata or {}).get('integration_recipe') or {}
            dialog = QuadrantPlotDialog(
                dataframe, title=tab_name, parent=self,
                rna_lfc_cutoff=recipe.get('rna_lfc', 1.0),
                atac_lfc_cutoff=recipe.get('atac_lfc', 1.0),
            )
            dialog.exec()
        elif plot_type == "heatmap":
            from gui.concordance_heatmap_dialog import ConcordanceHeatmapDialog
            dialog = ConcordanceHeatmapDialog(dataframe, title=tab_name, parent=self)
            dialog.exec()
        elif plot_type == "summary":
            from gui.concordance_summary_dialog import ConcordanceSummaryDialog
            dialog = ConcordanceSummaryDialog(dataframe, title=tab_name, parent=self)
            dialog.exec()
        elif plot_type == "integrated_volcano":
            from gui.integrated_volcano_dialog import IntegratedVolcanoDialog
            dialog = IntegratedVolcanoDialog(dataframe, title=tab_name, parent=self)
            dialog.exec()
        elif plot_type == "association":
            self._open_da_deg_association(dataset, tab_name)

    def _on_tf_integration(self):
        """Analysis → TF Activity × Expression: 설정 → 'TF activity: …' 시트와 산점도."""
        from gui.tf_activity_dialog import TFSetupDialog
        current = getattr(self.presenter.current_dataset, "name", None)
        dialog = TFSetupDialog(self.presenter.datasets, self,
                               preselect=[*self.dataset_manager.selected_root_datasets(),
                                          *([current] if current else [])],
                               defaults=getattr(self, '_last_tf_params', None))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        params = dialog.params()
        if self._run_tf_integration(params):
            self._last_tf_params = params
            self._on_tf_plot()

    def _run_tf_integration(self, params, quiet=False):
        """params: TFSetupDialog.params(). 프로젝트 복원(quiet)에서는 창 대신 로그만 남긴다."""
        from gui.busy_cursor import busy_cursor
        from services.tf_integration import integrate_tfs, read_sites

        def say(text):
            if quiet:
                self.logger.warning(f"TF Activity × Expression: {text}")
            else:
                QMessageBox.warning(self, "TF Activity × Expression", text)
        inputs = ("rna", "chromvar", "motif_up", "motif_down", "footprint", "atac")
        names = {k: params.get(k) for k in inputs if params.get(k)}
        missing = [n for n in names.values() if n not in self.presenter.datasets]
        if missing or "rna" not in names:
            say(f"Not loaded: {', '.join(missing) or 'the DE result'}")
            return None
        sets = {k: self.presenter.datasets[n] for k, n in names.items()}
        cutoffs = {k: params[k] for k in ("rna_padj", "rna_lfc", "min_base_mean", "activity_padj",
                                          "atac_padj", "atac_lfc", "site_top_percent") if k in params}
        try:
            with busy_cursor():
                sites = read_sites(params["sites"]) if params.get("sites") else None
                if sites is None:
                    sets.pop("atac", None)
                result = integrate_tfs(sites=sites, **sets, **cutoffs)
        except (ValueError, KeyError, OSError) as exc:
            say(str(exc))
            return None
        self._pending_sheet_recipe = {
            'kind': 'comparison', 'comparison_type': 'tf_integration',
            'dataset_names': list(names.values()), 'tf_params': dict(params)}
        try:
            table = self._create_data_tab(f"TF activity: {names['rna']}", sheet_type='comparison')
            self.populate_table(table, result.table)
        finally:
            self._pending_sheet_recipe = None
        self._show_tab_of(table)
        if result.notices:
            say("\n\n".join(result.notices))
        return table

    def _on_tf_plot(self):
        """현재 TF 시트의 산점도 (활성 변화 × 발현 변화)."""
        widget = self.data_tabs.currentWidget()
        model = widget.model() if isinstance(widget, QTableView) else None
        df = model.dataframe() if isinstance(model, DataFrameTableModel) else None
        if df is None or not {"tf", "tf_call"} <= set(df.columns):
            QMessageBox.warning(self, "TF Activity Plot",
                                "Open a TF sheet first (Analysis → TF Activity × Expression).")
            return
        from gui.tf_activity_dialog import TFActivityDialog
        TFActivityDialog(df, self.data_tabs.tabText(self.data_tabs.currentIndex()), self).exec()

    def _open_da_deg_association(self, dataset, tab_name: str):
        """통합 시트의 원본 DE·ATAC 결과로 DA–DEG 연관 검정 (시트의 cutoff와 연결 방식 그대로)."""
        from gui.busy_cursor import busy_cursor
        from gui.da_deg_association_dialog import DaDegAssociationDialog
        from services.da_deg_association import associate, integration_sources
        sources = integration_sources(dataset, self.presenter.datasets.values())
        if sources is None:
            QMessageBox.warning(
                self, "DA–DEG Association",
                "The DE and ATAC-seq results this sheet was made from are not loaded.\n"
                "Load them and run Integrate RNA + ATAC again.")
            return
        meta = dataset.metadata or {}
        recipe = meta.get('integration_recipe') or {}
        try:
            with busy_cursor():
                result = associate(
                    *sources,
                    method=recipe.get('method') or meta.get('integration_method', 'nearest_gene'),
                    tss_window=recipe.get('tss_window') or meta.get('tss_window', 2000),
                    **{k: recipe[k] for k in ('rna_padj', 'rna_lfc', 'atac_padj', 'atac_lfc')
                       if k in recipe})
        except ValueError as exc:
            QMessageBox.warning(self, "DA–DEG Association", str(exc))
            return
        DaDegAssociationDialog(result, title=f"DA–DEG association — {tab_name}",
                               parent=self).exec()

    def _on_export_multi_omics(self):
        """Multi-Omics 결과를 다중 시트 Excel로 내보내기"""
        current_index = self.data_tabs.currentIndex()
        if current_index < 0 or current_index not in self.tab_data:
            return

        dataframe = self.tab_data[current_index]['dataframe']
        dataset = self.tab_data[current_index]['dataset']
        if dataset is None or dataset.dataset_type != DatasetType.MULTI_OMICS:
            QMessageBox.warning(self, "Invalid Dataset",
                                "Please select a Multi-Omics integrated tab first.")
            return

        path, _ = remembered_save_path(
            self, "Export Multi-Omics Results",
            f"{dataset.name}_integrated.xlsx",
            "Excel (*.xlsx)",
        )
        if path:
            self.presenter.export_multi_omics_excel(dataframe, path)
            self.logger.info(f"Multi-omics Excel saved: {path}")

    def _on_go_visualization(self, plot_type: str):
        """GO/KEGG 시각화"""
        from PyQt6.QtWidgets import QMessageBox
        from models.data_models import DatasetType

        # 현재 탭 확인
        current_index = self.data_tabs.currentIndex()
        if current_index < 0:
            QMessageBox.warning(self, "No Data", 
                              "Please load a GO/KEGG dataset first.")
            return
        
        # 현재 탭의 데이터 가져오기
        if current_index not in self.tab_data:
            QMessageBox.warning(self, "No Data", 
                              "No data available in current tab.")
            return
        
        dataframe = self.tab_data[current_index]['dataframe']
        dataset = self.tab_data[current_index]['dataset']
        
        # GO/KEGG 데이터셋인지 확인
        if dataset and dataset.dataset_type != DatasetType.GO_ANALYSIS:
            QMessageBox.warning(
                self,
                "Invalid Dataset",
                "GO/KEGG visualization is only available for GO/KEGG datasets.\n"
                "Please load GO/KEGG results first."
            )
            return
        
        # 현재 탭의 필터링된 데이터를 반영하기 위해 dataset의 dataframe을 업데이트
        if dataset:
            from models.data_models import Dataset
            # metadata를 사본(섯할로 복사)하여 원본 dict 변이 방지
            meta_copy = dict(dataset.metadata)
            filtered_dataset = Dataset(
                name=dataset.name,
                dataset_type=dataset.dataset_type,
                dataframe=dataframe,  # 현재 탭의 필터링된 dataframe 사용
                original_columns=dataset.original_columns,
                metadata=meta_copy
            )
            dataset = filtered_dataset
        
        # Cluster Dot Plot: 인-앱 'Clustered:' 탭이거나, cluster_id 컬럼이 이미 있는
        # 데이터셋(업스트림 파이프라인에서 클러스터링해 반입한 파일)이면 허용한다.
        if plot_type == "network":
            from models.standard_columns import StandardColumns as _SC
            current_tab_name = self.data_tabs.tabText(current_index)
            _has_cluster_col = (
                dataset is not None and dataset.dataframe is not None
                and _SC.CLUSTER_ID in dataset.dataframe.columns
            )
            if not (current_tab_name.startswith("Clustered:") or _has_cluster_col):
                QMessageBox.information(
                    self,
                    "Use Clustered Data",
                    "Cluster Dot Plot requires clustered data (a 'cluster_id' column).\n\n"
                    "Either:\n"
                    "• Filter GO/KEGG data → 'GO Analysis → Cluster GO Terms' → open on the "
                    "'Clustered:' tab, or\n"
                    "• Import a GO file that already has a 'cluster_id' column (clustered "
                    "upstream).\n\n"
                    "Each dot represents one cluster's representative term,\n"
                    "sized by cluster member count and colored by fold enrichment."
                )
                return

        try:
            # 시각화 다이얼로그 열기
            if plot_type == "dotplot":
                # GO Term Comparison 탭인 경우 Comparison Dot Plot
                is_comparison = (
                    dataset is not None
                    and isinstance(getattr(dataset, 'metadata', None), dict)
                    and dataset.metadata.get('is_go_comparison', False)
                )
                if is_comparison:
                    from gui.go_comparison_dot_plot_dialog import GOComparisonDotPlotDialog
                    dialog = GOComparisonDotPlotDialog(dataset, self)
                else:
                    from gui.go_dot_plot_dialog import GODotPlotDialog
                    dialog = GODotPlotDialog(dataset, self)
                dialog.exec()
                
            elif plot_type == "barplot":
                from gui.go_bar_chart_dialog import GOBarChartDialog
                dialog = GOBarChartDialog(dataset, self)
                dialog.exec()
                
            elif plot_type == "network":
                from gui.go_network_dialog import GONetworkDialog
                dialog = GONetworkDialog(dataset, self)
                dialog.exec()
            
            self.logger.info(f"GO/KEGG visualization opened: {plot_type}")
            
        except Exception as e:
            self.logger.error(f"GO/KEGG visualization failed: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "Visualization Error",
                f"Failed to create GO/KEGG visualization:\n{str(e)}"
            )
    
    def _on_filter_completed(self, filtered_df: pd.DataFrame, tab_name: str):
        """필터링/클러스터링 완료 시 새 탭에 결과 표시"""
        try:
            # 데이터셋 생성 - 현재 활성 데이터셋의 타입을 유지
            from models.data_models import Dataset, DatasetType
            current_dataset = self.presenter.current_dataset
            _par = current_dataset.name if current_dataset else None

            # 손자 시트 방지: 현재 활성 탭이 이미 자식 시트(filtered/plot, 예: 컬럼 subset
            # 시트)라면, 새 시트의 부모를 그 자식이 아니라 '루트 조상'으로 평탄화한다.
            # (트리는 루트 아래 한 단계 시트만 지원하고, 복원도 루트 위에서 레시피를 replay
            #  하므로 — 부모를 자식으로 두면 트리 등록 실패 + build_spec phantom root 발생.)
            #
            # 단, 이 휴리스틱은 "활성 탭 = 지금 필터링한 대상(current_dataset)" 일 때만 안전
            # 하다. 프로젝트 복원(_replay_dataset_sheets) 은 여러 루트를 순회하며
            # presenter.switch_dataset() 만 호출하고 GUI 탭은 그대로 두므로(Whole Dataset 은
            # 공유 탭이라 새 탭이 안 생기고, 탭 전환도 안 일어남), 활성 탭이 '이전 루트에서
            # 마지막으로 만든 무관한 시트'로 남아 있을 수 있다. 그 상태에서 이 휴리스틱을 그대로
            # 쓰면 새로 복원 중인 시트가 엉뚱한(이전) 루트 아래로 잘못 귀속된다. 활성 탭 자체가
            # current_dataset 을 보여주고 있을 때만(=사용자가 실제로 그 자식 시트를 보며 필터를
            # 건 인터랙티브 상황) 적용한다.
            _cur_entry = self.tab_data.get(self.data_tabs.currentIndex(), {})
            _cur_tab_dataset = _cur_entry.get('dataset')
            _tab_shows_current = (
                current_dataset is not None and _cur_tab_dataset is not None
                and getattr(_cur_tab_dataset, 'name', None) == current_dataset.name
            )
            if _tab_shows_current and _cur_entry.get('sheet_type') in ('filtered', 'plot') \
                    and _cur_entry.get('parent_dataset'):
                _par = _cur_entry['parent_dataset']

            # 덮어쓰기 대상: "같은 부모 데이터셋"에서 나온 동일 이름의 필터 탭만.
            # (다른 데이터셋에 같은 필터를 적용한 결과는 이름이 같아도 보존한다)
            existing_indices = []
            for i in range(self.data_tabs.count()):
                if self.data_tabs.tabText(i) != tab_name:
                    continue
                entry = self.tab_data.get(i)
                if entry is not None and entry.get('parent_dataset') == _par:
                    existing_indices.append(i)

            # 기존 동일 이름 탭 제거 (역순 처리 + tab_data 재정렬)
            if existing_indices:
                for idx in reversed(existing_indices):
                    self._remove_tab_safely(idx)

            # 새 탭 생성
            table = self._create_data_tab(tab_name, sheet_type='filtered',
                                          parent_dataset=_par)
            new_tab_index = self.data_tabs.indexOf(table)
            dataset_type = current_dataset.dataset_type if current_dataset else DatasetType.GO_ANALYSIS
            
            dataset = Dataset(
                name=tab_name,
                dataset_type=dataset_type,  # 현재 dataset type 유지
                dataframe=filtered_df,
                original_columns={},
                metadata=current_dataset.metadata.copy() if current_dataset else {}
            )
            
            # 테이블에 데이터 채우기
            self.populate_table(table, filtered_df, dataset)

            # filter_params를 tab_data에 저장 (Project Save/Load용)
            criteria = getattr(self.presenter, "last_filter_criteria", None)
            if criteria is not None and new_tab_index in self.tab_data:
                self.tab_data[new_tab_index]["filter_params"] = criteria.to_dict()

            # 비교 패널 업데이트 (populate_table 이후에 한 번만)
            self._update_comparison_panel_datasets()
            
            # 탭 활성화
            self.data_tabs.setCurrentIndex(new_tab_index)
            
            self.logger.info(f"Filter completed: {tab_name} ({len(filtered_df)} rows)")
            
        except Exception as e:
            self.logger.error(f"Failed to create filtered tab: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "Error",
                f"Failed to create filtered tab:\n{str(e)}"
            )
    
    def _on_presenter_error(self, error_message: str):
        """Presenter에서 오류 발생 시"""
        QMessageBox.critical(
            self,
            "Error",
            error_message
        )
    
    def _on_progress_updated(self, progress: int):
        """진행률 업데이트"""
        # 상태 바에 진행률 표시 (필요시 구현)
        pass
    
    def _save_ui_settings(self):
        """UI 설정 저장"""
        try:
            # 윈도우 크기와 위치
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue("windowState", self.saveState())
            
            # Splitter 상태
            self.settings.setValue(_SPLITTER_KEY, self.main_splitter.saveState())
            
            # 테이블 컬럼 너비 저장 (현재 활성 탭)
            current_index = self.data_tabs.currentIndex()
            if current_index >= 0:
                current_table = self.data_tabs.widget(current_index)
                if isinstance(current_table, QTableView) and current_table.model() is not None:
                    col_count = current_table.model().columnCount()
                    col_widths = []
                    for col in range(col_count):
                        col_widths.append(current_table.columnWidth(col))
                    self.settings.setValue("tableColumnWidths", col_widths)
            
            self.logger.debug("UI settings saved")
        except Exception as e:
            self.logger.error(f"Failed to save UI settings: {e}")
    
    def _restore_ui_settings(self):
        """UI 설정 복원"""
        try:
            # 윈도우 크기와 위치
            geometry = self.settings.value("geometry")
            if geometry:
                self.restoreGeometry(geometry)

            window_state = self.settings.value("windowState")
            if window_state:
                self.restoreState(window_state)

            # 저장된 geometry가 다른 화면(다른 해상도/DPI 배율)에서 저장됐을 수 있음 —
            # 지금 화면보다 크거나 밖으로 나가면 안으로 보정 (첫 실행의 하드코딩된
            # 기본 크기가 작은 화면엔 클 때도 동일하게 적용됨).
            from utils.dialog_geometry import clamp_to_current_screen
            clamp_to_current_screen(self)

            # Splitter 상태 (창 크기가 위에서 이미 현재 화면에 맞게 보정된 뒤 복원 —
            # QSplitter가 stretch factor에 따라 알아서 재분배함)
            splitter_state = self.settings.value(_SPLITTER_KEY)
            if splitter_state:
                self.main_splitter.restoreState(splitter_state)

            self.logger.debug("UI settings restored")
        except Exception as e:
            self.logger.error(f"Failed to restore UI settings: {e}")
    
    def _restore_table_column_widths(self, table: QTableView):
        """테이블 컬럼 너비 복원"""
        try:
            model = table.model()
            if model is None:
                return
            col_widths = self.settings.value("tableColumnWidths")
            if col_widths and isinstance(col_widths, list):
                col_count = min(model.columnCount(), len(col_widths))
                for col in range(col_count):
                    if col < len(col_widths):
                        # QSettings가 str로 저장할 수 있으므로 int로 변환
                        width = int(col_widths[col]) if col_widths[col] is not None else 100
                        table.setColumnWidth(col, width)
        except Exception as e:
            self.logger.error(f"Failed to restore column widths: {e}")
    
    def _show_table_context_menu(self, table: QTableView, pos):
        """
        테이블 셀 우클릭 시 컨텍스트 메뉴 표시
        Gene symbol/ID, GO term, KEGG pathway에 대한 외부 데이터베이스 링크 제공
        """
        from PyQt6.QtWidgets import QMenu
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl

        # 클릭된 셀 찾기
        index = table.indexAt(pos)
        if not index.isValid():
            return

        model = table.model()
        if not isinstance(model, DataFrameTableModel):
            return

        row = index.row()
        col = index.column()

        # 정렬 후에도 올바른 DataFrame 행을 찾기 위해 원본 위치 인덱스를 모델에서 가져옴
        original_row = model.source_row(row)

        # 컬럼 헤더 이름 가져오기
        header = model.headerData(col, Qt.Orientation.Horizontal,
                                  Qt.ItemDataRole.DisplayRole)
        if header is None:
            return

        column_name = str(header).lower()

        # 셀 값 가져오기
        cell_text = str(model.data(index, Qt.ItemDataRole.DisplayRole) or "").strip()

        # 컬럼 타입 감지
        is_gene_column = any(keyword in column_name for keyword in
                            ['gene_id', 'gene id', 'geneid', 'symbol', 'gene_symbol', 'gene symbol',
                             'nearest_gene', 'gene_name'])

        is_go_column = any(keyword in column_name for keyword in
                          ['term_id', 'termid', 'go_id', 'goid', 'go term'])

        is_kegg_column = any(keyword in column_name for keyword in
                            ['pathway_id', 'pathwayid', 'kegg_id', 'keggid', 'kegg pathway'])

        is_description_column = any(keyword in column_name for keyword in
                                   ['description', 'term_name', 'pathway_name', 'name'])

        # ATAC-seq 여부 — 현재 탭의 dataset 확인
        current_index = self.data_tabs.indexOf(table)
        if current_index < 0:
            current_index = self.data_tabs.currentIndex()
        is_atac_tab = False
        atac_dataset = None
        atac_dataframe = None
        if current_index in self.tab_data:
            _df = self.tab_data[current_index]['dataframe']
            _ds = self.tab_data[current_index]['dataset']
            if _ds and _ds.dataset_type == DatasetType.ATAC_SEQ:
                is_atac_tab = True
                coord_cols = {'chromosome', 'peak_start', 'peak_end'}
                if _df is not None and coord_cols.issubset(_df.columns):
                    atac_dataframe = _df
                    atac_dataset = _ds

        has_atac_coords = atac_dataframe is not None

        # 아무 것도 해당하지 않으면 메뉴 표시 안 함
        if not (is_gene_column or is_go_column or is_kegg_column or is_description_column
                or is_atac_tab):
            return

        # 빈 셀이고 ATAC 탭도 아닌 경우 표시 안 함
        if not cell_text and not is_atac_tab:
            return
        
        # 컨텍스트 메뉴 생성
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: white;
                border: 1px solid #cccccc;
            }
            QMenu::item {
                padding: 5px 20px;
            }
            QMenu::item:selected {
                background-color: #0078d4;
                color: white;
            }
        """)
        
        # Gene 컬럼인 경우
        if is_gene_column:
            self._add_gene_menu_items(menu, cell_text)
        
        # GO Term 컬럼인 경우
        elif is_go_column or (is_description_column and cell_text.startswith('GO:')):
            self._add_go_menu_items(menu, cell_text)
        
        # KEGG Pathway 컬럼인 경우
        elif is_kegg_column or (is_description_column and any(kw in cell_text.lower() for kw in ['pathway', 'kegg'])):
            self._add_kegg_menu_items(menu, cell_text)
        
        # Description 컬럼이지만 GO/KEGG가 아닌 경우 - 일반 검색만
        elif is_description_column:
            self._add_general_search_items(menu, cell_text)

        # ATAC-seq: IGV 이동 / Locus 복사
        if has_atac_coords:
            if menu.actions():
                menu.addSeparator()
            igv_action = menu.addAction("🔬 Send to IGV")
            igv_action.triggered.connect(
                lambda checked=False, r=original_row: self._send_peak_to_igv(atac_dataframe, atac_dataset, r))
            copy_action = menu.addAction("📋 Copy Locus")
            copy_action.triggered.connect(
                lambda checked=False, r=original_row: self._copy_locus(atac_dataframe, r))

        # 메뉴 표시
        if menu.actions():  # 메뉴 항목이 있을 때만 표시
            menu.exec(table.viewport().mapToGlobal(pos))
    
    def _add_gene_menu_items(self, menu, gene_text):
        """Gene 관련 메뉴 항목 추가"""
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        
        # NCBI Gene 검색
        ncbi_action = menu.addAction(f"🔍 Search '{gene_text}' in NCBI Gene")
        ncbi_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.ncbi.nlm.nih.gov/gene/?term={gene_text}")
            )
        )
        
        # GeneCards 검색
        genecards_action = menu.addAction(f"🔍 Search '{gene_text}' in GeneCards")
        genecards_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.genecards.org/cgi-bin/carddisp.pl?gene={gene_text}")
            )
        )
        
        # Ensembl 검색
        ensembl_action = menu.addAction(f"🔍 Search '{gene_text}' in Ensembl")
        ensembl_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.ensembl.org/Multi/Search/Results?q={gene_text}")
            )
        )
        
        menu.addSeparator()
        
        # UniProt 검색 (단백질 정보)
        uniprot_action = menu.addAction(f"🔍 Search '{gene_text}' in UniProt")
        uniprot_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.uniprot.org/uniprotkb?query={gene_text}")
            )
        )
        
        # Google Scholar 검색 (논문)
        scholar_action = menu.addAction(f"📚 Search '{gene_text}' in Google Scholar")
        scholar_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://scholar.google.com/scholar?q={gene_text}")
            )
        )
    
    def _add_go_menu_items(self, menu, go_text):
        """GO Term 관련 메뉴 항목 추가"""
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        import re
        
        # GO ID 추출 (GO:0008150 형식)
        go_id_match = re.search(r'GO:\d+', go_text)
        go_id = go_id_match.group(0) if go_id_match else go_text
        
        # QuickGO (EBI)
        quickgo_action = menu.addAction(f"🔍 View '{go_id}' in QuickGO")
        quickgo_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.ebi.ac.uk/QuickGO/term/{go_id}")
            )
        )
        
        # AmiGO (official GO browser)
        amigo_action = menu.addAction(f"🔍 View '{go_id}' in AmiGO")
        amigo_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"http://amigo.geneontology.org/amigo/term/{go_id}")
            )
        )
        
        menu.addSeparator()
        
        # Gene Ontology (official site)
        go_action = menu.addAction(f"🔍 Search '{go_id}' in Gene Ontology")
        go_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"http://geneontology.org/docs/ontology-documentation/")
            )
        )
        
        # NCBI Gene search with GO term
        ncbi_action = menu.addAction(f"🔍 Search genes with '{go_id}' in NCBI")
        ncbi_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.ncbi.nlm.nih.gov/gene/?term={go_id}")
            )
        )
    
    def _add_kegg_menu_items(self, menu, kegg_text):
        """KEGG Pathway 관련 메뉴 항목 추가"""
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        import re
        
        # KEGG pathway ID 추출 (hsa04110, mmu04110 등)
        kegg_id_match = re.search(r'[a-z]{2,4}\d{5}', kegg_text)
        kegg_id = kegg_id_match.group(0) if kegg_id_match else kegg_text
        
        # KEGG Pathway 직접 링크
        pathway_action = menu.addAction(f"🔍 View '{kegg_id}' in KEGG Pathway")
        pathway_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.genome.jp/pathway/{kegg_id}")
            )
        )
        
        # KEGG Pathway 검색
        search_action = menu.addAction(f"🔍 Search '{kegg_text}' in KEGG")
        search_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.genome.jp/dbget-bin/www_bfind_sub?mode=bfind&max_hit=1000&dbkey=pathway&keywords={kegg_text}")
            )
        )
        
        menu.addSeparator()
        
        # Reactome (alternative pathway database)
        reactome_action = menu.addAction(f"🔍 Search '{kegg_text}' in Reactome")
        reactome_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://reactome.org/content/query?q={kegg_text}")
            )
        )
        
        # WikiPathways
        wiki_action = menu.addAction(f"🔍 Search '{kegg_text}' in WikiPathways")
        wiki_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://www.wikipathways.org/index.php/Special:SearchPathways?query={kegg_text}")
            )
        )
    
    def _add_general_search_items(self, menu, text):
        """일반 검색 메뉴 항목 추가 (description 등)"""
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl
        
        # Google Scholar 검색
        scholar_action = menu.addAction(f"📚 Search '{text}' in Google Scholar")
        scholar_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://scholar.google.com/scholar?q={text}")
            )
        )
        
        # PubMed 검색
        pubmed_action = menu.addAction(f"📚 Search '{text}' in PubMed")
        pubmed_action.triggered.connect(
            lambda: QDesktopServices.openUrl(
                QUrl(f"https://pubmed.ncbi.nlm.nih.gov/?term={text}")
            )
        )

    # ──────────────────────────── IGV integration ────────────────────────────

    def _send_peak_to_igv(self, dataframe, dataset, row: int):
        from utils.igv_connector import IGVConnector
        from PyQt6.QtWidgets import QMessageBox

        chrom = str(dataframe.iloc[row]['chromosome'])
        start = int(dataframe.iloc[row]['peak_start'])
        end = int(dataframe.iloc[row]['peak_end'])

        port = self.settings.value("igv/port", 60151, type=int)
        padding = self.settings.value("igv/padding", 500, type=int)
        auto_genome = self.settings.value("igv/auto_genome", True, type=bool)

        connector = IGVConnector(port=port)
        if not connector.is_running():
            QMessageBox.warning(
                self, "IGV Not Running",
                "IGV에 연결할 수 없습니다.\n\n"
                "IGV를 실행하고 Tools → Preferences → Advanced에서\n"
                "'Enable port (60151)'을 체크해 주세요."
            )
            return

        if auto_genome:
            genome = (dataset.metadata.get('genome_build') or
                      self.settings.value("igv/last_genome", ""))
            if genome:
                connector.set_genome(genome)

        success = connector.goto_peak(chrom, start, end, padding)
        if not success:
            self.logger.warning(f"IGV goto failed: {chrom}:{start}-{end}")

    def _copy_locus(self, dataframe, row: int):
        from PyQt6.QtWidgets import QApplication

        chrom = str(dataframe.iloc[row]['chromosome'])
        start = int(dataframe.iloc[row]['peak_start'])
        end = int(dataframe.iloc[row]['peak_end'])
        locus = f"{chrom}:{start}-{end}"
        QApplication.clipboard().setText(locus)
        if hasattr(self, 'status_label'):
            self.status_label.setText(f"Copied: {locus}")

    def _on_igv_settings(self):
        from gui.igv_settings_dialog import IGVSettingsDialog
        dialog = IGVSettingsDialog(self.settings, self)
        dialog.exec()
