# CMG-SeqViewer MCP / AI Agent Integration Plan

- **상태**: Phase 0/1/2 v1.2 구현 완료, Claude Code E2E 완료 (2026-11-15). `run_enrichment_paste`/`run_enrichment_meta`(+prerank) 및 `search_genes`/`expression_lookup` 추가, OpenCode E2E 완료 (2026-12-04); Codex/Antigravity는 config 예시만 작성, E2E 미검증
- **목표 버전**: v1.5.0 이후 (미정; 별도 `cmg-seqviewer-mcp` optional extra)
- **작성일**: 2026-10-21
- **관련 문서**: [CLI 도움말](../user/help/19-command-line-interface.md) · [파이프라인 연동](../developer/pipeline-integration.md) · [Expression Summary](../user/help/22-expression-summary.md)

> **Privacy warning (중요)**
> MCP tool의 출력은 **AI 클라이언트로 전달되며**, 클라이언트/모델 제공자에 따라
> 로그·보관·학습에 사용될 수 있습니다. MCP 서버는 이 클라이언트 측 처리를 통제할 수
> 없습니다. 식별 가능한 인간 데이터에는 기관 IRB/DPIA 검토 없이 MCP를 켜지 마세요.
> 기본 정책은 **schema-only**(값 미전송)이며, row preview·이미지·집계값은 프로젝트별
> 명시적 opt-in이 필요합니다. 민감 데이터는 로컬 모델 또는 MCP 비활성화를 권장합니다.

---

## 1. Goal

연구자가 **자신이 구독 중인 AI 클라이언트**(Claude Desktop, Cursor 등)에서 자연어로
cmg-seqviewer의 분석을 실행하고 결과를 확인할 수 있게 한다.

- 기존 GUI 기능은 그대로 유지
- CLI와 MCP가 **동일한 headless 서비스 계층**을 사용
- AI가 도움말·스키마를 참조해 **사용법을 안내**하면서 작업
- v1은 GUI 없이 동작하는 **headless MCP**를 목표로 함
- MCP 서버 자체는 LLM을 호출하지 않음 — 연구자의 AI 클라이언트가 tool을 호출
- **데이터 최소 노출이 기본**: schema-only 정책, row/이미지/집계는 프로젝트별 opt-in

## 2. Non-goals (v1)

- GUI를 AI가 직접 조작하는 live control
- 세포 단위 raw expression 탐색
- MCP 서버 자체에서 LLM/API 호출
- 모든 GUI 기능의 CLI/MCP 노출
- 원격/멀티유저 MCP 서버
- GO/KEGG enrichment의 완전 자동화 (dataset/paste/meta-signature source ORA + meta prerank까지 지원, 2026-12-04)
- AI 클라이언트로 raw table/full dataset을 기본 전송하는 것
- 클라이언트 측 데이터 보관·학습 정책을 MCP 서버가 보장하는 것

### 2.1 AI agent usage paths

| Path | Status | Notes |
|---|---|---|
| **CLI / headless MCP** | **v1 primary** | AI client calls MCP tools; CLI shares the same service layer. No GUI needed. |
| **GUI bridge** | Optional Phase 3 | Connect the service layer to the running GUI. Not detailed in v1; not live AI control. |
| **GUI live control** | Non-goal | AI does not click/drag the GUI or use screen vision. |
| **In-app chat assistant** | Not planned | AI stays in the researcher's own client (Claude Desktop, Cursor, etc.). |

So the plan is **CLI/headless-first**. The GUI is kept unchanged; a GUI bridge is
only an optional later phase and is not the primary AI-agent path.

## 3. Current State

