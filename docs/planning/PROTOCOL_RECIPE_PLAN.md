# 분석 프로토콜 계획 (CLI 우선)

> 상태: 설계 초안 (2026-12-12). **구현은 보류** — 실제로 반복할 절차가 생기면 그 절차로 P1 범위를
> 정해 착수한다(사용자 결정, 2026-12-12; 착수 조건 §10.1). 결정이 필요한 항목은 §10.
> 관련: [META_ANALYSIS_ROADMAP.md](META_ANALYSIS_ROADMAP.md) (P5b recipe),
> [MCP_AGENT_INTEGRATION_PLAN.md](MCP_AGENT_INTEGRATION_PLAN.md), 도움말 19장 (CLI)

확정된 여러 단계 분석 절차(선택 → 필터 → enrichment → meta → link → 내보내기)를 파일 하나에
적어 두고, 다른 프로젝트·실험에 같은 절차를 다시 적용하는 기능. 실행할 때마다 무엇을 넣어 무엇이
나왔는지 기록을 남겨, 나중에 같은 결과가 나오는지 확인할 수 있게 한다.

---

## 0. 배경 — 2026-10 CLI 논의 (문서 없이 진행됨)

2026-10-11의 CLI 작업은 대화에서 정한 계획으로 진행됐고, 계획 문서는 남기지 않았다
(`cb9622d` 커밋 메시지: "plan discussed in conversation, not yet written to docs/planning/").
커밋 메시지에서 복원한 내용:

| 단계 | 내용 | 결과 |
|---|---|---|
| Phase 0 | GUI 없이 돌릴 수 있는지 확인 — 필터 로직은 이미 Qt 없이 재사용 가능, 파일 유형 판별만 GUI와 엉켜 있음 | `utils/dataset_detection.py` 추출 |
| Phase 1 | `load` / `filter` / `export` — GUI와 같은 불러오기·필터 코드 | `cb9622d` |
| Phase 2 | YAML recipe(입력 + 필터 + 출력) — `run` | `ff7cfa5` |
| Phase 3 | 같은 recipe를 여러 파일에 — `batch`(파일별 실패는 기록하고 계속, manifest) | `ff7cfa5` |

그때 정한 원칙(`ff7cfa5`): **탐색적 분석은 GUI에서 한다. recipe는 절차가 확정된 뒤 쓰는 것이고,
`run`으로 재현(논문 Methods에서 인용할 수 있는 기록)하거나 `batch`로 데이터셋 모음 전체에
적용한다.** 이 계획도 이 원칙을 그대로 이어 간다.

그 뒤로 여러 단계를 엮는 데 필요한 조각이 생겼다.

- 서비스 계층(`9a152d6`): GUI·CLI·MCP가 같은 `services/*` 코드를 쓴다.
- DB 접근, enrichment의 dataset/paste/meta/modules 입력(`322d177`), meta 분석 P0–P5b,
  Link Results, module 목록.
- 결과별 제작 기록(P5b): 입력 ID + 파일 체크섬, 다시 계산해 비교(`meta recompute`).

`run`/`batch`는 아직 **한 단계(불러오기 → 필터 → 내보내기)**만 다룬다. 여러 단계를 엮는
것이 이 계획의 범위다.

## 1. 용어 — "recipe"가 이미 여러 뜻으로 쓰인다

| 지금 있는 것 | 성격 | 위치 |
|---|---|---|
| `analysis_recipe` (meta 저장 결과) | 결과의 **제작 기록**: 입력·설정·버전, 다시 계산해 비교 | DB |
| `enrichment_recipe`, `link_recipe`, `integration_recipe` | 결과의 제작 기록(재실행 없음) | 실행 중 메타데이터 |
| 프로젝트 파일의 시트 replay 설정 | 프로젝트를 열 때 시트를 다시 만드는 설정 | `.cmgproj` |
| CLI `run`/`batch` recipe | 사람이 쓰는 **절차 파일**, 한 단계 | YAML |

새 기능은 사람이 쓰는 절차 파일이고 여러 단계라서, 혼동을 피하려고 **프로토콜(protocol)**이라고
부른다(이름은 §10 Q1에서 확정). "recipe"는 결과별 제작 기록의 뜻으로 남긴다. 기존 `run`/`batch`
recipe는 그대로 두고, 문서에서는 "한 단계짜리 프로토콜"로 설명한다.

## 2. 목표와 비목표

