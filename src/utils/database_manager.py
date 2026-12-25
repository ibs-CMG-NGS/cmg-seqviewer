"""
Database Manager for Pre-loaded Datasets

자주 사용하는 데이터셋을 Parquet 포맷으로 변환하여 저장하고,
메타데이터와 함께 관리하는 시스템입니다.
"""

import hashlib
import json
import logging
import shutil
from pathlib import Path
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid
import numpy as np
import pandas as pd

from models.data_models import Dataset, PreloadedDatasetMetadata, DatasetType
from utils.data_path_config import DataPathConfig

def _is_go_dataframe(df) -> bool:
    """파이프라인/레거시/표준 GO·KEGG parquet 감지 (자동 임포트 스킵 방지).

    인정 어휘:
    1. 표준: term_id + description + fdr (in-app/표준화 결과)
    2. 점-구분 레거시: GO.ID + GO.Term (+ ratio/count/pvalue)
    3. R clusterProfiler(파이프라인): ID + Description + p.adjust + (GeneRatio|BgRatio|geneID+Count)
    4. 카테고리 지시: ID + Description + ontology(값이 BP/MF/CC/GO/KEGG)
    """
    cols_l = {str(c).lower() for c in df.columns}
    def has(*names):
        return all(n in cols_l for n in names)
    if has('term_id', 'description', 'fdr'):
        return True
    if has('go.id', 'go.term') and (has('gene.ratio') or has('gene.count') or has('pvalue')):
        return True
    if has('id', 'description', 'p.adjust') and \
            (has('generatio') or has('bgratio') or (has('geneid') and has('count'))):
        return True
    if 'ontology' in cols_l and has('id', 'description'):
        try:
            vals = {str(v).strip().upper() for v in df['ontology'].dropna().head(50)}
            if vals & {'BP', 'MF', 'CC', 'GO', 'KEGG'}:
                return True
        except Exception:
            pass
    return False


def _is_composition_dataframe(df) -> bool:
    """Cell-type composition(propeller/limma) parquet 감지."""
    from utils.composition_loader import CompositionLoader
    return CompositionLoader.is_composition_dataframe(df)


def _bundle_companion_names(item: dict) -> list:
    """manifest 항목의 expression/distribution companion 파일명 목록."""
    names = []
    for schema_key in ('expression_schema', 'distribution_schema'):
        schema = item.get(schema_key) or {}
        comp = schema.get('companion_files') or {}
        if isinstance(comp, dict):
            names.extend(Path(str(v)).name for v in comp.values() if v)
    return names


_SPECIES_NAMES = {
    'mouse': 'Mus musculus',
    'human': 'Homo sapiens',
    'rat': 'Rattus norvegicus',
}


def _expression_manifest_alias(manifest: dict, source_dir: Path) -> str:
    if manifest.get('alias'):
        return str(manifest['alias'])
    level = manifest.get('cell_type_column') or manifest.get('cell_type_level') or ''
    ds_label = ''
    if manifest.get('by_dataset'):
        datasets = manifest.get('datasets')
        if isinstance(datasets, str):
            ds_label = datasets
        elif isinstance(datasets, list) and datasets:
            ds_label = ','.join(str(d) for d in datasets[:3])
            if len(datasets) > 3:
                ds_label += '…'
    parts = ['HypoMap']
    if level:
        parts.append(str(level))
    if ds_label:
        parts.append(ds_label)
    parts.append('expression')
    alias = ' '.join(parts)
    # Import Folder가 .../export/expression 형태면 상위 프로젝트명을 앞에 붙인다.
    if source_dir.name == 'expression' and len(source_dir.parents) >= 2:
        project = source_dir.parents[1].name
        if project and project not in ('datasets', 'export'):
            alias = f"{project} — {alias}"
    return alias


def _expression_manifest_to_dataset(manifest: dict, source_dir: Path) -> Optional[dict]:
    """파이프라인 고유의 expression manifest.json을 seqviewer dataset 항목으로 변환.

    기대 형태:
      {"table": "expression", "files": {"expression_wide_mean": "...", ...}, ...}
    """
    if not isinstance(manifest, dict) or manifest.get('table') != 'expression':
        return None
    files = manifest.get('files') or {}
    if not isinstance(files, dict):
        return None

    primary = files.get('expression_wide_mean') or files.get('expression_long')
    if not primary:
        return None
    layout = 'wide' if files.get('expression_wide_mean') else 'long'
    primary_path = source_dir / Path(str(primary)).name
    if not primary_path.exists():
        return None

    cell_type_columns = None
    if layout == 'wide':
        try:
            import pyarrow.parquet as pq
            names = pq.ParquetFile(primary_path).schema_arrow.names
            cell_type_columns = [c for c in names if c != 'gene_id']
        except Exception:
            cell_type_columns = None

    pct_scale = '0-100'  # 이 파이프라인은 100 * n_expressing / n_cells 를 쓴다.
    pct_name = files.get('expression_wide_pct')
    if pct_name:
        pct_path = source_dir / Path(str(pct_name)).name
        try:
            import pandas as _pd
            pct_df = _pd.read_parquet(pct_path)
            num = pct_df.select_dtypes(include='number')
            if not num.empty and float(num.max().max()) <= 1.5:
                pct_scale = '0-1'
        except Exception:
            pass

    companions = {}
    for key, manifest_key in (
            ('pct', 'expression_wide_pct'),
            ('gene_index', 'gene_index'),
            ('cell_type_summary', 'cell_type_summary'),
            ('cell_type_dataset_counts', 'cell_type_dataset_counts'),
            ('skipped_groups', 'skipped_groups')):
        name = files.get(manifest_key)
        if name:
            companions[key] = Path(str(name)).name

    species = str(manifest.get('species') or '')
    schema = {
        'schema_version': str(manifest.get('schema_version') or '1.0'),
        'layout': layout,
        'value_type': 'mean_expression',
        'cell_type_level': manifest.get('cell_type_column') or '',
        'cell_type_columns': cell_type_columns,
        'gene_id_type': manifest.get('gene_id_type') or 'symbol',
        'normalization': manifest.get('normalization') or '',
        'detection': manifest.get('detection') or '',
        'pct_scale': pct_scale,
        'by_dataset': bool(manifest.get('by_dataset')),
        'dataset_column': manifest.get('dataset_column'),
        'min_cells': manifest.get('min_cells'),
        'n_cells_input': manifest.get('n_cells_input'),
        'n_cells_used': manifest.get('n_cells_used'),
        'source': manifest.get('source') or '',
        'companion_files': companions,
    }

    return {
        'alias': _expression_manifest_alias(manifest, source_dir),
        'original_filename': Path(str(primary)).name,
        'file_path': Path(str(primary)).name,
        'dataset_type': DatasetType.EXPRESSION_SUMMARY.value,
        'organism': _SPECIES_NAMES.get(species.lower(), species),
        'row_count': int(manifest.get('n_genes') or 0),
        'gene_count': int(manifest.get('n_genes') or 0),
        'significant_genes': 0,
        'cell_type_count': int(manifest.get('n_cell_types')
                               or len(cell_type_columns or []) or 0),
        'notes': (
            f"HypoMap expression export; normalization={manifest.get('normalization') or ''}; "
            f"detection={manifest.get('detection') or ''}; source={manifest.get('source') or ''}"),
        'tags': ['HypoMap', schema['cell_type_level'], 'expression'],
        'expression_schema': schema,
    }


def _expression_bundle_companions(filename: str):
    """HypoMap-style expression bundle의 primary/companion 파일명 규칙.

    Returns: (prefix, layout, {companion_key: filename}) or (None, None, {})
    """
    if filename.endswith('_wide_mean.parquet'):
        prefix = filename[:-len('_wide_mean.parquet')]
        return prefix, 'wide', {
            'pct': f'{prefix}_wide_pct.parquet',
            'gene_index': f'{prefix}_gene_index.parquet',
            'cell_type_summary': f'{prefix}_cell_type_summary.parquet',
        }
    if filename.endswith('_long.parquet'):
        prefix = filename[:-len('_long.parquet')]
        return prefix, 'long', {
            'gene_index': f'{prefix}_gene_index.parquet',
            'cell_type_summary': f'{prefix}_cell_type_summary.parquet',
        }
    return None, None, {}


def _is_expression_companion(datasets_dir: Path, filename: str) -> bool:
    """primary(_wide_mean/_long)가 같은 폴더에 있는 expression companion인지."""
    for suffix in ('_wide_pct.parquet', '_gene_index.parquet', '_cell_type_summary.parquet'):
        if filename.endswith(suffix):
            prefix = filename[:-len(suffix)]
            return ((datasets_dir / f'{prefix}_wide_mean.parquet').exists()
                    or (datasets_dir / f'{prefix}_long.parquet').exists())
    return False


def _is_distribution_companion(datasets_dir: Path, filename: str) -> bool:
    """primary(_pseudobulk/_distribution)가 같은 폴더에 있는 distribution companion인지."""
    for suffix in ('_gene_index.parquet', '_cell_type_summary.parquet'):
        if filename.endswith(suffix):
            prefix = filename[:-len(suffix)]
            return ((datasets_dir / f'{prefix}_pseudobulk.parquet').exists()
                    or (datasets_dir / f'{prefix}_distribution.parquet').exists())
    return False


def _detect_expression_distribution_bundle(datasets_dir: Path, filename: str, df):
    """manifest 없이 `*_pseudobulk.parquet` + companion 세트를 자동 감지한다."""
    if not filename.endswith('_pseudobulk.parquet'):
        return None, []
    if not {'gene_id', 'cell_type', 'sample', 'mean_expression'}.issubset(df.columns):
        return None, []
    prefix = filename[:-len('_pseudobulk.parquet')]
    companions = {
        'gene_index': f'{prefix}_gene_index.parquet',
        'cell_type_summary': f'{prefix}_cell_type_summary.parquet',
    }
    required = [v for v in companions.values() if (datasets_dir / v).exists()]
    if not required:
        return None, []
    schema = {
        'schema_version': '1.0',
        'layout': 'pseudobulk',
        'gene_id_type': 'symbol',
        'cell_type_column': 'cell_type',
        'sample_column': 'sample',
        'sample_unit': 'biological_replicate',
        'value_column': 'mean_expression',
        'pct_column': 'pct_expressing',
        'n_cells_column': 'n_cells',
        'pct_scale': '0-100',
        'companion_files': {k: v for k, v in companions.items()
                            if (datasets_dir / v).exists()},
        'source': 'auto-detected',
    }
    try:
        pct_max = pd.to_numeric(df.get('pct_expressing'), errors='coerce').max()
        if pd.notna(pct_max) and float(pct_max) <= 1.5:
            schema['pct_scale'] = '0-1'
    except Exception:
        pass
    entry = {
        'dataset_id': str(uuid.uuid4()),
        'alias': f'{prefix} pseudobulk distribution',
        'original_filename': filename,
        'file_path': filename,
        'dataset_type': DatasetType.EXPRESSION_DISTRIBUTION.value,
        'row_count': len(df),
        'gene_count': int(df['gene_id'].nunique()) if 'gene_id' in df.columns else 0,
        'cell_type_count': int(df['cell_type'].nunique()) if 'cell_type' in df.columns else 0,
        'sample_count': int(df['sample'].nunique()) if 'sample' in df.columns else 0,
        'notes': 'Auto-detected expression distribution bundle (pseudobulk); no manifest',
        'tags': ['expression', 'distribution', 'pseudobulk', 'auto-detected'],
        'distribution_schema': schema,
    }
    return entry, required


