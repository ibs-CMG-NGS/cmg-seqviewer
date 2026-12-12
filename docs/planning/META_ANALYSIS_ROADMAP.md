# Cross-Dataset Meta-Analysis Roadmap

- **상태**: P0 ✅ · P1 ✅ (2026-12-09, `feat/meta-analysis-p0-p1`) · P2 ✅ (2026-12-09, `feat/meta-analysis-p2`). 다음: P3.
  2026-12-09 개정: meta의 분석 단위를 **실험**으로 정함(§2.5). 실험 안의 비교는 파이프라인의
  time-series / module 분석이 담당하고, meta는 실험 사이를 결합한다.
- **기준 버전**: v1.5.4
- **선행 문서**: [Meta-analysis M1–M5 (archive)](archive/META_ANALYSIS_PLAN.md) ·
  [MCP / AI Agent integration](MCP_AGENT_INTEGRATION_PLAN.md)

---

## 1. 왜 이 방향인가

단일 데이터셋 작업(volcano, GO 한 번, 필터링)은 AI agent가 R/Python으로 몇 분이면
만들 수 있어서 차별점이 되기 어렵다. 이 프로그램만 할 수 있는 일은 **연구실이 쌓아온 여러
데이터셋을 같은 형식으로 보관하고, 그 위에서 여러 데이터셋에 걸친 질문에 답하는 것**이다.

- "이 유전자는 우리가 가진 모든 실험에서 어떻게 움직이나?"
- "서로 다른 실험(모델·코호트·조직)에서 공통으로 움직이는 유전자와 pathway는?"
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

1. **meta 통계가 GUI 안에 묶여 있다.** *(P1에서 `MetaAnalysisService`로 분리, P2에서 CLI `meta` / MCP `meta_genes`·`meta_terms`로 노출 — 해결)* 유전자 수준 결합(`_compare_statistics`)과 GO term
   결합(`_compare_go_terms`)이 `main_window.py`에 Qt 코드(QMessageBox, filter_panel)와 섞여
   있다. CLI와 MCP의 `compare_datasets`는 겹치는 유전자를 찾는 수준이고 meta 통계를 계산하지
   않는다. 즉 **이 프로그램의 핵심 기능이 AI agent에게 막혀 있다.**
2. **통계적 가정이 검증되지 않았다.**
   - **방향을 무시하는 Fisher가 기본 FDR이다.** `meta_fdr_fisher`는 A에서 up, B에서 down인
     유전자도 유의하게 만든다. 방향은 `meta_direction` 라벨로만 구분된다.
   - **데이터셋이 서로 독립이라고 가정한다.** P0 감사 결과 DE 데이터셋 13개 **전부**가 같은
     Control 라벨을 공유하는 그룹 3개에 속하고, 사용자가 실제로 같은 Control 표본을 쓴다고
     확인했다(예: mouse Chronic 24h/48h와 Acute D1/D3가 한 Control 사용; 개별 Control을 가진
     비교는 없음). 같은 실험의 비교를 독립으로 결합하면 Control의 우연한 변동이 "여러 데이터셋의
     일관된 신호"처럼 보여 Fisher/Stouffer p가 지나치게 작아진다. 현재 도구는 이를 구분하지 않는다
     (§2.5에서 분석 단위로 해결).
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
   | 실험 소속(어떤 비교들이 표본을 공유하는지) | 필드 없음 |

   조직·시점·대조군으로 데이터셋을 고르거나 묶을 수 없고, 어떤 데이터셋들이 같은 실험인지
   자동으로 알 수 없다.
4. **유전자 중심 조회가 없다.** 한 유전자를 DB 전체에서 보려면 데이터셋을 하나씩 열어야 한다.
5. **분석 결과끼리 이어지지 않는다.** (코드 확인, 2026-12-09)
   - meta 결과는 비교 탭으로만 남는다. 데이터셋으로 등록되지 않아 DB에 저장하거나 다시 비교
     대상으로 고를 수 없다(Meta Volcano, enrichment, 내보내기, 프로젝트 저장은 됨).
   - `multi_group`(time-series / module) 결과는 enrichment 입력이 될 수 없다(DE만 허용, 붙여넣기로만
     우회). `cluster_id`는 heatmap에서 수동 지정해야 하고, module 목록·module별 유전자 집합·module별
     enrichment가 없다.
   - "meta에서 일관되게 down이면서 module 3에 속하거나 time-series에서 유의한 유전자" 같은 질문은
     내보내기 → 붙여넣기 없이는 답할 수 없다.

### 데이터 여건 (좋은 점)

DE 데이터셋 13개(mouse 9, human 4) **모두** `pvalue`, `lfcse`, `log2fc`, `adj_pvalue`,
`symbol`, `gene_id`, `stat`를 갖고 있다. 효과크기 기반 meta(random-effects)를 전면에 둘 수 있다.

단, 실험 단위로 세면 이 13개는 **독립 실험 3개**다. 현재 DB에서 실험 간 meta의 k는 최대 3이다.
DB에는 `multi_group` 데이터셋 4개도 있다. 파이프라인의 `time_series`(maSigPro)와
`coexpression_module` 결과가 이 유형으로 들어온다(`DATASET_TYPE_ALIASES`). 지금은 Multi-group
heatmap과 padj 필터로만 볼 수 있고 meta에는 쓰이지 않는다.

## 2.5 분석 단위: 실험 (2026-12-09 결정)

**실험**은 표본을 공유하는 비교들의 묶음이다. 같은 Control을 쓰는 24h/48h/D1/D3 비교는 실험 하나다.

| 질문 | 담당 | 이유 |
|---|---|---|
| 한 실험 안: "시간·조건에 따라 변하는 유전자는?" | **분석 파이프라인**의 time-series / coexpression module 분석. seqviewer는 결과를 보관·표시·연결 | 하나의 모델이 표본 구조를 반영하므로 p를 그대로 믿을 수 있다 |
| 실험 사이: "다른 실험·종에서도 같은 방향인가?" | **seqviewer meta** | 실험끼리는 표본이 독립이라 결합 통계의 가정이 맞다 |

- 내부 데이터는 파이프라인이 가능한 경우 time-series·module 분석을 **기본으로** 만든다. 따라서
  같은 실험 안의 비교들을 meta로 결합할 일은 사실상 없다. seqviewer는 이를 지원 대상으로 삼지 않는다.
- 사용자가 같은 실험의 비교를 함께 고르면 결합 p를 내지 않는다(또는 무효로 표시한다).
  방향 일치 개수 같은 서술 지표만 보이고, 해당 실험의 time-series / module 결과로 안내한다.
- 실험 간 meta에서 한 실험은 **한 번만** 기여한다(P4 참조). 그래서 공유 표본 수에 기반한 상관
  보정은 필요 없고, 그룹별 표본 수도 요구하지 않는다.

## 3. 원칙

- **서비스 계층 하나.** meta 로직은 Qt 없는 `src/services/`에 두고 GUI, CLI, MCP가 같이 쓴다.
  세 경로의 결과가 숫자까지 같아야 한다.
- **기존 결과를 조용히 바꾸지 않는다.** 기존 컬럼의 정의는 유지하고, 통계 개선은 새 컬럼과
  새 기본값으로 낸다. 기본값을 바꿀 때는 릴리스 노트에 명시한다.