**목표**
- 여러 단계 분석 절차를 YAML 파일 하나로 적는다. 연구자가 읽고 고칠 수 있어야 한다.
- 같은 파일을 다른 프로젝트·실험·유전자 목록에 적용한다(`params`, §4.2).
- 실행마다 **run 기록**(`run.json`)을 남긴다: 입력 ID와 파일 체크섬, 실제로 쓰인 설정, 앱·라이브러리·
  주석(annotation) 버전, 단계별 결과와 경고. 이 기록으로 다시 실행해 결과가 같은지 확인한다(§6).
- 각 단계는 GUI·CLI·MCP와 **같은 서비스 코드**를 부른다. 같은 입력·설정이면 결과 표가 같아야 한다.

**비목표 (v1)**
- 탐색적 분석을 대신하는 것 — 그것은 GUI의 몫(§0 원칙).
- 조건 분기·반복·임의 코드 같은 프로그래밍 언어 기능. 선언형으로만 쓴다. 더 복잡한 흐름은 셸
  스크립트에서 프로토콜 여러 개를 순서대로 부른다.
- 스케줄링, 새 데이터 도착 감시, 원격·분산 실행.
- 단일세포 DE의 meta 분석(로드맵에서 보류한 결정과 같음).

## 3. 왜 CLI 먼저인가

1. **원래 원칙과 맞는다.** 확정된 절차를 재현·반복하는 일은 CLI의 역할로 정했다(§0).
2. **얇게 만들 수 있다.** 단계마다 부를 서비스와 CLI 명령이 이미 있다. 러너는 파일을 읽고,
   검증하고, 서비스를 순서대로 부르고, 기록을 남기는 일만 한다.
3. **테스트가 쉽다.** Qt 없이 돌고, 각 단계 결과를 기존 CLI 단일 명령 결과와 칸 단위로 비교할 수
   있다(§9).
4. **서버에서 돈다.** 파이프라인 서버에서 납품 직후 실행할 수 있다. manifest 사전 기입 요청
   (2026-12-12)으로 `project_name`·`experiment_id`가 채워지면, 프로젝트 단위로 입력을 고르는 것이
   믿을 만해진다.
5. **GUI는 그다음에 붙인다.** GUI의 "프로토콜 실행"은 같은 러너를 worker에서 부르면 되고, "지금
   한 작업을 프로토콜로 저장"은 프로젝트 파일에 이미 있는 시트 replay 설정에서 만들 수 있다(§7).

## 4. 파일 형식 (초안)

### 4.1 예시 A — 데이터셋마다 같은 표준 보고서 (데이터셋별 반복)

```yaml
protocol: 1
name: de-standard-report
description: DE 결과마다 유의 유전자 필터 → GO/KEGG enrichment → 엑셀로 내보내기

params:
  project: {type: str, required: true}
  padj: {type: float, default: 0.05}
  lfc: {type: float, default: 1.0}

inputs:
  de:
    select: {project: "${project}", type: differential_expression}

steps:
  - id: sig
    use: filter
    from: de                      # 데이터셋마다 실행
    with: {mode: statistical, adj_pvalue_max: "${padj}", log2fc_min: "${lfc}"}

  - id: enr
    use: enrichment
    from: de                      # 데이터셋마다; 유의 기준은 enrichment 자체 인자로
    with: {fdr_max: "${padj}", fc_min: "${lfc}", libraries: [BP, KEGG], engine: local}

outputs:
  - {from: sig, file: "{dataset}/significant.xlsx"}
  - {from: enr, file: "{dataset}/enrichment.xlsx"}
```

실행: `cmg-seqviewer-cli protocol run de-standard-report.yaml --set project=2026-abc-mouse-rna`

### 4.2 예시 B — 시간 경과 핵심 유전자 (여러 데이터셋을 결합)

