# Pipeline Integration Guide

RNA-seq DE/GO 분석 파이프라인 출력물을 cmg-seqviewer에 바로 연결하기 위한 규격 문서입니다.

이 문서는 두 부분으로 나뉩니다.

- **§1–9: 누구나 쓰는 반입 형식.** 어느 파이프라인의 결과든 이 형식만 맞으면 들어오고, 들어온
  뒤에는 모든 기능을 쓸 수 있습니다. manifest 필드가 비어 있어도 반입은 막히지 않으며, 빈 값은
  앱에서 채웁니다.
- **§10: CMG 파이프라인 납품 규약.** CMG 내부 파이프라인 결과가 메타정보까지 채워진 채 바로
  들어오도록 정한 추가 규칙입니다. 납품 전 점검 스크립트 `scripts/check_manifest.py`와 함께
  관리합니다.

---

## 목차

1. [개요](#1-개요)
2. [출력 디렉토리 구조](#2-출력-디렉토리-구조)
3. [DE 결과 parquet 규격](#3-de-결과-parquet-규격)
4. [GO 결과 parquet 규격](#4-go-결과-parquet-규격)
5. [metadata.json 규격](#5-metadatajson-규격)
6. [앱 연결 방법](#6-앱-연결-방법)
7. [R 파이프라인 구현 예시](#7-r-파이프라인-구현-예시)
8. [주의사항](#8-주의사항)
9. [`seqviewer_manifest.json` 규격](#9-seqviewer_manifestjson-규격)
10. [CMG 파이프라인 납품 규약](#10-cmg-파이프라인-납품-규약)

---

## 1. 개요

### 현재 워크플로우 (문제점)

```
파이프라인 출력 (Excel / CSV)
        ↓
  앱에서 파일 수동 불러오기
        ↓
  컬럼명 매핑 (ColumnMapper dialog)  ← 매번 반복
        ↓
  DB import
```

파이프라인 출력 구조가 고정되어 있음에도 불구하고 앱에서 컬럼 매핑을 매번 반복해야 하는 마찰이 있습니다.

### 개선된 워크플로우

```
파이프라인 출력 (표준 컬럼명 parquet + metadata.json)
        ↓
  data/datasets/ 폴더에 복사
        ↓
  앱 재시작 → 자동 인식  ← 컬럼 매핑 불필요
```

파이프라인 마지막 단계에서 **표준 컬럼명 parquet** 와 **metadata.json** 을 함께 생성하면, 앱은 컬럼 매핑 없이 즉시 데이터를 인식합니다.

---

## 2. 출력 디렉토리 구조

파이프라인은 아래 구조로 출력해야 합니다.

```
output/
├── metadata.json              ← 필수: 앱 인식의 핵심
└── datasets/
    ├── {alias}_de_{uuid8}.parquet    ← DE 결과
    └── {alias}_go_{uuid8}.parquet   ← GO 결과
```

### 파일명 규칙

```
{alias_slug}_{uuid8}.parquet
```

| 항목 | 설명 | 예시 |
|------|------|------|
| `alias_slug` | alias를 영숫자/한글/언더스코어만 남긴 문자열 (최대 40자) | `MonTG_vs_nMonTF_de` |
| `uuid8` | UUID v4 앞 8자리 (충돌 방지용) | `b8cc6614` |

> **주의**: 파일명에 공백, `-`, `(`, `)` 등 특수문자는 `_`로 변환해야 합니다.

---

## 3. DE 결과 parquet 규격

### 필수 컬럼 (반드시 포함)

| 컬럼명 | 타입 | 설명 |
|--------|------|------|
| `gene_id` | `string` | 유전자 식별자 (ENSEMBL ID 또는 symbol) |
| `symbol` | `string` | 유전자 심볼 (사람이 읽을 수 있는 이름) |
| `log2fc` | `float64` | Log2 Fold Change |
| `adj_pvalue` | `float64` | FDR (Benjamini-Hochberg adjusted p-value) |

> `symbol` 컬럼이 없을 경우 앱이 `gene_id` 값을 자동으로 복사해 사용합니다 (fallback). 가능하면 명시적으로 포함하는 것을 권장합니다.

### 권장 컬럼 (있으면 시각화에 활용됨)

| 컬럼명 | 타입 | 설명 |
|--------|------|------|
| `base_mean` | `float64` | 전체 샘플 평균 발현량 (DESeq2: baseMean) |
| `pvalue` | `float64` | Raw p-value |
| `lfcse` | `float64` | Log2FC standard error (DESeq2: lfcSE) |
| `stat` | `float64` | Test statistic (DESeq2: stat) |

### DESeq2 출력 컬럼 대응표

| DESeq2 컬럼명 | 표준 컬럼명 | 비고 |
|---------------|------------|------|
| rownames (ENSEMBL ID) | `gene_id` | |
| gene_symbol 또는 별도 컬럼 | `symbol` | |
| `baseMean` | `base_mean` | |
| `log2FoldChange` | `log2fc` | apeglm shrinkage 후 권장 |
| `lfcSE` | `lfcse` | |
| `stat` | `stat` | |
| `pvalue` | `pvalue` | |
| `padj` | `adj_pvalue` | |

### 예시 데이터 (상위 3행)

```
gene_id          symbol    base_mean  log2fc   lfcse   stat    pvalue      adj_pvalue
ENSMUSG00000001  Actb      1523.4     -1.82    0.12    -15.2   1.2e-52     3.4e-49
ENSMUSG00000002  Gapdh     2841.1      0.43    0.09     4.8    1.6e-06     1.2e-04
ENSMUSG00000003  Tnf        234.7      3.21    0.21    15.3    8.9e-53     3.1e-49
```

---

## 4. GO 결과 parquet 규격

### 필수 컬럼 (반드시 포함)

| 컬럼명 | 타입 | 설명 |
|--------|------|------|
| `term_id` | `string` | GO ID 또는 KEGG ID (예: `GO:0006955`, `mmu04110`) |
| `description` | `string` | Term 설명 (예: `immune response`) |
| `gene_count` | `int64` | 해당 term에 속한 유전자 수 |
| `fdr` | `float64` | BH-adjusted p-value |

### 권장 컬럼

| 컬럼명 | 타입 | 설명 | 예시 |
|--------|------|------|------|
| `pvalue` | `float64` | Raw p-value | `0.0001` |
| `qvalue` | `float64` | Q-value | `0.0023` |
| `gene_symbols` | `string` | 유전자 심볼 목록 (`/` 구분자) | `"Tnf/Il6/Cxcl10"` |
| `gene_ratio` | `string` | `"분자/분모"` 형식 | `"15/342"` |
| `bg_ratio` | `string` | `"분자/분모"` 형식 | `"200/20000"` |
| `direction` | `string` | 발현 방향 | `UP` / `DOWN` / `TOTAL` |
| `ontology` | `string` | Ontology 종류 | `BP` / `MF` / `CC` / `KEGG` |

### clusterProfiler 출력 컬럼 대응표

| clusterProfiler 컬럼명 | 표준 컬럼명 | 비고 |
|------------------------|------------|------|
| `ID` | `term_id` | |
| `Description` | `description` | |
| `Count` | `gene_count` | |
| `pvalue` | `pvalue` | |
| `p.adjust` | `fdr` | |
| `qvalue` | `qvalue` | |
| `geneID` | `gene_symbols` | `/`로 구분된 문자열 그대로 사용 가능 |
| `GeneRatio` | `gene_ratio` | |
| `BgRatio` | `bg_ratio` | |

> `direction` 과 `ontology` 컬럼은 clusterProfiler 출력에 없습니다. 파이프라인에서 직접 추가해야 합니다.

---

## 5. metadata.json 규격

### 전체 구조

```json
{
  "version": "1.0",
  "last_updated": "2026-03-10T09:00:00",
  "datasets": [
    { ... },
    { ... }
  ]
}
```

### 데이터셋 항목 (datasets 배열의 각 원소)

| 필드명 | 타입 | 필수 | 설명 |
|--------|------|------|------|
| `dataset_id` | `string` | ✅ | UUID v4 (파이프라인에서 생성, 파일명의 앞 8자리와 일치해야 함) |
| `alias` | `string` | ✅ | 앱에 표시될 이름 (예: `"MonTG vs nMonTF DE"`) |
| `original_filename` | `string` | ✅ | 원본 파일명 (참고용) |
| `dataset_type` | `string` | ✅ | `"differential_expression"` 또는 `"go_analysis"` |
| `file_path` | `string` | ✅ | parquet 파일명 (경로 아님, 파일명만) |
| `row_count` | `int` | ✅ | 전체 행 수 |
| `gene_count` | `int` | ✅ | 유전자 수 (DE) 또는 0 (GO) |
| `significant_genes` | `int` | ✅ | padj < 0.05 유전자 수 (DE) 또는 0 (GO) |
| `import_date` | `string` | ✅ | ISO 8601 형식 (예: `"2026-03-10T09:00:00"`) |
| `experiment_condition` | `string` | ☑️ 권장 | 비교 조건 (예: `"MonTG vs nMonTF"`) |
| `organism` | `string` | ☑️ 권장 | 생물종 (예: `"Mus musculus"`) |
| `cell_type` | `string` | 선택 | 세포 타입 (예: `"Primary macrophage"`) |
| `tissue` | `string` | 선택 | 조직 (예: `"Liver"`) |
| `timepoint` | `string` | 선택 | 시간점 (예: `"24h post-treatment"`) |
| `notes` | `string` | 선택 | 자유 메모 (예: `"DESeq2, apeglm shrinkage"`) |
| `tags` | `string[]` | 선택 | 검색 태그 (예: `["DESeq2", "MonTG"]`) |

### 완성 예시

```json
{
  "version": "1.0",
  "last_updated": "2026-03-10T09:00:00",
  "datasets": [
    {
      "dataset_id": "b8cc6614-30aa-498b-bd4e-7ea0f4e940ef",
      "alias": "MonTG vs nMonTF DE",
      "original_filename": "MonTG_vs_nMonTF_de.parquet",
      "dataset_type": "differential_expression",
      "experiment_condition": "MonTG vs nMonTF",
      "cell_type": "Primary macrophage",
      "organism": "Mus musculus",
      "tissue": "",
      "timepoint": "",
      "row_count": 15000,
      "gene_count": 15000,
      "significant_genes": 342,
      "import_date": "2026-03-10T09:00:00",
      "file_path": "MonTG_vs_nMonTF_de_b8cc6614.parquet",
      "notes": "DESeq2 v1.42, apeglm LFC shrinkage",
      "tags": ["DESeq2", "MonTG", "nMonTF", "macrophage"]
    },
    {
      "dataset_id": "6dac2c5c-1234-5678-abcd-ef0123456789",
      "alias": "MonTG vs nMonTF GO",
      "original_filename": "MonTG_vs_nMonTF_go.parquet",
      "dataset_type": "go_analysis",
      "experiment_condition": "MonTG vs nMonTF",
      "cell_type": "Primary macrophage",
      "organism": "Mus musculus",
      "tissue": "",
      "timepoint": "",
      "row_count": 850,
      "gene_count": 0,
      "significant_genes": 0,
      "import_date": "2026-03-10T09:00:00",
      "file_path": "MonTG_vs_nMonTF_go_6dac2c5c.parquet",
      "notes": "clusterProfiler v4.10, enrichGO (BP/MF/CC) + enrichKEGG",
      "tags": ["clusterProfiler", "GO", "KEGG", "MonTG", "nMonTF"]
    }
  ]
}
```

---

## 6. 앱 연결 방법

### 방법 A: 직접 복사 (가장 간단)

```
파이프라인 output/
    ├── metadata.json
    └── datasets/
        ├── MonTG_vs_nMonTF_de_b8cc6614.parquet
        └── MonTG_vs_nMonTF_go_6dac2c5c.parquet
```

위 파일들을 앱의 `data/` 폴더에 복사합니다.

```
# Windows
data\
    metadata.json       ← output/metadata.json 복사 (기존 항목과 병합)
    datasets\
        *.parquet       ← output/datasets/*.parquet 복사
```

앱을 재시작하면 자동으로 인식됩니다.

> **metadata.json 병합 주의**: 기존 `data/metadata.json`이 있다면 `datasets` 배열을 **합쳐야** 합니다. 덮어쓰면 기존 데이터셋이 사라집니다.

### 방법 B: export_dataset() 활용

앱에서 이미 DB에 등록된 데이터셋을 `export_dataset(dataset_id, export_dir)`로 내보낸 뒤 다른 PC에 배포합니다. metadata.json 병합이 자동으로 처리됩니다.

---

## 7. R 파이프라인 구현 예시

파이프라인 마지막 단계에 아래 함수를 추가합니다.

```r
library(arrow)      # parquet 저장
library(jsonlite)   # metadata.json 생성
library(dplyr)

# ─────────────────────────────────────────────────────────────
# 헬퍼 함수
# ─────────────────────────────────────────────────────────────

#' alias 문자열을 파일명 안전 slug로 변환
make_alias_slug <- function(alias, max_len = 40) {
  slug <- gsub("[^\\w가-힣]+", "_", alias, perl = TRUE)
  slug <- gsub("^_|_$", "", slug)
  substr(slug, 1, max_len)
}

#' UUID v4 생성 (R base 기준)
new_uuid <- function() {
  hex <- paste0(sample(c(0:9, letters[1:6]), 32, replace = TRUE), collapse = "")
  paste(
    substr(hex,  1,  8),
    substr(hex,  9, 12),
    paste0("4", substr(hex, 14, 16)),           # version 4
    paste0(sample(c("8","9","a","b"), 1), substr(hex, 18, 20)),  # variant
    substr(hex, 21, 32),
    sep = "-"
  )
}

# ─────────────────────────────────────────────────────────────
# DE 결과 저장
# ─────────────────────────────────────────────────────────────

save_de_for_seqviewer <- function(
    de_df,          # DESeq2 results() 후 data.frame으로 변환한 것
    alias,          # 앱에 표시될 이름 (예: "MonTG vs nMonTF DE")
    output_dir,     # 출력 폴더 경로
    organism   = "Mus musculus",
    cell_type  = "",
    condition  = "",
    notes      = "",
    tags       = character(0)
) {
  # 컬럼 이름 표준화
  de_std <- de_df %>%
    rename(
      gene_id    = any_of(c("gene_id", "ensembl_id", "GeneID")),
      symbol     = any_of(c("symbol", "gene_name", "external_gene_name")),
      base_mean  = any_of(c("base_mean", "baseMean")),
      log2fc     = any_of(c("log2fc", "log2FoldChange")),
      lfcse      = any_of(c("lfcse", "lfcSE")),
      stat       = any_of(c("stat", "stat")),
      pvalue     = any_of(c("pvalue", "pvalue")),
      adj_pvalue = any_of(c("adj_pvalue", "padj"))
    )

  # symbol 없으면 gene_id 복사 (앱 fallback과 동일한 로직)
  if (!"symbol" %in% colnames(de_std)) {
    de_std$symbol <- de_std$gene_id
  }

  # UUID 및 파일명 생성
  uid       <- new_uuid()
  uid8      <- substr(gsub("-", "", uid), 1, 8)
  slug      <- make_alias_slug(alias)
  filename  <- paste0(slug, "_", uid8, ".parquet")

  # 출력 폴더 생성
  datasets_dir <- file.path(output_dir, "datasets")
  dir.create(datasets_dir, recursive = TRUE, showWarnings = FALSE)

  # parquet 저장
  write_parquet(de_std, file.path(datasets_dir, filename))

  # metadata 항목 반환
  list(
    dataset_id         = uid,
    alias              = alias,
    original_filename  = filename,
    dataset_type       = "differential_expression",
    experiment_condition = condition,
    cell_type          = cell_type,
    organism           = organism,
    tissue             = "",
    timepoint          = "",
    row_count          = nrow(de_std),
    gene_count         = nrow(de_std),
    significant_genes  = sum(de_std$adj_pvalue < 0.05, na.rm = TRUE),
    import_date        = format(Sys.time(), "%Y-%m-%dT%H:%M:%S"),
    file_path          = filename,
    notes              = notes,
    tags               = as.list(tags)
  )
}

# ─────────────────────────────────────────────────────────────
# GO 결과 저장
# ─────────────────────────────────────────────────────────────

save_go_for_seqviewer <- function(
    go_df,          # clusterProfiler enrichGO/enrichKEGG 결과를 as.data.frame()한 것
    alias,          # 앱에 표시될 이름 (예: "MonTG vs nMonTF GO")
    output_dir,
    direction  = "TOTAL",   # "UP" / "DOWN" / "TOTAL"
    ontology   = "BP",      # "BP" / "MF" / "CC" / "KEGG"
    organism   = "Mus musculus",
    cell_type  = "",
    condition  = "",
    notes      = "",
    tags       = character(0)
) {
  # 컬럼 이름 표준화
  go_std <- go_df %>%
    rename(
      term_id     = any_of(c("term_id", "ID")),
      description = any_of(c("description", "Description")),
      gene_count  = any_of(c("gene_count", "Count")),
      pvalue      = any_of(c("pvalue", "pvalue")),
      fdr         = any_of(c("fdr", "p.adjust")),
      qvalue      = any_of(c("qvalue", "qvalue")),
      gene_symbols = any_of(c("gene_symbols", "geneID")),
      gene_ratio  = any_of(c("gene_ratio", "GeneRatio")),
      bg_ratio    = any_of(c("bg_ratio",   "BgRatio"))
    ) %>%
    mutate(
      direction = direction,
      ontology  = ontology
    )

  # UUID 및 파일명 생성
  uid       <- new_uuid()
  uid8      <- substr(gsub("-", "", uid), 1, 8)
  slug      <- make_alias_slug(alias)
  filename  <- paste0(slug, "_", uid8, ".parquet")

  datasets_dir <- file.path(output_dir, "datasets")
  dir.create(datasets_dir, recursive = TRUE, showWarnings = FALSE)

  write_parquet(go_std, file.path(datasets_dir, filename))

  list(
    dataset_id         = uid,
    alias              = alias,
    original_filename  = filename,
    dataset_type       = "go_analysis",
    experiment_condition = condition,
    cell_type          = cell_type,
    organism           = organism,
    tissue             = "",
    timepoint          = "",
    row_count          = nrow(go_std),
    gene_count         = 0L,
    significant_genes  = 0L,
    import_date        = format(Sys.time(), "%Y-%m-%dT%H:%M:%S"),
    file_path          = filename,
    notes              = notes,
    tags               = as.list(tags)
  )
}

# ─────────────────────────────────────────────────────────────
# metadata.json 저장 (기존 파일이 있으면 병합)
# ─────────────────────────────────────────────────────────────

save_metadata_json <- function(dataset_entries, output_dir) {
  meta_path <- file.path(output_dir, "metadata.json")

  existing_datasets <- list()
  if (file.exists(meta_path)) {
    existing <- fromJSON(meta_path, simplifyVector = FALSE)
    existing_datasets <- existing$datasets
  }

  # dataset_id 기준 중복 제거 (새 항목 우선)
  new_ids     <- sapply(dataset_entries, `[[`, "dataset_id")
  kept_old    <- Filter(function(x) !x$dataset_id %in% new_ids, existing_datasets)
  all_datasets <- c(kept_old, dataset_entries)

  metadata <- list(
    version      = "1.0",
    last_updated = format(Sys.time(), "%Y-%m-%dT%H:%M:%S"),
    datasets     = all_datasets
  )

  write_json(metadata, meta_path, pretty = TRUE, auto_unbox = TRUE)
  message("Saved metadata.json: ", length(all_datasets), " dataset(s)")
}

# ─────────────────────────────────────────────────────────────
# 사용 예시
# ─────────────────────────────────────────────────────────────

# output_dir <- "output/seqviewer"
#
# # 1. DE 결과 저장
# entry_de <- save_de_for_seqviewer(
#   de_df     = as.data.frame(dds_results),
#   alias     = "MonTG vs nMonTF DE",
#   output_dir = output_dir,
#   organism  = "Mus musculus",
#   cell_type = "Primary macrophage",
#   condition = "MonTG vs nMonTF",
#   notes     = "DESeq2 v1.42, apeglm LFC shrinkage",
#   tags      = c("DESeq2", "MonTG", "nMonTF")
# )
#
# # 2. GO 결과 저장 (UP regulated 유전자 기반)
# entry_go_up <- save_go_for_seqviewer(
#   go_df     = as.data.frame(ego_up),
#   alias     = "MonTG vs nMonTF GO UP",
#   output_dir = output_dir,
#   direction = "UP",
#   ontology  = "BP",
#   organism  = "Mus musculus",
#   condition = "MonTG vs nMonTF",
#   notes     = "clusterProfiler v4.10, enrichGO BP, UP-regulated genes",
#   tags      = c("GO", "BP", "UP", "MonTG")
# )
#
# # 3. metadata.json 저장 (병합)
# save_metadata_json(
#   dataset_entries = list(entry_de, entry_go_up),
#   output_dir      = output_dir
# )
```

---

## 8. 주의사항

### parquet 파일명과 metadata.json의 `file_path` 일치

`metadata.json`의 `file_path` 필드는 반드시 실제 parquet 파일명과 동일해야 합니다 (경로 포함하지 않음, 파일명만).

```json
// ✅ 올바름
"file_path": "MonTG_vs_nMonTF_de_b8cc6614.parquet"

// ❌ 틀림 (경로 포함)
"file_path": "output/datasets/MonTG_vs_nMonTF_de_b8cc6614.parquet"
```

### metadata.json 병합

기존 `data/metadata.json`이 있을 때 새 파일로 **덮어쓰면** 기존 데이터셋 목록이 사라집니다. 반드시 `datasets` 배열을 **병합**하세요. 위 R 예시의 `save_metadata_json()` 함수가 자동으로 병합을 처리합니다.

### NA 값 처리

DESeq2에서 `padj`가 `NA`인 행(low-count filtering 등)은 그대로 저장해도 무방합니다. 앱은 `pd.to_numeric(..., errors='coerce')`로 처리하므로 `NA → NaN`으로 자동 변환됩니다.

### gene_symbols 컬럼 구분자

GO 결과의 `gene_symbols` 컬럼은 `/` 구분자를 사용해야 합니다.

```r
# clusterProfiler의 geneID 컬럼은 이미 "/" 구분자를 사용하므로 그대로 사용 가능
go_df$gene_symbols <- go_df$geneID  # "Tnf/Il6/Cxcl10" 형식
```

---

## 9. `seqviewer_manifest.json` 규격

`metadata.json` 대신 **`seqviewer_manifest.json`** 을 사용할 수 있습니다. 두 파일 모두
`datasets` 배열을 가지며, manifest는 파이프라인이 이미 알고 있는 메타데이터
(`cell_type`, `organism`, `tags`, `provenance` 성격의 값)를 함께 담기에 적합합니다.

### 9.1 인식 위치

| 경로 | 인식 시점 |
|------|-----------|
| `{DB}/datasets/seqviewer_manifest.json` + 같은 폴더의 `*.parquet` | DB 스캔/새로고침 |
| `{source}/seqviewer_manifest.json` + `{source}/datasets/*.parquet` | **Import Folder** |
| `{source}/metadata.json` + `{source}/datasets/*.parquet` | **Import Folder** (기존 방식) |

`metadata.json`과 manifest가 동시에 있으면 `metadata.json`이 우선합니다.

### 9.2 최소 예시

```json
{
  "datasets": [
    {
      "alias": "Tcell_IFN_vs_Control_DE",
      "original_filename": "Tcell_IFN_vs_Control_DE.parquet",
      "dataset_type": "differential_expression",
      "experiment_condition": "IFN vs Control",
      "cell_type": "T cell",
      "organism": "Homo sapiens",
      "tags": ["scRNA", "Tcell", "IFN"],
      "row_count": 1523,
      "gene_count": 1523,
      "significant_genes": 210
    }
  ]
}
```

현재 앱은 다음 키를 **자동 보완**합니다 (이전에는 누락 시 항목 전체가 조용히
컬럼 추측으로 fallback됐습니다).

| 키 | 자동 보완 규칙 |
|----|----------------|
| `file_path` | `original_filename`의 basename |
| `original_filename` | `file_path`의 basename |
| `alias` | `file_path`/`original_filename`의 stem |
| `dataset_id` | 파일명 기반 uuid5 (재반입 시 중복 방지) |

`dataset_type`은 자동 추론하지 않으므로 **반드시 명시**해야 합니다.

### 9.3 전체 필드

| 필드 | 타입 | 필수 | 비고 |
|------|------|------|------|
| `dataset_type` | string | ✅ | 아래 허용값 참고 |
| `file_path` 또는 `original_filename` | string | ✅ (하나 이상) | `filename.parquet` 또는 `datasets/filename.parquet` (importer가 basename으로 정규화) |
| `alias` | string | 권장 | 없으면 파일명 stem |
| `dataset_id` | string | 선택 | 없으면 uuid5 자동 생성 |
| `experiment_condition` | string | 권장 | 비교 조건 |
| `cell_type` | string | 선택 | 세포 타입 |
| `organism` | string | 권장 | 파일의 유전자 ID가 어느 종 기준인지. 소문자 일반명 권장: `mouse`, `human`, `rat`, `macaque` (`Homo sapiens` 같은 학명도 읽음) |
| `tissue` | string | 선택 | 조직 |
| `timepoint` | string | 선택 | 시간점 |
| `row_count` | int | 선택 | 전체 행 수 |
| `gene_count` | int | 선택 | DE 유전자 수 / ATAC peak 수 |
| `significant_genes` | int | 선택 | padj(및 |log2FC|) 기준 유의 수 |
| `cell_type_count` | int | 선택 | expression_summary/distribution 세포타입 수 |
| `sample_count` | int | 선택 | expression_distribution sample/replicate 수 |
| `expression_schema` | object | 선택 | expression_summary layout/companion/pct_scale 등 |
| `distribution_schema` | object | 선택 | expression_distribution layout/sample/condition/companion 등 |
| `notes` | string | 선택 | 자유 메모 |
| `tags` | string[] | 선택 | 검색 태그 (문자열 배열) |
| `researcher` | string 또는 string[] | 선택 | 이니셜. tags에도 자동 추가 |
| `project_name` | string | 선택 | 프로젝트 식별자. 보통 실행 폴더명. 비어 있으면 폴더명에서 추론(§9.4) |
| `experiment_id` | string | 선택 | 개체(동물·기증자)를 공유하는 결과 묶음. Meta-analysis의 독립 단위 |
| `contrast_case` / `contrast_control` | string | 선택 | 비교의 case / control 라벨 (DE, GO/KEGG, ATAC) |
| `analysis_date` | string | 선택 | `YYYY-MM-DD` |
| `source` | string | 선택 | `lab` 또는 `public` |
| `accession` | string | 선택 | 공개 데이터 번호 (GEO series 등). Database Browser 검색에 걸림 |
| `samples_case` / `samples_control` | string[] | 선택 | 비교 양쪽의 시료(라이브러리) ID |
| `n_case` / `n_control` | integer | 선택 | 비교 양쪽의 표본 수. `samples_case`/`samples_control`을 적으면 그 길이를 쓰므로 생략 |
| `subjects_case` / `subjects_control` | string[] | 선택 | 비교 양쪽의 개체(동물·기증자) ID |
| `samples` / `subjects` | string[] | 선택 | Multi-Group·time-series·module 결과 전체의 시료 / 개체 ID |
| `import_date` | string | 선택 | ISO 8601 |
| `genome_build` | string | 선택 | 예: `hg38`, `mm10` |
| `peak_caller` | string | 선택 | ATAC 전용 (예: `MACS2`) |

**`dataset_type` 허용값:**
`differential_expression`, `go_analysis`, `multi_group`, `atac_seq`, `multi_omics`,
`motif_enrichment`, `tf_footprint`, `chromvar_diff_tf`, `composition`,
`expression_summary`, `expression_distribution`, `unknown`
(별칭: `differential_accessibility`→`atac_seq`, `time_series`/`coexpression_module`→`multi_group`,
`cell_composition`/`composition_analysis`→`composition`,
`expression_atlas`/`cell_type_expression`→`expression_summary`,
`pseudobulk`/`expression_pseudobulk`/`cell_type_distribution`→`expression_distribution`)

`source`부터 `subjects`까지는 값이 있을 때만 저장되며, 아직 분석에는 쓰이지 않습니다.
시료·개체 ID는 나중에 실험 ID가 다른데 개체가 겹치는 결과를 찾는 데 쓸 값입니다.

그 외 키(`schema_version`, `provenance`, `padj_cutoff`, `log2fc_cutoff` 등)는 오류 없이
무시되고 저장되지 않습니다. manifest의 `datasets[]` 밖에 둔 목록(예: `unsupported_datasets[]`)도
읽지 않습니다. 파이프라인 provenance는 `notes`/`tags`로 표현하거나,
추가가 필요하면 이슈로 요청해 주세요.

### 9.4 폴더명에서 project / researcher / analysis_date 추론

`metadata.json`/`seqviewer_manifest.json`에 `project_name`, `researcher`, `analysis_date`가
비어 있으면 **Import Folder로 선택한 폴더의 이름**에서 추론합니다. manifest에 값이 있으면
폴더명은 쓰지 않으므로, 세 값은 manifest에 채우는 것이 가장 정확합니다.

```
2026-05-abc-mouse-rna
│    │  │   │     └─ type
│    │  │   └─────── organism (없어도 됨)
│    │  └─────────── researcher 이니셜 (알파벳, 길이 ≤ 4, 여러 개 가능)
│    └────────────── month (없어도 됨: 예전 실행 2026-abc-mouse-rna)
└─────────────────── year
```

- `project_name`: 폴더명이 `YYYY-…`(segment 3개 이상) 또는 공개 데이터 규칙
  `GSE<번호>-<설명>-<종>`을 따를 때 폴더명 그대로. 다른 이름(`results` 등)은 쓰지 않음
- `researcher`: 연(·월) 다음부터 organism·assay 단어(`mouse`, `human`, `rna`, `atac` 등)
  앞까지의 짧은 알파벳 segment. `tags`에도 자동 추가됨
- `analysis_date`: 월이 있으면 `YYYY-MM-01`, 없으면 `YYYY-01-01` (근사값)
- 공개 데이터 폴더에서는 researcher와 analysis_date를 추론하지 않음

### 9.5 CLI로 반입 전 검증

파이프라인 CI에서는 parquet을 직접 검증할 수 있습니다.

```bash
cmg-seqviewer-cli load datasets/Tcell_IFN_vs_Control_DE.parquet --json
```

```json
{
  "dataset_type": "differential_expression",
  "rows": 1523,
  "columns": ["gene_id", "log2fc", "adj_pvalue", "baseMean"],
  "valid": true,
  "required_columns": ["gene_id", "log2fc", "adj_pvalue"],
  "missing_required_columns": [],
  "file": "datasets/Tcell_IFN_vs_Control_DE.parquet"
}
```

`missing_required_columns`가 비어 있고 `valid`가 `true`면 DB 반입 가능한 상태입니다.
자동 감지가 실패하면 `--type differential_expression|go_analysis|multi_group|atac|composition|expression_summary|expression_distribution`으로
강제할 수 있습니다.

### 9.6 Multi-Group parquet 규격

pseudobulk count matrix나 LRT/time-series/module 결과를 Multi-Group Heatmap ·
PCA · Gene Expression Bar로 넘길 때의 규격입니다.

| 항목 | 규칙 |
|------|------|
| 유전자 식별 컬럼 | `gene_id` 또는 `gene_symbol` 권장 (없으면 히트맵 라벨이 행 번호로 표시됨) |
| 샘플 컬럼 | 숫자형 컬럼 3개 이상. 이름 규칙은 자유 (`<condition>_<rep>` 권장) |
| `padj` | 선택 — 있으면 히트맵 유의성 필터에 사용. 없으면 필터만 생략됨 |
| `cluster_id` | 선택 — `padj`가 없을 때 자동 감지용으로 사용 (`"Cluster01"` 같은 문자열 권장) |
| `fdr` / `qvalue` | 통계 컬럼으로 간주되어 **샘플 컬럼에서 제외** |
| `baseMean`, `stat`, `pvalue`, `lfcse` | 통계 컬럼으로 간주되어 샘플에서 제외 |
| `cluster_id` (숫자형) | 메타 컬럼으로 간주되어 샘플에서 제외 |

**자동 감지 조건** (`is_multi_group_dataframe`):

1. `padj`/`p_adj`/`p_value`/`p_val` 중 하나, **또는** `cluster_id` 존재
2. `log2foldchange`/`log2fc`/`lfc` 계열 컬럼 **없음**
3. 통계·메타 컬럼을 제외한 숫자형 컬럼이 **3개 이상**

`padj`도 `cluster_id`도 없는 **순수 발현행렬**은 자동 감지되지 않습니다.
이 경우 다음 중 하나로 명시하세요.

```bash
cmg-seqviewer-cli load matrix.csv --type multi_group
```

```json
{ "dataset_type": "multi_group", "file_path": "matrix.parquet", "...": "..." }
```

**최소 예시 (pseudobulk matrix):**

```text
gene_id  Tcell_ctrl_1  Tcell_ctrl_2  Tcell_IFN_1  Tcell_IFN_2
G1       120.5         118.2         340.1        355.0
G2       0.0           1.2           88.4         91.2
```

**예시 (LRT/time-series 결과):**

```text
gene_id  padj    baseMean  stat    ctrl_1  ctrl_2  24h_1  24h_2  3D_1  3D_2
G1       0.001   210.4     45.2    100.1   98.2    220.1  230.4  310.5 320.1
```

### 9.7 Cell-type Composition parquet 규격

propeller/limma 기반 세포타입 비율 변화 결과를 `dataset_type: "composition"`으로
넘길 때의 규격입니다.

| 컬럼 | 필수 | 규칙 |
|------|------|------|
| `cell_type` | ✅ | 세포 타입 이름. `CellType`/`population` 등도 자동 인식 |
| `PropMean.<condition>` | ✅ (또는 `PropRatio`) | 조건별 평균 비율. 조건명은 `PropMean.` 뒤 문자열 |
| `PropRatio` | ✅ (또는 `PropMean` 2개↑) | 조건 간 비율 차이 |
| `P.Value` / `pvalue` | 권장 | `P.Value`, `p_value`, `pvalue` 모두 인식 |
| `FDR` / `padj` | 권장 | `FDR`, `padj`, `adj_pvalue`, `qvalue` 모두 인식 |

표준화 결과: `cell_type`, `prop_ratio`, `pvalue`, `fdr` (PropMean 컬럼은 원본 이름 유지).

**최소 예시:**

```text
cell_type  PropMean.Control  PropMean.Treatment  PropRatio  P.Value  FDR
T cell     0.45              0.55                0.10       0.001    0.003
B cell     0.30              0.20               -0.10       0.020    0.030
NK cell    0.25              0.25                0.00       0.900    0.950
```

manifest 예시:

```json
{
  "alias": "Tcell_IFN_composition",
  "file_path": "Tcell_IFN_composition.parquet",
  "dataset_type": "composition",
  "experiment_condition": "IFN vs Control",
  "cell_type": "T cell",
  "organism": "Homo sapiens",
  "tags": ["scRNA", "composition", "propeller"]
}
```

> 순수 `PropRatio`만 있고 `PropMean.*`가 없어도 비율 차이 막대로 시각화할 수
> 있습니다. 반대로 `PropMean.*`가 2개 이상이면 평균 비율 그룹 막대도 사용할 수
> 있습니다.

---

**See also**: [scRNA-seq 3차 분석 파이프라인 연동 회신](pipeline-integration-response.md)
(원문 Q1~Q7/R1에 대한 항목별 답변과 예시)

### 9.8 Expression Summary parquet 규격 (`expression_summary`)

HypoMap 등 **전 유전자 × 세포타입** 발현 요약을 넘길 때의 규격입니다. v1은
**wide layout**과 per-dataset **long layout**(최대 5M rows)을 지원합니다.

**Primary (wide mean):**

| 컬럼 | 필수 | 규칙 |
|------|------|------|
| `gene_id` | ✅ | symbol 또는 Ensembl ID |
| `gene_name` / `symbol` | 권장 | 표시용 이름 (없으면 gene_id) |
| 세포타입 컬럼 | ✅ 1개 이상 | 숫자형. 컬럼명이 세포타입 라벨 |
| `cell_type` | long 전용 | long layout(≤5M rows)은 pivot 후 사용 |

**Companion 파일 (선택):**

| 키 | 내용 |
|----|------|
| `pct` | mean과 동일 shape의 `pct_expressing` |
| `gene_index` | `gene_id`, `max_mean`, `max_pct`, `n_cell_types_detected` |
| `cell_type_summary` | `cell_type`, `n_cells`, `dataset` 구성 |

manifest:

```json
{
  "datasets": [{
    "alias": "HypoMap C66 mean expression",
    "file_path": "hypomap_C66_wide_mean.parquet",
    "dataset_type": "expression_summary",
    "organism": "Mus musculus",
    "expression_schema": {
      "schema_version": "1.0",
      "layout": "wide",
      "value_type": "mean_expression",
      "cell_type_level": "C66",
      "gene_id_type": "symbol",
      "normalization": "log1p_normalized",
      "detection": "count > 0",
      "pct_scale": "0-100",
      "companion_files": {
        "pct": "hypomap_C66_wide_pct.parquet",
        "gene_index": "hypomap_gene_index.parquet",
        "cell_type_summary": "hypomap_cell_type_summary.parquet"
      }
    }
  }]
}
```

- `pct_scale`는 `0-1` 또는 `0-100` 중 하나로 명시해 주세요.
- wide 표에 세포타입이 아닌 숫자형 메타 컬럼이 섞여 있으면 `expression_schema.cell_type_columns`에 세포타입 컬럼 목록을 명시해 주세요.
- `cell_type_level`(C66/C185)은 **별도 dataset entry**로 분리하는 것을 권장합니다.
- long layout은 최대 5,000,000행까지 pivot으로 지원합니다. 10^7 규모의 전체
  long table은 거부되므로 wide mean/pct를 사용하거나 v2 DuckDB loader를 기다려 주세요.
- `Import Folder`는 위 `seqviewer_manifest.json` 외에 파이프라인 고유의
  `manifest.json`(`"table": "expression"`, `"files": {...}`)도 자동 인식합니다.
  이 경우 `expression_wide_mean`을 primary로 사용하고, `pct_scale`은 pct 행렬의
  최대값(>1.5)을 보고 `0-100`으로 자동 판별합니다.
- manifest 없이 `data/datasets/`에 `*_wide_mean.parquet` + `*_wide_pct.parquet` +
  `*_gene_index.parquet` + `*_cell_type_summary.parquet` 세트를 넣고 Refresh해도
  expression_summary로 자동 등록됩니다(`*_long.parquet` + gene_index/summary도 동일).
  단, `cell_type_level`/`organism`/provenance는 manifest가 있을 때만 채워집니다.
- CLI 검증: `cmg-seqviewer-cli load <mean.parquet> --type expression_summary --json`

### 9.9 Expression Distribution parquet 규격 (`expression_distribution`)

Per-sample pseudobulk/quantile 분포(violin/box)를 넘길 때의 규격입니다.
`expression_summary`의 mean/pct/n_cells 집계로는 분포를 그릴 수 없으므로,
**sample(replicate) 단위 값** 또는 **quantile 통계**가 필요합니다.

**Primary (long-format):**

| 컬럼 | 필수 | 규칙 |
|------|------|------|
| `gene_id` | ✅ | symbol 또는 Ensembl ID |
| `gene_name` | 권장 | 표시용 이름 (없으면 gene_id) |
| `cell_type` | ✅ | 세포타입 라벨 |
| `mean_expression` | ✅ | sample × cell_type의 정규화 mean |
| `sample` | pseudobulk ✅ | biological replicate ID |
| `dataset` | 권장 | study/dataset ID |
| `condition` | 권장 | 조건 (예: `Normal chow`, `Fasted`) |
| `n_cells` | 권장 | group 세포 수 |
| `n_expressing` / `pct_expressing` | 권장 | detection 비율 (`pct_scale` 명시) |
| `mean_counts` | 선택 | raw count mean |
| `p10`/`p25`/`median`/`p75`/`p90` | quantile ✅ | `layout: "quantile"`일 때 `median` 필수 |

**Companion 파일 (선택):**

| 키 | 내용 |
|----|------|
| `gene_index` | `gene_id`, `max_mean_expression`, `max_pct_expressing`, `n_cell_types_detected` |
| `cell_type_summary` | `cell_type`, `n_cells` |

manifest:

```json
{
  "datasets": [{
    "alias": "HypoMap Dowsett10xnuc pseudobulk distribution",
    "file_path": "hypomap_Dowsett10xnuc_pseudobulk.parquet",
    "dataset_type": "expression_distribution",
    "organism": "Mus musculus",
    "row_count": 7740,
    "gene_count": 30,
    "cell_type_count": 43,
    "sample_count": 6,
    "distribution_schema": {
      "schema_version": "1.0",
      "layout": "pseudobulk",
      "gene_id_type": "symbol",
      "cell_type_column": "cell_type",
      "sample_column": "sample",
      "sample_unit": "biological_replicate",
      "dataset_column": "dataset",
      "condition_column": "condition",
      "group_columns": ["condition", "dataset"],
      "value_column": "mean_expression",
      "pct_column": "pct_expressing",
      "n_cells_column": "n_cells",
      "pct_scale": "0-100",
      "detection": "raw counts > 0",
      "value_definition": "mean of normalized value layer per sample x cell_type",
      "min_cells": 10,
      "companion_files": {
        "gene_index": "hypomap_Dowsett10xnuc_gene_index.parquet",
        "cell_type_summary": "hypomap_Dowsett10xnuc_cell_type_summary.parquet"
      }
    }
  }]
}
```

- `sample_unit`은 `biological_replicate` / `dataset` / `unknown` 중 하나로 명시해
  주세요. replicate가 없는데 `biological_replicate`로 표기하면 통계적 해석이
  왜곡됩니다.
- `layout`은 `pseudobulk` 또는 `quantile`입니다. quantile이면 viewer는 violin
  대신 box/range를 그립니다.
- `pct_scale`은 `0-1` 또는 `0-100`으로 명시해 주세요.
- v1은 **dataset 단위** 로드(최대 5,000,000행)입니다. 전체 atlas는 dataset별로
  나누거나 선택 gene panel로 export해 주세요.
- manifest 없이 `data/datasets/`에 `*_pseudobulk.parquet` +
  `*_gene_index.parquet` + `*_cell_type_summary.parquet`를 넣고 Refresh해도
  자동 등록됩니다. 단 `sample_unit`/`condition`/provenance는 manifest가 있을
  때만 채워집니다.
- CLI 검증: `cmg-seqviewer-cli load <pseudobulk.parquet> --type expression_distribution --json`


### 9.10 데이터셋 컬렉션 (`collection.json`)

실행 폴더 여러 개를 한 번에 나눠 주려면 컬렉션으로 묶습니다. 받는 쪽은 새 결과와 바뀐 결과만
반영합니다(CLI `datasets sync-collection`, 도움말 19장). 누구나 같은 형식으로 만들 수 있습니다.

```
<collection>/
├── collection.json
└── projects/
    └── <project>/              ← Import Folder 폴더 (9.1–9.3)
        ├── seqviewer_manifest.json
        └── datasets/*.parquet
```

```json
{
  "collection": "Example lab collection",
  "release": "2026-12-13",
  "generated": "2026-12-13T03:00:00",
  "projects": [
    {
      "id": "2026-05-abc-mouse-rna",
      "folder": "projects/2026-05-abc-mouse-rna",
      "datasets": [
        {"dataset_id": "…", "file_path": "a_vs_ctrl_DE.parquet", "size": 10243, "sha256": "…"}
      ]
    }
  ],
  "retired": []
}
```

| 키 | 필수 | 뜻 |
|----|------|----|
| `collection` | 예 | 컬렉션 이름. 앱은 이 이름으로 같은 컬렉션인지 판단하므로 바꾸지 않습니다 |
| `release` | 예 | `YYYY-MM-DD`. 같은 날 다시 내면 `.2`, `.3`…을 붙입니다. 앱은 (날짜, 번호)로 순서를 비교합니다(번호가 없으면 1) |
| `generated` | 권장 | 만든 시각(ISO 8601). 릴리스가 같을 때 보조 기준 |
| `projects[].folder` | 권장 | 프로젝트 폴더의 상대 경로. 없으면 `projects/<id>` |
| `projects[].datasets[]` | 예 | 그 폴더 manifest의 모든 데이터셋: `dataset_id`, `file_path`(파일명), `sha256`(필수), `size`(바이트, 권장) |
| `retired[]` | 선택 | 빠진 데이터셋의 누적 목록: `dataset_id`, `reason`(`renamed`·`removed`·`project_not_included`), `replaced_by`(새 ID), `retired_in`, `note` |

- `collection.json`은 일부 프로젝트만 담은 묶음에서도 언제나 그 릴리스의 전체 목록입니다. 앱은 여기 없는
  데이터셋만 "컬렉션에서 빠짐"으로 보고, 사본에 없는 프로젝트는 건너뜁니다.
- 각 프로젝트 manifest와 `collection.json`의 `dataset_id`·`file_path`가 같아야 합니다. 다르면 앱은 그
  프로젝트를 건너뜁니다.
- `dataset_id`는 릴리스가 바뀌어도 그대로 둡니다. 파일이 바뀌면 `sha256`만 바뀝니다. 내용이 같아도 다시
  내보내 바이트가 달라지면 앱은 내용 갱신으로 봅니다.
- 받는 쪽은 폴더나 zip을 지정합니다. 여러 개로 나뉜 zip은 한 번에 지정하고, zip 안의 최상위 폴더 이름은
  상관없습니다. 웹에서 프로젝트 폴더만 골라 받을 때는 `collection.json`도 함께 고릅니다.
- 앱 화면에 보이는 값은 `collection`, `release`, `retired[]`의 `reason`과 `note`입니다. 앱 화면은 영어이므로
  이 값들도 영어로 씁니다. 컬렉션 이름은 사용자가 처음 동기화하기 전에 정하고, 그 뒤에는 바꾸지 않습니다.
- 위 표에 없는 키(릴리스 메모, 프로젝트 설명, 데이터셋별 메타정보 사본 등)는 앱이 읽지 않으므로 자유롭게
  둘 수 있습니다. 데이터셋 메타정보는 언제나 프로젝트 manifest에서 읽습니다.

---

## 10. CMG 파이프라인 납품 규약

CMG 내부 파이프라인으로 분석해 DB에 넣는 모든 실행에 적용합니다. 우리 파이프라인으로 다시 분석한
공개 데이터도 포함합니다. RNA-seq DE/GO 파이프라인은 2026-12-12부터 적용했고, ATAC-seq 파이프라인은
같은 규칙으로 맞출 예정입니다. 외부 사용자는 이 절을 따를 필요가 없습니다(§1–9 형식이면 충분).

### 10.1 폴더와 파일

```
2026-05-abc-mouse-rna/
├── seqviewer_manifest.json
└── datasets/
    ├── 2026-05-abc-mouse-rna_6H_vs_Ctrl_DE.parquet
    ├── 2026-05-abc-mouse-rna_6H_vs_Ctrl_GO.parquet
    └── 2026_05_abc_mouse_rna_Time_Series.parquet
```

- **실행 폴더명:** `YYYY-MM-이니셜-[organism-]type`(예전 실행은 `YYYY-이니셜-organism-type`),
  공개 데이터는 `GSE<번호>-<설명>-<종>`. 이미 납품한 폴더명은 바꾸지 않습니다. 기준은 manifest의
  `project_name`이며, 폴더명은 그 값이 비었을 때만 씁니다(§9.4).
- **파일명:** pairwise 결과 앞에 `project_name`을 붙입니다. 다른 실행에 같은 파일명이 있어도 겹치지
  않게 하기 위해서입니다.
- **`metadata.json`을 함께 두지 않습니다.** 두 파일이 다 있으면 앱은 `metadata.json`만 읽고
  manifest를 무시합니다.

### 10.2 필드

| 구분 | 필드 |
|------|------|
| 필수 | `dataset_type`, `file_path`, `organism`, `project_name` |
| 필수(실험 단위 결과: DE, GO/KEGG, ATAC DA, Multi-Group·time-series·module) | `experiment_id`(§10.3) |
| 필수(DE, GO/KEGG, ATAC DA) | `contrast_case`, `contrast_control` — 비교 설정값 그대로 |
| 권장 | `dataset_id`(§10.5), `alias`, `experiment_condition`, `researcher`, `analysis_date`, `genome_build`. 실험 단위 결과에서 나온 다른 결과(예: ATAC DA의 chromVAR)에는 출발한 결과와 같은 `experiment_id`·contrast |
| 있으면 | `timepoint`, `cell_type`, `tissue`, `source`, `accession`, `samples_case`/`samples_control`, `subjects_case`/`subjects_control`, `samples`/`subjects` |

필드 형식은 §9.3과 같습니다. `dataset_type`은 앱이 반입하는 유형(§9.3 허용값과 별칭, 예:
`chromvar_diff_tf`, `expression_summary`)만 씁니다. Meta-analysis의 단위가 되는 것은 위 실험 단위
결과뿐이라 `experiment_id`는 여기에만 필수입니다. 앱이 받지 않는 결과(예: `cross_condition_go`)는
`datasets[]`가 아니라 `unsupported_datasets[]`에 둡니다. 앱은 `datasets[]`만 읽습니다.

### 10.3 `experiment_id`: 개체 기준

Meta-analysis는 `experiment_id`가 다른 결과를 서로 독립인 증거로 셉니다. 그래서 실험은 **개체(동물·
기증자)를 공유하는 결과의 묶음**입니다. 시료가 달라도 같은 동물의 부위·반구·시점은 같은 실험입니다.

- 기본값은 `project_name`입니다.
- DE에서 만든 GO/KEGG는 그 DE와 같은 `experiment_id`, 같은 contrast를 씁니다. 같은 개체의
  time-series·module 결과도 같은 `experiment_id`를 쓰고 contrast는 비웁니다.
- 한 실행에 RNA와 ATAC가 함께 있으면 `<project_name>/rna`, `<project_name>/atac`로 나눕니다.
- 그룹을 공유하는 비교끼리 묶은 뒤, 개체를 하나라도 공유하는 묶음은 다시 합칩니다. 개체가 겹치지
  않는다고 확인될 때만 `<project_name>/<기준 control>`로 나눕니다. 확인할 수 없으면 나누지 않습니다.
  독립인 실험을 합치면 결합할 실험 수만 줄지만, 같은 개체를 나누면 유의성이 부풀려집니다.
- 같은 표본을 다시 분석한 실행은 처음 실행의 `experiment_id`를 씁니다.
- **여러 하위 실험에 걸친 결과**(예: 하위 실험 둘의 동물을 모두 쓴 Multi-Group·module 결과)는
  하위 실험을 다시 합치지 않고 `project_name`을 씁니다. Meta-analysis는 DE(유전자)와 GO/KEGG(term)만
  결합하고 Multi-Group·time-series·module 결과는 입력으로 받지 않으므로, 이 결과가 독립 증거로 세어지지
  않습니다. `<project_name>`이 `<project_name>/<기준 control>`들을 포괄한다는 관계는 이름에 남습니다.

### 10.4 `organism`

파일 안 유전자 ID가 **어느 종 기준인지**를 소문자 일반명(`mouse`, `human`, `rat`, `macaque`)으로
씁니다. 앱은 이 값으로 Meta-analysis의 종간 매핑(mouse·rat·macaque·marmoset → human)과 앱 안 GO/KEGG
enrichment(human·mouse)를 정합니다. 조직의 종과 유전자 ID의 종이 다르면(예: 사람 유전자 기준
마이크로어레이로 잰 macaque 조직) 유전자 ID의 종을 쓰고, 조직의 종은 `tags`나 `notes`에 남깁니다.

### 10.5 `dataset_id`

다시 실행해도 같은 값이 나오도록 이름에서 만듭니다. 나중에 같은 ID로 메타정보를 갱신하는 기능의
전제이므로 생성식을 바꾸지 않습니다.

```python
import uuid
NS = uuid.uuid5(uuid.NAMESPACE_URL, "cmg-seqviewer")   # d0fed4f6-2882-58e0-8f29-485a71b4c351
dataset_id = str(uuid.uuid5(NS, f"{project_name}/{file_path}"))
```

### 10.6 납품 전 점검

파이프라인 마지막 단계에서 `scripts/check_manifest.py`를 실행해 `OK`가 아니면 실패로 처리합니다.
표준 라이브러리만 쓰므로 앱 없이 돌아갑니다.

```bash
python check_manifest.py 2026-05-abc-mouse-rna   # OK: N datasets (종료 코드 0)
```

- 빈 필수 필드(실험 단위 결과의 빈 `experiment_id` 포함), 앱이 모르는 `dataset_type`, 빈 contrast, `datasets/`에 없는 파일, 중복된
  `dataset_id`·`file_path`, 남아 있는 `metadata.json`을 한 줄씩 출력하고 종료 코드 1을 냅니다.
- GO/KEGG가 출발한 DE와 같은 `experiment_id`·contrast인지, 개체 기준이 지켜졌는지는 보지 않으므로
  눈으로 확인합니다.
- 이 레포의 사본이 기준입니다. 앱이 받는 유형이나 필수 필드가 바뀌면 스크립트와 이 절을 함께 고치고
  파이프라인에 새 사본을 보냅니다(`test/test_check_manifest.py`가 스크립트의 유형을 앱과 대조합니다).
- 받는 쪽은 Database Browser의 Import Folder로 반입합니다. 결과 창에 organism·contrast·Experiment ID
  누락 안내가 없으면 통과입니다.

### 10.7 이미 납품한 실행

다시 반입하지 않습니다. 기존 DB 항목은 ID가 무작위라, 새로 만든 결과를 반입하면 같은 결과가 하나 더
생깁니다. 대신 DB에서 뽑은 보완 대상 목록(`dataset_id` 포함)에 파이프라인이 `project_name`,
`experiment_id`, contrast를 채워 돌려주고, 요청자가 Suggest Experiments·Bulk Edit로 반영합니다.

### 10.8 변경 기록

| 날짜 | 내용 |
|------|------|
| 2026-12-12 | 규약 요청. RNA-seq DE/GO 파이프라인 적용 |
| 2026-12-13 | `experiment_id` 개체 기준, `organism` 의미, `source`·`accession`·표본/개체 ID 필드, `unsupported_datasets[]`, `metadata.json` 검사 추가. 실행 폴더명은 바꾸지 않고 `project_name`을 기준으로 함 |
| 2026-12-13 | 점검이 앱이 반입하는 모든 유형을 받음(ATAC의 `chromvar_diff_tf` 등). `experiment_id`는 실험 단위 결과에만 필수. 여러 하위 실험에 걸친 결과는 `project_name` |

---

**See also**:
[scRNA-seq 3차 분석 파이프라인 연동 회신](pipeline-integration-response.md) ·
[HypoMap expression summary 연동 회신](hypomap-expression-integration-response.md) ·
[Expression Distribution 계획](../planning/EXPRESSION_DISTRIBUTION_PLAN.md)