- **meta의 단위는 실험이다.** 같은 실험의 비교는 독립 증거로 세지 않는다(§2.5).
- **불확실성을 숨기지 않는다.** 실험 수 k, 이질성 I², 같은 실험 비교 포함 여부, 잘린 GO 목록
  여부를 결과와 함께 낸다.
- **MCP 정책을 우회하지 않는다.** 새 tool은 기존 data_policy 등급을 따르고 결과는
  `result_handle`로 이어진다.

## 4. Phase 개요

| Phase | 내용 | 의존 | 크기 |
|---|---|---|---|
| P0 | 기준선 고정 + 메타데이터 감사 | — | S |
| P1 | meta 로직을 `MetaAnalysisService`로 추출 (GUI 동작 동일) | P0 | M |
| P2 | CLI / MCP에 meta 분석 열기 | P1 | M |
| P3 | 메타데이터 스키마(`experiment_id` 중심) + 입력 검증 + 보강 도구 | P0 | M |
| P4 | 통계 정합성 강화 (실험 단위 결합, 방향성, GO 선택 편향) | P1, P3 | L |
| P5 | 결과 연결 (meta 결과 · time-series · module을 한 layer에서) | P2, P3 | M |
| P6 | 유전자 중심 조회 (Gene atlas, time-series/module 소속 포함) | P3, P5 | M |
| P7 | Pathway 수준 meta (실험 × pathway 일관성) | P4 | M |
| P8 | 메타데이터 기반 실험 그룹 비교 | P3, P4 | M |

P2(agent 노출)를 P4(통계 강화)보다 먼저 두는 이유: P2는 현재 GUI와 같은 숫자를 내므로
새 위험이 없고, agent에서 실제로 써 보면서 P4의 우선순위를 정할 수 있다. 단 P2의 tool
설명과 결과에는 P4 전까지 "독립 가정, Fisher는 방향 무시" 경고를 넣고, 같은 실험으로 보이는
데이터셋이 섞이면 이를 구체적으로 경고한다(아래 P2).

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
  유의" 현상을 테스트로 기록(P4에서 바꿀 동작). 이 합성 fixture는 데이터셋을 독립으로 생성하므로
  P4 이후에는 "서로 다른 실험 3개"로 취급한다.
- `src/utils/meta_audit.py` + `scripts/audit_metadata.py`: 집계 리포트
  [`generated/meta_audit_2026-12-09.md`](generated/meta_audit_2026-12-09.md) (개수만; `--details`는
  데이터셋 이름 포함이라 커밋하지 않음). §2 실측과 일치, 추가 발견: DE 13개 전부가 공유 Control 후보
  그룹(3개)에 속함 → 사용자 확인 결과 실제 공유 Control, 즉 독립 실험 3개. GO 31개 중 3개가 유의 term만 저장.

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
- 수동 확인 완료: 실제 GUI에서 Statistics Filtering / GO Term Comparison(사용자, 2026-12-09).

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
- **같은 실험 경고(임시).** `experiment_id`(P3)가 생기기 전까지는 P0 감사의 `parse_contrast`로
  organism + Control 라벨이 같은 데이터셋을 "같은 실험일 수 있음"으로 묶어 결과의 `notices`에 낸다.
  경고 문구: "이 데이터셋들은 같은 Control을 공유하는 것으로 보입니다. 결합 p는 과소평가됩니다.
  실험 안의 비교는 time-series / module 결과를 쓰세요." GUI에도 같은 notice가 뜬다.
- F1 도움말 11 / 19 / 19a 장과 "What you can ask" 표에 예시 추가. 11장에 §2.5의 실험 단위 원칙을 적는다.

**검증**
- CLI, MCP, GUI 세 경로가 같은 입력에 대해 같은 테이블을 낸다(동일성 테스트).
- 정책 테스트: `schema_only`에서 유전자 이름이 응답에 나오지 않는다(응답 문자열 전수 검사).
- stdio MCP 테스트에서 tool 수와 `result_handle` → `plot(meta_volcano)` → `export_table` 흐름.
- 같은 실험 경고: 실제 DB에서 mouse Chronic 24h + 48h를 함께 넣으면 경고가 나오고, mouse 1개 +
  human 1개를 넣으면 나오지 않는다.
- 실제 클라이언트 E2E(OpenCode): "mouse 실험과 human 실험에서 공통으로 down인 유전자를
  찾아 meta volcano를 그리고 xlsx로 저장"을 요청해 tool 호출 순서와 결과 수치가 GUI와 같은지 확인.

**결과 (✅ 2026-12-09)**
- MCP `meta_genes`, `meta_terms` (tool 19 → 21개), workflow `meta-analysis`, prompt `meta-analysis`.
  응답은 항상 `n_datasets`, `meta_counts`(Fisher 유의 / concordant up·down / discordant / RE 유의),
  `caveats`(Fisher 방향 무시, 독립 가정), `notices`를 담는다. 이름은 `aggregate`, 행은 `preview`.
  `meta_terms`는 term ID가 없으면 어느 데이터셋에서든 FDR ≤ 0.05인 term을 쓴다(`select_term_ids`).
- CLI `meta genes|terms` (파일 + `--db-id`), 요약·JSON 출력은 MCP와 같은 `result_payload`를 쓴다.
- **GUI: Compare와 Meta-analysis 분리.** Compare(Statistics / GO Term)는 데이터셋을 가리지 않고 표를
  병합만 하고 meta 컬럼을 만들지 않는다(`meta_stats=False`). 실험 간 meta는 새 **Analysis →
  Meta-analysis (across experiments)** 대화상자(`gui/meta_analysis_dialog.py`)에서만 실행하며 시트 이름도
  `Meta-analysis: Genes|GO Terms`로 구분한다. 이름 기반 같은 실험 추정은 불완전하므로 결과 모양을 바꾸지
  않고, 대화상자에서 선택한 데이터셋에 대한 안내(⚠ Possible shared control)로만 쓴다.
  (검토 중 "자동으로 켜지고 꺼지는 meta 체크박스"도 시도했으나, 추정이 틀리면 결과가 조용히 달라져 폐기.)
- 프로젝트 복원: meta 시트는 대화상자 설정을 recipe로 저장해 그대로 재생성. 분리 이전 프로젝트의
  Statistics / GO Term 시트(meta 컬럼 포함)는 내용이 바뀌지 않도록 meta 분석으로 복원한다.
- 같은 실험 경고: `shared_control_groups`(organism + Control 라벨, `parse_contrast` 재사용)가 meta 경로
  (GUI 대화상자, CLI, MCP)에서 "Possible Shared Control"을 알린다. Compare에는 경고가 없다(p를 결합하지 않음).
- `meta_volcano`: 파라미터 없이 호출하면 GUI 다이얼로그와 같은 기본 컬럼을 고른다.
- 기존 버그 수정: 저장한 meta 결과 표(CSV/Parquet/XLSX)를 다시 불러오면 DE로 오인되어 meta 컬럼이
  표준화되고 행이 비었다(`plot meta_volcano`, `enrichment --mode meta`가 빈 결과). 이제 meta 표를
  먼저 감지해 원본 그대로 연다(`dataset_detection.is_meta_table`).