```yaml
protocol: 1
name: time-course-core-genes
description: 실험 간 meta 분석 → time-series·module과 연결 → 연결된 유전자로 enrichment

params:
  project: {type: str, required: true}
  genes_of_interest: {type: genes, default: []}    # 비워 두면 전체

inputs:
  de:
    select: {project: "${project}", type: differential_expression}
  ts:
    select: {project: "${project}", type: multi_group}
    expect: 1                      # 정확히 1개가 아니면 실행 전에 멈춘다

steps:
  - id: meta
    use: meta_genes
    from: de                       # 전체를 한 번에 결합
    with: {log2fc_min: 1.0, adj_pvalue_max: 0.05}

  - id: linked
    use: link
    from: {meta: meta, ts: ts}     # 이름 = Link 조건식의 label
    with:
      where: 'meta.fdr < 0.05 and ts.padj < 0.05'
      genes: "${genes_of_interest}"

  - id: enr
    use: enrichment
    from: linked                   # Link에서 선택된 유전자
    with: {libraries: [BP], engine: local}

outputs:
  - {from: meta, file: meta_genes.xlsx}
  - {from: linked, file: linked_genes.xlsx}
  - {from: enr, file: linked_enrichment.xlsx}
  - {from: meta, save_db: "core genes ${project}"}  # 명시했을 때만 DB에 저장 (recipe 포함)
```

### 4.3 규칙

- **모르는 키는 바로 오류**(G14 "조용한 fallback 금지", 기존 `Recipe.load`와 같은 원칙). 오탈자로
  설정이 빠진 채 실행되는 것을 막는다.
- **`with:`의 키는 그 서비스의 인자 이름과 1:1**(기존 recipe의 `filter:` ↔ `FilterCriteria`와 같은
  방식). 새 이름을 만들지 않으므로 도움말 19장의 CLI 옵션 설명이 그대로 통한다.
- **치환은 `${param}`만 지원.** 식 계산이나 조건은 없다. 출력 경로의 `{dataset}`·`{step}`은 러너가
  채운다.
- **`from:`**은 입력 이름이나 앞 단계의 `id`. 순환 참조와 없는 이름은 검증할 때 오류로 처리한다.
- **반복과 결합은 단계 종류가 정한다**(아래 표). 사용자는 `for_each`를 따로 쓰지 않는다(v1).
- `params`의 type: `str`, `int`, `float`, `bool`, `genes`(목록 또는 `@파일경로`), `ids`.
- `protocol: 1`은 형식 버전이다. 이 앱보다 새 버전이면 실행하지 않는다(meta recipe의
  `recipe_version`과 같은 방식).

### 4.4 단계 종류

| `use:` | 동작 | 서비스 / 대응 CLI | 단계 |
|---|---|---|---|
| (inputs) `select` | DB 조회: project, experiment_id, type, organism, tags, alias 패턴 | `DatabaseService.list` (+ project/experiment 조건 추가 필요) / `datasets list` | P1 |
| (inputs) `ids`, `files` | ID 목록, 파일·glob | `DatabaseService.load`, `DatasetService.load` | P1 |
| `filter` | 데이터셋별 | `FilterService` / `filter` | P1 |
| `enrichment` | DE 데이터셋별(`run_dataset`), meta 결과(`run_meta`), link 결과의 선택 유전자(`run_paste`) | `EnrichmentService` / `enrichment` | P1 |
| `meta_genes`, `meta_terms` | 결합 | `MetaAnalysisService.gene_meta` / `term_meta` / `meta genes`, `meta terms` | P1 |
| `link` | 결합 (label = 조건식 이름) | `link_service.link_datasets` / `meta link` | P2 |
| `modules` | Multi-Group 데이터셋별 module 목록, module별 enrichment | `module_service` / `modules`, `enrichment --mode modules` | P2 |
| `compare` | 결합 (overlap) | `AnalysisService.compare_datasets` / `compare` | P2 |
| `plot` | 데이터셋별 그림 | `PlotService` / `plot` | 나중 |
| outputs `file` / `save_db` | 내보내기 / meta 결과를 recipe와 함께 DB에 저장 | `DatasetService.export` / `meta --save-db` | P1 / P2 |

## 5. 실행과 기록

### 5.1 명령

```bash
cmg-seqviewer-cli protocol validate p.yaml                    # 형식만 검사, 데이터 안 읽음
cmg-seqviewer-cli protocol plan p.yaml --set project=...       # 입력을 실제로 골라 보여 주고 멈춤
cmg-seqviewer-cli protocol run  p.yaml --set project=... --out-dir results/
cmg-seqviewer-cli protocol rerun results/<run>/run.json        # 같은 입력 ID로 다시 실행해 비교 (P3)
```

`plan`은 실행 전 점검이다. 실제로 고른 데이터셋 목록, 단계 순서, 출력 경로, 그리고 meta 대화상자와
같은 경고를 보여 준다: experiment_id 없음 / 공유 Control 의심, 생물종 섞임, significant-only GO 목록,
온라인 enrichment 엔진. **`run`도 먼저 같은 점검을 하고, 오류가 있으면 아무것도 계산하지 않는다.**

