# Cross-Dataset Meta-Analysis Roadmap

- **상태**: P0 ✅ · P1 ✅ (2026-12-09, `feat/meta-analysis-p0-p1`). 다음: P2.
- **기준 버전**: v1.5.4
- **선행 문서**: [Meta-analysis M1–M5 (archive)](archive/META_ANALYSIS_PLAN.md) ·
  [MCP / AI Agent integration](MCP_AGENT_INTEGRATION_PLAN.md)

---

## 1. 왜 이 방향인가

단일 데이터셋 작업(volcano, GO 한 번, 필터링)은 AI agent가 R/Python으로 몇 분이면
만들 수 있어서 차별점이 되기 어렵다. 이 프로그램만 할 수 있는 일은 **연구실이 쌓아온 여러
데이터셋을 같은 형식으로 보관하고, 그 위에서 여러 데이터셋에 걸친 질문에 답하는 것**이다.

- "이 유전자는 우리가 가진 모든 실험에서 어떻게 움직이나?"
- "급성/만성 모델에서 공통으로 움직이는 유전자와 pathway는?"
- "mouse 결과가 human 데이터에서도 재현되나?"

앞으로의 투자는 이 질문들에 집중한다. GUI의 기존 단일 데이터셋 기능은 유지하되 새로
확장하지 않는다.

## 2. 현재 상태 (코드·DB 실측, 2026-12-09)

### 이미 있는 것

| 기능 | 위치 | 비고 |
|---|---|---|
| 유전자 수준 Fisher / Stouffer 결합 + BH | `src/utils/meta_stats.py` | M1 |
| Random-effects (DerSimonian-Laird, I²) | `src/utils/meta_stats.py` | M5 |
| GO term 수준 late aggregation | `MainWindow._compare_go_terms` | M4a |
| Mouse → human ortholog 통일 | `src/utils/ortholog_mapper.py`, `MainWindow._harmonize_cross_species` | M2 |
| Meta Volcano | `src/gui/meta_volcano_dialog.py` | M3 |
| Meta-signature → enrichment (ORA/prerank) | `EnrichmentService.run_meta`, MCP `run_enrichment_meta` | M4b (실질 완료) |

### 빈틈

1. **meta 통계가 GUI 안에 묶여 있다.** *(P1에서 `MetaAnalysisService`로 분리 완료; CLI/MCP 노출은 P2)* 유전자 수준 결합(`_compare_statistics`)과 GO term
   결합(`_compare_go_terms`)이 `main_window.py`에 Qt 코드(QMessageBox, filter_panel)와 섞여
   있다. CLI와 MCP의 `compare_datasets`는 겹치는 유전자를 찾는 수준이고 meta 통계를 계산하지
   않는다. 즉 **이 프로그램의 핵심 기능이 AI agent에게 막혀 있다.**
2. **통계적 가정이 검증되지 않았다.**
   - **방향을 무시하는 Fisher가 기본 FDR이다.** `meta_fdr_fisher`는 A에서 up, B에서 down인
     유전자도 유의하게 만든다. 방향은 `meta_direction` 라벨로만 구분된다.
   - **데이터셋이 서로 독립이라고 가정한다.** P0 감사 결과 DE 데이터셋 13개 **전부**가 같은
     Control 라벨을 공유하는 후보 그룹 3개에 속한다(실제 같은 표본인지는 확인 필요). DB의 DE 데이터셋 대부분은 같은 프로젝트에서
     같은 Control 그룹을 공유한다(예: `6H/1D/3D vs CONTROL`). 이러면 Fisher/Stouffer p가
     지나치게 작아진다.
   - **GO term 결합에 선택 편향이 있다.** DB의 GO 데이터셋 일부는 유의한 term만 저장되어
     있다(예: `3H vs CONTROL GO+KEGG` 38행, 최대 p 0.008). 나머지는 전체 term(~10k–34k행,
     최대 p 1.0)이다. 저장 안 된 term을 "검정 안 됨"으로 빼면 유의한 결과만 결합된다.
3. **메타데이터가 부족하다.** DB 59개 데이터셋 기준:

   | 필드 | 채워진 수 |
   |---|---|
   | organism | 46 / 59 |
   | experiment_condition | 44 / 59 |
   | tags | 44 / 59 |
   | tissue, timepoint, project_name | 0 / 59 |
   | 공유 Control 정보 | 필드 없음 |

   조직·시점·대조군으로 데이터셋을 고르거나 묶을 수 없고, 공유 Control을 자동으로 알 수 없다.