- 검증: GUI Meta-analysis 경로와 MCP 결과가 P0 GUI golden과 일치(합집합, cross-species, GO term), GUI Compare
  결과는 golden에서 `meta_*` 컬럼만 뺀 것과 일치, 같은 CSV에서 CLI와 MCP 표가
  일치, `schema_only` 응답에 유전자 이름 없음, 정책 거부 코드, stdio tool 수 21. 실제 DB: mouse Chronic
  24h + 48h → 경고, mouse Chronic 24h + mouse 3H vs Ctrl / human 비교 → 경고 없음. 전체 536 passed,
  `mkdocs build --strict` 통과.
- 실데이터 관찰(P4 근거): mouse Chronic 24h + human Acute 1D(cross-species)에서 Fisher FDR ≤ 0.05
  1,037개 중 512개가 discordant, random-effects 유의는 113개.
- 남은 확인: 실제 MCP 클라이언트(OpenCode) E2E는 사용자 환경에서 수행.

## P3. 메타데이터 스키마 + 입력 검증 + 보강 도구

**목표.** 데이터셋을 조건으로 고르고, 어떤 데이터셋들이 **같은 실험**인지 알 수 있는 메타데이터를 갖춘다.

**작업**
- 핵심 필드 `experiment_id`: 표본을 공유하는 비교들(같은 Control의 DE들, 그 실험의
  time-series / module 결과, 그 DE에서 나온 GO 결과)이 같은 값을 갖는다.
- 그 밖의 스키마 확장(모두 선택 필드, 기존 DB와 호환):
  `organism`, `tissue`, `cell_type`, `timepoint`, `treatment`, `model`,
  `contrast` (`case` / `control` 라벨), `project_id`, `batch`.
- 가져오기 시 검증: organism 누락, contrast 미기재, `experiment_id` 미기재를 경고한다.
  기존 데이터는 막지 않는다.
- `experiment_id` 자동 제안: 같은 organism + 같은 Control 라벨 + 같은 프로젝트/가져오기 묶음이면
  같은 실험으로 제안한다(P0 감사의 3개 그룹이 그대로 3개 실험으로 제안되어야 한다).
- 보강 도구: 파일명·`experiment_condition`·tags에서 후보 값을 추출해 제안하고, 사용자가
  확인 후 저장한다(GUI 일괄 편집 + `cmg-seqviewer-cli datasets annotate`).
  예: `6H_vs_CONTROL` → timepoint=6h, contrast case=6H / control=CONTROL.
- 파이프라인 측 요구사항을 `RNA_PIPELINE_SEQVIEWER_PACKAGING.md`에 추가한다: manifest가
  `experiment_id`를 채우고, 같은 실험의 DE·GO·time-series·module 결과에 같은 값을 쓴다.

**검증**
- 스키마 마이그레이션 테스트: 기존 DB 파일을 열어 손실 없이 읽고, 새 필드는 빈 값이다.
- 보강 제안기 정확도: 현재 DB 59개에 대해 제안 결과를 수작업 정답표와 비교해 contrast/timepoint
  제안 정확도 ≥ 90%. 틀린 제안은 사용자가 확인하는 단계에서 걸러지는지 확인.
- `experiment_id` 제안: 현재 DB의 DE 13개가 사용자 확인과 같은 3개 실험으로 묶인다.
- P0 감사 스크립트를 다시 돌려 핵심 필드(organism, contrast, experiment_id) 채움률이 DE
  데이터셋 기준 100%가 된다.

**결과 (구현 2026-12-10, 실제 DB 적용은 사용자 확인 대기)**
- 설계 결정: **프로젝트를 근거로 실험을 묶는다.** 사람이 아는 단위는 "실험"보다 "프로젝트"이므로
  `project_name`(기존 필드, GUI 입력 칸이 없어 59개 전부 비어 있었음)을 살리고, `experiment_id`는 기본값을
  프로젝트로 두되 한 프로젝트에 assay(RNA/ATAC)나 Control 라벨이 섞이면 `project/atac`, `project/Ctrl`처럼
  나눠 제안한다. 로드맵 초안의 `project_id`는 `project_name`으로 대체, `treatment`/`model`/`batch`는 실제로
  쓰는 P8로 미룸.
- 스키마: `experiment_id`, `contrast_case`, `contrast_control` 추가(선택 필드, 기존 DB는 빈 값으로 열림).
  DB에서 로드한 Dataset의 `metadata`에 project/experiment/contrast가 붙는다.
- 제안기 `utils/experiment_suggest.py`(Qt 없음): 기존 `experiment_id` 유지 → `project_name` → 없으면
  가져오기 묶음(같은 날짜 + organism), 묶음 안의 프로젝트형 이름(`2026-05-abc-rna Multi-Group`)이 하나면 그
  이름을 프로젝트로. contrast/timepoint는 "X vs Control" 이름에서(`6H vs Ctrl` → 6H / Ctrl / 6h).
- 입력: 단일 편집(Contrast, Project, Experiment ID), 일괄 편집(Project 입력 시 Experiment ID 자동 채움),
  Database Browser **🧪 Suggest Experiments...**(편집 가능한 표, 체크한 행만 저장, 빈 값은 덮어쓰지 않음),
  CLI `datasets annotate`(기본은 출력만, `--apply`로 저장; `--project`/`--experiment-id`는 대상 ID 필수).
  Import Folder: 파이프라인 규칙 폴더명은 프로젝트로 기록, 핵심 필드 누락은 결과 창에서 안내(막지 않음).
- meta 연동: `shared_control_groups`가 `experiment_id`가 있으면 그것으로, 없으면 이름 추정으로 묶고
  `basis`를 표시한다. Meta-analysis 대화상자는 "⚠ Same experiment" / "⚠ Possible shared control (guessed
  from names)"를 구분해 보여 준다. notice 본문에는 experiment_id를 쓰지 않고, MCP는 `schema_only`에서
  `experiment_id`를 `project_name`과 같이 숨긴다(`list_database`, `load_from_database` 둘 다).
- 파이프라인 요구사항: `RNA_PIPELINE_SEQVIEWER_PACKAGING.md`에 `project_name`/`experiment_id`/contrast 필드와
  "같은 실험의 DE·GO·time-series·module에 같은 `experiment_id`" 규칙을 추가.
- 검증: 실제 DB 구조를 본뜬 합성 메타데이터에서 DE가 3개 실험으로, GO·multi-group이 해당 실험으로 묶임;
  assay/Control 분할; 기존 값 유지; 빈 값 미덮어쓰기; 예전 메타데이터 호환; CLI 제안/저장; MCP 비노출;
  GUI 대화상자 저장. 전체 565 passed, `mkdocs build --strict` 통과.
- 실제 DB(읽기 전용 실행): DE 13개 → 3개 실험(mouse Ctrl 프로젝트, human Cont 프로젝트 — 둘 다 같은
  날 가져온 multi-group 이름에서 프로젝트명을 얻음 — 그리고 프로젝트 이름이 없는 07-10 mouse 묶음), 전체
  53개 → 7개 실험 제안. contrast가 있는 데이터셋은 모두 contrast/timepoint가 제안됨.
  사용자 확인 필요: 09-03 가져오기 묶음(organism 없는 GO 12개 + mouse acute time-series)이 하나로 묶이는데,
  그중 `D1/D3_vs_Control` GO는 07-10 실험의 재가져오기일 수 있음; 06-22 ATAC 묶음 이름.