### 5.2 결과 폴더

```
results/time-course-core-genes/2026-12-12T1530_2026-abc-mouse-rna/
├── run.json                 # 실행 기록 (아래)
├── protocol.yaml            # 실행한 프로토콜 사본 (그대로)
├── meta_genes.xlsx
├── linked_genes.xlsx
└── linked_enrichment.xlsx
```

`run.json`에 남기는 것:
- 프로토콜 이름·형식 버전·파일 SHA-256, 실제로 쓰인 `params`(기본값 포함)
- 입력: 이름, dataset_id, 파일 행 수·SHA-256(`DatabaseManager.input_fingerprint`, P5b), 당시
  experiment_id·organism — **질의가 아니라 실제로 고른 목록**
- 단계마다: 상태, 걸린 시간, 행 수, 경고(Notice), 결과별 제작 기록(`meta_recipe`·`enrichment_recipe`
  등 기존 것을 그대로)
- 출력: 경로, 행 수, SHA-256
- 환경: 앱 버전, Python·pandas·SciPy·GOATOOLS 버전, GO/KEGG 주석 스냅샷 날짜

### 5.3 실패와 안전

- 검증 오류가 있으면 계산 전에 멈춘다. 종료 코드: 0 성공, 1 일부 실패(또는 `rerun` 결과가 다름),
  2 실행 불가(형식·입력 오류).
- 데이터셋별 단계에서 데이터셋 하나가 실패하면 기록하고 나머지는 계속한다(`batch`와 같음). 결합
  단계가 실패하면 그 단계에 의존하는 단계만 건너뛴다.
- **DB는 읽기 전용이다.** 예외는 `save_db`를 명시한 출력뿐이다. 입력 파일은 절대 고치지 않는다.
- 결과 폴더는 실행마다 새로 만들고, 기존 폴더를 덮어쓰지 않는다.
- 온라인 enrichment 엔진은 `plan`에서 경고한다(시간이 지나면 결과가 바뀔 수 있음).

## 6. 재현성 규칙

- **다시 실행할 때는 기록된 입력 목록을 쓴다.** 질의를 다시 돌리지 않는다(meta Recompute가 기록된
  experiment_id를 쓰는 것과 같은 원칙). `rerun --reselect`는 질의를 다시 돌려 입력이 늘거나 줄었는지만
  보여 준다.
- 결과 비교는 P5b의 `compare_tables`(숫자 rtol 1e-9, atol 0)와 `input_changes`를 재사용한다. 다를
  때는 입력 파일이 바뀌었는지, 계산이 바뀌었는지를 같은 방식으로 알려 준다.
- enrichment는 `engine: local`을 권장한다. 주석 스냅샷 날짜를 기록하고, 고정 옵션
  (`pin_snapshots`, 도움말 6장)을 프로토콜에서 켤 수 있게 한다.

## 7. GUI·MCP·기존 기능과의 관계

- **GUI (P4)**
  - **Analysis → Run Protocol…**: 파일을 고르고, params를 입력하고, `plan` 결과를 보여 준 뒤 worker로
    실행한다. 끝나면 출력을 시트로 연다.
  - **File → Save Session as Protocol…**: 지금 프로젝트의 시트 replay 설정(필터, Compare, meta, Link,
    Modules)을 프로토콜 초안으로 저장한다. GUI에서 탐색한 다음 "한 일을 그대로 적어 두는" 경로다.
    데이터셋 이름은 `inputs`의 ID 목록이 되고, 사용자가 `select` 질의나 params로 고친다.
- **MCP (P5)**: `validate_protocol` / `plan_protocol` / `run_protocol`. 기존 정책을 따른다: DB는
  `allow_database`, 출력은 workspace 안, 돌려주는 요약에는 `data_policy` 적용.
- **기존 `run`/`batch`**: 그대로 둔다. 나중에 러너 위에서 다시 구현할 수 있지만, 파일 형식과 동작은
  바꾸지 않는다.
- **meta `analysis_recipe`**: 프로토콜의 `save_db`는 지금처럼 결과에 recipe를 붙여 저장한다. 그
  결과는 Database Browser의 Recompute로도 확인할 수 있다.

## 8. 단계 (PR 단위)