| 영역 | 현재 | 판단 |
|------|------|------|
| CLI | `load/filter/run/batch` + `summary/query/plot/export/datasets/compare/schema/help` (`src/cli.py`) | 자동화 기반 확보 |
| Services | `src/services/` Dataset/Database/FilterEngine/Filter/Analysis/Plot/HelpService | 공유 계층 확보. GUI presenter도 FilterEngine에 위임 |
| 필터 | `FilterEngine` ← GUI `MainPresenter` / `FilterService` | 단일 순수 구현으로 통합 |
| 플롯 | `src/plots/*.py` + `PlotService` (Agg) | **핵심 자산**. headless 이미지 생성 가능 |
| DB | `DatabaseManager` import/load/search/export | ✅ `list_database`/`describe_database`/`load_from_database`로 노출 (2026-12-05, `allow_database` opt-in — workspace 밖 전체 카탈로그이므로 별도 게이트) |
| 도움말 | `docs/user/help/*.md` + `HelpService` | MCP **resources**로 그대로 제공 가능 |
| MCP/서버 | `src/mcp_server.py` v1.2 (stdio, 19 tools, resources, prompts) | compare_datasets + run_enrichment(+paste/meta/prerank) + search_genes/expression_lookup + database(list/describe/load) 포함 |

### Implementation status (2026-11-14)

- ✅ `DatasetService`: load/describe/summary/query/export
- ✅ `FilterEngine`: pure statistical/gene-list/keyword/column-subset logic
- ✅ `FilterService`: uses `FilterEngine` directly (no Qt/presenter)
- ✅ `PlotService`: Agg render to PNG/PDF/SVG using `plots.registry`
- ✅ `HelpService`: list/read/search F1 Markdown
- ✅ CLI: `summary`, `query`, `plot`, `export`, `schema`, `help`
- ✅ CLI `filter`: statistical/gene_list/keyword/column_subset modes
- ✅ MCP server v1.2 (stdio): `src/mcp_server.py`, `cmg-seqviewer-mcp`
- ✅ MCP `compare_datasets`: counts by default; gene lists/table gated by policy
- ✅ MCP `run_enrichment`: dataset-source ORA; network + aggregate/preview gated
- ✅ MCP `run_enrichment_paste`/`run_enrichment_meta`(+prerank): paste/meta-signature source, 동일 policy gating (2026-12-04)
- ✅ MCP `search_genes`(always)/`expression_lookup`(aggregate/preview): Expression Summary
  gene 검색 + gene×cell-type 조회, `plots.expression_dot.build_expression_long` 재사용 (2026-12-04)
- ✅ MCP `list_database`/`describe_database`/`load_from_database`: 로컬 DB 노출, 신규
  `allow_database` opt-in(기본 false) — workspace allowlist와 별개 게이트(아래 §14 결정 9 참고).
  `load_from_database`는 manifest 기반 import 경로를 타므로 companion이 붙어, `expression_lookup`
  mean-only degrade 문제를 이 경로로 해결 (2026-12-05). `researcher`/`notes`/`project_name`은
  aggregate/preview gated, DB 내부 `file_path`는 항상 미노출
- ✅ MCP policy/audit: schema-only default, preview/images/write/database opt-in, JSONL audit
- ✅ MCP resources: help, dataset schema, pipeline doc, workflow notes
- ✅ MCP prompts: DE, expression summary, composition
- ✅ `AnalysisService`: headless compare over `StatisticalAnalyzer`
- ✅ CLI `datasets list|describe` + `compare`
- Verification: `462 passed, 4 deselected`; service/CLI/MCP tests included (2026-12-05)

### 현재 CLI의 한계

- `load --json`은 타입/행수/컬럼/유효성만 반환
- ✅ `filter`는 statistical/gene_list/keyword/column_subset 모드 지원
- `summary`, `query`, `plot`, `export`, `compare`, `datasets`, `schema` 명령 없음
- 플롯은 GUI 다이얼로그에서만 실행
- `MainPresenter`를 `SimpleNamespace`로 인스턴스화해 필터만 재사용하는 구조 — MCP에
  그대로 쓰기에는 취약

## 4. Architecture