- 남은 일: 사용자가 Suggest Experiments에서 확인·저장 → P0 감사 재실행으로 DE 핵심 필드 채움률 100% 확인.

## P4. 통계 정합성 강화

**목표.** meta 결과의 유의성을 믿을 수 있게 만든다. 이 단계가 이 로드맵에서 가장 중요하다.

**작업**
1. **방향성 있는 통계를 기본으로.** 유전자 수준 기본 지표를 Random-effects(효과크기 + SE,
   이미 13/13 DE에 SE 있음)와 방향성 Stouffer로 바꾼다. Fisher는 "어느 방향이든 어딘가에서
   변함"을 묻는 보조 지표로 남기고 이름과 도움말에 그렇게 표시한다. Stouffer FDR(`meta_fdr_stouffer`)과
   RE FDR(`meta_fdr_re`)을 추가한다.
2. **실험 단위 결합.** P3의 `experiment_id`로 입력을 실험별로 묶고, 한 실험은 한 번만 기여한다.
   - 실험마다 대표 비교 하나를 쓴다. 사용자가 고르고, 고르지 않으면 결과에 어느 비교를 썼는지
     표시한다(효과크기·SE가 필요한 RE는 항상 대표 비교 하나만 쓴다).
   - p 기반 결합에서 한 실험의 여러 비교를 쓰고 싶으면 실험 안에서 먼저 Simes로 합친다. Simes는
     양의 상관(공유 Control이 만드는 구조)에서 유효하므로 표본 수 없이 쓸 수 있다.
   - 입력이 모두 같은 실험이면 결합 p를 내지 않고, 방향 일치 개수만 낸 뒤 그 실험의 time-series /
     module 결과로 안내한다(§2.5).
   - 결과에 `meta_n_experiments`(k)와 실험별 사용 비교를 표시한다.
3. **GO 선택 편향 처리.** GO 데이터셋을 "전체 목록 / 유의 term만"으로 판별(P0 로직)한다.
   잘린 목록은 term meta에서 기본 제외하고 경고한다. 포함 옵션을 켜면 결과에 표시한다.
   가능한 경우 원본 DE에서 enrichment를 다시 돌려 전체 목록을 만드는 경로를 안내한다(v1.5.4 엔진).
4. **견고성 지표.** `meta_found_in`(k), I², leave-one-out 최대 변화(가장 영향 큰 데이터셋 이름),
   최소 k 기본값 3.

**검증**
- **기준 구현 대조**: RE 결과를 `statsmodels.stats.meta_analysis.combine_effects(method_re="dl")`와,
  Fisher/Stouffer를 `scipy.stats.combine_pvalues`와 대조(상대오차 < 1e-8).
- **실험 단위의 정확성(시뮬레이션)**: 실험 3개 × 실험당 Control 공유 비교 2–4개의 귀무가설 DE를
  시뮬레이션(유전자 10,000개 × 반복 200회)한다. α=0.05에서 1종 오류를 측정한다.
  - 기준: 실험 단위 결합(대표 비교, 실험 내 Simes) 모두 0.04–0.06이다.
  - 같은 시뮬레이션에서 모든 비교를 독립으로 결합한 방식(현재 방식)이 이 범위를 벗어남을 함께
    기록한다. 실험 단위가 필요하다는 근거다.
- **검정력 확인**: 같은 시뮬레이션에 실험 간 일관 신호 유전자 200개를 넣어 대부분(≥ 80%)이
  회수되는지 확인한다.
- **같은 실험만 입력**: 결합 p 컬럼이 나오지 않고 안내 notice가 나온다.
- **방향성**: A up / B down 유전자가 기본 지표에서 유의하지 않고, Fisher 보조 지표에서만
  유의함을 단위 테스트로 고정한다.
- **GO 편향**: 실제 DB의 `3H vs CONTROL`(잘린 목록)을 포함/제외했을 때 결과 차이와 경고를 확인한다.
- **실데이터 sanity**: 현재 DB의 실험 3개(mouse 2, human 1)로 실험 간 meta를 돌려 결과를
  연구자가 검토한다. 같은 실험의 비교들을 독립으로 결합했을 때와 유의 유전자 수를 비교해 기록한다.
- 기존 컬럼은 값이 바뀌지 않는다(P0 golden). 기본값 변경은 릴리스 노트와 F1 도움말 11장에 적는다.

**결과 (구현 2026-12-11)**
- 사용자 결정: 유의 판정 기본값 = **방향성 Stouffer FDR**(`meta_fdr_stouffer`), 같은 실험의 여러 비교 =
  **대표 비교 1개**(대화상자에서 실험별로 선택, 기본은 처음 고른 것). 실험 내 Simes 결합은 구현하지 않음
  (대표 비교만으로 실험 단위 유효성이 확보되고 해석이 단순; 필요해지면 추가).
- 실험 단위 결합: 기록된 `experiment_id`로만 묶는다(`experiment_units`). 이름 추정은 경고만 하고 숫자를
  바꾸지 않는다. 모두 한 실험이면 결합 p 없이 안내(`Only One Experiment`). 대표가 아닌 비교는 표에 남는다.
- 새 컬럼: `meta_fdr_stouffer`, `meta_n_experiments`, `meta_fdr_re`, `meta_loo_max_delta`,
  `meta_loo_dataset`(실험 3개 이상). 기존 컬럼은 값이 그대로다(P0 golden 통과; golden 비교는 P4 컬럼 추가만 허용).
- 최소 k: 결과를 자르지 않고, 실험 2개면 "preliminary, 3개 이상 권장" 안내(대화상자 + notice).
- GO 선택 편향: `go_list_completeness`가 significant_only/partial인 목록은 term meta 결합에서 기본 제외하고
  경고(원본 DE로 enrichment 재실행 안내), `include_truncated`로 포함. Compare(병합)에는 적용하지 않음.
  분리 이전 프로젝트의 GO Term 시트는 내용이 바뀌지 않도록 포함 설정으로 복원.
- 기본값 전환: Meta Volcano, meta-signature enrichment(`deg_input`), CLI/MCP `meta_counts.significant`, figure
  bundle이 `meta_fdr_stouffer`를 우선 쓰고, 그 컬럼이 없는 예전 표는 Fisher로 폴백.
- 성능: 유전자 × 실험 행렬로 벡터화(`combine_pvalues_matrix`, `random_effects_matrix`,
  `leave_one_out_matrix`)하고 표 조립을 dict 조회로 바꿈. 실제 DB DE 13개: 약 25초 → 0.4초.
- 검증:
  - 기준 구현 대조: Fisher/Stouffer = `scipy.stats.combine_pvalues`(상대오차 < 1e-8), RE =
    `statsmodels combine_effects(method_re="dl")`. 단 statsmodels는 음수 τ²를 0으로 자르지 않으므로 그 경우는
    fixed-effect 추정치와 대조(DerSimonian-Laird 표준 정의).
  - 시뮬레이션(실험 3개 × 비교 2/3/4개, 공유 Control 상관 0.5, 유전자 10,000 × 200회): α=0.05 1종 오류
    — 실험 단위 Stouffer 0.0500, Fisher 0.0499; 모든 비교를 독립으로 결합하면 Stouffer 0.177, Fisher 0.085.
    일관 신호 200개(비교당 z +3) 회수율 97.1%(최소 92.5%), Stouffer FDR ≤ 0.05.
  - 방향성(A up / B down → Stouffer 비유의, Fisher만 유의), 단일 실험(결합 p 없음), 대표 변경 시 결과 변화,
    잘린 GO 제외/포함, MCP·CLI 파라미터, 대화상자. 전체 테스트 통과, `mkdocs build --strict` 통과.