| 단계 | 내용 | 크기 |
|---|---|---|
| PR0 | 이 문서 + §10 결정 | S |
| P1 | 러너 핵심: 형식·검증·params, inputs(`ids`, `files`, `select` + DB 질의에 project/experiment 조건 추가), 단계 `filter`·`enrichment`·`meta_genes`·`meta_terms`, 출력 `file`, `validate`/`plan`/`run`, `run.json`, 도움말 19장 새 절 | M |
| P2 | `link`, `modules`, `compare`, 출력 `save_db`, 예시 프로토콜 2~3개(합성 데이터 이름만) | M |
| P3 | `rerun` + 결과 비교, `--reselect` | S |
| P4 | GUI: Run Protocol…, Save Session as Protocol… | M |
| P5 | MCP 도구 | S |

## 9. 검증 규칙

- **같은 결과**: 각 단계의 결과 표 = 같은 설정의 CLI 단일 명령 결과(`compare_tables` identical).
  P4에서는 GUI 결과와도 비교한다.
- **실데이터**: 실제 DB의 사본에서 돌리고, 원본은 체크섬으로 변경 없음을 확인한다(P5b 점검 방식).
- **개인정보**: 문서·테스트·예시 프로토콜에는 합성 이름만 쓴다. 실제 run.json은 커밋하지 않는다.
- 형식 오류(모르는 키, 없는 `from`, 순환, 잘못된 type)마다 테스트를 하나씩 둔다.

## 10. 정해야 할 것

| # | 질문 | 추천 |
|---|---|---|
| Q1 | 이름: protocol / workflow / pipeline | **protocol** — 실험실 용어와 맞고, 외부 "파이프라인"(서버 분석)과 겹치지 않음 |
| Q2 | 입력을 고르는 단위 | **project/experiment 질의 + ID 목록 둘 다.** 질의는 메타데이터가 채워져야 믿을 수 있으므로, 사전 기입 요청과 기존 데이터 보완이 전제 |
| Q3 | 프로젝트·실험마다 같은 절차를 자동으로 반복(`for_each`)해야 하나 | v1에서는 빼고, `--set project=…`를 셸에서 반복. 필요하면 P2에서 추가 |
| Q4 | 결과를 DB에도 저장할지 | 기본은 **파일만**, DB 저장은 `save_db`를 명시할 때 |
| Q5 | 처음 만들 대표 프로토콜 1~2개 | 실제로 반복하는 절차로 P1 범위를 정한다. 예시 A·B가 맞는지, 다른 절차가 있는지 |

### 10.1 착수 조건 (2026-12-12 결정: 필요가 생기면 시작)

실제 절차 없이 형식부터 만들면 쓰지 않을 기능을 만들거나 정작 필요한 단계를 빠뜨리기 쉽다. 그래서
아래 중 하나가 생길 때 시작하고, **그 절차를 P1의 첫 예시이자 테스트 기준으로 삼는다**(Q5가 그때
정해진다).

- 같은 여러 단계 분석을 두 번째 프로젝트·실험에 다시 하게 될 때
- 파이프라인 납품 직후 같은 분석을 자동으로 돌려야 할 때(서버에서 실행)
- 논문 Methods에 "이 절차로 만들었다"는 기록을 남겨야 할 때

그때까지는 지금 있는 것으로 충분하다: CLI 단일 명령(`filter`, `enrichment`, `meta genes|terms`,
`meta link`, `modules`)을 셸 스크립트로 이어 쓰고, 결과마다 붙는 제작 기록(meta는 DB 저장 +
Recompute)으로 확인한다. 착수 전에 할 일은 메타데이터 보완(Q2의 전제)뿐이다.

## 11. 위험과 대응

| 위험 | 대응 |
|---|---|
| 메타데이터가 비어 있어 질의가 엉뚱한 입력을 고름 | `plan`이 고른 목록을 보여 줌, `expect:`로 개수 확인, meta 단계는 experiment_id 없음을 경고 |
| 형식이 점점 프로그래밍 언어가 됨 | 선언형 유지(§2 비목표). 복잡한 흐름은 셸 스크립트 |
| 온라인 엔진·주석 갱신으로 결과가 바뀜 | local 권장, 스냅샷 날짜 기록·고정 옵션, `plan` 경고 |
| 긴 실행 | 단계별 진행·시간 출력, 데이터셋별 실패는 기록하고 계속 |
| 서비스 인자 이름이 바뀌어 기존 프로토콜이 깨짐 | 모르는 키는 바로 오류이므로 조용히 틀리지 않음. 이름을 바꿀 때는 별칭을 한 버전 동안 유지 |