```
AI client (MCP 지원)
   │ stdio
   ▼
cmg-seqviewer-mcp
   │
   ├── DatasetService
   ├── FilterService
   ├── PlotService
   ├── AnalysisService
   └── HelpService
   │
   ├── 기존 loaders / database_manager
   ├── plots.registry + matplotlib Agg + figure_export
   └── docs/user/help + schema docs

cmg-seqviewer-cli ── 같은 서비스 계층
GUI ─────────────── 기존 유지 (필요 시 서비스 계층 점진적 공유)
```

**원칙**

- MCP는 CLI stdout 파서가 아니라 서비스 API를 직접 호출
- CLI는 서비스의 검증/CI/fallback 인터페이스
- 대용량 결과는 요약 + 파일 artifact + pagination
- 플롯은 GUI와 동일한 renderer/params 사용
- MCP 서버는 상태를 가질 수 있지만, tool 입력은 항상 `dataset_handle`로 명시

## 5. Proposed Service Layer

```
src/services/
├── __init__.py
├── dataset_service.py   # load/list/describe/query/export
├── database_service.py  # pre-loaded DB list/describe/load
├── filter_engine.py     # pure statistical/gene list/keyword/column subset
├── filter_service.py    # headless facade over FilterEngine
├── plot_service.py      # plot_type + params -> PNG/SVG/PDF
├── analysis_service.py  # compare
├── enrichment_service.py # dataset-source GO/KEGG ORA
└── help_service.py      # F1 help/schema 조회
```

- `DatasetService.load()`는 `Dataset` + `handle(UUID)` 반환
- `FilterEngine`은 순수 로직, `MainPresenter`와 `FilterService`가 공유
- `PlotService`는 `plots.registry.render_to_figure()` + `figure_export.save_figure()` 사용
- `AnalysisService`는 compare, `EnrichmentService`는 dataset-source ORA 담당
- 서비스 반환값은 JSON 직렬화 가능한 dict + artifact path + (플롯) PNG bytes

### Dataset handle

- MCP 세션 내 in-memory registry: `handle -> Dataset`
- `list_datasets`로 현재 handle 목록 확인
- `close_dataset(handle)`로 명시 해제 (선택)
- CLI는 상태를 갖지 않음 — 각 명령이 파일을 다시 읽음

## 6. CLI Expansion

기존 명령/옵션은 유지하고 추가:

```
cmg-seqviewer-cli datasets list|describe|load
cmg-seqviewer-cli load <file> --json
cmg-seqviewer-cli filter <file> --mode statistical|gene-list|keyword|column-subset ...  # implemented
cmg-seqviewer-cli summary <file> --json
cmg-seqviewer-cli query <file> --columns ... --limit ... --offset ...
cmg-seqviewer-cli plot <file> --plot-type volcano --params-json '{...}' --out out.png
cmg-seqviewer-cli export <file> --format csv|xlsx|parquet --out out.csv
cmg-seqviewer-cli compare <file1> <file2> ... --json
cmg-seqviewer-cli enrichment <file> --mode dataset|paste|meta [--prerank] ...  # 2026-12-05
cmg-seqviewer-cli expression search-genes|lookup <file> ...                   # 2026-12-05
cmg-seqviewer-cli schema|help
```

- 모든 명령에 `--json`/`--out` 규약
- headless 플롯은 `matplotlib.use("Agg")` 사용
- exit code: 0 성공, 1 실패 (기존 규약 유지)
- ✅ `enrichment`/`expression`/`datasets load` 2026-12-05 추가 — MCP의 동등 tool과
  동일한 서비스 계층(`EnrichmentService`/`ExpressionSummaryService`/`DatabaseService`) 재사용

## 7. MCP Server v1

### 7.1 Transport / Packaging