- 실데이터(읽기 전용, cross-species): 실험별 1개씩 3개(mouse Ctrl 프로젝트 / human / mouse Control)
  → 유전자 1,779개 중 Stouffer FDR 977, Fisher 1,268, RE 120. Stouffer 유의 중 601개는 실험 간 부호가
  하나라도 다름(두 실험이 강하게 같은 방향이면 유의) — 표의 `meta_direction`과 실험별 컬럼으로 확인 필요.
  RE 유의가 크게 적은 것은 종 간 이질성(I²) 때문. 13개 전체를 넣으면 기록된 실험(5개 비교)은 1개로
  계산되고, ID가 없는 human·mouse Control 묶음에는 Possible Shared Control 경고가 뜬다.
- GUI 확인(사용자): 대표 비교 선택이 결과에 반영됨, 같은 실험만 고르면 결합 p 컬럼 없음, Meta Volcano 기본값
  Stouffer FDR. 같은 실험만 고른 결과는 Compare 표와 내용이 같으므로(실제 DB로 확인) 시트 이름도
  `Comparison: Statistics (…, one experiment)`로 연다 — `Meta-analysis:` 이름이면 meta 컬럼이 필요한 도구
  (Meta Volcano)가 빈 결과를 낸다. GO에서 쓸 수 있는 목록이 2개 미만으로 남을 때도 같다.
- 남은 일: 연구자 결과 검토, 다음 릴리스 노트에 기본값 변경 명시.

## P5. 결과 연결

**목표.** 실험 안 분석(time-series / module)과 실험 간 분석(meta)의 결과를 seqviewer 안에서
같은 유전자 축으로 이어, 조회·교집합·enrichment·시각화를 한 번에 할 수 있게 한다.

**작업**
1. **meta 결과를 데이터셋으로.** `MetaResult.to_dataset()`을 GUI·CLI·MCP에서 실제 데이터셋으로
   등록한다(새 유형 `meta_result` 또는 메타데이터 표시). DB에 저장할 때 recipe(파라미터, 사용한 실험과
   대표 비교, 버전)를 함께 저장해 다시 계산할 수 있게 한다. 비교 패널·필터·Venn/UpSet에서 고를 수 있다.
2. **module 단위 기능.** `multi_group` 데이터셋에서 module(`cluster_id`/`module`) 컬럼을 자동 인식한다.
   - module 목록(크기, 대표 패턴), module별 유전자 집합을 만든다.
   - module별 enrichment를 지원한다(기존 엔진, 배경 = 그 데이터셋의 전체 유전자).
   - time-series 결과는 padj 필터를 통과한 유전자 집합을 enrichment 입력으로 쓸 수 있다.
3. **결과 연결 표(linked layer).** `LinkService.link(gene_universe, layers)`가 유전자 × layer 표를 만든다.
   - 열: meta(방향, 효과크기, FDR, k), 실험별 time-series padj, 실험별 module 소속, 필요하면 DE log2FC.
   - 유전자 ID는 symbol 기준으로 맞추고, 종이 다르면 ortholog로 맞춘다(P1 로직 재사용).
   - 조건식 필터를 둔다(예: `meta.direction == down AND meta.fdr < 0.05 AND moduleA == "3"`).
   - 결과 집합은 enrichment, heatmap, 내보내기로 바로 이어진다.
4. **노출.** GUI는 Compare 메뉴의 "Link results" 창, CLI는 `meta link`, MCP는 `link_results`
   tool(+ `result_handle`)로 연다. F1 도움말에 "실험 안 결과와 실험 간 결과를 함께 보기" 절을 추가한다.

**검증**
- **값 일치:** 연결 표의 값이 각 결과(meta 탭, `multi_group` 데이터셋)를 직접 열어 찾은 값과 같다.
  임의 유전자 50개로 확인한다.
- **교집합 정답:** 합성 데이터(meta up 유전자 집합, module A 집합, time-series 유의 집합을 미리 정함)에서
  조건식 필터 결과가 정답 집합과 정확히 같다.
- **ortholog:** mouse module + human 포함 meta에서 연결이 ortholog 표와 일치하고, 매핑 안 된 유전자 수를 보고한다.
- **재현:** DB에 저장한 meta 결과를 recipe로 다시 계산하면 저장된 표와 같다.
- **module enrichment:** 합성 module에 심은 GO term이 그 module에서만 상위로 나온다. 실데이터 module 1개는
  연구자가 검토한다.
- **세 경로 동일성:** GUI·CLI·MCP가 같은 연결 표를 낸다. 정책 테스트(`schema_only`면 개수만)도 통과한다.

### P5 진행 (2026-12-11)

사용자 결정: PR을 나눈다 — **P5a = 결과 연결 표 먼저**, P5b = meta 결과 DB 저장(recipe) + module별 enrichment.
실제 module/time-series 결과는 사용자가 파이프라인 산출물을 DB에 넣어 검증한다(현재 DB의 multi_group 3개는 LRT 결과뿐).

**P5a 구현**
- `services/link_service.py`(Qt 없음): `make_layer`(meta / within / de 정규화), `LinkService.link`, `evaluate_condition`
  (AST 화이트리스트: 비교·and/or/not·in·is None만, 함수 호출·연산 거부), `summary_payload`.
  - 필드: meta `fdr`(Stouffer, 예전 표는 Fisher)·`effect`(RE pooled, 없으면 평균)·`dir`·`concordant`·`k`;
    within `padj`·`module`(`cluster_id` 등, 텍스트); de `log2fc`·`padj`·`dir`.
  - 유전자 키: 모든 layer가 gene_id를 공유하면 gene_id(Ensembl 버전 접미사 무시), 아니면 symbol. 종이 섞이면
    비인간 layer를 human ortholog로 먼저 맞춘다(매핑 안 된 수 보고). 중복은 첫 행 + 안내.
  - 결측과의 비교는 거짓(어떤 결과에 없는 유전자는 그 결과 조건을 통과하지 않음), `is None`으로 찾음.
- GUI: Analysis → 🔗 Link Results — 열린 *Meta-analysis: Genes* 시트 + Multi-Group/DE/저장된 meta 표, 라벨 편집,
  조건식 + "Insert column…", Check(개수 미리보기) → *Linked: …* 시트. 프로젝트 저장 시 recipe로 재생성.
  Linked 시트에서 GO/KEGG Enrichment를 열면 Paste 탭에 유전자가 채워진다.
- CLI `meta link [label=]file … --db-id [label=]id --where …`, MCP `link_results`(+ `result_handle`; 이름은
  aggregate, 행은 preview). Multi-Group 로더는 `module`/`module_id` 컬럼도 샘플에서 뺀다.
- 덤으로 고친 기존 버그: Enrichment 대화상자의 "Meta-analysis: Genes" 소스가 실제 표 모델(`dataframe()`이
  메서드)에서 시트를 못 읽어 항상 "not a Meta-analysis sheet"를 띄우던 문제.