4. **유전자 중심 조회가 없다.** 한 유전자를 DB 전체에서 보려면 데이터셋을 하나씩 열어야 한다.

### 데이터 여건 (좋은 점)

DE 데이터셋 13개(mouse 9, human 4) **모두** `pvalue`, `lfcse`, `log2fc`, `adj_pvalue`,
`symbol`, `gene_id`, `stat`를 갖고 있다. 효과크기 기반 meta(random-effects)를 전면에 둘 수 있다.

## 3. 원칙

- **서비스 계층 하나.** meta 로직은 Qt 없는 `src/services/`에 두고 GUI, CLI, MCP가 같이 쓴다.
  세 경로의 결과가 숫자까지 같아야 한다.
- **기존 결과를 조용히 바꾸지 않는다.** 기존 컬럼의 정의는 유지하고, 통계 개선은 새 컬럼과
  새 기본값으로 낸다. 기본값을 바꿀 때는 릴리스 노트에 명시한다.
- **불확실성을 숨기지 않는다.** 데이터셋 수 k, 이질성 I², 공유 Control 여부, 잘린 GO 목록
  여부를 결과와 함께 낸다.
- **MCP 정책을 우회하지 않는다.** 새 tool은 기존 data_policy 등급을 따르고 결과는
  `result_handle`로 이어진다.

## 4. Phase 개요

| Phase | 내용 | 의존 | 크기 |
|---|---|---|---|
| P0 | 기준선 고정 + 메타데이터 감사 | — | S |
| P1 | meta 로직을 `MetaAnalysisService`로 추출 (GUI 동작 동일) | P0 | M |
| P2 | CLI / MCP에 meta 분석 열기 | P1 | M |
| P3 | 메타데이터 스키마 + 입력 검증 + 보강 도구 | P0 | M |
| P4 | 통계 정합성 강화 (방향성, 공유 Control, GO 선택 편향) | P1, P3 | L |
| P5 | 유전자 중심 조회 (Gene atlas) | P1, P2 | M |
| P6 | Pathway 수준 meta (데이터셋 × pathway 일관성) | P4 | M |
| P7 | 메타데이터 기반 그룹 비교 | P3, P4 | M |

P2(agent 노출)를 P4(통계 강화)보다 먼저 두는 이유: P2는 현재 GUI와 같은 숫자를 내므로
새 위험이 없고, agent에서 실제로 써 보면서 P4의 우선순위를 정할 수 있다. 단 P2의 tool
설명과 결과에는 P4 전까지 "독립 가정, Fisher는 방향 무시" 경고를 넣는다.

---

## P0. 기준선 고정 + 메타데이터 감사

**목표.** 리팩터링 전에 현재 GUI meta 결과를 숫자로 고정하고, DB 메타데이터 상태를 기록한다.

**작업**
- 작은 합성 DE/GO fixture 3–4개로 현재 `_compare_statistics`, `_compare_go_terms` 출력을
  golden 파일로 저장한다(유전자 수준, GO term 수준, cross-species 포함).
- `scripts/audit_metadata.py`: DB 전체의 필드 채움률, 데이터셋 유형별 컬럼 보유 현황,
  GO 데이터셋의 "전체 목록 / 유의 term만" 판별 결과를 표로 출력한다.

**산출물.** golden fixture, 감사 리포트(`docs/planning/generated/meta_audit_YYYY-MM-DD.md`).

**결과 (✅ 2026-12-09)**
- `test/test_meta_baseline.py`: 현재 GUI 메서드를 가짜 `self`로 그대로 실행해 4개 시나리오(합집합, 공통만,
  cross-species, GO term)를 `test/fixtures/meta_golden/*.csv`에 고정(rtol 1e-12). 입력은
  `test/meta_fixtures.py`가 고정 seed + 번들 ortholog 표로 생성. "방향 반대 유전자도 Fisher meta FDR로
  유의" 현상을 테스트로 기록(P4에서 바꿀 동작).