- 기본 **stdio** (외부 포트 없음)
- `cmg-seqviewer-mcp` 콘솔 스크립트
- `mcp` SDK는 **optional extra** (`pip install "cmg-seqviewer[mcp]"`)
- HTTP/SSE는 v2 이후 (localhost + token)
- 공식 지원 클라이언트(v1): **Claude Desktop + Cursor** (E2E 검증은 Claude Code + OpenCode, §9/§14 참고)
- 클라이언트 중립성: 서버는 표준 stdio MCP(공식 `mcp` Python SDK)만 사용, Claude 전용
  확장 없음 — 이론상 모든 MCP 호환 클라이언트(Codex, OpenCode, Antigravity 등)에서 동작.
  단, 각 클라이언트의 config 포맷은 다름(JSON `mcpServers` map / OpenCode `opencode.json`
  `mcp.servers` / Codex TOML `~/.codex/config.toml` `[mcp_servers.*]`) — 예시는
  `docs/developer/mcp-integration.md#client-configuration` 참고. ✅ OpenCode 1.19.5 E2E
  완료 (2026-12-04, tool discovery 14개 + load/describe/summarize + NETWORK_DENIED
  게이트). Codex/Antigravity는 config 예시만 작성, 실제 E2E 미검증.

### 7.2 Tools

| Tool | 입력/출력 |
|------|-----------|
| `list_datasets` | session/db dataset 목록 |
| `load_dataset` | path 또는 db_id → `handle`, summary |
| `describe_dataset` | handle → type/rows/columns/dtypes/metadata/preview |
| `filter_dataset` | handle + mode/criteria → 새 handle, rows_before/after |
| `summarize_dataset` | handle + group_by → 타입별 통계 |
| `query_rows` | columns/filters/limit/offset → rows preview |
| `plot` | handle + plot_type/params/out_path → image + file path |
| `export_table` | handle + format/out_path |
| `compare_datasets` | handles + method → table/summary |
| `run_enrichment` | handle + direction/libraries/engine → ORA summary/table (v1.2) |
| `run_enrichment_paste` | gene_list + libraries/engine → ORA summary/table (handle 불필요, 2026-12-04) |
| `run_enrichment_meta` | handle(meta-signature) + meta_cutoff/prerank → ORA 또는 GSEA prerank summary/table (2026-12-04) |
| `search_genes` | handle(expression_summary) + query → gene_id/gene_name substring 매치 목록 (2026-12-04) |
| `expression_lookup` | handle(expression_summary) + genes/top_n_cell_types → gene×cell-type mean/pct/n_cells (2026-12-04) |
| `list_database` | query/filters → 로컬 DB 카탈로그 목록 (workspace 무관, `allow_database` 필요, 2026-12-05) |
| `describe_database` | dataset_id → DB 메타데이터 + schema (`allow_database` 필요, 2026-12-05) |
| `load_from_database` | dataset_id → handle (companion 포함, `allow_database` 필요, 2026-12-05) |
| `get_help` | topic → 도움말 markdown |

**plot_type (v1 우선순위)**

- `volcano`
- `heatmap`
- `pca`
- `composition`
- `expression_dot`
- (v1.1) `go_dot`, `go_bar`, `multi_group_heatmap`, `gene_expression_bar`

### 7.3 Resources

- `help://index`
- `help://section/{slug}` — F1 도움말 (`docs/user/help/*.md`)
- `schema://dataset/{dataset_type}` — 필수/권장 컬럼
- `docs://pipeline-integration` — 파이프라인 연동 규격
- `workflow://de-analysis`
- `workflow://expression-summary`
- `workflow://composition`
- `workflow://compare-datasets`
- `workflow://enrichment`

### 7.4 Prompts

- “DE 분석: load → filter → volcano → summary”
- “Expression Summary: gene 검색 → dot plot”
- “Composition: PropRatio/FDR 해석”
- “여러 dataset 비교”
- “GO/KEGG enrichment 실행”
- “이 데이터셋에 맞는 필터/플롯 추천”

### 7.5 Output Contract (privacy-first)