**P5a 검증 결과**
- 교집합 정답: 미리 정한 meta down / module 3 / time-series 유의 집합의 교집합과 조건식 결과가 정확히 같다
  (연산자별 5가지 + 결측·`is None`·`common_only`).
- 값 일치: 임의 50 유전자에서 연결 표 값 = meta 표·DE 표를 직접 찾은 값. 실제 DB(meta 13 DE + LRT 1개)에서도
  LRT padj 50개 일치.
- ortholog: mouse module + human meta에서 gene_id로 연결, 매핑 안 된 1개 보고.
- 세 경로 동일: 서비스·CLI·MCP 표가 같다(합성), 실제 DB에서 서비스와 CLI 모두 446 / 59,463.
- 성능: 실제 DB 3-layer(≈ 6만 유전자) 연결 0.14초 (처음 구현 5.7초 → `bfill(axis=1)` 제거).
- 정책: schema_only = 개수만, 이름은 aggregate, 표는 preview; 잘못된 조건식은 사용 가능한 컬럼을 알려 준다.
- 실제 파이프라인 산출물 2개(공개 데이터: macaque co-expression module 5,027 유전자·56 module, mouse maSigPro
  time-series 879 유전자·6 cluster)로 확인하며 고친 것:
  - Multi-Group 로더가 `r_squared`를 샘플로 세던 문제(29 → 30 샘플, 가짜 `r_squared` 그룹) — `module_id`도
    master에서는 샘플로 셌음(이번에 제외).
  - 두 산출물 모두 **선택된 유전자만** 담는다(module은 padj ≤ 0.05, maSigPro는 R² ≥ 0.6, padj 없이 `p_value`).
    → within 필드에 `pvalue`·`r2`·`found` 추가(`ts.found` = 그 결과에 있음).
  - 유전자 키: 선택 목록은 다른 결과와 겹침이 작아(879 중 25%) 겹침 기준이 symbol로 잘못 떨어졌다 → Ensembl ID
    형식이면 gene_id로 맞춤.
  - 사람+mouse가 섞인 meta 표를 ortholog로 맞출 때 이미 사람인 행을 버리던 문제 → 유지.
  - 결과: mouse meta(DE 9개) 감소·유의 ∧ time-series에 있음 = 41 유전자, gene_id 연결 0.04초; 세 종 연결
    (meta·mouse time-series·macaque module) 0.17초.
- 사내 실험 산출물 2개(human co-expression module 1,973 유전자·4 module, mouse maSigPro time-series 234 유전자·6
  cluster; 각 실험의 LRT 결과가 DB에 있음)로 재확인: 코드 수정 없이 동작. 샘플 그룹 자동 인식(이름에 시점 포함),
  module 파일 padj = 같은 실험 LRT padj(1,973/1,973), time-series 유전자 226/234가 LRT padj < 0.05.
  DB 전체 meta(DE 13개 → 9 실험, cross-species) × time-series × module 연결 0.2초. time-series cluster와 meta
  방향이 맞물림(cluster 1: meta up 14/15, cluster 2: meta down 23/28) — P5가 의도한 "실험 안 패턴 × 실험 간
  일관성" 질문에 답이 나온다. 단 meta에 그 실험 자체도 대표 비교 1개로 들어 있으므로 독립 재현을 보려면 그
  실험을 빼고 meta를 돌려야 한다(도움말에 안내 필요 여부 검토).
  module 파일이 13개 중 8개 샘플(D3·48h 없음)인 것은 의도된 것(사용자 확인): 하루 안의 acute 시점만으로
  module을 나눴고, 유전자 선택 padj는 전체 시점 LRT 값이다. 이처럼 within 결과는 실험 일부 샘플로 만들어질 수
  있으므로 연결 표의 module은 "그 분석의 샘플 범위 안에서의 패턴"으로 읽어야 한다.
- 산출물 쪽 확인 필요(파이프라인): 샘플 컬럼이 GSM/SRR 번호뿐이라 그룹(시점·조건)을 알 수 없다 — Multi-Group
  heatmap이 한 그룹으로 본다. macaque 파일은 gene_id가 symbol(+ RefSeq 번호)이라 종을 자동 인식 못 함 —
  DB에 넣을 때 organism을 macaque로 지정해야 ortholog 연결이 된다.
- 남은 일(P5b): meta 결과를 recipe와 함께 DB에 저장·재계산, module 목록·module별 enrichment(배경 = 그 데이터셋
  전체 유전자), 실제 module 결과로 연구자 검토.

**P5b 구현 (2026-12-11)**
- meta 결과 저장(`services/meta_recipe.py`, Qt 없음): 새 유형 `DatasetType.META_ANALYSIS` +
  `PreloadedDatasetMetadata.analysis_recipe`. recipe = level(gene/term)·파라미터·입력(DB id, 이름, 당시
  experiment_id, 유형)·대표 비교·safe_names·앱 버전·계산 일시. `recompute(recipe, load)`가 입력을 id로 다시 읽고
  이름·experiment_id를 기록값으로 되돌려 재실행(바뀐 experiment_id는 안내), `compare_tables`가 칸 단위 비교
  (숫자 rtol 1e-9, **atol 0** — 1e-30 대 1e-29 p-value를 같다고 보지 않음).
  - 예전 버전 호환: 디스크에는 `unknown` + `analysis_recipe.kind = meta_analysis`로 쓴다(예전 버전은 모르는
    dataset_type 하나 때문에 metadata.json 전체를 못 읽고, 그 상태에서 저장하면 DB를 덮어씀). recipe 사본을
    parquet schema metadata에도 넣어, 예전 버전이 metadata.json을 다시 쓰며 recipe를 지워도 복원한다. 이 버전이
    모르는 유형 문자열은 UNKNOWN으로 읽되 저장할 때 원래 문자열을 되돌린다.
  - Sig. Genes = Stouffer(없으면 RE, Fisher) FDR < 0.05 행 수. term 결과는 앱에서 GO 비교 표(`is_go_comparison`)로 연다.
  - GUI: meta 시트에서 Ctrl+I → recipe와 함께 저장(파일 입력이 있으면 재계산 불가 안내 후 확인). Database Browser
    우클릭 **Recompute from Recipe…**. CLI `meta genes|terms --save-db`, `meta recompute`(exit 0 같음/1 다름/2 불가).
    MCP는 DB 읽기만; `schema_only`에서 recipe의 입력 이름을 개수로 줄인다(열 이름은 schema라 그대로).
  - 덤으로 고친 버그: meta 시트에서 Ctrl+I가 직전 데이터셋을 저장하던 문제. Compare·Linked·Modules 시트에서는
    안내만 한다.