- `src/utils/meta_audit.py` + `scripts/audit_metadata.py`: 집계 리포트
  [`generated/meta_audit_2026-12-09.md`](generated/meta_audit_2026-12-09.md) (개수만; `--details`는
  데이터셋 이름 포함이라 커밋하지 않음). §2 실측과 일치, 추가 발견: DE 13개 전부가 공유 Control 후보
  그룹(3개)에 속함, GO 31개 중 3개가 유의 term만 저장.

**검증**
- golden 테스트가 현재 코드에서 통과한다(기준선 자체 확인).
- 감사 리포트 수치가 이 문서 §2의 실측(59개, organism 46/59, GO 잘린 목록 존재)과 일치한다.

## P1. `MetaAnalysisService` 추출

**목표.** meta 계산을 Qt 없는 서비스로 옮기고 GUI는 그 서비스를 호출만 한다.
사용자가 보는 동작과 숫자는 바뀌지 않는다.

**작업**
- `src/services/meta_analysis_service.py`
  - `gene_meta(datasets, *, fc_min, fdr_max, common_only, include_unique, cross_species) -> MetaResult`
  - `term_meta(datasets, *, term_ids=None) -> MetaResult`
  - `MetaResult`: wide 테이블, 사용한 데이터셋/매핑 요약, 경고 목록, recipe(재현용 파라미터)
- 컬럼 이름 탐색(`log2FC/log2fc/log2FoldChange…`), `_full_gene_stats`, ortholog 통일을
  서비스로 이동한다. 사용자 알림(QMessageBox)은 서비스의 경고 목록을 GUI가 표시하는 방식으로 바꾼다.
- `MainWindow._compare_statistics` / `_compare_go_terms`는 서비스 호출 + 탭 표시만 남긴다.

**결과 (✅ 2026-12-09)**
- `src/services/meta_analysis_service.py`: `gene_meta`, `term_meta`, `resolve_term_ids`,
  `harmonize_cross_species`, `full_gene_stats`. 중단 사유는 `MetaAnalysisError`, 안내는 `MetaResult.notices`.
- `MainWindow._compare_statistics` / `_compare_go_terms`는 서비스 호출 + 탭 표시만 남음(`main_window.py` 약 510줄 감소).
- 동작 변화 1건(버그 수정): 필터를 통과한 데이터셋이 하나뿐이면 기존 코드가 표를 띄운 뒤
  `set.union()` TypeError로 오류 창을 띄웠음 → 서비스는 정상 처리.
- 검증: golden이 GUI 경로·서비스 양쪽에서 통과, PyQt6 import 차단 상태에서 서비스 실행,
  실제 DB(mouse DE 4개 합집합/공통, human 2 + mouse 2 cross-species, GO 3개 × 200 term)에서
  리팩터링 전 코드와 결과가 `check_exact=True`로 동일. 전체 506 passed.
- 남은 확인: 실제 GUI에서 Statistics Filtering / GO Term Comparison 수동 실행(사용자).

**검증**
- P0 golden 테스트가 **서비스 출력**과 **GUI 경로 출력** 모두에서 그대로 통과한다(값·컬럼 순서 동일).
- PyQt6 import를 차단한 상태에서 서비스 테스트가 통과한다(v1.5.3 때 쓴 차단 방식 재사용).
- 실제 DB의 mouse DE 3개로 GUI에서 Statistics Filtering을 돌려 리팩터링 전후 결과 파일이 일치한다.
- 전체 테스트 통과, F1 도움말 11장 동작 설명이 여전히 맞는다.

## P2. CLI / MCP에 meta 분석 열기

**목표.** AI agent가 "이 세 데이터셋의 공통 DEG와 meta 통계"를 자연어로 요청할 수 있다.

**작업**
- MCP tool
  - `meta_genes(handles, fc_min, fdr_max, cross_species=false, top_n=…)` → 요약 + `result_handle`
  - `meta_terms(handles, term_ids=None, top_n=…)` → 요약 + `result_handle`
  - 결과 handle은 기존 `plot`(meta volcano 추가), `query_dataset`, `export_table`,
    `run_enrichment_meta`로 이어진다.
- 정책: 유전자/term 이름 목록은 `aggregate` 이상, 개별 값은 `preview`. `schema_only`에서는
  개수·분포 요약만 낸다(기존 `compare_datasets`와 같은 등급표).