- 기본 응답은 **schema/count/aggregate만** 포함하고 **row 값은 포함하지 않는다.**
  ```json
  {
    "schema_version": "1.0",
    "handle": "...",
    "dataset_type": "differential_expression",
    "row_count": 24506,
    "columns": [{"name": "gene_id", "dtype": "string"}, ...],
    "summary": {"significant_genes": 342},
    "data_policy": "schema_only",
    "warnings": []
  }
  ```
- `query_rows`/preview는 `allow_row_preview=true` + 프로젝트별 동의가 있을 때만
  소량(기본 20행, 최대 100행) 반환한다.
- 이미지(`plot`)는 gene/cell type/condition 라벨을 포함할 수 있으므로
  `allow_images=true` opt-in일 때만 반환한다.
- 대용량 테이블은 **preview + row_count + artifact_path**만 반환한다.
- artifact path는 workspace 상대경로 + SHA-256을 반환하고, 절대경로/사용자명은
  기본적으로 노출하지 않는다.
- 오류: 구조화된 `{error_code, message, hint}` (데이터 값 미포함)

### 7.6 Security

- stdio only, workspace root allowlist
- path traversal 차단 (`..`, 절대경로 정책)
- 기본 read-only, `--allow-write` opt-in
- 네트워크는 enrichment에만 허용
- timeout / max rows / max image size
- **AI 클라이언트 측 데이터 처리(보관/학습/전송)는 MCP 서버가 통제할 수 없음**을
  설정 화면과 문서에 명시
- 민감 데이터는 사용자가 workspace를 지정해 통제
- tool 호출 감사 로그(로컬 JSONL, 기본 on, 값 미기록)
- `CMG_MCP_DISABLE=1` / config `enabled=false` kill switch

### 7.7 Privacy & Data Governance

#### 위협 모델

- MCP tool 결과는 **AI 클라이언트로 전송**되고, 클라이언트가 이를 모델 제공자에게
  보낼 수 있다.
- 클라이언트/모델 제공자의 보관·학습·전송 정책은 앱이 보장할 수 없다.
- 따라서 “데이터가 로컬에만 있다”는 보장은 **MCP 사용 시 성립하지 않는다.**

#### 데이터 노출 레벨

| Level | 이름 | 반환 내용 | 기본 |
|-------|------|-----------|------|
| L0 | `schema_only` | 컬럼명, dtype, row/column count, metadata | ✅ 기본 |
| L1 | `aggregate` | 그룹별 count/평균/top-N 등 집계값 | opt-in |
| L2 | `preview` | 사용자가 지정한 소량 row preview (≤100) | opt-in (per dataset) |
| L3 | `full` | 전체 테이블 | **MCP 미지원** (CLI/로컬 파일 사용) |

- `ai_data_policy` 기본값은 **`schema_only`**.
- `aggregate`/`preview`/`allow_images`는 프로젝트별 config에 명시적으로 기록.
- 데이터셋별 `ai_access` 플래그(예: `deny`, `schema_only`, `aggregate`, `preview`)를
  manifest/metadata에 둘 수 있다.

#### 동의·감사

- MCP 서버는 workspace별 `.cmg-mcp-policy.json`(또는 사용자 config) 없이는
  `schema_only`로만 동작한다.
- 첫 `load_dataset` 시 정책 파일이 없으면 **schema-only로 시작**하고,
  더 높은 레벨은 사용자가 명시적으로 설정해야 한다.
- 감사 로그: `~/.cmg-seqviewer/mcp_audit.jsonl`
  - 기록: timestamp, tool, dataset hash, data_policy, response bytes
  - 미기록: 실제 데이터 값, 절대경로, 사용자명

#### 민감 데이터 권장

- 식별 가능한 인간 데이터: **기관 IRB/DPIA 검토 후** 사용, 기본 MCP 비활성.
- 가능하면 **로컬 모델**(Ollama/llama.cpp 등) 또는 기관 승인 모델 사용.
- Claude Desktop/Cursor 등 클라우드 클라이언트는 제공자의 데이터 정책을 확인.
- MCP가 필요 없으면 `CMG_MCP_DISABLE=1` 또는 optional extra 미설치.

