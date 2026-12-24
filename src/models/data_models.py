"""
Data Models for RNA-Seq Analysis

RNA-Seq 데이터를 표현하는 모델 클래스들을 정의합니다.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, List, Dict, Any
import pandas as pd
from pathlib import Path


class DatasetType(Enum):
    """데이터셋 타입"""
    DIFFERENTIAL_EXPRESSION = "differential_expression"
    GO_ANALYSIS = "go_analysis"
    MULTI_GROUP = "multi_group"
    ATAC_SEQ = "atac_seq"
    MULTI_OMICS = "multi_omics"
    MOTIF_ENRICHMENT = "motif_enrichment"
    TF_FOOTPRINT = "tf_footprint"
    CHROMVAR_DIFF_TF = "chromvar_diff_tf"
    COMPOSITION = "composition"
    EXPRESSION_SUMMARY = "expression_summary"
    EXPRESSION_DISTRIBUTION = "expression_distribution"
    # 저장된 meta-analysis 결과 (gene/term 수준 표 + 재계산 recipe). 디스크에는 예전 버전도
    # 읽을 수 있도록 "unknown" + analysis_recipe.kind 로 쓴다 (PreloadedDatasetMetadata 참고).
    META_ANALYSIS = "meta_analysis"
    UNKNOWN = "unknown"


#: analysis_recipe["kind"] marking a stored meta-analysis result (see META_ANALYSIS)
META_RECIPE_KIND = "meta_analysis"


# 외부 분석 파이프라인(R 스크립트 등)이 metadata.json / seqviewer_manifest.json에 쓰는
# dataset_type 문자열이 앱의 DatasetType.value와 이름이 다를 때의 매핑.
# PreloadedDatasetMetadata.from_dict()에서 단일 지점으로 적용되어, metadata.json 직접
# import든 manifest import든 동일하게 적용된다. 일치하는 값은 그대로 통과한다.
DATASET_TYPE_ALIASES: Dict[str, str] = {
    'differential_accessibility': DatasetType.ATAC_SEQ.value,
    # src/analysis/01c_run_masigpro_timeseries.R (maSigPro time-series 결과):
    # padj 있음 + log2fc 없음 + 샘플 컬럼 3개↑ — 앱에서는 MULTI_GROUP이 이 형태를 담당
    'time_series': DatasetType.MULTI_GROUP.value,
    # src/analysis/10_run_coexpression_modules.R (coexpression module 결과): 위와 동일 형태
    'coexpression_module': DatasetType.MULTI_GROUP.value,
    # propeller/limma 기반 cell-type composition 결과
    'cell_composition': DatasetType.COMPOSITION.value,
    'composition_analysis': DatasetType.COMPOSITION.value,
    # HypoMap 등 전 유전자 × 세포타입 발현 요약
    'expression_atlas': DatasetType.EXPRESSION_SUMMARY.value,
    'cell_type_expression': DatasetType.EXPRESSION_SUMMARY.value,
    # pseudobulk / quantile 분포 뷰
    'pseudobulk': DatasetType.EXPRESSION_DISTRIBUTION.value,
    'expression_pseudobulk': DatasetType.EXPRESSION_DISTRIBUTION.value,
    'cell_type_distribution': DatasetType.EXPRESSION_DISTRIBUTION.value,
}


class NormalizationType(Enum):
    """발현량 정규화 방법"""
    NORMALIZED_COUNT = "normalized_count"  # DESeq2 normalized counts (기본값)
    VST = "vst"                            # Variance Stabilizing Transformation
    TPM = "tpm"                            # Transcripts Per Million (추후 지원)


class FilterMode(Enum):
    """필터링 모드"""
    GENE_LIST = "gene_list"  # 유전자 리스트 기반 필터링
    STATISTICAL = "statistical"  # 통계값 기반 필터링 (p-value, FC)
    KEYWORD = "keyword"  # 식별자 컬럼(symbol/description 등) 부분문자열 검색
    COLUMN_SUBSET = "column_subset"  # 행은 그대로, 선택한 컬럼만 남긴 자식 시트


@dataclass
class DifferentialExpressionData:
    """
    차등 발현 분석 데이터 (Differential Expression)
    
    필수 컬럼:
        - Gene ID/Symbol
        - log2FC (log2 Fold Change)
        - p-value
        - adjusted p-value (adj.p-value, FDR)
    """
    gene_id: str
    gene_symbol: Optional[str] = None
    log2fc: float = 0.0
    pvalue: float = 1.0
    adj_pvalue: float = 1.0
    base_mean: Optional[float] = None
    additional_fields: Dict[str, Any] = field(default_factory=dict)
    
    def is_significant(self, adj_pvalue_cutoff: float = 0.05,
                       log2fc_cutoff: float = 1.0) -> bool:
        """통계적 유의성 판단 (메서드 — test 계약: is_significant(cutoff, log2fc))."""
        return (abs(self.log2fc) >= log2fc_cutoff and
                self.adj_pvalue <= adj_pvalue_cutoff)
    
    @property
    def regulation(self) -> str:
        """발현 방향 (Up/Down/No change)"""
        if self.log2fc > 0:
            return "Up"
        elif self.log2fc < 0:
            return "Down"
        else:
            return "No change"


@dataclass
class GOAnalysisData:
    """
    Gene Ontology (GO) 분석 데이터
    
    필수 컬럼:
        - Term (GO Term)
        - Gene Count
        - p-value
        - FDR (False Discovery Rate)
    """
    term_id: str
    term_name: str
    gene_count: int
    pvalue: float = 1.0
    fdr: float = 1.0
    genes: List[str] = field(default_factory=list)
    category: Optional[str] = None  # BP, MF, CC
    additional_fields: Dict[str, Any] = field(default_factory=dict)
    
    def is_significant(self, fdr_cutoff: float = 0.05) -> bool:
        """통계적 유의성 판단 (메서드 — GOAnalysisData 계약)."""
        return self.fdr <= fdr_cutoff


@dataclass
class Dataset:
    """
    RNA-Seq 데이터셋
    
    여러 타입의 데이터를 담을 수 있는 컨테이너입니다.
    
    Note: 
        dataframe의 컬럼명은 모두 표준 컬럼명(StandardColumns)을 사용합니다.
        원본 컬럼명은 original_columns에 참고용으로 저장됩니다.
    """
    name: str
    dataset_type: DatasetType
    file_path: Optional[Path] = None
    dataframe: Optional[pd.DataFrame] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # 원본 컬럼명 참고 정보 (표준 컬럼명 -> 원본 컬럼명)
    # 표시 목적으로만 사용, 실제 데이터 접근에는 사용하지 않음
    original_columns: Dict[str, str] = field(default_factory=dict)

    # 원본(raw) 컬럼명 -> 표준 컬럼명 매핑 (선택).
    # 생성 시 dataframe을 표준 컬럼명으로 rename하는 동작 추가 (test 계약).
    column_mapping: Dict[str, str] = field(default_factory=dict)
    
    def __post_init__(self):
        """데이터셋 초기화 후 처리"""
        if self.column_mapping and self.dataframe is not None:
            rename = {raw: std for raw, std in self.column_mapping.items()
                      if raw in self.dataframe.columns and raw != std}
            if rename:
                self.dataframe = self.dataframe.rename(columns=rename)
                self.original_columns = {std: raw for raw, std in rename.items()}
        if self.dataframe is not None:
            self.metadata['row_count'] = len(self.dataframe)
            self.metadata['column_count'] = len(self.dataframe.columns)
    
    @property
    def is_valid(self) -> bool:
        """데이터셋 유효성 검사"""
        if self.dataframe is None or self.dataframe.empty:
            return False
        
        # 타입별 필수 컬럼 검사 (StandardColumns가 단일 진실원천 — §반입 일반성 감사:
        # 이전엔 이 메서드, ColumnMapperDialog, DataLoader가 각자 하드코딩한 리스트를
        # 따로 썼고 GO는 'term'이라는 실재하지 않는 키라 검사가 사실상 무력화돼 있었다)
        from models.standard_columns import StandardColumns
        if self.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
            required = StandardColumns.get_de_required()
        elif self.dataset_type == DatasetType.ATAC_SEQ:
            required = StandardColumns.get_atac_required()
        elif self.dataset_type == DatasetType.GO_ANALYSIS:
            required = StandardColumns.get_go_required()
        elif self.dataset_type == DatasetType.MULTI_GROUP:
            # gene_id + 3개 이상의 샘플 컬럼 (padj는 선택 — 순수 발현행렬 허용)
            sample_cols = self.metadata.get('sample_columns', [])
            return len(sample_cols) >= 3
        elif self.dataset_type == DatasetType.COMPOSITION:
            cols = set(self.dataframe.columns)
            if 'cell_type' not in cols:
                return False
            mean_cols = self.metadata.get('mean_columns', [])
            return bool(mean_cols) or 'prop_ratio' in cols
        elif self.dataset_type == DatasetType.EXPRESSION_SUMMARY:
            cols = set(self.dataframe.columns)
            if 'gene_id' not in cols:
                return False
            cell_types = self.metadata.get('cell_types', [])
            if cell_types:
                return len(cell_types) >= 1
            return 'cell_type' in cols
        elif self.dataset_type == DatasetType.EXPRESSION_DISTRIBUTION:
            cols = set(self.dataframe.columns)
            if not {'gene_id', 'cell_type', 'mean_expression'}.issubset(cols):
                return False
            layout = str(self.metadata.get('layout') or '').lower()
            if layout == 'pseudobulk':
                return 'sample' in cols
            if layout == 'quantile':
                return 'median' in cols
            return 'sample' in cols or 'median' in cols
        else:
            return True
        
        # DataFrame에 필수 컬럼이 있는지 확인
        df_cols = set(self.dataframe.columns)
        return all(col in df_cols for col in required)
    
    def get_filtered_data(self, **filters) -> pd.DataFrame:
        """
        필터 조건에 맞는 데이터 반환
        
        Args:
            **filters: 필터 조건 (예: adj_pvalue_max=0.05, log2fc_min=1.0)
            
        Returns:
            필터링된 DataFrame
        """
        if self.dataframe is None:
            return pd.DataFrame()

        # boolean-mask 인덱싱(filtered[...])은 매번 새 DataFrame을 만들어내므로,
        # 조건이 하나라도 걸리면 그 시점에 이미 self.dataframe과 분리된다. 아래서
        # self.dataframe과 같은 객체가 그대로 남는 경우(= 걸린 조건이 없음)에만
        # 끝에서 한 번 복사해, 매 호출마다 전체를 선복사하던 낭비를 없앤다.
        filtered = self.dataframe

        # Differential Expression 필터 (표준 컬럼명 직접 사용)
        if self.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
            if 'adj_pvalue_max' in filters:
                if 'adj_pvalue' in filtered.columns:
                    filtered = filtered[filtered['adj_pvalue'] <= filters['adj_pvalue_max']]

            if 'log2fc_min' in filters:
                if 'log2fc' in filtered.columns:
                    filtered = filtered[abs(filtered['log2fc']) >= filters['log2fc_min']]

            if 'gene_list' in filters and filters['gene_list']:
                if 'gene_id' in filtered.columns:
                    filtered = filtered[filtered['gene_id'].isin(filters['gene_list'])]

        # GO Analysis 필터 (표준 컬럼명 직접 사용)
        elif self.dataset_type == DatasetType.GO_ANALYSIS:
            if 'fdr_max' in filters:
                if 'fdr' in filtered.columns:
                    filtered = filtered[filtered['fdr'] <= filters['fdr_max']]

        if filtered is self.dataframe:
            filtered = filtered.copy()
        return filtered
    
    def get_genes(self, filters: Optional[Dict] = None) -> List[str]:
        """
        유전자 목록 반환
        
        Args:
            filters: 필터 조건 (선택)
            
        Returns:
            유전자 ID 리스트
        """
        if filters:
            df = self.get_filtered_data(**filters)
        else:
            df = self.dataframe
        
        if df is None or df.empty:
            return []
        
        # 표준 컬럼명 직접 사용
        if 'gene_id' in df.columns:
            return df['gene_id'].tolist()
        
        return []
    
    def get_summary(self) -> Dict[str, Any]:
        """데이터셋 요약 정보 반환"""
        summary = {
            'name': self.name,
            'type': self.dataset_type.value,
            'file_path': str(self.file_path) if self.file_path else None,
            'valid': self.is_valid,
        }
        summary.update(self.metadata)
        
        if self.dataframe is not None and not self.dataframe.empty:
            # 타입별 추가 통계 (표준 컬럼명 직접 사용)
            if self.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
                if 'adj_pvalue' in self.dataframe.columns and 'log2fc' in self.dataframe.columns:
                    sig_genes = self.dataframe[
                        (self.dataframe['adj_pvalue'] < 0.05) & 
                        (abs(self.dataframe['log2fc']) > 1.0)
                    ]
                    summary['total_genes'] = len(self.dataframe)
                    summary['significant_genes'] = len(sig_genes)
                    summary['upregulated'] = len(sig_genes[sig_genes['log2fc'] > 0])
                    summary['downregulated'] = len(sig_genes[sig_genes['log2fc'] < 0])
            
            elif self.dataset_type == DatasetType.ATAC_SEQ:
                if 'adj_pvalue' in self.dataframe.columns and 'log2fc' in self.dataframe.columns:
                    sig_peaks = self.dataframe[
                        (self.dataframe['adj_pvalue'] < 0.05) &
                        (abs(self.dataframe['log2fc']) > 1.0)
                    ]
                    summary['total_peaks'] = len(self.dataframe)
                    summary['significant_peaks'] = len(sig_peaks)
                    summary['up_peaks'] = len(sig_peaks[sig_peaks['log2fc'] > 0])
                    summary['down_peaks'] = len(sig_peaks[sig_peaks['log2fc'] < 0])

            elif self.dataset_type == DatasetType.GO_ANALYSIS:
                if 'fdr' in self.dataframe.columns:
                    sig_terms = self.dataframe[self.dataframe['fdr'] < 0.05]
                    summary['total_terms'] = len(self.dataframe)
                    summary['significant_terms'] = len(sig_terms)

            elif self.dataset_type == DatasetType.COMPOSITION:
                summary['total_cell_types'] = len(self.dataframe)
                if 'fdr' in self.dataframe.columns:
                    summary['significant_cell_types'] = int(
                        (pd.to_numeric(self.dataframe['fdr'], errors='coerce') < 0.05).sum())

            elif self.dataset_type == DatasetType.EXPRESSION_SUMMARY:
                summary['total_genes'] = len(self.dataframe)
                summary['cell_type_count'] = (
                    len(self.metadata.get('cell_types', []))
                    or int(self.metadata.get('cell_type_count', 0) or 0))

            elif self.dataset_type == DatasetType.EXPRESSION_DISTRIBUTION:
                summary['total_genes'] = int(
                    self.metadata.get('gene_count')
                    or self.dataframe['gene_id'].nunique())
                summary['cell_type_count'] = int(
                    self.metadata.get('cell_type_count')
                    or self.dataframe['cell_type'].nunique())
                summary['sample_count'] = int(
                    self.metadata.get('sample_count', 0) or 0)

        return summary


@dataclass
class FilterCriteria:
    """
    필터링 기준
    
    두 가지 필터링 모드를 지원:
    1. GENE_LIST: gene_list에 있는 유전자만 필터링
    2. STATISTICAL: adj_pvalue, log2fc 기준으로 필터링 (DE) 또는 fdr, ontology, direction 기준 (GO)
    """
    mode: FilterMode = FilterMode.STATISTICAL
    
    # Statistical 모드용 (DE)
    adj_pvalue_max: float = 0.05
    log2fc_min: float = 1.0
    regulation_direction: str = "both"  # "up", "down", "both"
    
    # Statistical 모드용 (GO)
    fdr_max: float = 0.05
    fold_enrichment_min: float = 0.0
    go_min_gene_count: int = 3  # term 에 걸린 내 유전자 수(Count) 최소값. 0 = 필터 안 함
    ontology: str = "All"  # "All", "BP", "MF", "CC", "KEGG"
    go_direction: str = "All"  # "All", "UP", "DOWN", "TOTAL"

    # Statistical 모드용 (Multi-Group)
    mg_padj_max: float = 0.05
    mg_basemean_min: float = 10.0

    # Statistical 모드용 (ATAC-seq)
    atac_annotation: str = "All"                   # "All" / "Promoter" / "Enhancer" / "Intergenic" 등
    atac_distance_max: Optional[int] = None        # |distance_to_tss| <= N bp (None = 제한 없음)
    atac_peak_width_min: Optional[int] = None      # peak_width >= N bp
    atac_peak_width_max: Optional[int] = None      # peak_width <= N bp

    # Statistical 모드용 (RNA-ATAC 통합 시트): "All", "concordant", "discordant" 또는
    # ConcordanceCategory 값 하나 (Concordant_Both_UP 등)
    mo_concordance: str = "All"

    # Gene List 모드용
    gene_list: Optional[List[str]] = None
    term_id_list: Optional[List[str]] = None  # GO Term ID 리스트 (GO:0006955 형식)

    # KEYWORD 모드용 (식별자 컬럼 부분문자열 검색)
    search_keyword: str = ""
    search_column: str = ""  # 검색할 컬럼명(빈 값이면 데이터셋 타입으로 자동 선택)

    # COLUMN_SUBSET 모드용 (선택한 컬럼만 남김)
    subset_columns: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환"""
        return {
            'mode': self.mode.value,
            'adj_pvalue_max': self.adj_pvalue_max,
            'log2fc_min': self.log2fc_min,
            'gene_list': self.gene_list,
            'term_id_list': self.term_id_list,
            'search_keyword': self.search_keyword,
            'search_column': self.search_column,
            'subset_columns': self.subset_columns,
            'fdr_max': self.fdr_max,
            'fold_enrichment_min': self.fold_enrichment_min,
            'go_min_gene_count': self.go_min_gene_count,
            'regulation_direction': self.regulation_direction,
            'ontology': self.ontology,
            'go_direction': self.go_direction,
            'mg_padj_max': self.mg_padj_max,
            'mg_basemean_min': self.mg_basemean_min,
            'atac_annotation': self.atac_annotation,
            'atac_distance_max': self.atac_distance_max,
            'atac_peak_width_min': self.atac_peak_width_min,
            'atac_peak_width_max': self.atac_peak_width_max,
            'mo_concordance': self.mo_concordance,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'FilterCriteria':
        """딕셔너리로부터 생성"""
        # mode는 enum으로 변환
        if 'mode' in data and isinstance(data['mode'], str):
            data['mode'] = FilterMode(data['mode'])
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class ComparisonResult:
    """다중 데이터셋 비교 결과"""
    dataset_names: List[str]
    common_genes: List[str] = field(default_factory=list)
    unique_genes: Dict[str, List[str]] = field(default_factory=dict)
    comparison_table: Optional[pd.DataFrame] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def get_overlap_stats(self) -> Dict[str, int]:
        """교집합 통계 반환"""
        return {
            'total_datasets': len(self.dataset_names),
            'common_genes_count': len(self.common_genes),
            'unique_genes_per_dataset': {
                name: len(genes) for name, genes in self.unique_genes.items()
            }
        }


def _coerce_list(value) -> list:
    """str or list → list 변환 (researcher·표본 ID 필드용)."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value:
        return [value]
    return []


def _coerce_count(value) -> int:
    """표본 수: 양의 정수만, 그 밖은 0(모름)."""
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


#: manifest 선택 필드 — 값이 있을 때만 metadata.json에 쓴다 (빈 키로 파일을 불리지 않게).
OPTIONAL_MANIFEST_FIELDS = (
    'source', 'accession', 'samples_case', 'samples_control',
    'subjects_case', 'subjects_control', 'samples', 'subjects', 'n_case', 'n_control',
)


@dataclass
class PreloadedDatasetMetadata:
    """Pre-loaded 데이터셋 메타데이터"""
    dataset_id: str                      # 고유 ID (UUID)
    alias: str                           # 사용자 지정 별명
    original_filename: str               # 원본 파일명
    dataset_type: DatasetType           # DIFFERENTIAL_EXPRESSION or GO_ANALYSIS
    
    # 실험 정보
    experiment_condition: str = ""       # 실험 조건 (예: "Treatment vs Control")
    cell_type: str = ""                  # 세포 타입 (예: "HeLa", "MCF7")
    organism: str = ""                   # 생물종 (예: "Homo sapiens", "Mus musculus")
    tissue: str = ""                     # 조직 (예: "Liver", "Brain")
    timepoint: str = ""                  # 시간점 (예: "24h", "48h")
    
    # 데이터 정보
    row_count: int = 0                   # 행 개수
    gene_count: int = 0                  # 유전자 개수
    significant_genes: int = 0           # 유의미한 유전자 수 (padj<0.05)
    sig_genes_criteria_version: int = 0  # significant_genes 계산 기준 버전(마이그레이션 완료 표시).
                                          # 0 = 아직 현재 기준으로 재계산 안 됨(구버전 또는 미도입 시점
                                          # 데이터). database_manager._migrate_significant_genes가 이
                                          # 값으로 "이미 확인함"을 판단해, 매 실행마다 전체 parquet을
                                          # 다시 읽지 않는다.
    cell_type_count: int = 0             # expression_summary/distribution: 세포타입 수
    sample_count: int = 0                # expression_distribution: sample/replicate 수
    
    # 메타데이터
    import_date: str = ""                # 데이터베이스 임포트 날짜
    file_path: str = ""                  # 저장된 파일 경로 (parquet)
    notes: str = ""                      # 사용자 메모
    tags: List[str] = field(default_factory=list)  # 태그 (검색용)

    # 연구자·프로젝트 정보
    researcher: List[str] = field(default_factory=list)  # 분석 담당자 이니셜 (예: ["ljh", "hiy"])
    project_name: str = ""               # 연구 묶음 식별자 (예: "2026-human-atac")
    experiment_id: str = ""              # 표본을 공유하는 결과 묶음(같은 Control의 DE, 그 GO,
                                          # time-series/module). meta 분석의 독립 단위. 보통 =
                                          # project_name, 한 프로젝트에 실험이 여럿이면 세분.
    contrast_case: str = ""              # 비교의 case 라벨 (예: "6H")
    contrast_control: str = ""           # 비교의 control 라벨 (예: "Ctrl")
    analysis_date: str = ""              # 분석 실행일 (YYYY-MM-DD)

    # 출처 (파이프라인 manifest 선택 필드)
    source: str = ""                     # "lab" | "public"
    accession: str = ""                  # 공개 데이터 번호 (예: GEO series)
    # 표본·개체 ID (manifest 선택 필드) — DE·GO/KEGG·ATAC은 case/control별, Multi-Group은
    # 전체. 아직 분석에는 쓰지 않고 보관만 한다: 실험 ID가 다른데 개체(동물·기증자)가
    # 겹치는 결과를 찾는 데 쓸 값이다.
    samples_case: List[str] = field(default_factory=list)
    samples_control: List[str] = field(default_factory=list)
    subjects_case: List[str] = field(default_factory=list)
    subjects_control: List[str] = field(default_factory=list)
    samples: List[str] = field(default_factory=list)
    subjects: List[str] = field(default_factory=list)

    # 비교 양쪽의 표본 수 (0 = 모름). meta 분석의 표본 수 가중에 쓴다. 비어 있으면
    # samples_case/control 의 길이를 쓴다 (sample_counts()).
    n_case: int = 0
    n_control: int = 0

    # ATAC-seq 전용 메타데이터
    genome_build: str = ""               # 참조 게놈 (예: mm10, hg38)
    peak_caller: str = ""                # Peak caller (예: MACS2, HOMER)

    # Expression summary 전용 (wide/long layout, companion files, normalization 등)
    expression_schema: Dict[str, Any] = field(default_factory=dict)
    # 저장된 분석 결과를 다시 계산하는 recipe (meta_analysis: 입력 dataset_id·파라미터·버전).
    analysis_recipe: Dict[str, Any] = field(default_factory=dict)
    # 이 버전이 모르는 dataset_type 문자열 (새 버전이 쓴 DB) — UNKNOWN으로 읽되 저장 때 그대로 되돌린다.
    raw_dataset_type: str = ""

    # Expression distribution 전용 (pseudobulk/quantile layout, sample/condition, companions)
    distribution_schema: Dict[str, Any] = field(default_factory=dict)
    # 컬렉션 동기화 기록 (services/collection_sync.py): 컬렉션 이름·릴리스, 반영한 파일
    # sha256, 그때 컬렉션이 준 필드 값. 다음 동기화가 앱에서 고친 값과 컬렉션이 바꾼 값을
    # 구별하는 데 쓴다. 컬렉션에서 오지 않은 항목은 비어 있다.
    collection: Dict[str, Any] = field(default_factory=dict)
    # 컬렉션 ID로 옮기기 전의 ID들 (P2 ID 전환). 예전 ID로 저장한 프로젝트 파일(.cmgproj)과
    # meta recipe가 계속 이 항목을 찾는다 (DatabaseManager.get_metadata).
    previous_ids: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환 (JSON 저장용)"""
        return {
            'dataset_id': self.dataset_id,
            'alias': self.alias,
            'original_filename': self.original_filename,
            'dataset_type': self.dataset_type.value,
            'experiment_condition': self.experiment_condition,
            'cell_type': self.cell_type,
            'organism': self.organism,
            'tissue': self.tissue,
            'timepoint': self.timepoint,
            'row_count': int(self.row_count),
            'gene_count': int(self.gene_count),
            'significant_genes': int(self.significant_genes),
            'sig_genes_criteria_version': int(self.sig_genes_criteria_version),
            'cell_type_count': int(self.cell_type_count),
            'sample_count': int(self.sample_count),
            'import_date': self.import_date,
            'file_path': self.file_path,
            'notes': self.notes,
            'tags': self.tags,
            'researcher': self.researcher,
            'project_name': self.project_name,
            'experiment_id': self.experiment_id,
            'contrast_case': self.contrast_case,
            'contrast_control': self.contrast_control,
            'analysis_date': self.analysis_date,
            'source': self.source,
            'accession': self.accession,
            'samples_case': list(self.samples_case),
            'samples_control': list(self.samples_control),
            'subjects_case': list(self.subjects_case),
            'subjects_control': list(self.subjects_control),
            'samples': list(self.samples),
            'subjects': list(self.subjects),
            'n_case': int(self.n_case),
            'n_control': int(self.n_control),
            'genome_build': self.genome_build,
            'peak_caller': self.peak_caller,
            'expression_schema': self.expression_schema,
            'distribution_schema': self.distribution_schema,
            'analysis_recipe': self.analysis_recipe,
            'collection': self.collection,
            'previous_ids': list(self.previous_ids),
        }

    def sample_counts(self) -> tuple:
        """(case, control) 표본 수. 입력한 값이 먼저, 없으면 표본 ID 목록의 길이, 모르면 0."""
        return (self.n_case or len(self.samples_case),
                self.n_control or len(self.samples_control))

    def to_disk_dict(self) -> Dict[str, Any]:
        """metadata.json에 쓸 형태 — 예전 버전 앱도 읽을 수 있게 한다.

        예전 버전은 모르는 dataset_type 하나 때문에 metadata.json 전체를 못 읽으므로
        (공유 DB가 통째로 비어 보이고, 그 상태에서 저장하면 덮어쓴다) META_ANALYSIS는
        "unknown"으로 쓰고 analysis_recipe.kind 로 구분한다. 이 버전이 모르는 유형은
        읽은 문자열 그대로 되돌린다.
        """
        out = self.to_dict()
        if self.dataset_type == DatasetType.META_ANALYSIS:
            out['dataset_type'] = DatasetType.UNKNOWN.value
            recipe = dict(self.analysis_recipe or {})
            recipe['kind'] = META_RECIPE_KIND
            out['analysis_recipe'] = recipe
        elif self.dataset_type == DatasetType.UNKNOWN and self.raw_dataset_type:
            out['dataset_type'] = self.raw_dataset_type
        for key in ('analysis_recipe', 'collection', 'previous_ids'):
            if not out.get(key):
                out.pop(key, None)
        for key in OPTIONAL_MANIFEST_FIELDS:
            if not out.get(key):
                out.pop(key, None)
        return out
    
    @staticmethod
    def from_dict(data: Dict[str, Any]) -> 'PreloadedDatasetMetadata':
        """딕셔너리에서 생성"""
        raw_type = data['dataset_type']
        recipe = data.get('analysis_recipe') or {}
        unknown_raw = ""
        try:
            dataset_type = DatasetType(DATASET_TYPE_ALIASES.get(raw_type, raw_type))
        except ValueError:
            # 새 버전이 쓴 유형: 읽기는 UNKNOWN, 저장할 때 원래 문자열을 되돌린다
            dataset_type, unknown_raw = DatasetType.UNKNOWN, str(raw_type)
        if dataset_type == DatasetType.UNKNOWN and recipe.get('kind') == META_RECIPE_KIND:
            dataset_type = DatasetType.META_ANALYSIS
        return PreloadedDatasetMetadata(
            dataset_id=data['dataset_id'],
            alias=data['alias'],
            original_filename=data['original_filename'],
            dataset_type=dataset_type,
            raw_dataset_type=unknown_raw,
            analysis_recipe=dict(recipe),
            experiment_condition=data.get('experiment_condition', ''),
            cell_type=data.get('cell_type', ''),
            organism=data.get('organism', ''),
            tissue=data.get('tissue', ''),
            timepoint=data.get('timepoint', ''),
            row_count=data.get('row_count', 0),
            gene_count=data.get('gene_count', 0),
            significant_genes=data.get('significant_genes', 0),
            sig_genes_criteria_version=data.get('sig_genes_criteria_version', 0),
            cell_type_count=data.get('cell_type_count', 0),
            sample_count=data.get('sample_count', 0),
            import_date=data.get('import_date', ''),
            file_path=data.get('file_path', ''),
            notes=data.get('notes', ''),
            tags=data.get('tags', []),
            researcher=_coerce_list(data.get('researcher', [])),
            project_name=data.get('project_name', ''),
            experiment_id=data.get('experiment_id', '') or '',
            contrast_case=data.get('contrast_case', '') or '',
            contrast_control=data.get('contrast_control', '') or '',
            analysis_date=data.get('analysis_date', ''),
            source=str(data.get('source') or ''),
            accession=str(data.get('accession') or ''),
            samples_case=_coerce_list(data.get('samples_case')),
            samples_control=_coerce_list(data.get('samples_control')),
            subjects_case=_coerce_list(data.get('subjects_case')),
            subjects_control=_coerce_list(data.get('subjects_control')),
            samples=_coerce_list(data.get('samples')),
            subjects=_coerce_list(data.get('subjects')),
            n_case=_coerce_count(data.get('n_case')),
            n_control=_coerce_count(data.get('n_control')),
            genome_build=data.get('genome_build', ''),
            peak_caller=data.get('peak_caller', ''),
            expression_schema=data.get('expression_schema', {}) or {},
            distribution_schema=data.get('distribution_schema', {}) or {},
            collection=dict(data.get('collection') or {}),
            previous_ids=[str(x) for x in _coerce_list(data.get('previous_ids'))],
        )