- CLI: `cmg-seqviewer-cli meta genes|terms <files…|--db-ids …>` (`--json`, `--out`).
- `plot`에 `meta_volcano` 타입 추가(GUI 다이얼로그의 렌더 함수를 headless로 공유).
- F1 도움말 19 / 19a 장과 "What you can ask" 표에 예시 추가.

**검증**
- CLI, MCP, GUI 세 경로가 같은 입력에 대해 같은 테이블을 낸다(동일성 테스트).
- 정책 테스트: `schema_only`에서 유전자 이름이 응답에 나오지 않는다(응답 문자열 전수 검사).
- stdio MCP 테스트에서 tool 수와 `result_handle` → `plot(meta_volcano)` → `export_table` 흐름.
- 실제 클라이언트 E2E(OpenCode): "DB의 Chronic 데이터셋들에서 일관되게 down인 유전자를
  찾아 meta volcano를 그리고 xlsx로 저장"을 요청해 tool 호출 순서와 결과 수치가 GUI와 같은지 확인.

## P3. 메타데이터 스키마 + 입력 검증 + 보강 도구

**목표.** 데이터셋을 조건으로 고르고, 공유 Control을 자동으로 알 수 있는 메타데이터를 갖춘다.

**작업**
- 스키마 확장(모두 선택 필드, 기존 DB와 호환):
  `organism`, `tissue`, `cell_type`, `timepoint`, `treatment`, `model`,
  `contrast` (`case` / `control` 라벨), `control_group_id`, `project_id`, `batch`.
- 가져오기 시 검증: organism 누락, contrast 미기재, 같은 프로젝트 내 Control 라벨 중복을 경고한다.
  기존 데이터는 막지 않는다.
- 보강 도구: 파일명·`experiment_condition`·tags에서 후보 값을 추출해 제안하고, 사용자가
  확인 후 저장한다(GUI 일괄 편집 + `cmg-seqviewer-cli datasets annotate`).
  예: `6H_vs_CONTROL` → timepoint=6h, contrast case=6H / control=CONTROL.
- 파이프라인 측 요구사항을 `RNA_PIPELINE_SEQVIEWER_PACKAGING.md`에 추가한다(manifest에서 바로 채우기).

**검증**
- 스키마 마이그레이션 테스트: 기존 DB 파일을 열어 손실 없이 읽고, 새 필드는 빈 값이다.
- 보강 제안기 정확도: 현재 DB 59개에 대해 제안 결과를 수작업 정답표와 비교해 contrast/timepoint
  제안 정확도 ≥ 90%. 틀린 제안은 사용자가 확인하는 단계에서 걸러지는지 확인.
- P0 감사 스크립트를 다시 돌려 핵심 필드(organism, contrast, control_group_id) 채움률이 DE
  데이터셋 기준 100%가 된다.

## P4. 통계 정합성 강화

**목표.** meta 결과의 유의성을 믿을 수 있게 만든다. 이 단계가 이 로드맵에서 가장 중요하다.

**작업**
1. **방향성 있는 통계를 기본으로.** 유전자 수준 기본 지표를 Random-effects(효과크기 + SE,
   이미 13/13 DE에 SE 있음)와 방향성 Stouffer로 바꾼다. Fisher는 "어느 방향이든 어딘가에서
   변함"을 묻는 보조 지표로 남기고 이름과 도움말에 그렇게 표시한다. Stouffer FDR(`meta_fdr_stouffer`)과
   RE FDR(`meta_fdr_re`)을 추가한다.
2. **공유 Control 보정.** P3의 `control_group_id`로 데이터셋 간 의존을 알아낸다.
   - 기본: 같은 Control을 공유하는 비교끼리는 상관을 반영한 Stouffer(공분산 보정, 상관은 공유 표본
     비율로 근사 `ρ ≈ n_ctrl / sqrt((n_ctrl+n_a)(n_ctrl+n_b))`).
   - 대안: 공유 그룹당 하나로 합친 뒤 결합(보수적).
   - 표본 수를 모르면 보정 불가를 경고로 내고, 결과에 `meta_dependence` 컬럼으로 표시한다.
3. **GO 선택 편향 처리.** GO 데이터셋을 "전체 목록 / 유의 term만"으로 판별(P0 로직)한다.
   잘린 목록은 term meta에서 기본 제외하고 경고한다. 포함 옵션을 켜면 결과에 표시한다.
   가능한 경우 원본 DE에서 enrichment를 다시 돌려 전체 목록을 만드는 경로를 안내한다(v1.5.4 엔진).