#### 이미지·플롯 주의

- Volcano/heatmap/dot plot 이미지에는 gene symbol, cell type, condition명이 포함될 수
  있다. `allow_images=false`가 기본이며, 켤 때 경고를 표시한다.
- “집계값만” 사용하더라도 top-N gene list는 민감할 수 있으므로 `aggregate`도
  프로젝트별 opt-in으로 둔다.

## 8. Optional GUI Bridge (Phase 3)

- 실행 중인 GUI에 `QLocalServer` 또는 localhost HTTP + token
- `open_in_gui(handle)`, `show_plot_in_gui(...)`, `apply_filter_in_gui(...)`
- GUI가 꺼져 있으면 headless 결과로 fallback
- WSLg 환경에서는 GUI bridge를 권장하지 않음 (현재 알려진 팝업/커서 제약)

## 9. Testing

- `test_services_*.py`: service 단위 테스트
- `test_cli_*.py`: CLI JSON/exit code/출력 포맷
- `test_mcp_server.py`: stdio JSON-RPC tool 호출 (테스트 클라이언트)
- `test_plot_service.py`: Agg 렌더 smoke + 파일 생성
- 대용량 pagination/preview 테스트
- 기존 GUI 테스트 유지 (전체 pytest)
- ✅ 최소 1개 실제 AI 클라이언트 end-to-end 수동 검증 (Claude Code, 2026-11-15)

## 10. Docs

- `docs/planning/MCP_AGENT_INTEGRATION_PLAN.md` — 본 문서
- `docs/developer/mcp-integration.md` — tool/resource 스키마, 클라이언트 설정
- `docs/user/help/` — “AI Agent / MCP” 사용자 안내
  - Tips/FAQ가 마지막이 되도록 **22번 앞**에 배치하고 Tips/FAQ를 한 칸씩 뒤로 조정
- 보안/privacy 섹션 (`docs/developer/mcp-privacy.md`)
- 데이터 노출 레벨·동의·감사 로그·로컬 모델 권장
- 클라이언트 설정 예시 (Claude Desktop, Cursor)

## 11. Phases & Estimates

| Phase | 내용 | 예상 |
|------|------|------|
| 0 | 결정·tool schema·client 호환성 | 2–3일 (✅ 2026-11-14) |
| 1 | headless services + CLI 확장 + 테스트 (services + inspection/plot/export/datasets/compare + pure FilterEngine) | 1–2주 (✅ 2026-11-14) |
| 2 | MCP server v1.2 (stdio, tools/resources/prompts) | 1주 (✅ v1.2, 2026-11-15) |
| 3 | (선택) GUI bridge — service-layer bridge only, not live control | 1–2주 |
| 4 | packaging/docs/security | 3–5일 |

Phase 3 제외 시 **2–3주**, 포함 시 **4–5주** (1인 기준).

## 12. Acceptance Criteria

- 기존 GUI 기능/테스트 유지
- CLI가 서비스 계층을 통해 `load→filter→plot→export` 수행
- MCP 클라이언트에서 동일 workflow를 headless로 실행
- 플롯 이미지가 AI 클라이언트에 표시되고 파일로 저장됨
- 도움말/스키마 resource로 AI가 사용법을 안내
- MCP 서버가 workspace 밖 접근/쓰기를 기본 차단
- 기본 `schema_only`에서 row 값/이미지가 응답에 포함되지 않음
- `preview`/`aggregate`/이미지는 명시적 opt-in 없이는 거부됨
- 감사 로그가 기록되고 절대경로/사용자명이 노출되지 않음
- ✅ 최소 1개 AI 클라이언트(Claude Code)에서 end-to-end 검증 (2026-11-15)

## 13. Risks