def _detect_expression_summary_bundle(datasets_dir: Path, filename: str, df):
    """companion 파일명 규칙으로 expression_summary를 자동 감지한다.

    manifest가 없는 경우의 fallback이다. `*_wide_mean.parquet`(+pct/gene_index/
    summary) 또는 `*_long.parquet`(+gene_index/summary) 세트만 인정해, 일반
    wide matrix를 expression summary로 오인하지 않도록 한다.
    """
    prefix, layout, companions = _expression_bundle_companions(filename)
    if not prefix:
        return None, []
    if layout == 'wide':
        required = ('pct', 'gene_index', 'cell_type_summary')
    else:
        required = ('gene_index', 'cell_type_summary')
    if not all((datasets_dir / companions[k]).exists() for k in required):
        return None, []

    pct_scale = '0-100'
    if layout == 'wide' and 'pct' in companions:
        try:
            pct_df = pd.read_parquet(datasets_dir / companions['pct'])
            num = pct_df.select_dtypes(include='number')
            if not num.empty and float(num.max().max()) <= 1.5:
                pct_scale = '0-1'
        except Exception:
            pass
    elif layout == 'long' and 'pct_expressing' in df.columns:
        try:
            mx = pd.to_numeric(df['pct_expressing'], errors='coerce').max()
            pct_scale = '0-100' if pd.notna(mx) and float(mx) > 1.5 else '0-1'
        except Exception:
            pass

    gene_count = len(df)
    cell_type_count = 0
    schema = {
        'schema_version': '1.0',
        'layout': layout,
        'value_type': 'mean_expression' if layout == 'wide' else 'long',
        'pct_scale': pct_scale,
        'companion_files': {k: companions[k] for k in required},
        'source': 'auto-detected',
    }
    if layout == 'wide':
        cell_types = [c for c in df.columns
                      if c != 'gene_id'
                      and pd.api.types.is_numeric_dtype(df[c])]
        schema['cell_type_columns'] = cell_types
        cell_type_count = len(cell_types)
    else:
        try:
            gene_index = pd.read_parquet(datasets_dir / companions['gene_index'])
            gene_count = len(gene_index)
        except Exception:
            pass
        if 'cell_type' in df.columns:
            cell_type_count = int(df['cell_type'].nunique())

    entry = {
        'dataset_id': str(uuid.uuid4()),
        'alias': f'{prefix} expression',
        'original_filename': filename,
        'file_path': filename,
        'dataset_type': DatasetType.EXPRESSION_SUMMARY.value,
        'row_count': len(df),
        'gene_count': gene_count,
        'cell_type_count': cell_type_count,
        'notes': f'Auto-detected expression summary bundle ({layout}); no manifest',
        'tags': ['expression', 'auto-detected'],
        'expression_schema': schema,
    }
    return entry, [companions[k] for k in required]


def _load_expression_manifest(source_dir: Path, filename: str = 'manifest.json'):
    """source_dir의 expression manifest.json을 seqviewer manifest 형태로 반환."""
    path = source_dir / filename
    if not path.exists():
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return None
    entry = _expression_manifest_to_dataset(data, source_dir)
    return {'datasets': [entry]} if entry else None

# dataset_type 문자열 별칭 매핑(differential_accessibility → atac_seq 등)은
# PreloadedDatasetMetadata.from_dict()에서 단일 지점으로 적용된다
# (models.data_models.DATASET_TYPE_ALIASES) — manifest/metadata.json 어느 경로든 동일 적용.

# manifest 필드명 → PreloadedDatasetMetadata 필드명 (값이 없을 때만 보완)
_MANIFEST_FIELD_FALLBACK = {
    'gene_count': 'peak_count',
    'significant_genes': 'significant_peaks',
}