4. **견고성 지표.** `meta_found_in`(k), I², leave-one-out 최대 변화(가장 영향 큰 데이터셋 이름),
   최소 k 기본값 3.

**검증**
- **기준 구현 대조**: RE 결과를 `statsmodels.stats.meta_analysis.combine_effects(method_re="dl")`와,
  Fisher/Stouffer를 `scipy.stats.combine_pvalues`와 대조(상대오차 < 1e-8).
- **보정 정확성(시뮬레이션)**: 공유 Control 구조를 가진 귀무가설 DE 데이터를 시뮬레이션(유전자
  10,000개 × 반복 200회)해 보정 전후 meta p의 1종 오류를 측정한다. 기준: α=0.05에서 보정 후
  0.04–0.06, 보정 전에는 이 범위를 벗어나는 것을 함께 기록한다(보정이 실제로 필요함을 증명).
- **검정력 확인**: 같은 시뮬레이션에 일관 신호 유전자 200개를 넣어 보정 후에도 대부분(≥ 80%)
  회수되는지 확인한다.
- **방향성**: A up / B down 유전자가 기본 지표에서 유의하지 않고, Fisher 보조 지표에서만
  유의함을 단위 테스트로 고정한다.
- **GO 편향**: 실제 DB의 `3H vs CONTROL`(잘린 목록)을 포함/제외했을 때 결과 차이와 경고를 확인한다.
- **실데이터 sanity**: mouse Chronic 시계열 DE로 돌려 알려진 일관 신호(이전 M5 검증의 세포주기
  유전자 일관 down)가 보정 후에도 상위에 남는지 확인한다.
- 기존 컬럼은 값이 바뀌지 않는다(P0 golden). 기본값 변경은 릴리스 노트와 F1 도움말 11장에 적는다.

## P5. 유전자 중심 조회 (Gene atlas)

**목표.** "Gene X는 우리 DB 전체에서 어떻게 움직이나"에 한 번에 답한다.

**작업**
- `MetaAnalysisService.gene_atlas(genes, *, dataset_filter=…)`: DB의 DE(그리고 선택적으로 ATAC,
  Expression Summary) 데이터셋에서 유전자별 log2FC, SE, padj, 메타데이터를 long 표로 모은다.
  종이 다르면 ortholog로 맞춘다.
- 시각화: forest plot(데이터셋별 log2FC ± 95% CI + RE pooled), 여러 유전자는 데이터셋 × 유전자 heatmap.
- GUI: 유전자 검색 → Gene atlas 창. MCP: `gene_atlas` tool(`allow_database` 필요). CLI: `meta gene-atlas`.
- DB 전체를 매번 로드하지 않도록 유전자 → 데이터셋 인덱스를 캐시한다(DB 변경 시 갱신).

**검증**
- 정확성: 임의 유전자 20개에 대해 atlas 값이 각 데이터셋을 직접 열어 찾은 값과 일치한다.
- forest plot의 pooled 값이 P4 RE 결과와 같다.
- 성능: 현재 DB(DE 13개, 총 ~40만 행)에서 인덱스 생성 후 유전자 10개 조회 < 1초, 첫 인덱스 생성 시간 기록.
- 정책: `allow_database=false`면 거부, `schema_only`면 데이터셋 수·유의 횟수 요약만.
- E2E: agent에게 "Trp53과 Cdkn1a가 우리 데이터에서 어떻게 움직이는지 보여줘"를 요청해 forest plot
  미리보기를 보고 설명하는지 확인.

## P6. Pathway 수준 meta

**목표.** "여러 조건에서 일관되게 움직이는 pathway"를 찾고 한눈에 본다.

**작업**
- 두 경로를 명확히 구분해 제공한다.
  - **Late aggregation**: 데이터셋별 GO/KEGG 결과의 term p 결합(P4 규칙 적용: 잘린 목록 제외,
    방향은 up/down 분리 결과 또는 NES 부호).
  - **Early aggregation**: 유전자 meta-signature → 한 번의 enrichment(`run_enrichment_meta`, 이미 있음).