- **데이터 유출/클라이언트 보관·학습**: MCP tool 결과는 AI 클라이언트로 전송됨 → 기본 schema-only, opt-in, 로컬 모델 권장
- 대용량 dataset을 AI context에 넣을 수 없음 → preview/artifact 필수
- headless 플롯과 GUI 플롯의 파라미터 기본값 불일치 → 동일 renderer/params 사용
- enrichment 네트워크/캐시 지연 → `allow_network` opt-in + aggregate/preview 정책으로 제한
- MCP 클라이언트별 tool 지원 차이 → 초기 1–2개 클라이언트만 공식 지원
- GUI bridge의 보안/복잡도 → v2로 연기
- WSLg GUI 제약 → MCP headless로 우회, bridge는 비권장
- MCP SDK/스펙 변경 → 버전 pin + 호환성 테스트
- **로컬 DB는 workspace allowlist 밖**: `list_database`/`describe_database`/`load_from_database`를 켜면
  이 머신에 임포트된 모든 프로젝트의 카탈로그(연구자 이니셜·메모·프로젝트명 포함 가능)가 현재
  workspace와 무관하게 노출됨 → 완화책: 별도 `allow_database` opt-in(기본 false, 명시적 동의 없이는
  꺼짐) + `researcher`/`notes`/`project_name`은 기존 aggregate/preview 노출 등급을 그대로 적용 +
  DB 내부 `file_path`(bare filename)는 cwd 우연 일치로도 새지 않도록 항상 제거(2026-12-05 버그 수정,
  OpenCode E2E로 재현·확인 후 반영)

## 14. Decisions

확정된 기본값:

1. **v1 범위**: headless 결과(JSON + opt-in PNG + artifact)만. GUI bridge는 Phase 3 선택.
2. **공식 지원 클라이언트**: Claude Desktop + Cursor (E2E는 Claude Code + OpenCode로 수행).
   서버는 표준 stdio MCP만 사용해 클라이언트 중립적이므로 Codex/Antigravity 등 다른
   MCP 클라이언트도 설정 포맷만 맞으면 동작할 것으로 예상 — config 예시는
   §7.1·`docs/developer/mcp-integration.md`에 작성. ✅ OpenCode E2E 완료(2026-12-04);
   Codex/Antigravity는 여전히 미검증.
3. **v1 필수 plot**: volcano, heatmap, PCA, composition, expression_dot.
4. **GO/KEGG enrichment**: v1.2 dataset-source ORA (`allow_network` + aggregate/preview).
5. **쓰기 권한**: 기본 read-only + export 허용 (DB import/삭제는 opt-in).
6. **패키징**: 별도 `cmg-seqviewer-mcp` 콘솔 스크립트 + `[mcp]` optional extra.
7. **데이터 정책 기본값**: `schema_only` (row/image/aggregate는 프로젝트별 opt-in). MCP는 optional extra이며, 사용자가 `cmg-seqviewer-mcp`를 실행할 때만 동작한다.
8. **배포 경계**: GUI installer에는 CLI/MCP를 번들하지 않는다. CLI/MCP는 pip/source의 optional extra로 제공한다.
   ✅ "추후 별도 CLI tools/AI tools artifact 검토"는 **별도 pip 패키지로 쪼개지 않고, 기존
   패키지 안에서 `install_requires`/`extras_require`만 재배치**하는 쪽으로 해결 (2026-12-05):
   PyQt6를 `install_requires`에서 `extras_require["gui"]`로 이동, headless core(CLI+MCP
   서비스 계층 대부분)는 PyQt6 없이 기본 설치만으로 동작하도록 함. 근거: `src/services/`가
   이미 Qt-free 설계였고, 패키지를 물리적으로 쪼개면 `core`/`gui`/`cli` 3분할 리팩터링이
   필요해 이 프로젝트 규모 대비 유지보수 부담이 과함. import-hook으로 PyQt6를 완전히 막은
   채 `cli.py` 전체 명령(enrichment 포함)과 `MCPToolService`(database 포함)를 실제로 실행해
   검증, `test_pyqt6_is_gui_extra_not_base_dependency`로 회귀 방지 고정.