- module 기능(`services/module_service.py`, Qt 없음): `module_column`(P5a 공유), `module_gene_sets`(자연 순서,
  숫자 라벨 "1.0"→"1"), `module_summary`(크기·미할당 grey/0·패턴 = 샘플 그룹별 평균 z가 가장 높은/낮은 그룹·
  module 평균 프로파일을 가장 잘 따르는 유전자 3개·그룹별 평균 z·median padj; log2(x+1) 후 유전자별 z, VST/로그
  값은 그대로), `significant_genes`(padj, 없으면 p_value), `run_set_enrichment`(기존 `EnrichmentService.run_paste`를
  module마다, `module`·`gene_set = "Module N"` 표시, fold ≤ 1 고갈 term 제외·개수 기록, 5개 미만 module 건너뜀).
  - GUI: Enrichment 대화상자 4번째 탭 **Multi-Group: Modules**(Multi-Group 데이터셋에서 열면 이 탭으로 시작),
    module 표(체크, 미할당·작은 module은 해제), padj 통과 유전자 모드, 배경 = 데이터셋 전체 유전자(기본, 로컬 GO;
    KEGG 제외)/Common Options. **Open Module List as Sheet** → *Modules: …* 시트(프로젝트 저장 시 recipe
    `module_list`로 재생성). 결과는 *Module Enrichment: …* 하나 — Filter 패널 Gene Set 목록으로 module을 고른다.
  - CLI `modules`, `enrichment --mode modules|significant`(`--modules`, `--module-column`, `--sig-max`,
    `--engine-background`, `--db-id`). MCP `list_modules`(크기·패턴 aggregate, top genes preview),
    `run_enrichment_modules`.
  - 덤으로 고친 버그: GOATOOLS gene2go 읽기가 `prt`와 무관하게 stdout에 "HMS … READ:" 줄을 찍어
    `enrichment --engine local --json` 출력을 깨던 문제(로컬 GO가 도는 모든 CLI JSON 경로).

**P5b 검증 결과**
- 재현: 합성 DE 4개(같은 experiment_id 2개 + cross-species) gene meta, 합성 GO 3개 term meta를 DB에 저장 → recipe로
  재계산한 표 = 저장된 표(모든 칸, 최대 차이 0). experiment_id를 바꾼 뒤에도 기록값으로 같은 표 + 안내. 저장 표의
  셀 하나를 바꾸면 CLI가 exit 1과 다른 칸을 보고.
- 예전 버전 호환: metadata.json에 새 유형 문자열 없음; recipe를 지운 metadata.json에서도 parquet 사본으로 복원.
- module enrichment: 합성 Multi-Group(3 module × 40 + grey 8, 그룹별 패턴 심음)에서 module 패턴(high_in)이 심은
  그룹과 일치. 합성 gene2go(로컬 GOATOOLS, 네트워크 없음)에서 module 2 유전자 25/40에 심은 GO term이 module 2의
  1위(FDR < 0.01)이고 다른 module에는 유의하게 나오지 않음(고갈 term은 제외). GUI·CLI·MCP 같은 경로.
- 남은 일: 실데이터 module 1개 연구자 검토(GUI에서 Multi-Group 탭으로 실행), 필요하면 module × term 비교 점도표.

**P5b 보완 — 입력 파일 기록 (2026-12-12, 릴리스 전 점검)**
- 점검 결과: 같은 데이터를 다시 가져오면 새 dataset_id(Ctrl+I는 uuid4) 또는 중복 건너뜀(Import Folder)이라,
  Recompute는 "입력을 다시 가져온 뒤"를 확인하지 못한다(도움말 3.14 문구가 사실과 달랐음). 또 결과가 다를 때
  입력이 바뀐 것인지 계산이 바뀐 것인지 구분할 정보가 없었다.
- recipe 입력마다 DB 파일의 행 수(`n_rows`)와 SHA-256(`file_sha256`)을 계산 시점에 기록
  (`DatabaseManager.input_fingerprint`). recipe_version은 1 그대로(새 칸은 선택, 없으면 `unrecorded`).
- `input_changes(recipe, fingerprint)` → 입력별 same/changed/missing/unrecorded, `difference_cause` →
  inputs/calculation/unknown. GUI·CLI 메시지가 원인을 말하고, CLI `--json`에 `cause`·`input_changes`.
- 같은 내용을 다른 바이트로 다시 쓴 파일은 changed로 보이지만, 표가 같으면 Identical + "파일은 바뀌었지만 결과는
  같음" 안내.
- 도움말 6장·FAQ 24.10 정정: `enrichment_recipe`는 앱이 열려 있는 동안과 CLI JSON에만 있고, DB·프로젝트
  저장 시 남지 않는다.
- 메시지: "Different." 바로 뒤에 원인, 그 다음 다른 칸 목록(열 8개까지 + "and N more"; CLI JSON은 전부).
- 실데이터 점검(실제 DB의 사본, 원본은 체크섬으로 변경 없음 확인):
  - CLI 저장 → 새 프로세스에서 재계산: mouse DE 9개(그중 5개가 한 실험) gene meta 1835행, cross-species DE 8개
    2544행, mouse GO 4개 term meta 500 term — 모두 Identical(최대 차이 0), 입력 전부 same.
  - GUI 경로(Database에서 열기 → meta 시트 → Ctrl+I → Database Browser Recompute): gene·term 모두 Identical,
    입력 9/9 파일 기록. 같은 입력·설정의 GUI 표 = CLI 표.
  - 사본에서 입력 파일 하나를 바꾸면(log2FC 부호 반전, 100행 삭제) 그 입력과 행 수(30642 → 30542)를 원인으로 보고.

## P6. 유전자 중심 조회 (Gene atlas)

**목표.** "Gene X는 우리 DB 전체에서 어떻게 움직이나"에 한 번에 답한다.

**작업**
- `MetaAnalysisService.gene_atlas(genes, *, dataset_filter=…)`: DB의 DE(그리고 선택적으로 ATAC,
  Expression Summary) 데이터셋에서 유전자별 log2FC, SE, padj, 메타데이터를 long 표로 모은다.
  종이 다르면 ortholog로 맞춘다. 결과는 `experiment_id`로 묶인다.
- 같은 실험의 time-series / module(`multi_group`) 결과에서 그 유전자의 소속(유의 여부, padj,
  `cluster_id`/module)을 함께 보인다. "실험 안에서 어떻게 움직이나"는 이 값이 답한다.
  값은 P5 결과 연결 표에서 가져온다(유전자 하나 기준으로 본 연결 표).
- 시각화: forest plot(실험별로 묶은 비교별 log2FC ± 95% CI + 실험 단위 RE pooled), 여러 유전자는
  비교 × 유전자 heatmap(실험 경계 표시).
- GUI: 유전자 검색 → Gene atlas 창. MCP: `gene_atlas` tool(`allow_database` 필요). CLI: `meta gene-atlas`.
- DB 전체를 매번 로드하지 않도록 유전자 → 데이터셋 인덱스를 캐시한다(DB 변경 시 갱신).
- (2026-12-11 사용자 질문에서) **Expression Summary 교차 조회**: 여러 단일세포 atlas에서 한 유전자의 세포 타입별
  발현을 모아 보거나, 한 세포 타입의 결과를 여러 atlas에서 모아 본다. 지금은 Expression Summary 창·CLI·MCP가
  데이터셋 하나만 받는다. 필요한 것: 세포 타입 이름 대응(연구마다 이름·해상도가 다름; 대응표 또는 Cell
  Ontology), 데이터셋 간 절댓값 대신 데이터셋 안 순위/z-score + `pct_expressing` 표시, 종이 다르면 ortholog.
  두 번째 Expression Summary 데이터셋이 DB에 들어오면 진행.

