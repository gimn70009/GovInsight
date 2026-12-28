# 수집·AI 서버

[프로젝트](../README.md) · [설치 가이드](../docs/SETUP.md) · [근거 조사와 검증](../docs/AI.md) · [백엔드](../backend/README.md)

FastAPI가 내부 작업을 접수합니다. Playwright와 문서 파서가 공고와 첨부를 읽고, 분석 결과를 검증해 Spring Boot에 전달합니다. Oracle 연결 정보는 이 모듈에 필요하지 않습니다.

## 실행

Python 3.12를 사용합니다. 처음이라면 [의존성과 설정 파일](../docs/SETUP.md#2-의존성과-설정-파일)에서 Chromium과 한글 렌더러까지 설치하세요. 다음 명령은 `ai` 폴더 기준입니다.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

[상태 확인](http://127.0.0.1:8000/health)에서 `{"status":"UP"}`을 확인합니다. [FastAPI 문서](http://127.0.0.1:8000/docs)에서 요청과 응답 형식을 볼 수 있습니다. 실제 수집은 백엔드와 웹을 실행한 뒤 모니터링 화면에서 시작합니다.

## 분석 설정

[설정 코드](app/domains/analysis/config.py)는 프로세스 환경변수를 우선하고, 지정되지 않은 항목은 `ai/.env`에서 읽습니다. 아래 표는 **값이 없을 때의 기본값**과 [예시 파일](.env.example)을 복사했을 때의 값을 구분합니다.

| 변수 | 코드 기본값 | 예시 파일 | 적용 범위 |
| --- | ---: | ---: | --- |
| `ANALYSIS_TIMEOUT_SECONDS` | 120 | 180 | 공고 분석 시도당 초 |
| `ANALYSIS_MAX_ATTEMPTS` | 2 | 3 | 최초 시도를 포함한 분석 횟수 |
| `PROPOSAL_TIMEOUT_SECONDS` | 240 | 180 | 제안 생성 제한 시간(초) |
| `ANALYSIS_CONCURRENCY` | 3 | 3 | 분석과 후속 제안의 단계별 동시 처리 |
| `ANALYSIS_MAX_TEXT_CHARS` | 40,000 | 40,000 | 기본 분석 텍스트 길이 |
| `ANALYSIS_RESULT_MAX_ATTEMPTS` | 3 | 3 | 결과 전송 시도 |

- `OPENAI_API_KEY`는 실제 모델 호출에 필요합니다. 분석과 사업 제안의 모델은 `OPENAI_MODEL`과 `PROPOSAL_MODEL`로 지정합니다. 실행 계정에서 사용할 수 있는 모델인지 확인하세요.
- [모델 어댑터](app/core/openai_models.py)는 OpenAI SDK와 LangChain 인터페이스를 연결합니다. API 호출 비용은 모델·입력·출력·재시도에 따라 달라집니다.
- `SPRING_BOOT_BASE_URL`은 백엔드 결과 수신 주소입니다. 기본값은 `http://127.0.0.1:8080`입니다.
- 모델·시간 설정을 바꾼 뒤 서버를 재시작합니다. 이미 저장된 결과나 실패 캐시가 재시작만으로 다시 생성되지는 않습니다.

## 작업별 진입점

모든 경로에는 `/internal/monitoring` 접두사가 붙습니다. 아래 API는 백엔드가 호출합니다.

| 영역 | POST 경로 | 처리 내용 |
| --- | --- | --- |
| [수집](app/domains/monitoring/api.py) | `/jobs` | 게시판, 상세, 첨부 추출과 비동기 결과 전달 |
| [분석](app/domains/analysis/api.py) | `/analysis-jobs` | 공고 분석과 자동 생성 대상 제안 처리 |
| [공고 비교](app/domains/analysis/legal) | `/legal-pair-review` | 두 공고의 관련 조항 대조 |
| [제안](app/domains/analysis/proposals) | `/proposal-prepare` | 저장 분석과 해당 설정 버전으로 선택 생성 |
| [신청서](app/domains/analysis/api.py) | `/proposal-template`, `/proposal-write` | 양식 판독과 선택 항목 작성 |
| [신청 자격](app/domains/participation/api.py) | `/participation-rewrite`, `/participation-rewrite/stream` | 일곱 분야의 조건·인용 검증과 중간 결과 전달 |
| [제출 안내](app/domains/submission/api.py) | `/submission-notes` | 서류 누락 검수와 조건·공통 유의사항 정리 |
| [보고서](app/domains/report/api.py) | `/report-jobs`, `/email-review-briefs` | 보고서와 메일용 검토 문구 생성 |

## 수집과 문서 처리

- [기관별 수집기](app/domains/monitoring/collectors)는 게시판별 탐색 규칙과 상세 본문 선택자를 관리합니다. [파서](app/domains/monitoring/parsers)는 추출 실패와 원문이 비어 있는 경우를 구분합니다.
- HWP·HWPX는 로컬 WebAssembly 렌더러와 Chromium으로 PDF 변환을 시도합니다. 설치 파일은 `.hwp-renderer`에 보관하며 [설치 스크립트](scripts/install_hwp_renderer.py)가 버전과 파일 무결성을 확인합니다. Windows에서는 맑은 고딕을 사용합니다. 다른 환경은 `HWP_PDF_FONT_PATH`로 한글 TTF를 지정합니다.
- `VLM_OCR_ENABLED`로 시각 판독을 켜고 끕니다. 예시 설정은 게시글당 2개 파일, 파일당 4쪽, 총 8회까지 허용합니다. 원본 PDF는 한글 변환 단계를 건너뜁니다.
- `REPORT_BRIEF_ENABLED`와 `SUBMISSION_NOTES_ENABLED`는 보고서 보강과 제출 안내 검수 설정입니다. 각각의 입력과 결과 재사용 조건이 다릅니다.

## 결과 전달과 진단

1. 분석에 전달된 `jobId`를 접수 응답과 콜백에 유지합니다. 같은 실행 안에서도 재시도별 ID가 다를 수 있습니다.
2. 기본 분석을 먼저 보내고 생성된 제안을 순차 전달합니다. [백엔드 계약](../backend/README.md#결과-수신과-복구)에 맞춰 마지막 결과만 작업을 종료합니다.
3. 수집 결과 전송은 네트워크 오류·5xx·429에 한해 최대 3회 시도합니다. 분석 결과 전송이 429 외 4xx로 거절되면 별도 실패 경로로 알립니다.
4. 지연은 `model_call_*`과 `report_brief_*` 로그에서 호출 ID·단계·소요 시간·사용량을 대조합니다. 키와 전체 프롬프트, 원문, 내부 추론은 남기지 않습니다.

## 분석 코드 찾기

| 폴더 | 역할 |
| --- | --- |
| [context](app/domains/analysis/context) | 회사 프로필, 이전 분석 조회, 공통 입력 지시 |
| [evidence](app/domains/analysis/evidence) | 근거 조사 에이전트·도구, 긴 원문 선택, 버전 비교 |
| [legal](app/domains/analysis/legal) | 법률 검토, 공고 간 비교, 설명 문체 |
| [proposals](app/domains/analysis/proposals) | 사업 제안, 준비도 점수, 양식·초안 작성과 언어 검증 |
| [workflow](app/domains/analysis/workflow) | 분석 에이전트·그래프, 재시도, 기회 점수, 검색용 텍스트 |
| [schemas](app/domains/analysis/schemas) | 요청·응답·결과·전송 형식 |
| [clients](app/domains/analysis/clients) | 백엔드 결과 전송 |

[분석 테스트](tests/domains/analysis)도 같은 역할별 폴더로 구분합니다. 양식 테스트 자료는 `proposals/fixtures`에 있습니다.

### 제안과 분석 로직을 수정할 때

| 작업 | 실행 흐름 | 확인할 코드 |
| --- | --- | --- |
| 사업 제안 생성 | [drafting.py](app/domains/analysis/proposals/drafting.py) | [모델 지시문](app/domains/analysis/proposals/draft_prompts.py) · [응답 형식](app/domains/analysis/proposals/draft_models.py) · [원문 근거](app/domains/analysis/proposals/draft_sources.py) · [신청 요건](app/domains/analysis/proposals/eligibility_requirements.py) · [준비 항목 검증](app/domains/analysis/proposals/preparation.py) |
| 선택한 양식으로 초안 작성 | [writer.py](app/domains/analysis/proposals/writer.py) | [국문·영문 지시문](app/domains/analysis/proposals/writing_prompts.py) · [양식과 초안 스키마](app/domains/analysis/proposals/writing_models.py) · [제목·본문 검증과 보완](app/domains/analysis/proposals/writing_validation.py) |
| 공고 분석과 재시도 | [graph.py](app/domains/analysis/workflow/graph.py) | [분석 결과 검증과 복구](app/domains/analysis/workflow/business_rules.py) · [마감 후 안내 문구](app/domains/analysis/workflow/expired_notice.py) · [긴급도 점수](app/domains/analysis/workflow/urgency.py) |

## 테스트와 문제 해결

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q tests/domains/analysis/workflow/test_configured_scoring.py
```

한글 원본의 표·쪽수·렌더링 검증은 기본 실행에서 건너뜁니다. Chromium과 렌더러를 설치한 환경에서는 아래 명령으로 별도 실행합니다.

```powershell
$env:HWP_RENDERER_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/domains/monitoring/test_hwp_renderer_integration.py
```

| 증상 | 확인 순서 |
| --- | --- |
| 재로더만 뜨고 앱이 응답하지 않음 | `/health` 확인 → 가상환경 경로 확인 → `requirements-dev.txt`와 설치 상태 대조 |
| HWP 변환이 되지 않음 | Chromium 설치 → 렌더러 설치와 한글 폰트 확인 → [회귀 자료](tests/domains/monitoring/fixtures/hwp-renderer/README.md) 확인 |
| 모델을 찾을 수 없다는 응답 | 환경변수와 `.env`의 기능별 모델 이름, 프로젝트 접근 권한 확인 |
| 결과는 생성됐지만 저장되지 않음 | 백엔드 주소, 응답 코드, 실행과 시도 ID 확인 후 전송 실패와 생성 실패 구분 |