9. **로컬 DB 읽기 접근(list/describe/load)**: workspace allowlist로 막지 않고 별도 opt-in
   `allow_database`(기본 false)로 게이트한다. 근거: workspace allowlist는 원래
   `load_dataset`의 path traversal 방지용이지 "프로젝트 격리"용이 아니었고, GUI의
   Database Browser도 애초에 workspace 구분 없이 전체 카탈로그를 보여주는 설계라
   DB에 workspace 경계를 적용하는 것 자체가 맞지 않음. 대신 "DB 전체를 AI에게
   보여줄지"를 `allow_network`/`allow_write`와 동일한 패턴의 명시적 스위치로 분리.
   DB import/edit/delete는 여전히 비노출(결정 5).

추가 협의 가능:

- HPC/원격 MCP 필요 여부
- GUI bridge를 어느 시점에 넣을지

## 15. Next Actions

1. Phase 0: ✅ privacy threat model/노출 레벨 + tool schema + client 설정 문서
2. Phase 1: ✅ services + CLI inspection/plot/export/datasets/compare + pure `FilterEngine`
3. Phase 2: ✅ `cmg-seqviewer-mcp` stdio v1.2 + resources/prompts + compare + enrichment
4. Phase 3 이후: GUI bridge, 추가 클라이언트(Codex/Antigravity E2E). ✅ paste/meta/prerank
   enrichment MCP 노출 완료 (2026-12-04)
5. ✅ Claude Code E2E 완료 (list/load/summarize/compare/help/filter/plot/policy gate,
   2026-11-15); ✅ OpenCode 1.19.5 E2E 완료 (tool discovery/load/describe/summarize/
   NETWORK_DENIED gate, 2026-12-04); Claude Desktop/Cursor/Codex/Antigravity는 선택적 반복
6. 모든 Phase에서 privacy acceptance criteria(7.7) 충족 여부를 릴리스 게이트로 확인
7. enrichment는 v1.2에서 dataset-source ORA로 구현, v1.3에서 paste/meta/prerank로 확장 (2026-12-04)
8. ✅ Expression Summary gene 검색/조회(`search_genes`/`expression_lookup`) MCP 노출 완료,
   OpenCode E2E 포함 (2026-12-04). Expression Distribution(violin/box) dialog 워크플로우는
   미착수(long-format이라 기존 generic query_rows/filter_dataset으로 상당 부분 커버될 가능성 — 재검토 필요)
9. ✅ MCP용 database list/describe/load 추가 완료 — `allow_database` opt-in,
   OpenCode E2E 포함 (2026-12-05). 이로써 §8 companion 접근 불가 문제 해결됨.
10. ✅ `plot` PNG preview 반환(AI가 그린 그림을 직접 봄, `allow_images` 동의 범위 안) +
    `run_enrichment*`/`compare_datasets` 결과를 `result_handle`로 등록해 plot/export로
    이어지게 함 (2026-12-09). 실제 클라이언트(OpenCode + Claude Haiku 5.5)에서 모델이
    preview의 범례 수치를 정확히 읽는 것과 compare→result_handle→export 흐름을 확인.
11. 다음 단계 후보 (우선순위 미확정): (a) plot 종류·파라미터 목록 tool, (b) aggregate
    등급용 요약 tool(top-N 등), (c) Codex/Antigravity E2E, (d) Expression Distribution
    재검토, (e) GUI bridge 재검토.
    ✅ 해결 (2026-12-09): local/offline enrichment FDR=1.0 문제. 실제 원인은 background 없는
    paste/meta 입력에서 population이 study 자신(self-background)으로 잡혀 모든 term이
    p=FDR=1.0이 된 것. 기본 population을 해당 종의 GO 주석 유전자 전체로 바꾸고(경고 표시),
    bg_ratio는 GOATOOLS가 실제 검정한 pop_count/pop_n을 표시, `get_assoc_nss`→`get_ns2assc`.