def _normalize_manifest_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """seqviewer_manifest.json의 datasets[] 항목을 PreloadedDatasetMetadata.from_dict()가
    이해하는 스키마로 변환한다 (peak_count/significant_peaks 등 ATAC 전용 필드명 보완).
    dataset_type 별칭 변환은 from_dict()에서 공통 처리되므로 여기서는 건드리지 않는다.

    파이프라인이 `dataset_id`/`original_filename`/`file_path`를 모두 채우지 않아도
    되도록 여기서 보완한다 — 예전에는 이 키가 없으면 항목 전체가 조용히 컬럼 추측으로
    fallback됐다. dataset_id는 파일명 기반 uuid5로 고정해 재반입 시 중복을 막는다."""
    norm = dict(item)

    filename = Path(norm.get('file_path') or norm.get('original_filename') or '').name
    if filename:
        if not norm.get('file_path'):
            norm['file_path'] = filename
        if not norm.get('original_filename'):
            norm['original_filename'] = filename
    if not norm.get('alias') and filename:
        norm['alias'] = Path(filename).stem
    if not norm.get('dataset_id') and filename:
        norm['dataset_id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"seqviewer:{filename}"))

    for target, source in _MANIFEST_FIELD_FALLBACK.items():
        if not norm.get(target) and norm.get(source):
            norm[target] = norm[source]

    # distribution manifest가 schema 안에 count를 둔 경우 보완
    dist_schema = norm.get('distribution_schema') or {}
    if isinstance(dist_schema, dict):
        if not norm.get('gene_count') and dist_schema.get('n_genes'):
            norm['gene_count'] = dist_schema.get('n_genes')
        if not norm.get('sample_count') and dist_schema.get('n_samples'):
            norm['sample_count'] = dist_schema.get('n_samples')
        if not norm.get('cell_type_count') and dist_schema.get('n_cell_types'):
            norm['cell_type_count'] = dist_schema.get('n_cell_types')

    # researcher: str → list 통일
    r = norm.get('researcher')
    if isinstance(r, str) and r:
        norm['researcher'] = [r]
    # tags에 researcher 자동 포함 (없으면 추가)
    if norm.get('researcher'):
        tags = list(norm.get('tags', []))
        for initials in norm['researcher']:
            if initials and initials not in tags:
                tags.append(initials)
        norm['tags'] = tags
    return norm


# 실행 폴더명에서 이니셜이 끝나는 곳: organism·assay 단어
_FOLDER_NAME_STOP = {
    'mouse', 'human', 'rat', 'macaque', 'marmoset',
    'rna', 'atac', 'chip', 'scrna', 'snrna', 'mirna', 'multi', 'cutrun', 'cuttag',
}


def _parse_researcher_from_path(source_dir) -> tuple:
    """실행 폴더명에서 researcher 목록과 분석 연·월을 추론.

    폴더명 규칙은 ``YYYY-MM-이니셜-[organism-]type`` (예전 실행은
    ``YYYY-이니셜-organism-type``). 이니셜은 연(·월) 다음부터 organism·assay 단어
    앞까지의 짧은 알파벳 조각이다. 날짜는 월이 있으면 ``YYYY-MM-01``, 없으면
    ``YYYY-01-01`` — manifest의 analysis_date가 없을 때만 쓰는 근사값이다.
    Returns (researcher: list[str], analysis_date: str)."""
    parts = [p for p in Path(source_dir).name.split('-') if p]
    if not (len(parts) >= 3 and parts[0].isdigit() and len(parts[0]) == 4):
        return [], ''
    year, rest = parts[0], parts[1:]
    month = '01'
    if rest[0].isdigit() and len(rest[0]) == 2 and 1 <= int(rest[0]) <= 12:
        month, rest = rest[0], rest[1:]
    researchers = []
    for part in rest:
        if part.lower() in _FOLDER_NAME_STOP or not (part.isalpha() and len(part) <= 4):
            break
        researchers.append(part)
    else:
        researchers = researchers[:-1]   # organism·assay 단어 없이 끝나면 마지막 조각은 type
    return researchers, f"{year}-{month}-01"


def _parse_project_from_path(source_dir) -> str:
    """경로명이 실행 폴더 규칙(``YYYY-MM-이니셜-…``, ``YYYY-이니셜-…``, ``GSE<번호>-…``)을
    따르면 그 이름을 프로젝트명으로 (manifest에 project_name이 없을 때만 쓰인다).

    규칙을 따르지 않는 폴더(예: 'results', 'Downloads')는 빈 문자열 — 아무 폴더명을
    프로젝트로 삼으면 서로 다른 실험이 한 실험으로 묶일 수 있다.
    """
    from utils.experiment_suggest import project_from_name
    return project_from_name(Path(source_dir).name)


def _folder_fallback(source_dir):
    """실행 폴더명에서 project / researcher / analysis_date를 읽어, 빈 값만 채우는 함수를
    돌려준다 (manifest·사용자 값은 덮어쓰지 않는다). 규칙을 따르지 않는 이름은 아무것도
    채우지 않는다. Import Folder와 컬렉션 동기화가 같이 쓴다."""
    path_researchers, path_date = _parse_researcher_from_path(source_dir)
    path_project = _parse_project_from_path(source_dir)

    def apply(meta: PreloadedDatasetMetadata) -> None:
        if not meta.project_name and path_project:
            meta.project_name = path_project
        if not meta.researcher and path_researchers:
            meta.researcher = list(path_researchers)
            for initials in path_researchers:
                if initials and initials not in meta.tags:
                    meta.tags.append(initials)
        if not meta.analysis_date and path_date:
            meta.analysis_date = path_date

    apply.active = bool(path_project or path_researchers or path_date)
    return apply


class DatabaseManager:
    """Pre-loaded 데이터셋 데이터베이스 관리자"""
    
    def __init__(self, database_dir: Path = None):
        """
        Args:
            database_dir: 데이터베이스 디렉토리 경로 (None이면 다중 경로 사용)
        """
        self.logger = logging.getLogger(__name__)
        
        # 다중 경로 지원
        if database_dir is None:
            # 외부 데이터 디렉토리 구조 확인/생성
            DataPathConfig.ensure_external_data_structure()
            
            # 우선순위: 외부 데이터 > 레거시 데이터베이스
            self.external_data_dir = DataPathConfig.get_external_data_dir()
            self.legacy_database_dir = DataPathConfig.get_legacy_database_dir()
            
            # 기본 작업 디렉토리는 외부 데이터 디렉토리
            self.database_dir = self.external_data_dir
            self.datasets_dir = self.external_data_dir / "datasets"
            self.metadata_file = self.external_data_dir / "metadata.json"
            
            self.logger.info(f"External data dir: {self.external_data_dir}")
            self.logger.info(f"Legacy database dir: {self.legacy_database_dir}")
        else:
            # 단일 경로 모드 (하위 호환성)
            self.database_dir = Path(database_dir)
            self.datasets_dir = self.database_dir / "datasets"
            self.metadata_file = self.database_dir / "metadata.json"
            self.external_data_dir = None
            self.legacy_database_dir = None
        
        # 디렉토리 생성
        self._ensure_directories()
        
        # 메타데이터 로드
        self.metadata_list: List[PreloadedDatasetMetadata] = []
        
        # 파일 소스 디렉토리 매핑 (file_path -> source_dir)
        self._file_source_dirs: Dict[str, str] = {}
        
        self._load_all_metadata()
    
    def _ensure_directories(self):
        """필요한 디렉토리 생성"""
        self.database_dir.mkdir(parents=True, exist_ok=True)
        self.datasets_dir.mkdir(parents=True, exist_ok=True)
    
    def _load_all_metadata(self):
        """
        모든 경로에서 메타데이터 로드
        외부 데이터와 레거시 데이터베이스를 모두 스캔
        """
        # 단일 경로 모드 (database_dir 직접 지정) - export_dir 이식성 포함
        if self.external_data_dir is None and self.legacy_database_dir is None:
            if self.metadata_file.exists():
                self._load_metadata_from_file(self.metadata_file, self.datasets_dir)
                self.logger.info(f"Loaded {len(self.metadata_list)} datasets from {self.database_dir}")
                self._recover_recipes_from_parquet()
            return

        # 외부 데이터 먼저 로드 (우선순위 높음)
        if self.external_data_dir and (self.external_data_dir / "metadata.json").exists():
            self._load_metadata_from_file(self.external_data_dir / "metadata.json", 
                                          self.external_data_dir / "datasets")
            self.logger.info(f"Loaded {len(self.metadata_list)} datasets from external data")
        
        # 레거시 데이터베이스 로드 (중복 제거)
        if self.legacy_database_dir and (self.legacy_database_dir / "metadata.json").exists():
            legacy_count_before = len(self.metadata_list)
            self._load_metadata_from_file(self.legacy_database_dir / "metadata.json",
                                          self.legacy_database_dir / "datasets",
                                          skip_duplicates=True)
            legacy_added = len(self.metadata_list) - legacy_count_before
            self.logger.info(f"Loaded {legacy_added} datasets from legacy database")
        
        # 외부 데이터 폴더를 스캔하여 메타데이터 없는 parquet 파일 자동 임포트
        if self.external_data_dir:
            self._scan_and_auto_import(self.external_data_dir / "datasets")
        
        self.logger.info(f"Total loaded: {len(self.metadata_list)} dataset(s)")

        # 예전 버전이 metadata.json을 다시 쓰며 analysis_recipe를 지웠어도 parquet 안의
        # 사본으로 meta-analysis 결과를 되살린다
        self._recover_recipes_from_parquet()

        # ── Sig. Genes 기준 마이그레이션 ─────────────────────────────────
        # 구버전(padj < 0.05 only)으로 저장된 significant_genes를
        # 새 기준(padj < 0.05 AND |log2FC| > 1)으로 소급 재계산
        self._migrate_significant_genes()
    
    # parquet schema metadata 키 — analysis_recipe 사본 (metadata.json이 예전 버전에 의해
    # 다시 쓰여 recipe 칸이 빠져도 결과 파일과 함께 남는다)
    RECIPE_PARQUET_KEY = b"cmg_analysis_recipe"

    def _read_parquet_recipe(self, file_path: Path) -> Dict[str, Any]:
        try:
            import pyarrow.parquet as pq
            meta = pq.read_schema(file_path).metadata or {}
            raw = meta.get(self.RECIPE_PARQUET_KEY)
            return json.loads(raw.decode("utf-8")) if raw else {}
        except Exception as e:   # unreadable/missing file: nothing to recover
            self.logger.debug(f"No recipe in {file_path}: {e}")
            return {}

    def _recover_recipes_from_parquet(self) -> int:
        """UNKNOWN 유형 + recipe 없음 → parquet 안의 recipe로 meta_analysis 결과를 복원."""
        from models.data_models import META_RECIPE_KIND
        recovered = 0
        for meta in self.metadata_list:
            if meta.dataset_type != DatasetType.UNKNOWN or meta.analysis_recipe:
                continue
            path = self._find_dataset_file(meta.file_path)
            if not path:
                continue
            recipe = self._read_parquet_recipe(path)
            if recipe.get("kind") == META_RECIPE_KIND:
                meta.analysis_recipe = recipe
                meta.dataset_type = DatasetType.META_ANALYSIS
                recovered += 1
        if recovered:
            self.logger.info(f"Recovered {recovered} meta-analysis recipe(s) from parquet files")
        return recovered

    def _load_metadata_from_file(self, metadata_file: Path, datasets_dir: Path, 
                                 skip_duplicates: bool = False):
        """
        특정 메타데이터 파일에서 로드
        
        Args:
            metadata_file: metadata.json 파일 경로
            datasets_dir: datasets 폴더 경로
            skip_duplicates: 이미 로드된 데이터셋 ID 스킵 여부
        """
        try:
            with open(metadata_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                loaded_metas = [
                    PreloadedDatasetMetadata.from_dict(item) 
                    for item in data.get('datasets', [])
                ]
            
            # 중복 체크 (dataset_id와 file_path 모두 확인)
            existing_ids = {meta.dataset_id for meta in self.metadata_list}
            existing_files = {meta.file_path for meta in self.metadata_list}
            
            for metadata in loaded_metas:
                # Dataset ID 중복 체크
                if skip_duplicates and metadata.dataset_id in existing_ids:
                    self.logger.debug(f"Skipping duplicate dataset ID: {metadata.alias}")
                    continue
                
                # 파일 경로 정규화
                file_path = Path(metadata.file_path)
                if file_path.is_absolute():
                    metadata.file_path = file_path.name
                
                # 파일명 중복 체크 (같은 파일이 여러 경로에 있을 수 있음)
                if metadata.file_path in existing_files:
                    self.logger.debug(f"Skipping duplicate file: {metadata.file_path}")
                    continue
                
                # 실제 파일 존재 여부 확인
                actual_file = datasets_dir / metadata.file_path
                if actual_file.exists():
                    # 소스 디렉토리 정보를 내부 딕셔너리에 저장
                    self._file_source_dirs[metadata.file_path] = str(datasets_dir)
                    self.metadata_list.append(metadata)
                else:
                    self.logger.warning(f"Dataset file not found, skipping: {actual_file}")
                    
        except Exception as e:
            self.logger.error(f"Failed to load metadata from {metadata_file}: {e}")
    
    def _scan_and_auto_import(self, datasets_dir: Path) -> int:
        """
        폴더를 스캔하여 고아(orphan) parquet 파일을 자동으로 metadata.json에 등록.

        metadata.json에 없는 parquet 파일을 발견하면 컬럼 구조를 분석하여
        DE / GO 타입을 자동 판별하고 최소 메타데이터 항목을 생성해
        metadata.json에 추가합니다.

        Args:
            datasets_dir: 스캔할 datasets 폴더

        Returns:
            int: 새로 자동 등록된 데이터셋 수
        """
        if not datasets_dir.exists():
            return 0

        auto_imported = 0
        claimed_files: set = set()

        try:
            known_files = {meta.file_path for meta in self.metadata_list}

            # ── datasets_dir에 seqviewer_manifest.json이 직접 들어있으면 우선 사용 ──
            # (3차 파이프라인이 만든 풍부한 메타데이터를 컬럼 추측보다 먼저 적용)
            manifest_file = datasets_dir / "seqviewer_manifest.json"
            manifest_data = None
            manifest_source = manifest_file.name
            if manifest_file.exists():
                try:
                    with open(manifest_file, 'r', encoding='utf-8') as f:
                        manifest_data = json.load(f)
                except Exception as e:
                    self.logger.warning(f"Failed to read seqviewer_manifest.json: {e}")

            # HypoMap 등 파이프라인 고유 manifest.json도 동일하게 인식한다.
            if manifest_data is None:
                manifest_data = _load_expression_manifest(datasets_dir, 'manifest.json')
                manifest_source = 'manifest.json'

            if manifest_data is not None:
                try:
                    existing_ids = {meta.dataset_id for meta in self.metadata_list}
                    for item in manifest_data.get('datasets', []):
                        norm_item = _normalize_manifest_item(item)
                        # companion 파일(pct/gene_index/summary)은 독립 데이터셋이 아니므로
                        # 아래 parquet 자동 스캔에서 다시 등록되지 않도록 미리 claim한다.
                        claimed_files.update(_bundle_companion_names(norm_item))
                        filename = Path(norm_item.get('file_path', '')).name
                        if not filename or filename in known_files or filename in claimed_files:
                            claimed_files.add(filename)
                            continue
                        if not (datasets_dir / filename).exists():
                            continue
                        try:
                            meta = PreloadedDatasetMetadata.from_dict(norm_item)
                        except Exception as e:
                            self.logger.warning(
                                f"_scan_and_auto_import: invalid manifest item '{filename}', "
                                f"falling back to column-based detection — {e}"
                            )
                            continue
                        if meta.dataset_id in existing_ids:
                            claimed_files.add(filename)
                            continue
                        meta.file_path = filename
                        self.metadata_list.append(meta)
                        self._file_source_dirs[filename] = str(datasets_dir)
                        claimed_files.add(filename)
                        auto_imported += 1
                        self.logger.info(
                            f"Auto-imported '{meta.alias}' from {manifest_source} "
                            f"({meta.dataset_type.value}, {meta.row_count} rows)"
                        )
                except Exception as e:
                    self.logger.warning(f"Failed to process {manifest_source}: {e}")

            for parquet_file in sorted(datasets_dir.glob("*.parquet")):
                if parquet_file.name in claimed_files:
                    continue
                filename = parquet_file.name

                if filename in known_files:
                    continue

                # expression summary/distribution companion은 primary에서 함께
                # 등록되므로 여기서는 조용히 건너뛴다 (불필요한 경고 방지).
                if (_is_expression_companion(datasets_dir, filename)
                        or _is_distribution_companion(datasets_dir, filename)):
                    continue

                # ── parquet 열어서 컬럼 확인 ──────────────────────────────
                try:
                    df = pd.read_parquet(parquet_file, engine='pyarrow')
                except Exception as e:
                    self.logger.warning(f"Cannot read parquet (skipping): {filename} — {e}")
                    continue

                # manifest 없는 expression distribution bundle fallback
                _dist_entry, _dist_companions = _detect_expression_distribution_bundle(
                    datasets_dir, filename, df)
                if _dist_entry:
                    try:
                        _meta = PreloadedDatasetMetadata.from_dict(_dist_entry)
                        self.metadata_list.append(_meta)
                        self._file_source_dirs[filename] = str(datasets_dir)
                        claimed_files.add(filename)
                        claimed_files.update(_dist_companions)
                        auto_imported += 1
                        self.logger.info(
                            f"Auto-imported '{_meta.alias}' from distribution bundle "
                            f"({_meta.dataset_type.value}, {_meta.row_count} rows)"
                        )
                        continue
                    except Exception as e:
                        self.logger.warning(
                            f"Failed to register auto-detected distribution bundle "
                            f"'{filename}': {e}")

                # manifest 없는 expression summary bundle fallback
                _expr_entry, _expr_companions = _detect_expression_summary_bundle(
                    datasets_dir, filename, df)
                if _expr_entry:
                    try:
                        _meta = PreloadedDatasetMetadata.from_dict(_expr_entry)
                        self.metadata_list.append(_meta)
                        self._file_source_dirs[filename] = str(datasets_dir)
                        claimed_files.add(filename)
                        claimed_files.update(_expr_companions)
                        auto_imported += 1
                        self.logger.info(
                            f"Auto-imported '{_meta.alias}' from expression bundle "
                            f"naming convention ({_meta.dataset_type.value}, {_meta.row_count} rows)"
                        )
                        continue
                    except Exception as e:
                        self.logger.warning(
                            f"Failed to register auto-detected expression bundle '{filename}': {e}")

                cols = set(df.columns)

                # ATAC / DE / GO / chromVAR / Multi-Group 자동 판별
                from utils.atac_seq_loader import ATACSeqLoader
                from utils.multi_group_loader import MultiGroupLoader
                atac_required = {'peak_id', 'log2fc', 'adj_pvalue'}
                de_required = {'gene_id', 'log2fc', 'adj_pvalue'}
                # seqviewer parquet 형식: tf_name, mean_zscore_compare, delta_zscore, padj
                chromvar_required_parquet = {'tf_name', 'mean_zscore_compare', 'delta_zscore', 'padj'}
                # diff_tf.csv → parquet 변환 형식: motif, mean_compare, delta, padj
                chromvar_required_csv = {'motif', 'mean_compare', 'delta', 'padj'}

                if ATACSeqLoader.is_atac_dataframe(df) or atac_required.issubset(cols):
                    dataset_type = DatasetType.ATAC_SEQ
                elif chromvar_required_parquet.issubset(cols) or chromvar_required_csv.issubset(cols):
                    dataset_type = DatasetType.CHROMVAR_DIFF_TF
                # Multi-Group (LRT/time-series/coexpression module 등): padj는 있으나 log2fc가
                # 없고 숫자형 샘플 컬럼이 3개 이상인 형태 — DE 판별보다 먼저 확인해야
                # (DE는 log2fc를 요구하므로 순서를 바꿔도 오판별 위험은 없지만, xlsx 로더
                #  (data_loader.py:_detect_dataset_type)와 동일한 우선순위를 유지한다)
                elif _is_go_dataframe(df):
                    dataset_type = DatasetType.GO_ANALYSIS
                elif _is_composition_dataframe(df):
                    dataset_type = DatasetType.COMPOSITION
                elif MultiGroupLoader.is_multi_group_dataframe(df):
                    dataset_type = DatasetType.MULTI_GROUP
                elif de_required.issubset(cols):
                    dataset_type = DatasetType.DIFFERENTIAL_EXPRESSION
                else:
                    self.logger.warning(
                        f"Cannot determine type of '{filename}' "
                        f"(no DE/GO/ATAC/Multi-Group/Composition standard columns found). "
                        f"If this is an Expression Summary bundle, place "
                        f"seqviewer_manifest.json in datasets/ or use Import Folder. Skipping."
                    )
                    continue

                # ── GO 데이터이고 gene_set 컬럼이 없으면 표준화 파이프라인 실행 후 parquet 재저장
                if dataset_type == DatasetType.GO_ANALYSIS and 'gene_set' not in cols:
                    try:
                        from models.standard_columns import StandardColumns as SC
                        from utils.go_kegg_loader import standardize_go_dataframe
                        df = standardize_go_dataframe(df)
                        if SC.DIRECTION not in df.columns:
                            df[SC.DIRECTION] = 'UNKNOWN'
                        if SC.ONTOLOGY not in df.columns:
                            df[SC.ONTOLOGY] = 'UNKNOWN'
                        if SC.GENE_SET not in df.columns:
                            df[SC.GENE_SET] = 'UNKNOWN'
                        df.to_parquet(parquet_file, engine='pyarrow', index=False)
                        cols = set(df.columns)
                        self.logger.info(
                            f"Re-saved '{filename}' with gene_set/direction/ontology/_gene_set "
                            "columns added (standardized)"
                        )
                    except Exception as _gs_err:
                        self.logger.warning(
                            f"Could not enrich '{filename}' with gene_set columns: {_gs_err}"
                        )

                # ── 통계 계산 ──────────────────────────────────────────────
                row_count = len(df)
                gene_count = 0
                significant_genes = 0

                if dataset_type == DatasetType.ATAC_SEQ:
                    gene_count = row_count  # ATAC에서는 peak_count 의미
                    if 'adj_pvalue' in cols:
                        try:
                            padj_ok = pd.to_numeric(df['adj_pvalue'], errors='coerce') < 0.05
                            if 'log2fc' in cols:
                                lfc_ok = pd.to_numeric(df['log2fc'], errors='coerce').abs() > 1
                                significant_genes = int((padj_ok & lfc_ok).sum())
                            else:
                                significant_genes = int(padj_ok.sum())
                        except Exception:
                            significant_genes = 0

                elif dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
                    gene_count = row_count
                    if 'adj_pvalue' in cols:
                        try:
                            padj_ok = pd.to_numeric(df['adj_pvalue'], errors='coerce') < 0.05
                            if 'log2fc' in cols:
                                lfc_ok = pd.to_numeric(df['log2fc'], errors='coerce').abs() > 1
                                significant_genes = int((padj_ok & lfc_ok).sum())
                            else:
                                significant_genes = int(padj_ok.sum())
                        except Exception:
                            significant_genes = 0

                elif dataset_type == DatasetType.CHROMVAR_DIFF_TF:
                    gene_count = row_count  # chromVAR에서는 TF(motif) 개수
                    if 'padj' in cols:
                        try:
                            significant_genes = int(
                                (pd.to_numeric(df['padj'], errors='coerce') < 0.05).sum()
                            )
                        except Exception:
                            significant_genes = 0

                elif dataset_type == DatasetType.MULTI_GROUP:
                    gene_count = row_count
                    if 'padj' in cols:
                        try:
                            # Multi-Group은 log2fc가 없으므로 padj만으로 유의미 유전자 판정
                            significant_genes = int(
                                (pd.to_numeric(df['padj'], errors='coerce') < 0.05).sum()
                            )
                        except Exception:
                            significant_genes = 0

                elif dataset_type == DatasetType.COMPOSITION:
                    gene_count = row_count  # composition에서는 cell type 수
                    if 'fdr' in cols:
                        try:
                            significant_genes = int(
                                (pd.to_numeric(df['fdr'], errors='coerce') < 0.05).sum()
                            )
                        except Exception:
                            significant_genes = 0

                # ── alias: 파일명에서 uuid8 suffix 제거 ───────────────────
                # 예) "MonTG_vs_nMonTF_de_b8cc6614.parquet" → "MonTG_vs_nMonTF_de"
                stem = parquet_file.stem  # 확장자 제외
                import re
                alias = re.sub(r'_[0-9a-f]{8}$', '', stem) or stem

                # ── 메타데이터 항목 생성 ────────────────────────────────────
                new_id = str(uuid.uuid4())
                metadata = PreloadedDatasetMetadata(
                    dataset_id=new_id,
                    alias=alias,
                    original_filename=filename,
                    dataset_type=dataset_type,
                    row_count=row_count,
                    gene_count=gene_count,
                    significant_genes=significant_genes,
                    import_date=datetime.now().isoformat(),
                    file_path=filename,
                    notes="Auto-imported (no metadata.json entry found)",
                )

                self.metadata_list.append(metadata)
                self._file_source_dirs[filename] = str(datasets_dir)
                auto_imported += 1

                self.logger.info(
                    f"Auto-imported '{alias}' ({dataset_type.value}, "
                    f"{row_count} rows) from {filename}"
                )

            # 새로 등록된 항목이 있으면 metadata.json 저장
            if auto_imported > 0:
                self._save_metadata()
                self.logger.info(f"Auto-imported {auto_imported} orphan parquet file(s)")

        except Exception as e:
            self.logger.error(f"Failed to scan directory: {e}")

        return auto_imported
    
    def _load_metadata(self):
        """메타데이터 파일 로드 (레거시 메서드 - 하위 호환성)"""
        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.metadata_list = [
                        PreloadedDatasetMetadata.from_dict(item) 
                        for item in data.get('datasets', [])
                    ]
                
                # 절대 경로를 파일명만으로 수정 (호환성)
                needs_update = False
                for metadata in self.metadata_list:
                    file_path = Path(metadata.file_path)
                    if file_path.is_absolute():
                        # 절대 경로면 파일명만 추출
                        metadata.file_path = file_path.name
                        needs_update = True
                        self.logger.info(f"Converted absolute path to filename: {metadata.file_path}")
                
                # 수정사항이 있으면 저장
                if needs_update:
                    self._save_metadata()
                
                self.logger.info(f"Loaded {len(self.metadata_list)} dataset metadata from database")
            except Exception as e:
                self.logger.error(f"Failed to load metadata: {e}")
                self.metadata_list = []
        else:
            self.metadata_list = []
            self._save_metadata()
    
    def _find_dataset_file(self, file_path: str) -> Optional[Path]:
        """
        다중 경로에서 데이터셋 파일 찾기
        
        Args:
            file_path: 파일 경로 (상대 또는 파일명)
            
        Returns:
            찾은 파일의 절대 경로 또는 None
        """
        filename = Path(file_path).name
        
        # 0. 파일이 로드된 원본 디렉토리 우선 검색 (정확한 파일 매칭)
        if filename in self._file_source_dirs:
            source_dir = Path(self._file_source_dirs[filename])
            source_file = source_dir / filename
            if source_file.exists():
                self.logger.debug(f"Found in original source: {source_file}")
                return source_file
        
        # 1. 외부 데이터 폴더에서 검색
        if self.external_data_dir:
            external_file = self.external_data_dir / "datasets" / filename
            if external_file.exists():
                self.logger.debug(f"Found in external data: {external_file}")
                return external_file
        
        # 2. 레거시 데이터베이스에서 검색
        if self.legacy_database_dir:
            legacy_file = self.legacy_database_dir / "datasets" / filename
            if legacy_file.exists():
                self.logger.debug(f"Found in legacy database: {legacy_file}")
                return legacy_file
        
        # 3. 기본 datasets 폴더에서 검색 (단일 경로 모드)
        default_file = self.datasets_dir / filename
        if default_file.exists():
            return default_file
        
        self.logger.warning(f"Dataset file not found in any location: {filename}")
        return None
    
    def _save_metadata(self):
        """메타데이터 파일 저장"""
        try:
            data = {
                'version': '1.0',
                'last_updated': datetime.now().isoformat(),
                'datasets': [meta.to_disk_dict() for meta in self.metadata_list]
            }
            with open(self.metadata_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            self.logger.info(f"Saved {len(self.metadata_list)} dataset metadata")
        except Exception as e:
            self.logger.error(f"Failed to save metadata: {e}")
            raise

    # significant_genes 계산 기준 버전. 기준식이 또 바뀌면 이 값을 올려서
    # PreloadedDatasetMetadata.sig_genes_criteria_version < 이 값인 데이터셋만
    # 다시 스캔하게 한다.
    _SIG_GENES_CRITERIA_VERSION = 1

    def _migrate_significant_genes(self):
        """
        기존 데이터셋의 significant_genes를 새 기준으로 소급 재계산.

        구버전 기준: padj < 0.05
        신버전 기준: padj < 0.05  AND  |log2FC| > 1

        log2fc 컬럼이 없는 데이터셋은 건드리지 않음.

        이미 현재 기준(_SIG_GENES_CRITERIA_VERSION)으로 확인된 데이터셋은
        sig_genes_criteria_version 플래그로 건너뛴다 — 이 플래그가 없던 시절에는
        매 앱 실행마다 모든 DE 데이터셋의 parquet 전체를 다시 읽어 2개 컬럼만
        재확인했는데, 누적형 공유 DB에서는 데이터셋이 쌓일수록 시작 시간이
        느려지는 원인이었다. 필요한 2개 컬럼만 읽어 1회성 비용도 줄인다.
        """
        updated_count = 0
        # 소스 디렉토리별로 변경 여부 추적
        dirty_source_dirs: set = set()

        for meta in self.metadata_list:
            if meta.dataset_type != DatasetType.DIFFERENTIAL_EXPRESSION:
                continue
            if meta.sig_genes_criteria_version >= self._SIG_GENES_CRITERIA_VERSION:
                continue

            source_dir = self._file_source_dirs.get(meta.file_path)
            if not source_dir:
                continue

            parquet_path = Path(source_dir) / meta.file_path
            if not parquet_path.exists():
                continue

            try:
                import pyarrow.parquet as pq
                available = set(pq.ParquetFile(parquet_path).schema_arrow.names)
                if 'log2fc' not in available or 'adj_pvalue' not in available:
                    # 재계산에 필요한 컬럼이 없어 소급 적용 불가 — 그래도 앱을 열 때마다
                    # 다시 스캔하지 않도록 "확인 완료"로 표시해둔다.
                    meta.sig_genes_criteria_version = self._SIG_GENES_CRITERIA_VERSION
                    updated_count += 1
                    dirty_source_dirs.add(source_dir)
                    continue

                df = pd.read_parquet(parquet_path, columns=['log2fc', 'adj_pvalue'])

                padj_ok = pd.to_numeric(df['adj_pvalue'], errors='coerce') < 0.05
                lfc_ok  = pd.to_numeric(df['log2fc'],     errors='coerce').abs() > 1
                new_sig = int((padj_ok & lfc_ok).sum())

                if new_sig != meta.significant_genes:
                    self.logger.info(
                        f"[migrate] {meta.alias}: sig_genes {meta.significant_genes} → {new_sig}"
                    )
                    meta.significant_genes = new_sig
                meta.sig_genes_criteria_version = self._SIG_GENES_CRITERIA_VERSION
                updated_count += 1
                dirty_source_dirs.add(source_dir)

            except Exception as e:
                self.logger.warning(f"[migrate] Could not process {meta.file_path}: {e}")

        if updated_count == 0:
            self.logger.debug("[migrate] significant_genes already up-to-date, nothing changed")
            return

        self.logger.info(f"[migrate] Updated {updated_count} dataset(s), saving metadata")

        # 변경된 소스 디렉토리별로 metadata.json 저장
        for source_dir_str in dirty_source_dirs:
            source_dir_path = Path(source_dir_str).parent  # datasets/ 의 부모 = database 루트
            meta_file = source_dir_path / "metadata.json"
            if not meta_file.exists():
                # 외부 데이터 경로는 self.metadata_file 사용
                meta_file = self.metadata_file

            # 해당 소스 디렉토리에 속한 메타데이터만 추출
            metas_for_dir = [
                m for m in self.metadata_list
                if self._file_source_dirs.get(m.file_path) == source_dir_str
            ]
            try:
                data = {
                    'version': '1.0',
                    'last_updated': datetime.now().isoformat(),
                    'datasets': [m.to_disk_dict() for m in metas_for_dir]
                }
                with open(meta_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                self.logger.info(f"[migrate] Saved {meta_file}")
            except Exception as e:
                self.logger.error(f"[migrate] Failed to save {meta_file}: {e}")

    def import_from_folder(self, source_dir: Path) -> tuple:
        """
        외부 폴더에 있는 metadata.json(또는 3차 파이프라인의 seqviewer_manifest.json)
        + parquet 파일들을 현재 DB에 병합.

        source_dir 안에 metadata.json 또는 seqviewer_manifest.json 이 있으면 해당 항목을
        읽어 (experiment_condition / organism / tags 등 메타데이터 포함) 등록합니다.
        둘 다 없으면 datasets/ 하위의 parquet 파일만 복사하여
        _scan_and_auto_import() 방식으로 자동 판별 등록합니다 (메타데이터는 비어있음).

        - parquet 파일은 self.datasets_dir 로 복사됩니다.
        - chromVAR 데이터셋이 있고 datasets/ 폴더에 tf_variability.csv 가 있으면 같이 복사합니다.
        - dataset_id 또는 파일명이 이미 존재하면 건너뜁니다(덮어쓰기 안 함).

        Args:
            source_dir: 병합할 폴더 경로 (metadata.json + datasets/ 폴더 포함)

        Returns:
            tuple[int, int, int]: (imported, skipped_duplicate, skipped_no_file)
        """
        source_dir = Path(source_dir)
        imported = 0
        skipped_dup = 0
        skipped_no_file = 0

        # 경로명에서 project / researcher / analysis_date 추론 (metadata·manifest 양쪽 공통 fallback)
        _apply_path_fallback = _folder_fallback(source_dir)

        meta_file = source_dir / "metadata.json"
        manifest_file = source_dir / "seqviewer_manifest.json"
        expression_manifest = source_dir / "manifest.json"
        is_manifest = not meta_file.exists() and manifest_file.exists()
        chosen_file = manifest_file if is_manifest else meta_file
        data = None

        if chosen_file.exists():
            # ── metadata.json / seqviewer_manifest.json 기반 병합 ──────────
            try:
                with open(chosen_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            except Exception as e:
                self.logger.error(f"import_from_folder: failed to read {chosen_file}: {e}")
                return 0, 0, 0
        elif expression_manifest.exists():
            # HypoMap 등 파이프라인 고유 manifest.json (단일 expression 테이블)
            data = _load_expression_manifest(source_dir, 'manifest.json')
            is_manifest = True
            chosen_file = expression_manifest

        if data is not None:
            existing_ids = {m.dataset_id for m in self.metadata_list}
            existing_ids.update(i for m in self.metadata_list for i in m.previous_ids)
            existing_files = {m.file_path for m in self.metadata_list}

            # parquet 파일 검색 경로: metadata.json 옆의 datasets/ 폴더 또는 source_dir 직접
            source_datasets_dir = source_dir / "datasets"

            # chromVAR TF 이름 조회용 tf_variability.csv 동반 복사 (있으면)
            self._install_tf_variability(lambda name: source_datasets_dir / name)

            for item in data.get('datasets', []):
                if is_manifest:
                    item = _normalize_manifest_item(item)
                try:
                    meta = PreloadedDatasetMetadata.from_dict(item)
                except Exception as e:
                    self.logger.warning(f"import_from_folder: invalid metadata item, skipping — {e}")
                    skipped_no_file += 1
                    continue

                # 파일 경로를 파일명만으로 정규화
                meta.file_path = Path(meta.file_path).name
                _apply_path_fallback(meta)

                # 중복 체크: dataset_id(UUID)가 동일하면 이미 반입된 데이터셋
                # file_path는 검사하지 않음 — organism이 달라도 조건명이 같으면
                # 파일명이 겹칠 수 있으며, 파일명 충돌은 아래 uuid-suffix 코드가 처리한다
                if meta.dataset_id in existing_ids:
                    self.logger.debug(f"import_from_folder: skipping duplicate '{meta.alias}' (same dataset_id)")
                    skipped_dup += 1
                    continue

                # parquet 파일 탐색
                src_parquet = source_datasets_dir / meta.file_path
                if not src_parquet.exists():
                    src_parquet = source_dir / meta.file_path  # fallback: source_dir 직접
                if not src_parquet.exists():
                    self.logger.warning(
                        f"import_from_folder: parquet not found for '{meta.alias}', skipping"
                    )
                    skipped_no_file += 1
                    continue

                dest_name = self._install_parquet(src_parquet, meta.file_path)
                meta.file_path = dest_name

                def _find_companion(cname):
                    for candidate in (source_datasets_dir / cname, source_dir / cname):
                        if candidate.exists():
                            return candidate
                    return None

                self._install_companions(meta, _find_companion)

                self.metadata_list.append(meta)
                self._file_source_dirs[meta.file_path] = str(self.datasets_dir)
                imported += 1
                self.logger.info(
                    f"import_from_folder: imported '{meta.alias}' → {dest_name}"
                )

        else:
            # ── metadata.json 없음: datasets/ 폴더 내 parquet 복사 후 자동 등록 ──
            source_datasets_dir = source_dir / "datasets"
            search_dir = source_datasets_dir if source_datasets_dir.exists() else source_dir

            for parquet_file in sorted(search_dir.glob("*.parquet")):
                dest_name = parquet_file.name
                dest_parquet = self.datasets_dir / dest_name
                if dest_parquet.exists():
                    # 파일 크기가 같으면 동일 파일로 간주하고 스킵
                    if dest_parquet.stat().st_size == parquet_file.stat().st_size:
                        skipped_dup += 1
                        continue
                    # 크기가 다르면 다른 파일(같은 조건명, 다른 organism 등) → uuid suffix 부여
                    stem = parquet_file.stem
                    suffix = str(uuid.uuid4())[:8]
                    dest_name = f"{stem}_{suffix}.parquet"
                    dest_parquet = self.datasets_dir / dest_name

                shutil.copy2(parquet_file, dest_parquet)
                # auto-import 스캔이 새 파일을 감지하도록 datasets_dir 를 다시 스캔
                # (직접 등록하지 않고 _scan_and_auto_import 에 맡김)

            # 복사 후 자동 스캔 실행 → 새로 복사된 파일 등록
            ids_before = {m.dataset_id for m in self.metadata_list}
            imported = self._scan_and_auto_import(self.datasets_dir)

            # 방금 스캔으로 추가된 항목에만 path 추론 메타데이터 채우기 — DB에 이미 있던
            # 데이터셋은 이 폴더와 상관없으므로 건드리지 않는다
            if _apply_path_fallback.active:
                for meta in self.metadata_list:
                    if meta.dataset_id not in ids_before:
                        _apply_path_fallback(meta)

        if imported > 0:
            self._save_metadata()

        return imported, skipped_dup, skipped_no_file

    def _install_parquet(self, src: Path, name: str) -> str:
        """src를 datasets 폴더에 name으로 복사. 같은 이름이 이미 있으면 uuid 접미사를 붙인
        새 이름을 쓴다(덮어쓰지 않음). 실제로 쓴 파일명을 돌려준다."""
        dest_name = Path(name).name
        dest = self.datasets_dir / dest_name
        if dest.exists():
            dest_name = f"{Path(dest_name).stem}_{str(uuid.uuid4())[:8]}.parquet"
            dest = self.datasets_dir / dest_name
        shutil.copy2(src, dest)
        return dest_name

    def _install_companions(self, meta: PreloadedDatasetMetadata, find) -> None:
        """Expression summary/distribution companion(pct/gene_index/summary)을 복사하고
        schema의 파일명을 실제로 쓴 이름으로 고친다. ``find(name)`` → 원본 Path 또는 None."""
        for schema_attr in ('expression_schema', 'distribution_schema'):
            schema = getattr(meta, schema_attr, None) or {}
            companions = schema.get('companion_files') or {}
            if not isinstance(companions, dict) or not companions:
                continue
            updated = {}
            for key, cname in companions.items():
                cname = Path(str(cname)).name
                src_c = find(cname)
                if src_c is None:
                    self.logger.warning(
                        f"companion '{cname}' not found for '{meta.alias}'")
                    updated[key] = cname
                    continue
                dest_c = self.datasets_dir / cname
                if dest_c.exists() and dest_c.stat().st_size != Path(src_c).stat().st_size:
                    cname = f"{Path(cname).stem}_{str(uuid.uuid4())[:8]}.parquet"
                    dest_c = self.datasets_dir / cname
                if not dest_c.exists():
                    shutil.copy2(src_c, dest_c)
                updated[key] = cname
            schema = dict(schema)
            schema['companion_files'] = updated
            setattr(meta, schema_attr, schema)

    def _install_tf_variability(self, find) -> None:
        """chromVAR TF 이름 조회용 tf_variability.csv/.tsv (DB에 아직 없을 때만 복사).
        ``find(name)`` → 원본 Path 또는 None."""
        for var_name in ("tf_variability.csv", "tf_variability.tsv"):
            if (self.datasets_dir / var_name).exists():
                continue
            src_var = find(var_name)
            if src_var is not None and Path(src_var).exists():
                shutil.copy2(src_var, self.datasets_dir / var_name)
                self.logger.info(f"copied '{var_name}' for chromVAR TF name lookup")

    def import_dataset(self, dataset: Dataset, metadata: PreloadedDatasetMetadata) -> bool:
        """
        데이터셋을 데이터베이스에 임포트
        
        Args:
            dataset: Dataset 객체
            metadata: PreloadedDatasetMetadata 객체
            
        Returns:
            bool: 성공 여부
        """
        try:
            # 고유 ID 생성 (없으면)
            if not metadata.dataset_id:
                metadata.dataset_id = str(uuid.uuid4())
            
            # 파일명: "{alias_slug}_{uuid_short}.parquet"
            # alias를 파일명 안전 문자로 변환 + uuid 앞 8자리로 충돌 방지
            import re
            alias_slug = re.sub(r'[^\w가-힣]+', '_', metadata.alias).strip('_')[:40]
            uuid_short = metadata.dataset_id.split('-')[0]   # 예: "57c3c146"
            filename = f"{alias_slug}_{uuid_short}.parquet"
            file_path = self.datasets_dir / filename
            metadata.file_path = filename  # 파일명만 저장 (상대 경로)
            
            # 임포트 날짜 설정
            metadata.import_date = datetime.now().isoformat()
            
            # 데이터 통계 자동 계산
            metadata.row_count = len(dataset.dataframe)
            metadata.gene_count = len(dataset.get_genes())
            
            # 유의미한 유전자/peak 수 계산 (padj < 0.05 AND |log2FC| > 1)
            if dataset.dataset_type in (DatasetType.DIFFERENTIAL_EXPRESSION, DatasetType.ATAC_SEQ):
                df = dataset.dataframe
                if df is not None and 'adj_pvalue' in df.columns:
                    try:
                        padj_ok = pd.to_numeric(df['adj_pvalue'], errors='coerce') < 0.05
                        if 'log2fc' in df.columns:
                            lfc_ok = pd.to_numeric(df['log2fc'], errors='coerce').abs() > 1
                            metadata.significant_genes = int((padj_ok & lfc_ok).sum())
                        else:
                            metadata.significant_genes = int(padj_ok.sum())
                    except Exception:
                        metadata.significant_genes = 0
            elif DatasetType.META_ANALYSIS in (dataset.dataset_type, metadata.dataset_type):
                # meta 결과: combined FDR < 0.05 인 유전자/term 수 (Stouffer → RE → Fisher 순)
                df = dataset.dataframe
                for col in ("meta_fdr_stouffer", "meta_fdr_re", "meta_fdr_fisher"):
                    if df is not None and col in df.columns:
                        metadata.significant_genes = int(
                            (pd.to_numeric(df[col], errors='coerce') < 0.05).sum())
                        break
            elif dataset.dataset_type == DatasetType.MULTI_GROUP:
                # Multi-Group은 log2fc가 없으므로 padj만으로 유의미 유전자 판정
                df = dataset.dataframe
                if df is not None and 'padj' in df.columns:
                    try:
                        metadata.significant_genes = int(
                            (pd.to_numeric(df['padj'], errors='coerce') < 0.05).sum()
                        )
                    except Exception:
                        metadata.significant_genes = 0

            # Parquet 형식으로 저장
            # GO 데이터의 경우 _gene_set 컬럼 (set 타입) 처리
            if dataset.dataframe is None:
                raise ValueError("Dataset has no dataframe to save")
            
            df_to_save = dataset.dataframe.copy()
            if '_gene_set' in df_to_save.columns:
                # set(또는 parquet 왕복 후의 list/ndarray)을 '/'-구분 문자열로 변환.
                # np.ndarray/list 등 배열형 값에 pd.isna() 를 직접 쓰면 원소별 배열이 반환돼
                # 뒤이은 bool 평가에서 "truth value of an array ... is ambiguous" 로 죽는다
                # (parquet 의 list<string> 컬럼은 pandas 로 읽으면 셀이 set 이 아니라 ndarray
                # 가 되는 경우가 흔함) — 배열형인지 먼저 판별해 그 경로를 피한다.
                def convert_set_to_str(x):
                    if isinstance(x, (set, frozenset, list, tuple, np.ndarray)):
                        items = sorted(str(v) for v in x)
                        return '/'.join(items) if items else ''
                    if pd.isna(x):  # 이 시점에 x 는 스칼라라고 보장됨
                        return ''
                    return str(x)

                df_to_save['_gene_set'] = df_to_save['_gene_set'].apply(convert_set_to_str)
            
            recipe = dict(metadata.analysis_recipe or {})
            if metadata.dataset_type == DatasetType.META_ANALYSIS:
                from models.data_models import META_RECIPE_KIND
                recipe['kind'] = META_RECIPE_KIND
                metadata.analysis_recipe = recipe
            if recipe:
                # recipe 사본을 parquet 안에도 넣는다 (_recover_recipes_from_parquet)
                import pyarrow as pa
                import pyarrow.parquet as pq
                table = pa.Table.from_pandas(df_to_save)
                schema_meta = dict(table.schema.metadata or {})
                schema_meta[self.RECIPE_PARQUET_KEY] = json.dumps(
                    recipe, ensure_ascii=False, default=str).encode("utf-8")
                pq.write_table(table.replace_schema_metadata(schema_meta), file_path,
                               compression='snappy')
            else:
                df_to_save.to_parquet(file_path, engine='pyarrow', compression='snappy')
            
            # 메타데이터 추가 및 저장
            # 기존 데이터셋 ID가 있으면 업데이트, 없으면 추가
            existing_idx = None
            for idx, meta in enumerate(self.metadata_list):
                if meta.dataset_id == metadata.dataset_id:
                    existing_idx = idx
                    break
            
            if existing_idx is not None:
                self.metadata_list[existing_idx] = metadata
                self.logger.info(f"Updated dataset: {metadata.alias}")
            else:
                self.metadata_list.append(metadata)
                self.logger.info(f"Imported new dataset: {metadata.alias}")
            
            self._save_metadata()
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to import dataset: {e}")
            return False
    
    def load_dataset(self, dataset_id: str) -> Optional[Dataset]:
        """데이터베이스에서 데이터셋 로드 + 실험 식별 메타데이터 부착.

        project/experiment/contrast 필드는 모든 타입에 공통이라 여기서 한 번에 붙인다
        (meta 분석의 같은-실험 판정이 ``dataset.metadata['experiment_id']``를 읽는다).
        """
        dataset = self._load_dataset_impl(dataset_id)
        metadata = self.get_metadata(dataset_id)
        if dataset is not None and metadata is not None:
            if dataset.metadata is None:
                dataset.metadata = {}
            dataset.metadata.update({
                'dataset_id': metadata.dataset_id,
                'project_name': metadata.project_name,
                'experiment_id': metadata.experiment_id,
                'contrast_case': metadata.contrast_case,
                'contrast_control': metadata.contrast_control,
                'n_case': metadata.sample_counts()[0],
                'n_control': metadata.sample_counts()[1],
                'original_filename': metadata.original_filename,
            })
            if metadata.analysis_recipe:
                dataset.metadata['analysis_recipe'] = dict(metadata.analysis_recipe)
        return dataset

    def input_fingerprint(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        """저장 파일의 행 수와 SHA-256 (meta recipe의 입력 기록 — 다시 계산할 때 입력 파일이
        저장 당시와 같은지 판정한다). 데이터셋이나 파일이 없으면 None."""
        metadata = self.get_metadata(dataset_id)
        if metadata is None:
            return None
        path = self._find_dataset_file(metadata.file_path)
        if not path or not path.exists():
            return None
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        n_rows: Optional[int] = None
        try:
            import pyarrow.parquet as pq
            n_rows = int(pq.ParquetFile(path).metadata.num_rows)
        except Exception:  # noqa: BLE001 — not a parquet file: the checksum still decides
            n_rows = None
        return {"n_rows": n_rows, "file_sha256": digest.hexdigest()}

    def _load_dataset_impl(self, dataset_id: str) -> Optional[Dataset]:
        """
        데이터베이스에서 데이터셋 로드
        다중 경로 지원: 외부 데이터 > 레거시 데이터베이스
        
        Args:
            dataset_id: 데이터셋 ID
            
        Returns:
            Optional[Dataset]: Dataset 객체 또는 None
        """
        # 메타데이터 찾기
        metadata = self.get_metadata(dataset_id)
        if metadata is None:
            self.logger.error(f"Dataset not found: {dataset_id}")
            return None
        
        try:
            # 다중 경로에서 파일 찾기
            file_path = self._find_dataset_file(metadata.file_path)
            
            if not file_path or not file_path.exists():
                self.logger.error(f"Dataset file not found: {metadata.file_path}")
                return None

            # chromVAR diff TF는 전용 로더로 처리 (컬럼 정규화 + tf_variability.csv TF 이름 조인)
            if metadata.dataset_type == DatasetType.CHROMVAR_DIFF_TF:
                from utils.chromvar_loader import ChromVARLoader
                dataset = ChromVARLoader().load(file_path, metadata.alias)
                dataset.metadata.update({
                    'experiment_condition': metadata.experiment_condition,
                    'cell_type': metadata.cell_type,
                    'organism': metadata.organism,
                    'tissue': metadata.tissue,
                    'timepoint': metadata.timepoint,
                    'import_date': metadata.import_date,
                    'notes': metadata.notes,
                    'tags': metadata.tags,
                })
                self.logger.info(
                    f"Loaded chromVAR dataset from database: {metadata.alias} "
                    f"({len(dataset.dataframe)} rows)"
                )
                return dataset

            # Multi-Group (LRT/time-series/coexpression module 등)도 전용 로더로 처리.
            # sample_columns / sample_groups 메타데이터는 아래 범용 parquet 로딩 경로에서는
            # 복원되지 않아, Dataset.is_valid 및 Multi-Group Heatmap 등이 깨지므로 필수.
            if metadata.dataset_type == DatasetType.MULTI_GROUP:
                from utils.multi_group_loader import MultiGroupLoader
                dataset = MultiGroupLoader().load_from_parquet(file_path, metadata.alias)
                dataset.metadata.update({
                    'experiment_condition': metadata.experiment_condition,
                    'cell_type': metadata.cell_type,
                    'organism': metadata.organism,
                    'tissue': metadata.tissue,
                    'timepoint': metadata.timepoint,
                    'import_date': metadata.import_date,
                    'notes': metadata.notes,
                    'tags': metadata.tags,
                })
                self.logger.info(
                    f"Loaded multi-group dataset from database: {metadata.alias} "
                    f"({len(dataset.dataframe)} rows)"
                )
                return dataset

            if metadata.dataset_type == DatasetType.COMPOSITION:
                from utils.composition_loader import CompositionLoader
                dataset = CompositionLoader().load(file_path, metadata.alias)
                dataset.metadata.update({
                    'experiment_condition': metadata.experiment_condition,
                    'organism': metadata.organism,
                    'tissue': metadata.tissue,
                    'timepoint': metadata.timepoint,
                    'import_date': metadata.import_date,
                    'notes': metadata.notes,
                    'tags': metadata.tags,
                })
                self.logger.info(
                    f"Loaded composition dataset from database: {metadata.alias} "
                    f"({len(dataset.dataframe)} rows)"
                )
                return dataset

            if metadata.dataset_type == DatasetType.EXPRESSION_DISTRIBUTION:
                from utils.expression_distribution_loader import ExpressionDistributionLoader
                loader = ExpressionDistributionLoader(metadata.distribution_schema)
                dataset = loader.load(
                    file_path, metadata.alias,
                    distribution_schema=metadata.distribution_schema)
                if Path(file_path).parent != self.datasets_dir and any(
                        dataset.metadata.get(k) is None
                        for k in ('gene_index', 'cell_type_summary')):
                    loader.load_companions(dataset, self.datasets_dir)
                dataset.metadata.update({
                    'experiment_condition': metadata.experiment_condition,
                    'organism': metadata.organism,
                    'tissue': metadata.tissue,
                    'timepoint': metadata.timepoint,
                    'import_date': metadata.import_date,
                    'notes': metadata.notes,
                    'tags': metadata.tags,
                    'cell_type_count': metadata.cell_type_count,
                    'sample_count': metadata.sample_count,
                })
                self.logger.info(
                    f"Loaded expression-distribution dataset from database: "
                    f"{metadata.alias} ({len(dataset.dataframe)} rows)"
                )
                return dataset

            if metadata.dataset_type == DatasetType.EXPRESSION_SUMMARY:
                from utils.expression_summary_loader import ExpressionSummaryLoader
                loader = ExpressionSummaryLoader(metadata.expression_schema)
                dataset = loader.load(
                    file_path, metadata.alias,
                    expression_schema=metadata.expression_schema)
                if Path(file_path).parent != self.datasets_dir and any(
                        dataset.metadata.get(k) is None
                        for k in ('pct_matrix', 'gene_index', 'cell_type_summary')):
                    loader.load_companions(dataset, self.datasets_dir)
                dataset.metadata.update({
                    'experiment_condition': metadata.experiment_condition,
                    'organism': metadata.organism,
                    'tissue': metadata.tissue,
                    'timepoint': metadata.timepoint,
                    'import_date': metadata.import_date,
                    'notes': metadata.notes,
                    'tags': metadata.tags,
                    'cell_type_count': metadata.cell_type_count,
                })
                self.logger.info(
                    f"Loaded expression-summary dataset from database: {metadata.alias} "
                    f"({len(dataset.dataframe)} genes)"
                )
                return dataset

            df = pd.read_parquet(file_path, engine='pyarrow')
            
            # GO 데이터의 경우 _gene_set 컬럼을 set으로 복원
            if '_gene_set' in df.columns:
                df['_gene_set'] = df['_gene_set'].apply(
                    lambda x: set(x.split('/')) if isinstance(x, str) and x else set()
                )
            
            # 컬럼명 표준화 (모든 database 파일을 표준화)
            from utils.data_loader import DataLoader
            from models.standard_columns import StandardColumns
            loader = DataLoader()
            
            # 데이터셋 타입에 따라 필수 컬럼 확인
            if metadata.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION:
                required_standard_cols = [StandardColumns.GENE_ID, StandardColumns.LOG2FC, StandardColumns.ADJ_PVALUE]
            elif metadata.dataset_type == DatasetType.GO_ANALYSIS:
                required_standard_cols = [StandardColumns.TERM_ID, StandardColumns.DESCRIPTION, StandardColumns.FDR]
            elif metadata.dataset_type == DatasetType.ATAC_SEQ:
                required_standard_cols = [StandardColumns.PEAK_ID, StandardColumns.LOG2FC, StandardColumns.ADJ_PVALUE]
            else:
                required_standard_cols = []
            
            all_standard_present = all(col in df.columns for col in required_standard_cols) if required_standard_cols else True
            
            if not all_standard_present and metadata.dataset_type == DatasetType.GO_ANALYSIS:
                # GO 데이터: GOKEGGLoader로 처리 (GO.ID + KEGG.ID 동시 매핑 지원)
                from utils.go_kegg_loader import GOKEGGLoader
                go_loader = GOKEGGLoader()
                df = go_loader._standardize_columns(df)
                original_columns = {}
                self.logger.info(f"Applied GO column standardization via GOKEGGLoader")
            elif not all_standard_present:
                # 표준화되지 않은 구버전 database (DE/ATAC) - 변환 필요
                auto_mapping = loader._map_columns(df, metadata.dataset_type)
                df, original_columns = loader._standardize_columns(df, auto_mapping, metadata.dataset_type)
                self.logger.info(f"Converted legacy database columns to standard format")
            elif metadata.dataset_type == DatasetType.GO_ANALYSIS:
                # GO 데이터는 필수 컬럼이 있어도 Gene.Set / GO.ID 등 점 구분자 컬럼이
                # 아직 rename 안 됐을 수 있으므로 항상 표준화 파이프라인 실행
                from utils.go_kegg_loader import GOKEGGLoader
                go_loader = GOKEGGLoader()
                df = go_loader._standardize_columns(df)
                original_columns = {}
                self.logger.info(f"Applied GO column standardization (dot-separator rename)")
            else:
                # 이미 표준화된 database
                original_columns = {}
                self.logger.info(f"Database already has standard column names")
            
            # gene_id와 symbol을 문자열로 변환 (ENTREZ ID 등이 정수형일 수 있음)
            if StandardColumns.GENE_ID in df.columns:
                df[StandardColumns.GENE_ID] = df[StandardColumns.GENE_ID].astype(str)
            
            if StandardColumns.SYMBOL in df.columns:
                df[StandardColumns.SYMBOL] = df[StandardColumns.SYMBOL].astype(str)
            
            self.logger.info(f"Available columns: {df.columns.tolist()[:10]}")
            
            # GO 데이터의 경우 fold_enrichment 파생 계산 (없을 때만)
            if metadata.dataset_type == DatasetType.GO_ANALYSIS:
                fe_col = StandardColumns.FOLD_ENRICHMENT
                if fe_col not in df.columns:
                    try:
                        df = loader._compute_fold_enrichment(df)
                    except Exception as _fe_err:
                        self.logger.warning(f"Could not compute fold_enrichment: {_fe_err}")

                # direction / gene_set / ontology 복구
                # parquet 직접 반입 등으로 이 컬럼들이 없을 수 있음
                need_direction = StandardColumns.DIRECTION not in df.columns
                need_gene_set  = StandardColumns.GENE_SET  not in df.columns
                need_ontology  = StandardColumns.ONTOLOGY  not in df.columns

                if need_direction or need_gene_set or need_ontology:
                    try:
                        from utils.go_kegg_loader import GOKEGGLoader
                        go_loader = GOKEGGLoader()
                        # gene_set 컬럼이 없으면 UNKNOWN으로 채움 (스캔 단계에서 이미 재저장 시도됨)
                        if need_gene_set:
                            df[StandardColumns.GENE_SET] = 'UNKNOWN'
                            self.logger.warning(
                                f"'{metadata.alias}': gene_set column missing — "
                                f"Gene Set filter will not work. "
                                f"Re-import the original Excel file to enable it."
                            )
                        # gene_set 이 있으면 direction/ontology 추출 시도
                        if not need_gene_set or StandardColumns.GENE_SET in df.columns:
                            df = go_loader._extract_direction_ontology(df)
                        # 여전히 없으면 기본값
                        if StandardColumns.DIRECTION not in df.columns:
                            df[StandardColumns.DIRECTION] = 'UNKNOWN'
                        if StandardColumns.ONTOLOGY not in df.columns:
                            df[StandardColumns.ONTOLOGY] = 'UNKNOWN'
                        self.logger.info(
                            f"Restored direction/ontology columns for '{metadata.alias}'"
                        )
                    except Exception as _dir_err:
                        self.logger.warning(f"Could not restore direction/ontology: {_dir_err}")
                        if StandardColumns.DIRECTION not in df.columns:
                            df[StandardColumns.DIRECTION] = 'UNKNOWN'
                        if StandardColumns.ONTOLOGY not in df.columns:
                            df[StandardColumns.ONTOLOGY] = 'UNKNOWN'
            
            # ATAC 데이터의 경우 annotation_categories 복원
            atac_annotation_categories = []
            if metadata.dataset_type == DatasetType.ATAC_SEQ:
                if StandardColumns.ANNOTATION in df.columns:
                    from utils.atac_seq_loader import ATACSeqLoader
                    raw_cats = df[StandardColumns.ANNOTATION].dropna().unique().tolist()
                    atac_annotation_categories = ATACSeqLoader()._normalize_annotation_categories(raw_cats)
                    self.logger.debug(f"Restored annotation_categories: {atac_annotation_categories}")

            # Dataset 객체 생성
            dataset_meta = {
                'experiment_condition': metadata.experiment_condition,
                'cell_type': metadata.cell_type,
                'organism': metadata.organism,
                'tissue': metadata.tissue,
                'timepoint': metadata.timepoint,
                'import_date': metadata.import_date,
                'notes': metadata.notes,
                'tags': metadata.tags,
            }
            if atac_annotation_categories:
                dataset_meta['annotation_categories'] = atac_annotation_categories

            dataset = Dataset(
                name=metadata.alias,
                dataset_type=metadata.dataset_type,
                dataframe=df,
                original_columns=original_columns,
                metadata=dataset_meta,
            )
            
            self.logger.info(f"Loaded dataset from database: {metadata.alias} ({len(df)} rows)")
            return dataset
            
        except Exception as e:
            self.logger.error(f"Failed to load dataset: {e}")
            return None
    
    def load_multiple_datasets(self, dataset_ids: List[str]) -> List[Dataset]:
        """
        여러 데이터셋을 한 번에 로드
        
        Args:
            dataset_ids: 데이터셋 ID 리스트
            
        Returns:
            List[Dataset]: Dataset 객체 리스트
        """
        datasets = []
        for dataset_id in dataset_ids:
            dataset = self.load_dataset(dataset_id)
            if dataset:
                datasets.append(dataset)
        return datasets
    
    def delete_dataset(self, dataset_id: str) -> bool:
        """
        데이터셋 삭제
        
        Args:
            dataset_id: 데이터셋 ID
            
        Returns:
            bool: 성공 여부
        """
        metadata = self.get_metadata(dataset_id)
        if metadata is None:
            return False

        try:
            # 파일 삭제 - _find_dataset_file()로 실제 경로 찾기
            file_path = self._find_dataset_file(metadata.file_path)
            if file_path and file_path.exists():
                file_path.unlink()
            else:
                self.logger.warning(f"Dataset file not found during delete: {metadata.file_path}")
            
            # 메타데이터에서 제거
            self.metadata_list = [m for m in self.metadata_list if m.dataset_id != dataset_id]
            self._save_metadata()
            
            self.logger.info(f"Deleted dataset: {metadata.alias}")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to delete dataset: {e}")
            return False
    
    def get_metadata(self, dataset_id: str) -> Optional[PreloadedDatasetMetadata]:
        """
        데이터셋 메타데이터 조회
        
        Args:
            dataset_id: 데이터셋 ID
            
        Returns:
            Optional[PreloadedDatasetMetadata]: 메타데이터 또는 None
        """
        for metadata in self.metadata_list:
            if metadata.dataset_id == dataset_id:
                return metadata
        # 컬렉션 ID로 옮긴 항목은 예전 ID로도 찾는다 (예전 .cmgproj, meta recipe 입력)
        for metadata in self.metadata_list:
            if dataset_id and dataset_id in metadata.previous_ids:
                return metadata
        return None
    
    def get_all_metadata(self) -> List[PreloadedDatasetMetadata]:
        """모든 데이터셋 메타데이터 반환"""
        return self.metadata_list.copy()
    
    def search_datasets(self,
                       query: str = "",
                       cell_type: str = "",
                       organism: str = "",
                       dataset_type: str = "",
                       researcher: str = "",
                       tags: List[str] = None) -> List[PreloadedDatasetMetadata]:
        """
        데이터셋 검색
        
        Args:
            query: 검색 쿼리 (alias, notes, experiment_condition, tags, researcher, accession)
            cell_type: 세포 타입 필터
            organism: 생물종 필터
            tags: 태그 필터
            
        Returns:
            List[PreloadedDatasetMetadata]: 검색 결과
        """
        results = self.metadata_list.copy()
        
        # 쿼리 검색 (alias, condition, notes, tags, researcher, accession 통합)
        if query:
            query_lower = query.lower()
            results = [
                meta for meta in results
                if query_lower in meta.alias.lower()
                or query_lower in meta.notes.lower()
                or query_lower in meta.experiment_condition.lower()
                or any(query_lower in t.lower() for t in meta.tags)
                or any(query_lower in r.lower() for r in meta.researcher)
                or query_lower in meta.accession.lower()
            ]
        
        # 세포 타입 필터
        if cell_type:
            results = [meta for meta in results if cell_type.lower() in meta.cell_type.lower()]
        
        # 생물종 필터
        if organism:
            results = [meta for meta in results if organism.lower() in meta.organism.lower()]
        
        # 태그 필터
        if tags:
            results = [
                meta for meta in results
                if any(tag in meta.tags for tag in tags)
            ]

        # 데이터셋 타입 필터
        if dataset_type:
            results = [
                meta for meta in results
                if meta.dataset_type.value.lower() == dataset_type.lower()
            ]

        # 연구자 필터
        if researcher:
            researcher_lower = researcher.lower()
            results = [
                meta for meta in results
                if any(researcher_lower == r.lower() for r in meta.researcher)
            ]

        return results

    def get_statistics(self) -> Dict[str, Any]:
        """데이터베이스 통계 정보 반환"""
        total_size = 0
        for meta in self.metadata_list:
            file_path = Path(meta.file_path)
            if file_path.exists():
                total_size += file_path.stat().st_size
        
        return {
            'total_datasets': len(self.metadata_list),
            'total_size_mb': total_size / (1024 * 1024),
            'cell_types': list(set(m.cell_type for m in self.metadata_list if m.cell_type)),
            'organisms': list(set(m.organism for m in self.metadata_list if m.organism)),
            'dataset_types': {
                'differential_expression': sum(1 for m in self.metadata_list if m.dataset_type == DatasetType.DIFFERENTIAL_EXPRESSION),
                'go_analysis': sum(1 for m in self.metadata_list if m.dataset_type == DatasetType.GO_ANALYSIS)
            }
        }
    
    def export_dataset(self, dataset_id: str, export_dir: Path) -> bool:
        """
        데이터셋을 외부 폴더로 내보내기 (이식 가능한 형태)

        parquet 파일과 해당 데이터셋의 metadata.json 항목을
        지정한 폴더에 복사합니다. 다른 PC나 다른 인스턴스에서
        metadata.json + datasets/*.parquet 을 data/ 폴더에 붙여넣으면
        즉시 인식됩니다.

        Args:
            dataset_id: 내보낼 데이터셋 ID
            export_dir: 내보낼 대상 폴더 (없으면 자동 생성)

        Returns:
            bool: 성공 여부
        """
        import shutil

        metadata = self.get_metadata(dataset_id)
        if metadata is None:
            self.logger.error(f"Dataset not found: {dataset_id}")
            return False

        try:
            export_dir = Path(export_dir)
            datasets_export_dir = export_dir / "datasets"
            datasets_export_dir.mkdir(parents=True, exist_ok=True)

            # parquet 파일 복사
            src_file = self._find_dataset_file(metadata.file_path)
            if src_file is None or not src_file.exists():
                self.logger.error(f"Source parquet not found: {metadata.file_path}")
                return False

            dest_file = datasets_export_dir / src_file.name
            shutil.copy2(src_file, dest_file)

            # metadata.json 작성 (이 데이터셋 항목만 포함)
            meta_file = export_dir / "metadata.json"
            if meta_file.exists():
                # 기존 파일이 있으면 병합 (중복 ID 제외)
                with open(meta_file, 'r', encoding='utf-8') as f:
                    existing = json.load(f)
                existing_ids = {d['dataset_id'] for d in existing.get('datasets', [])}
                if metadata.dataset_id not in existing_ids:
                    existing.setdefault('datasets', []).append(metadata.to_disk_dict())
                    data = existing
                else:
                    self.logger.info(f"Dataset already in target metadata.json: {metadata.alias}")
                    data = existing
            else:
                data = {
                    'version': '1.0',
                    'last_updated': datetime.now().isoformat(),
                    'datasets': [metadata.to_disk_dict()]
                }

            with open(meta_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            self.logger.info(
                f"Exported '{metadata.alias}' to {export_dir} "
                f"({dest_file.stat().st_size} bytes)"
            )
            return True

        except Exception as e:
            self.logger.error(f"Failed to export dataset: {e}")
            return False

    def refresh_database(self) -> tuple[int, int]:
        """
        데이터베이스를 새로고침하여 metadata.json을 다시 로드합니다.

        사용자가 외부 데이터 폴더(data/)에 parquet 파일을 추가한 후
        이 메서드를 호출하면 metadata.json 없이도 자동으로 등록됩니다.

        Returns:
            tuple[int, int]:
                (json_added, auto_imported)
                - json_added   : metadata.json 에서 새로 읽힌 데이터셋 수
                - auto_imported: 고아 parquet 파일에서 자동 등록된 수
        """
        self.logger.info("Refreshing database...")
        initial_count = len(self.metadata_list)

        # 메타데이터 리스트 초기화
        self.metadata_list = []
        self._file_source_dirs = {}

        # metadata.json 다시 로드 (auto_import 포함)
        # _load_all_metadata → _scan_and_auto_import 순서로 호출됨
        # _scan_and_auto_import의 반환값을 여기서 직접 받기 위해 분리 호출
        # ── 1단계: metadata.json 로드 ──────────────────────────────────
        if self.external_data_dir is None and self.legacy_database_dir is None:
            if self.metadata_file.exists():
                self._load_metadata_from_file(self.metadata_file, self.datasets_dir)
        else:
            if self.external_data_dir and (self.external_data_dir / "metadata.json").exists():
                self._load_metadata_from_file(
                    self.external_data_dir / "metadata.json",
                    self.external_data_dir / "datasets"
                )
            if self.legacy_database_dir and (self.legacy_database_dir / "metadata.json").exists():
                self._load_metadata_from_file(
                    self.legacy_database_dir / "metadata.json",
                    self.legacy_database_dir / "datasets",
                    skip_duplicates=True
                )

        json_count = len(self.metadata_list)
        json_added = json_count - initial_count  # 음수면 삭제된 것

        # ── 2단계: 고아 parquet 자동 등록 ─────────────────────────────
        auto_imported = 0
        if self.external_data_dir:
            # 다중 경로 모드: 외부 데이터 폴더 스캔
            auto_imported += self._scan_and_auto_import(self.external_data_dir / "datasets")
        else:
            # 단일 경로 모드: database_dir/datasets 스캔
            auto_imported += self._scan_and_auto_import(self.datasets_dir)

        total = len(self.metadata_list)
        self.logger.info(
            f"Refresh completed: total={total}, "
            f"from_json={json_added:+d}, auto_imported={auto_imported}"
        )

        return json_added, auto_imported
    
    @staticmethod
    def open_external_data_folder():
        """
        외부 데이터 폴더를 시스템 파일 탐색기에서 엽니다.
        
        사용자가 직접 parquet 파일을 추가할 수 있도록 도와줍니다.
        """
        import subprocess
        import platform
        
        external_dir = DataPathConfig.get_external_datasets_dir()
        external_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            system = platform.system()
            if system == "Windows":
                subprocess.run(["explorer", str(external_dir)], check=False)
            elif system == "Darwin":  # macOS
                subprocess.run(["open", str(external_dir)], check=False)
            elif system == "Linux":
                subprocess.run(["xdg-open", str(external_dir)], check=False)
            else:
                raise OSError(f"Unsupported platform: {system}")
                
            logging.getLogger(__name__).info(f"Opened external data folder: {external_dir}")
            
        except Exception as e:
            logging.getLogger(__name__).error(f"Failed to open folder: {e}")
            raise