- 데이터셋 × pathway 일관성 행렬: 각 칸은 방향 있는 점수(예: sign × −log10 FDR), 행 요약은
  일관성 점수(유의 데이터셋 비율, 방향 일치 비율). 정렬·클러스터 heatmap.
- 중복 term 축약(GO 상하위·유전자 겹침이 큰 term 묶기, Jaccard 기준)으로 상위 목록을 읽기 쉽게 한다.
- MCP `meta_pathways` tool + `result_handle`, `plot`에 `pathway_consistency_heatmap`.

**검증**
- 합성 데이터: 3개 데이터셋 중 2개에만 심은 pathway 신호가 일관성 행렬과 late/early 두 경로에서
  모두 상위로 나오고, 신호 없는 pathway는 상위 5%에 들지 않는다.
- late와 early 결과의 상위 term 순위 상관을 실데이터에서 보고한다(정답 기준이 아니라 일관성 확인용).
- 잘린 GO 목록이 섞였을 때 경고와 제외가 작동한다.
- 축약 후에도 대표 term이 원래 상위 term의 유전자 대부분(≥ 80%)을 덮는다.

## P7. 메타데이터 기반 그룹 비교

**목표.** "급성 vs 만성", "mouse vs human", "6h vs 24h처럼 시점별" 같은 데이터셋 그룹 간 비교.

**작업**
- 데이터셋 선택을 메타데이터 조건으로: `organism=mouse AND treatment=Chronic` 같은 필터를 GUI,
  CLI, MCP가 공유한다.
- 그룹별 meta → 그룹 간 비교: 공통(양쪽 유의·같은 방향), 그룹 특이, 방향 반대 유전자/pathway.
  그룹 간 차이는 meta-regression(그룹을 공변량으로 둔 RE)으로 검정한다.
- MCP `meta_compare_groups(filter_a, filter_b)`.

**검증**
- 메타데이터 필터 결과가 수작업 선택과 같다(대표 조건 10개).
- meta-regression 결과를 `statsmodels` WLS 기반 기준 구현과 대조한다.
- 합성 데이터: 그룹 A에만 심은 신호가 "A 특이"로, 양쪽 반대 방향 신호가 "반대"로 분류된다.
- 실데이터: Acute vs Chronic mouse 데이터셋으로 실행해 결과를 연구자가 검토한다(사용자 검증 항목).

---

## 5. 공통 검증 규칙 (모든 Phase)

- 전체 테스트 통과, `mkdocs build --strict` 통과.
- 새 기능은 **GUI·CLI·MCP 동일성 테스트**를 갖는다.
- 새 MCP tool은 정책 테스트(등급별 노출 범위)와 stdio 테스트를 갖는다.
- 사용자에게 보이는 변경은 같은 PR에서 F1 도움말(`docs/user/help/`)을 갱신한다.
- 통계 변경은 기준 구현 대조 또는 시뮬레이션 근거를 PR 본문에 남긴다.
- Phase 종료 시 이 문서의 상태 줄과 §2 현재 상태를 갱신한다.

## 6. 위험과 대응

| 위험 | 대응 |
|---|---|
| 메타데이터 보강이 사용자 수작업에 막힘 | P3 보강 제안기로 확인만 하면 되게 함; 파이프라인 manifest에서 자동 채움 요청 |
| 공유 Control 보정에 필요한 표본 수가 없음 | `sample_count` 0/59 현실 — 파이프라인에 요청, 없으면 보수적 "그룹당 하나" 방식 + 경고 |
| 기본 지표 변경으로 기존 결과와 달라짐 | 기존 컬럼 유지, 새 컬럼 추가, 릴리스 노트에 비교 예시 |
| 데이터셋 수가 적어(k=2–3) RE 추정이 불안정 | k 표시, k<3 경고, τ² 추정 실패 시 fixed-effect로 표시 |
| agent가 meta 결과를 과대 해석 | tool 응답에 k, I², 의존 경고를 항상 포함; 도움말에 해석 가이드 |

## 7. 비목표

- 원시 count 재분석(ComBat-seq 등 batch 보정 후 재-DE) — 이 프로그램은 결과(DE 통계)만 다룬다.
- 외부 공개 데이터(GEO 등) 자동 수집 — 사용자가 가져온 데이터만 대상.
- 단일 데이터셋 시각화·필터 기능의 새 확장.
