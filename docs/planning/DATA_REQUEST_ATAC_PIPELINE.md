# ATAC-seq 파이프라인 데이터 요청 (CMG-SeqViewer)

> **날짜:** 2026-12-23 · **수신:** ATAC-seq 파이프라인 담당 · **상태:** 요청
>
> RNA-seq 파이프라인에는 별도 요청서를 보냅니다. 서로의 파일을 기다릴 필요가 없습니다.

## 요약

CMG-SeqViewer에 "어떤 TF가 변화를 이끄는가"를 RNA와 함께 보는 기능을 만들고 있습니다. 필요한 값은
대부분 chromVAR와 TOBIAS가 이미 계산한 중간 결과입니다.

| # | 요청 | 어디에 | 언제부터 | 앱에서 쓰는 곳 |
|---|------|--------|----------|----------------|
| 1 | 시료·개체 ID, genome build, 주석 버전 | manifest | 다음 실행부터 | 표본 수, RNA–ATAC 개체 대응, peak–유전자 연결 |
| 2 | DA 파일이 아래 조건을 지키는지 확인 | 답장 | 먼저 답 부탁 | DA–DEG 연관 검정, peak–유전자 연결 |
| 3 | peak별 TF 결합 자리 | 새 파일 | **시험본 1건 먼저** | TF 표적 유전자 검정 |
| 4 | 정규화 count 행렬, chromVAR deviation 행렬 | 새 파일 | 여유 있을 때 | peak–유전자 상관, TF 활성–발현 상관 |

이미 납품한 실행은 다시 만들지 않아도 됩니다. 폴더 구조, 파일명, `dataset_id` 생성식,
`check_manifest.py`는 그대로입니다(pipeline-integration.md §10).

**3·4번 파일은 `datasets[]`가 아니라 `unsupported_datasets[]`에 적어 주세요.** 앱이 아직 받지 않는
형식이라 `datasets[]`에 넣으면 `check_manifest.py`가 실패합니다. 앱이 지원하면 새 점검 스크립트와 함께
알려 드리겠습니다.

## 1. manifest 필드

```json
{
  "dataset_type": "differential_accessibility",
  "file_path": "2026-05-abc-mouse-atac_6H_vs_Ctrl_DA.parquet",
  "contrast_case": "6H",
  "contrast_control": "Ctrl",
  "samples_case": ["A_6H_1", "A_6H_2", "A_6H_3"],
  "samples_control": ["A_Ctrl_1", "A_Ctrl_2", "A_Ctrl_3"],
  "subjects_case": ["M04", "M05", "M06"],
  "subjects_control": ["M01", "M02", "M03"],
  "genome_build": "mm10",
  "annotation_version": "GENCODE vM25"
}
```

- **DA 모델에 실제로 들어간 시료만** 적습니다. 앱이 이 목록의 길이를 표본 수로 씁니다.
- `subjects_*`는 `samples_*`와 **같은 순서, 같은 길이**로 적습니다.
- 개체 ID는 **실험자가 준 샘플 메타데이터의 값**을 그대로 씁니다. 새로 번호를 매기면 같은 동물의 RNA
  결과와 맞지 않습니다. 개체를 모르면 `subjects_*`는 비워 두고 `samples_*`만 채웁니다.
- `annotation_version`은 새 이름이며 지금 앱은 오류 없이 무시합니다. 다음 버전부터 읽습니다.

## 2. 확인 부탁: DA 파일

예전 실행은 유의하지 않은 peak까지 모두 들어 있었습니다. 모든 실행이 그런지 확인 부탁합니다.

1. 검정한 **모든 consensus peak**가 들어 있습니까(padj로 거르지 않음)? 유의한 peak만 있으면 "우연보다
   많은가"를 계산할 배경이 없습니다.
2. `chromosome`, `peak_start`, `peak_end`, `nearest_gene`, `distance_to_tss`, `base_mean`, `lfcse`가 있습니까?
3. 좌표는 BED와 같은 0-based입니까, 1-based입니까?
4. 한 실행 안에서 `peak_id`가 모든 비교에 걸쳐 같은 peak를 가리킵니까? 3·4번 파일은 이 `peak_id`로
   DA와 연결합니다.

## 3. peak별 TF 결합 자리

DA 유전자 옆의 peak에 어떤 TF가 붙는지 알아야 "그 TF의 표적 유전자 발현이 실제로 바뀌었는가"를 검정할 수
있습니다. 두 출처를 **같은 컬럼 형식**으로 부탁합니다.

| 컬럼 | 타입 | 내용 |
|------|------|------|
| `peak_id` | string | DA 파일과 같은 ID |
| `motif_id` | string | 예: `MA0107.1` |
| `tf` | string | TF 이름. 예: `RELA`, 이량체는 `FOS::JUN` |
| `evidence` | string | `motif_match` 또는 `footprint_bound` |
| `condition` | string | `footprint_bound`일 때 결합이 확인된 조건. `motif_match`는 비움 |
| `score` | float | 있으면. motif 점수 또는 footprint 점수 |

- **motif_match:** chromVAR에 넣은 `matchMotifs` 결과에서 TRUE인 (peak, motif) 쌍만 한 줄씩. 실행마다 한
  파일이고, 유의한 peak만이 아니라 **모든 consensus peak**를 씁니다.
- **footprint_bound:** TOBIAS BINDetect가 TF·조건마다 만드는 bound BED를 `peak_id`에 겹쳐서 한 파일로.
  TOBIAS를 돌리지 않은 실행은 생략합니다.
- 파일명은 `<project_name>_peak_motif_match.parquet`, `<project_name>_peak_footprint_bound.parquet`로 합니다.

```json
"unsupported_datasets": [
  {
    "dataset_type": "peak_tf_sites",
    "file_path": "2026-05-abc-mouse-atac_peak_motif_match.parquet",
    "evidence": "motif_match",
    "organism": "mouse",
    "genome_build": "mm10",
    "project_name": "2026-05-abc-mouse-atac",
    "experiment_id": "2026-05-abc-mouse-atac"
  }
]
```

행이 수백만에서 수천만이 될 수 있습니다. **전체에 적용하기 전에 실행 하나로 시험본을 만들어** 행 수와 파일
크기를 알려 주세요. 너무 크면 범위를 줄이는 방법을 앱 쪽에서 정해 다시 알려 드리겠습니다.

## 4. 샘플별 행렬 (여유 있을 때)

| 파일 | 행 | 값 | 컬럼 |
|------|----|----|------|
| `<project_name>_atac_norm.parquet` | 모든 consensus peak (`peak_id`) | 정규화 count, log2 척도(VST 등) | 시료마다 하나 |
| `<project_name>_chromvar_dev.parquet` | motif (`motif_id`, `tf`) | chromVAR deviation z-score | 시료마다 하나 |

- 시료 컬럼 이름은 `samples_*`의 시료 ID와 같게 합니다.
- `unsupported_datasets[]`에 `"dataset_type": "sample_matrix"`, `"matrix_kind": "atac_norm"` 또는
  `"chromvar_dev"`로 적고, `"samples"`와 `"subjects"`를 컬럼 순서대로 넣습니다.
- RNA와 같은 개체에서 얻은 실험, 그리고 시점이나 조건이 많아 시료가 12개 이상인 실험부터 쓸모가 있습니다.

## 답장에 부탁드리는 것

1. 2번의 네 질문에 대한 답
2. 1번을 다음 실행부터 넣을 수 있는지
3. 3번 시험본 1건과 행 수·파일 크기. 형식에 문제가 있으면 의견도 부탁합니다
4. 4번을 만들 수 있는지, 정규화 방법은 무엇인지