**검증**
- 정확성: 임의 유전자 20개에 대해 atlas 값이 각 데이터셋을 직접 열어 찾은 값과 일치한다.
- forest plot의 pooled 값이 P4 실험 단위 RE 결과와 같다.
- time-series / module 소속이 해당 `multi_group` 데이터셋을 직접 열어 찾은 값과 일치한다.
- 성능: 현재 DB(DE 13개, 총 ~40만 행)에서 인덱스 생성 후 유전자 10개 조회 < 1초, 첫 인덱스 생성 시간 기록.
- 정책: `allow_database=false`면 거부, `schema_only`면 데이터셋 수·유의 횟수 요약만.
- E2E: agent에게 "Trp53과 Cdkn1a가 우리 데이터에서 어떻게 움직이는지 보여줘"를 요청해 forest plot
  미리보기를 보고 설명하는지 확인.

## P7. Pathway 수준 meta

**목표.** "여러 조건에서 일관되게 움직이는 pathway"를 찾고 한눈에 본다.

**작업**
- 두 경로를 명확히 구분해 제공한다.
  - **Late aggregation**: 데이터셋별 GO/KEGG 결과의 term p 결합(P4 규칙 적용: 잘린 목록 제외,
    방향은 up/down 분리 결과 또는 NES 부호).
  - **Early aggregation**: 유전자 meta-signature → 한 번의 enrichment(`run_enrichment_meta`, 이미 있음).
- 실험 × pathway 일관성 행렬: 각 칸은 방향 있는 점수(예: sign × −log10 FDR), 행 요약은
  일관성 점수(유의 실험 비율, 방향 일치 비율). 정렬·클러스터 heatmap. 결합은 P4 실험 단위 규칙을 따른다.
- 중복 term 축약(GO 상하위·유전자 겹침이 큰 term 묶기, Jaccard 기준)으로 상위 목록을 읽기 쉽게 한다.
- MCP `meta_pathways` tool + `result_handle`, `plot`에 `pathway_consistency_heatmap`.

**검증**
- 합성 데이터: 3개 실험 중 2개에만 심은 pathway 신호가 일관성 행렬과 late/early 두 경로에서
  모두 상위로 나오고, 신호 없는 pathway는 상위 5%에 들지 않는다.
- late와 early 결과의 상위 term 순위 상관을 실데이터에서 보고한다(정답 기준이 아니라 일관성 확인용).
- 잘린 GO 목록이 섞였을 때 경고와 제외가 작동한다.
- 축약 후에도 대표 term이 원래 상위 term의 유전자 대부분(≥ 80%)을 덮는다.

## P8. 메타데이터 기반 그룹 비교

**목표.** "mouse vs human", "모델 A vs 모델 B", "조직별"처럼 **실험 그룹** 간 비교.
같은 실험 안의 조건 비교(예: 같은 Control의 Acute vs Chronic, 6h vs 24h)는 대상이 아니다.
이는 파이프라인의 time-series / module 분석이 담당한다(§2.5).

**작업**
- 실험 선택을 메타데이터 조건으로: `organism=mouse AND tissue=hypothalamus` 같은 필터를 GUI,
  CLI, MCP가 공유한다.
- 그룹별 meta → 그룹 간 비교: 공통(양쪽 유의·같은 방향), 그룹 특이, 방향 반대 유전자/pathway.
  그룹 간 차이는 meta-regression(그룹을 공변량으로 둔 RE)으로 검정한다.
- MCP `meta_compare_groups(filter_a, filter_b)`.

**검증**
- 메타데이터 필터 결과가 수작업 선택과 같다(대표 조건 10개).
- meta-regression 결과를 `statsmodels` WLS 기반 기준 구현과 대조한다.
- 합성 데이터: 그룹 A에만 심은 신호가 "A 특이"로, 양쪽 반대 방향 신호가 "반대"로 분류된다.
- 각 그룹에 실험이 2개 이상일 때만 meta-regression을 실행하고, 아니면 서술 비교만 내는지 확인한다.
- 실데이터: mouse 실험들 vs human 실험으로 실행해 결과를 연구자가 검토한다(사용자 검증 항목).

---

## 보류: 단일세포 DE의 meta 분석 (2026-12-11, 사용자 결정으로 보류)

현재 앱의 단일세포 데이터(Expression Summary / Distribution, Composition)는 참조용 요약이라 meta 대상이
아니다. 단일세포 **DE**를 DE 데이터셋으로 넣으면, pseudobulk DE(샘플 단위 DESeq2/edgeR, 예: muscat)는 bulk와
똑같이 맞다. 그 밖에는 다음 빈틈이 있다(재개 시 출발점).

1. **형식 인식**: Seurat `FindMarkers` 출력(`avg_log2FC`, `p_val`, `p_val_adj`, `pct.1`, `pct.2`)이 DE로 인식되지
   않고 Multi-Group으로 판정되며 gene_id가 행 번호로 채워진다(시험 파일로 확인). scanpy
   `rank_genes_groups` 출력도 확인 필요.
2. **세포 단위 검정**: 세포를 반복으로 취급한 p(0 또는 1e-300 수준)는 pseudoreplication이라 결합에 쓰면 안
   된다. SE가 없어 RE도 불가. 판별(`pct.1`/`pct.2`, SE 없음, p=0) 후 meta에서 기본 제외 + 경고.
3. **세포 타입 단위**: 한 연구의 세포 타입별 DE는 같은 개체를 공유하므로 Experiment ID가 같다. 지금의
   "실험당 대표 1개"는 세포 타입 하나를 고르게 되어 의미가 틀어진다. 실험 단위를 "실험 × 세포 타입"으로
   세고, 선택한 데이터셋의 `cell_type`이 섞이면 경고(또는 세포 타입별로 따로 meta).
4. (선택) 표본 수 가중 Stouffer — 단일세포 연구 간 표본 수 차이가 크다(bulk에도 해당).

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
| 실험 소속(`experiment_id`)이 없는 기존·외부 데이터 | P3 자동 제안(같은 organism + Control 라벨) + 사용자 확인; 모르면 "같은 실험일 수 있음" 경고 |
| 독립 실험 수가 적음(현재 DB k=3) | 결과에 k를 항상 표시; 실험이 늘어날수록 가치가 커지는 기능임을 도움말에 적음 |
| 기본 지표 변경으로 기존 결과와 달라짐 | 기존 컬럼 유지, 새 컬럼 추가, 릴리스 노트에 비교 예시 |
| 실험 수가 적어(k=2–3) RE 추정이 불안정 | k 표시, k<3 경고, τ² 추정 실패 시 fixed-effect로 표시 |
| agent가 meta 결과를 과대 해석 | tool 응답에 실험 수 k, I², 같은 실험 경고를 항상 포함; 도움말에 해석 가이드 |

## 7. 비목표

- 원시 count 재분석(ComBat-seq 등 batch 보정 후 재-DE) — 이 프로그램은 결과(DE 통계)만 다룬다.
- 같은 실험 안의 비교 결합(시점·조건 간) — 파이프라인의 time-series / module 분석이 담당한다(§2.5).
  seqviewer는 그 결과를 보관·표시하고 gene atlas에서 연결한다.
- 외부 공개 데이터(GEO 등) 자동 수집 — 사용자가 가져온 데이터만 대상.
- 단일 데이터셋 시각화·필터 기능의 새 확장.
