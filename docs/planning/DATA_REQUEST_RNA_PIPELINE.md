# RNA-seq 파이프라인 데이터 요청 (CMG-SeqViewer)

> **날짜:** 2026-12-23 · **수신:** RNA-seq 파이프라인 담당 · **상태:** 요청
>
> ATAC-seq 파이프라인에는 별도 요청서를 보냅니다. 서로의 파일을 기다릴 필요가 없습니다.

## 요약

이미 계산한 값을 더 적어 주시면 되는 요청입니다. 새 분석은 없습니다.

| # | 요청 | 어디에 | 언제부터 | 앱에서 쓰는 곳 |
|---|------|--------|----------|----------------|
| 1 | 비교 양쪽의 시료·개체 ID | manifest(기존 필드) | 다음 실행부터 | 표본 수로 가중한 메타분석, RNA–ATAC 개체 대응 |
| 2 | genome build, 유전자 주석 버전 | manifest | 다음 실행부터 | ATAC peak와 유전자를 같은 기준으로 연결 |
| 3 | log2FC shrinkage와 `lfcse` 확인 | 답장 | 먼저 답 부탁 | random-effects 메타분석 |
| 4 | 전체 유전자의 정규화 발현 행렬 | 기존 `multi_group` 파일 | 여유 있을 때 | 샘플별 발현 그림, 이후 peak–유전자 상관 |

이미 납품한 실행은 다시 만들지 않아도 됩니다. 폴더 구조, 파일명, `dataset_id` 생성식,
`check_manifest.py`는 그대로입니다(pipeline-integration.md §10).

## 1. 시료·개체 ID

§9.3에 이미 있는 선택 필드입니다. DE와 거기서 나온 GO/KEGG 항목에 채워 주세요.

```json
{
  "dataset_type": "differential_expression",
  "file_path": "2026-05-abc-mouse-rna_6H_vs_Ctrl_DE.parquet",
  "contrast_case": "6H",
  "contrast_control": "Ctrl",
  "samples_case": ["6H_1", "6H_2", "6H_3"],
  "samples_control": ["Ctrl_1", "Ctrl_2", "Ctrl_3"],
  "subjects_case": ["M04", "M05", "M06"],
  "subjects_control": ["M01", "M02", "M03"]
}
```

- **DE 모델에 실제로 들어간 시료만** 적습니다. QC에서 뺀 시료는 넣지 않습니다. 앱이 이 목록의 길이를
  표본 수로 씁니다.
- `subjects_*`는 `samples_*`와 **같은 순서, 같은 길이**로 적습니다. 한 개체에서 시료가 둘이면 같은 ID를
  두 번 적습니다.
- 개체 ID는 **실험자가 준 샘플 메타데이터의 값**을 그대로 씁니다. 파이프라인에서 새로 번호를 매기면
  같은 동물의 ATAC 결과와 맞지 않습니다. 개체를 모르면 `subjects_*`는 비워 두고 `samples_*`만 채웁니다.

## 2. genome build와 주석 버전

```json
"genome_build": "mm10",
"annotation_version": "GENCODE vM25"
```

`genome_build`는 기존 필드입니다. `annotation_version`은 새 이름이며, 지금 앱은 오류 없이 무시합니다.
미리 적어 두시면 다음 버전부터 읽습니다.

## 3. 확인 부탁: shrinkage와 `lfcse`

DE parquet의 `log2fc`와 `lfcse`가 어떤 값인지 알려 주세요.

1. `log2fc`는 shrink한 값입니까(apeglm, ashr), 원래 추정값(MLE)입니까?
2. `lfcse` 컬럼이 항상 들어 있습니까? 그 값은 `log2fc`와 **같은 단계**의 표준오차입니까?

random-effects 메타분석은 각 연구의 효과크기를 1/SE²로 가중합니다. shrink한 값은 이미 0 쪽으로 당겨져
있어서 연구를 합칠 때 효과를 작게 보이게 합니다. 우리 규격이 shrinkage를 권장해 왔으므로 파이프라인의
잘못이 아닙니다. 답을 받은 뒤 원래 추정값을 어떻게 함께 납품할지 정하겠습니다. **그 전에 DE 파일에 새
숫자 컬럼을 넣지 말아 주세요.** 앱이 샘플 발현 컬럼으로 잘못 읽을 수 있습니다.

## 4. 정규화 발현 행렬

실행마다 하나, `multi_group` 항목으로 부탁합니다. 앱이 지금도 읽는 형식입니다(§9.6).

| 컬럼 | 내용 |
|------|------|
| `gene_id`, `gene_symbol` | DE 파일과 같은 ID |
| 시료마다 한 컬럼 | VST 값(log2 척도). 컬럼 이름 = `samples_*`의 시료 ID |

- **검정한 모든 유전자**를 넣습니다. 유의한 유전자만 넣으면 배경이 없어 상관 분석에 쓸 수 없습니다.
- `padj`가 없으므로 manifest에 `"dataset_type": "multi_group"`을 꼭 적습니다.
  `experiment_id`는 여러 비교에 걸친 결과의 규칙(§10.3)을 따릅니다.
- `"samples"`와 `"subjects"`에 컬럼 순서대로 시료·개체 ID를 적습니다.
- 지금 납품하는 time-series 파일에 이미 모든 유전자와 모든 시료가 들어 있다면 새 파일은 필요 없습니다.
  그렇다고만 알려 주세요.

## 답장에 부탁드리는 것

1. 3번의 두 질문에 대한 답
2. 1·2번을 다음 실행부터 넣을 수 있는지
3. 4번: 기존 time-series 파일로 충분한지, 새로 만들어야 하는지
