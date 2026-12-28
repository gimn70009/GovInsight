# 백엔드 서버

[프로젝트](../README.md) · [설치 가이드](../docs/SETUP.md) · [시스템 설계](../docs/DESIGN.md) · [데이터 모델](../docs/DATABASE.md)

Spring Boot가 인증부터 모니터링 실행, 공고 버전 판정, 분석 저장, 보고서 발송까지 관리합니다. 게시판 수집과 AI 분석은 [Python 서버](../ai/README.md)에 요청합니다.

## 실행과 테스트

JDK 21, Oracle, [로컬 설정](src/main/resources/application.properties.example)을 준비합니다. 아래 명령은 `backend` 폴더 기준입니다.

```powershell
# 현재 로컬 설정으로 기동
.\gradlew.bat bootRun
```

설정 예시의 기본값은 `ddl-auto=none`입니다. 새 DB나 엔티티 변경이 있는 개발 DB에서는 먼저 [스키마 옵션](../docs/SETUP.md#개발-db-선택)을 확인하세요. **`create`는 기존 데이터와 저장된 AI 결과를 초기화합니다.**

```powershell
# H2와 외부 호출 대체 객체를 사용하는 테스트
.\gradlew.bat test
.\gradlew.bat test --tests "*OpportunityScoreCalculatorTest"
```

[Swagger UI](http://localhost:8080/swagger-ui.html)에서 화면용 Public API와 모듈 간 Internal API를 확인합니다. `POST /api/auth/login` 응답의 `data.accessToken`을 Authorize에 입력하면 사용자 API를 확인할 수 있습니다. 토큰은 문서와 로그에 남기지 않습니다.

## 주요 요청

| 사용자 동작 | API | 확인할 내용 |
| --- | --- | --- |
| 실행 시작 | `POST /api/monitoring-runs` | 진행 중인 실행이 있으면 409. 현재 상태는 `GET /api/monitoring-runs/active`에서 확인 |
| 회사 설정 | `GET·PUT /api/evaluation-settings` | 분석에 사용할 회사 정보와 점수 기준의 버전 |
| 재분석 전환 | `GET·PUT /api/evaluation-settings/analysis` | 공통 스위치와 revision. 이전 revision으로 저장하면 409 |
| 공고·북마크 조회 | `GET /api/document-detections`, `GET /api/bookmarks/documents` | 기간·검색어·우선순위·정렬과 `priorityCounts` |
| 상세 조회 | `GET /api/document-detections/{id}` | 원문 변경, 분석 상태, 제안, 신청 자격과 제출 안내 |
| 제안 선택 생성 | `POST /api/document-detections/{id}/proposal-prepare` | 적합도 40~59점. 본문 없이 호출하고 성공 후 상세 재조회 |
| 제안서 초안 생성 | `POST /api/document-detections/{id}/proposal-draft` | 선택한 첨부파일, ZIP 내부 항목과 작성할 제목을 전달 |
| 초안 다시 작성 | `POST /api/document-detections/{id}/proposal-draft/regenerate` | 새 초안이 완성되면 교체하고 직전 초안을 보관 |
| 이전 초안으로 복원 | `POST /api/document-detections/{id}/proposal-draft/restore` | 모델을 호출하지 않고 현재 초안과 직전 초안을 교환 |
| 보고서 발송 상세 | `GET /api/report-deliveries/{id}` | 보고서 ID로 채널별 발송 결과와 `emailPreviewHtml` 조회. 저장된 HTML이 없으면 기존 요약문 `body` 사용 |

`changeType`은 원문의 변경 여부, `analysisStatus`는 분석 결과의 이용 가능 상태, `analysisAction`은 해당 회차가 수행한 작업입니다. 재분석 중 이전 성공 결과가 표시될 수 있으므로 세 값을 각각 확인합니다.

## 결과 수신과 복구

Python에서 전달하는 경로의 공통 접두사는 `/internal/monitoring`입니다. 이 경로는 신뢰하는 서비스 사이에서만 접근하도록 구성합니다.

| 경로 | 저장 동작 |
| --- | --- |
| `/analysis-results` | 실행과 시도 ID를 확인하고 기본 분석 및 제안 진행 상태를 저장 |
| `/proposal-results` | `partial=true`이면 전달된 공고만 저장. 생략하거나 `false`이면 최종 처리 |
| `/analysis-result-failures` | 현재 시도의 결과가 거절됐다는 통지를 받아 실패 상태로 정리 |

저장된 준비안의 `strategy.plan`과 `strategy.keyPhrases`는 선택 필드입니다. 이전 결과에 없는 값은 생략할 수 있습니다. 선택 생성은 [ManualProposalService](src/main/java/com/publicmonitor/backend/domain/analysis/service/ManualProposalService.java)가 처리합니다. 대상이 아니거나 생성 중 재분석된 경우 409, 생성 실패는 502로 응답합니다.

| 상황 | 기본 동작 |
| --- | --- |
| 예약 시각 경과 | 한국 시간 기준 5초마다 확인. 기본 5분까지 지연을 허용하고 실행이 겹치면 한 회차를 대기 |
| 수집 결과 유실 | 기본 1시간이 지난 수집 작업을 실패로 정리 |
| 분석·제안 중단 | 기본 10초 주기로 복구 검사. 임대 기간은 문서당 15분, 최소 30분 |
| 이전 시도 콜백 | 만료된 시도는 409. 이미 완료한 시도는 결과와 발송을 반복하지 않음 |

[작업 상태와 콜백 흐름](../docs/DESIGN.md#실행-한-건의-생명주기) · [분석 작업 구현](src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisTaskService.java)

## 알림 연결

**Telegram**　`TELEGRAM_BOT_TOKEN`은 서버에서만 사용합니다. 첫 저장 전에는 `TELEGRAM_ENABLED`로 발송 여부를 정하며 수신자는 화면에서 등록합니다. 개인 채팅의 `/start` 응답이 필요하면 `TELEGRAM_COMMANDS_ENABLED`를 봇당 서버 한 대에서만 켭니다.

**이메일**　예시 설정의 `EMAIL_PROVIDER`는 `GMAIL` 또는 `NAVER`입니다. `EMAIL_USERNAME`은 전체 발신 주소, `EMAIL_PASSWORD`는 앱 비밀번호, `EMAIL_SENDER_NAME`은 표시 이름입니다. 보고서 발송 화면에서 수신자와 활성 상태를 확인합니다.

전송 결과가 불확실하면 기존 발송 이력을 먼저 확인합니다. 재전송 시 최초 발송에서 확정한 내용을 재사용합니다. [보고서와 발송 이력](../docs/DATABASE.md#보고서와-발송-이력)

## 변경 시 함께 확인할 곳

- [회사 설정 기본값](src/main/resources/opportunity-settings-defaults.json)과 [선택지 목록](src/main/resources/opportunity-settings-catalog.json)
- [점수 계산](src/main/java/com/publicmonitor/backend/domain/analysis/service/OpportunityScoreCalculator.java)과 [우선순위 테스트](src/test/java/com/publicmonitor/backend/domain/analysis/service/OpportunityScoreCalculatorTest.java)
- [상세 응답 DTO](src/main/java/com/publicmonitor/backend/domain/document/web/dto/DocumentDetectionDetailResponse.java)와 [웹 타입](../frontend/src/api/types.ts)
- [게시글 상세와 보고서가 공유하는 핵심 내용 파싱](src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisKeyPoints.java)과 [보고서 준비 테스트](src/test/java/com/publicmonitor/backend/domain/report/service/ReportPreparationServiceTest.java)
- [초안 API](src/main/java/com/publicmonitor/backend/domain/document/web/controller/ProposalWriteController.java)와 [사용자별 저장 및 복원](../docs/DATABASE.md#분석-당시와-초안-작성-당시)
- [신청 자격](src/test/resources/participation-conditions/README.md)과 [제출서류](src/test/resources/submission-documents/README.md) 회귀 자료
