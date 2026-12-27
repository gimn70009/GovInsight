# 백엔드 실행 안내

Spring Boot가 인증, 모니터링 실행, Oracle 저장·조회, Telegram 발송을 담당합니다. 수집·AI 작업은 Python에 요청합니다.

[프로젝트 소개](../README.md) · [전체 설계](../docs/DESIGN.md)

## 준비

Java 21과 Oracle이 필요합니다. 수집·분석까지 실행하려면 [AI 모듈](../ai/README.md)도 켜야 합니다. 아래 명령은 `backend` 폴더에서 실행합니다.

설정 파일이 없는 경우에만 예시를 복사합니다.

```powershell
if (!(Test-Path src/main/resources/application.properties)) {
    Copy-Item src/main/resources/application.properties.example src/main/resources/application.properties
}
```

환경변수 또는 복사한 로컬 설정에 다음 값을 넣습니다. 로컬 설정·비밀번호·토큰은 커밋하지 않습니다.

| 설정 | 필요한 값 |
| --- | --- |
| `DB_URL`, `DB_USERNAME`, `DB_PASSWORD` | 사용할 Oracle 접속 정보 |
| `JWT_SECRET` | 충분히 긴 무작위 서명 키(최소 32바이트) |
| `LOCAL_ADMIN_ENABLED` | 첫 관리자 생성 시 `true`, 기본 `false` |
| `LOCAL_ADMIN_LOGIN_ID`, `LOCAL_ADMIN_PASSWORD` | 처음 생성할 관리자의 로그인 정보 |
| `PYTHON_MONITORING_BASE_URL` | AI 모듈 주소, 기본 `http://localhost:8000` |

관리자는 활성화한 경우에만, 해당 계정이 없을 때 생성됩니다.

## 실행

개발 DB를 처음부터 다시 준비할 때는 `create`로 현재 엔티티 기준의 테이블과 시퀀스를 생성합니다. 기존 데이터는 초기화되며 별도 SQL 파일은 필요하지 않습니다.

```powershell
.\gradlew.bat bootRun --args="--spring.jpa.hibernate.ddl-auto=create"
```

스키마를 생성한 뒤 데이터를 유지하며 다시 실행할 때는 자동 DDL을 끕니다. 초기화 여부에 맞는 명령 하나를 사용합니다.

```powershell
.\gradlew.bat bootRun --args="--spring.jpa.hibernate.ddl-auto=none"
```

`none`은 테이블을 생성하거나 변경하지 않으므로 현재 엔티티에 맞는 스키마가 준비되어 있어야 합니다.

## 자동 예약의 지연 허용과 대기

예약 전용 스케줄러가 한국 시간 기준 5초마다 확인합니다. 예약 시각을 놓쳐도 기본 5분 안의 미접수 회차는 대기로 등록하며, 자정을 넘겨 확인해도 원래 예약일로 기록합니다.

| Spring 설정 | 기본값 | 설명 |
| --- | --- | --- |
| `app.monitoring.schedule.catch-up-window` | `PT5M` | 최초 대기 등록의 지연 허용 시간. 0보다 크고 24시간 미만이며 종료 경계를 포함 |

예시 설정의 `MONITORING_SCHEDULE_CATCH_UP_WINDOW` 환경변수로 조정할 수 있습니다. 예: `PT10M`. 설정이 없는 기존 설치에는 기본값을 적용합니다.

진행 중인 수동·예약 모니터링이 있으면 대기 한 건을 DB에 유지하고, 완료 또는 실패 후 다음 확인 주기에 실행합니다. **등록된 대기는 5분이 지나거나 서버를 재시작해도 만료되지 않습니다.** 여러 예약 회차가 겹쳐도 한 건으로 합쳐 누적 실행을 방지합니다. 활성 소스가 없으면 소스 활성화까지 기다립니다.

대기 해제와 새 실행 생성은 같은 트랜잭션에 참여하며 기존 Python 접수 HTTP 요청 동안 소스·설정 잠금을 유지합니다. Python 접수 실패는 FAILED 이력으로 남기고 그 대기는 해제합니다. 외부 접수 후 DB 저장 실패에 대한 정확히 한 번 실행 보장은 추가하지 않습니다.

대기 중 수동 실행은 409(`MONITORING_RUN_409_2`)를 반환합니다. 수동 실행을 우선하려면 화면에서 대기를 취소합니다. 자동 실행을 끄거나 저장된 일정을 바꾸면 기존 대기도 취소하며, 같은 설정을 다시 저장하면 유지합니다.

| 메서드·경로 | 내용 |
| --- | --- |
| `GET /api/monitoring-schedule` | 기존 일정과 `pendingScheduledAt`(한국 시간 ISO 시각 또는 null) 조회 |
| `PUT /api/monitoring-schedule` | 기존 요청 형식으로 일정 저장. 응답에는 대기 상태도 포함 |
| `DELETE /api/monitoring-schedule/pending?scheduledAt=2026-10-08T14:00:00` | 화면에서 확인한 대기 한 건 취소 후 갱신된 일정 반환 |

인증이 필요하며 누락·잘못된 취소 시각은 400, 이미 시작했거나 바뀐 대기 취소는 409(`MONITORING_SCHEDULE_409_1`)입니다. 대기 취소는 사용 설정과 해당 회차의 시도 기록을 유지하므로 바로 다시 등록되지 않습니다.

### DB 생성

`ddl-auto=create`로 시작하면 현재 엔티티를 기준으로 `monitoring_schedules.pending_scheduled_at` 컬럼까지 생성됩니다. 별도 SQL은 필요하지 않습니다. 실행 명령은 위의 실행 절을 따릅니다.

`create`는 기존 테이블과 데이터를 초기화합니다. 생성 후 데이터를 유지하며 다시 실행할 때는 `none` 또는 `validate`로 전환합니다. 실제 Oracle 초기화는 이번 코드 작업에서 수행하지 않았습니다.

## 모니터링 시 AI 재분석

기존 Oracle DB에서 스키마 자동 갱신을 사용하지 않는 경우 시작 전에 [analysis-reanalysis.sql](schema/analysis-reanalysis.sql)을 한 번 적용합니다. `analysis_settings`에 공통 설정을 보관하고 `monitoring_runs.reanalysis_enabled`에 수동·예약 실행 생성 시점의 값을 저장합니다. 과거 실행은 꺼짐으로 처리하고 과거 감지 기록의 `document_detections.analysis_action`은 비워 둡니다.

- 관리자용 `GET /api/evaluation-settings/analysis`의 초기 응답 데이터는 `{"revision":0,"reanalysisEnabled":false}`입니다. 같은 경로에 `PUT`으로 조회한 revision과 원하는 값을 전달합니다. 다른 관리자가 먼저 변경했으면 409로 응답하므로 다시 조회합니다.
- 설정은 회사 정보 및 점수 기준의 revision과 독립적입니다. 켜면 매 실행에서 분석 가능한 변경 없는 문서도 전체 분석합니다. 끄면 기존 재사용 및 필요한 갱신 규칙을 따릅니다. 저장만으로 모니터링을 시작하지 않습니다.
- 같은 파일명과 주소에 하나씩 대응하는 첨부의 다운로드 실패는 수집 경고에 남기고 기존 해시와 본문을 보존합니다. 복구 시 마지막으로 확인한 해시와 다르면 수정입니다. 이전 해시가 없거나 동일하면 기존 버전에 반영합니다. 실패했던 첨부 본문을 새로 읽으면 재분석 설정을 꺼도 이번 회차에 전체 분석합니다.
- 감지 목록·상세 응답의 `changeType`은 수집 결과, `analysisStatus`는 저장 결과의 이용 가능 상태, `analysisAction`은 해당 감지의 작업을 나타냅니다. 기존 결과가 있으면 대상 확인 중은 `CHECKING`, 기존 분석 활용은 `REUSED`, 재분석 중은 `REANALYZING`, 재분석 성공은 `REANALYZED`, 실패는 `REANALYSIS_FAILED`입니다. 최초 저장 성공은 `ANALYZED`입니다. 작업 정보가 없으면 null입니다. 이전 성공 결과가 있으면 재분석에 실패해도 `analysisStatus`는 `COMPLETED`입니다.

## 수집 결과 대기 시간과 복구

수집 결과가 유실되거나 AI 프로세스가 중단되어도 다음 자동 실행을 막지 않도록, 수집 단계가 기본 1시간을 넘기면 실행·소스를 실패로 정리합니다. 시작 10초 후부터 1분마다 최대 100건을 확인하며 예약 실행 직전에도 정리합니다. 기존 데이터베이스 스키마를 그대로 사용합니다.

| Spring 설정 | 기본값 | 설명 |
| --- | --- | --- |
| `app.monitoring.collection-recovery.enabled` | `true` | 수집 대기 시간 초과 정리 사용 |
| `app.monitoring.collection-recovery.timeout` | `PT1H` | 접수 시각(없으면 요청 시각) 기준 상한, 예: `PT2H` |
| `app.monitoring.collection-recovery.interval-ms` | `60000` | 복구 확인 간격 |
| `app.monitoring.collection-recovery.initial-delay-ms` | `10000` | 시작 후 최초 확인 대기 |

환경변수는 `APP_MONITORING_COLLECTIONRECOVERY_TIMEOUT`처럼 Spring의 환경변수 표기(점은 밑줄, 하이픈은 제거)를 사용할 수 있습니다. 정상 수집이 오래 걸리면 상한을 늘리세요. COLLECTED 이후 분석·제안 작업은 이 시간 제한 대상이 아닙니다. 만료 후 도착한 결과는 무시하며 Python 작업의 강제 종료·자동 재수집은 하지 않습니다.

`POST /internal/monitoring/collection-results`는 같은 실행의 중복 또는 만료 후 콜백에 HTTP 200과 빈 `data.documents`를 반환합니다. 잘못된 작업 ID는 기존 409 응답을 유지합니다. Python 재시도를 켜기 전에 이 백엔드 변경을 먼저 적용하세요.

## 수정 공고의 비교 입력

내부 분석 요청의 `documents[].previousVersion.attachments`에 직전 버전의 첨부 목록을 전달합니다. 각 항목은 현재 첨부와 같은 `attachmentId`, `fileName`, `extractedText` 형식이며, 파싱 완료 상태의 본문만 포함하고 읽기 실패는 `extractedText: null`로 전달합니다.

- `attachments: []`는 직전 버전에 첨부가 없었다는 뜻입니다.
- 필드 미전달 또는 `null`은 이전 목록을 알 수 없다는 뜻으로 AI가 구형 요청도 수용합니다.
- 파일명이 같은 첨부의 추출 본문을 비교하고 추가·삭제·중복 이름·비교 불가를 구분합니다. 변경 근거와 비교 한계를 기존 분석 입력에 포함하며 화면 응답 형식은 유지합니다.

상세 비교 범위와 제한은 [설계 문서](../docs/DESIGN.md)의 ‘수정 공고의 설명’을 참고합니다.

## 상세 응답의 신청 마감일과 분석 진행 상태

감지 상세 응답에 `analysis.applicationDeadline` 문자열 또는 `null`을 포함합니다. 저장된 `comparisonSummary.applicationDeadline`을 전달하며 기존 데이터에 날짜가 없거나 비교 요약을 읽을 수 없으면 `null`입니다. 프론트는 이 날짜로 접수 종료 여부를 판단하며 일반 요약의 종료 관련 문구를 사용하지 않습니다. DB 스키마 변경은 없습니다.

감지 상세 응답의 `analysisPending`은 같은 문서 버전의 **가장 최근 감지 실행**에서 분석·제안 처리가 진행될 수 있는지를 나타냅니다. 최신 실행이 완료·실패했거나 분석 작업이 `DONE`/`FAILED`이면 `false`이며, 진행 중인 실행의 분석 작업이 `PENDING`/`RUNNING`/`ANALYZED`이면 `true`입니다. 분석 작업 행이 없는 구형 실행은 실행의 진행 상태를 사용합니다. 과거 감지 상세를 열어도 같은 버전의 새 실행을 따라가며 다른 버전의 실행은 영향을 주지 않습니다.

`analysisPending`이 `true`인 동안 `analysis`가 `null`이거나 제안의 `draftStatus`가 `GENERATING`이면 상세를 다시 조회합니다. `false`이면 자동 조회를 종료하고 결과 없음 또는 제안 중단을 안내합니다. 개별 분석 실패나 분석할 본문이 없는 경우는 결과 행을 저장하지 않으므로 `null`을 실패로 단정하지 않습니다. 저장된 분석은 그대로 반환하며 새 필드는 DB 스키마·AI 요청 계약을 변경하지 않습니다.

## 감지 문서·북마크 목록 검색

`GET /api/document-detections`와 `GET /api/bookmarks/documents`는 선택 쿼리 매개변수 `query`(기관·게시판·제목 부분 일치, 최대 500자)와 `priority`(`HIGH`, `NORMAL`, `LOW`)를 받습니다. 생략하면 해당 필터를 적용하지 않습니다. 검색어 앞뒤 공백과 대소문자는 무시하고 SQL 와일드카드 문자는 일반 문자로 처리합니다.

선택한 실행·기간 또는 내 북마크 범위 전체에 조건을 적용한 뒤 DB에서 `page`·`size`로 나누며 건수도 같은 필터 기준입니다. 북마크는 전체 실행 중 내가 저장한 버전의 최신 감지 결과를 한 번씩 표시하는 기존 범위를 유지합니다. 분석 저장 시 기존 산식으로 총점과 우선순위를 함께 계산하며, 목록 조회는 저장된 값만 읽습니다. 세부 점수 CLOB와 전체 후보를 가져와 재계산하지 않습니다. API 응답 형식과 점수 판정 규칙은 유지합니다.

`document_analyses`에 `opportunity_priority`, `opportunity_ranking_version` 컬럼과 `ix_analysis_priority_score` 인덱스가 추가됩니다. 사용 중인 개발 방식대로 `ddl-auto=create`로 시작하면 엔티티 기준으로 생성되므로 별도 SQL은 필요하지 않습니다. `create`는 기존 데이터를 초기화하며, 데이터를 유지하는 DB에서는 새 컬럼·인덱스가 먼저 준비되어 있어야 합니다. `none/validate`는 스키마를 추가하지 않습니다. 이번 구현 작업에서 실제 DB를 초기화하지 않습니다.

기존 행이 있는 경우 백엔드 시작 준비 중 처리 버전이 null 또는 현재 버전(1)보다 낮은 행을 ID 순으로 200건씩 읽고, 행별 짧은 트랜잭션으로 보완합니다. 시작이 중단되어도 완료한 행은 다음 시작에서 건너뛰며, 새 분석 저장이 먼저 끝난 행은 이전 계산으로 덮어쓰지 않습니다. 저장 JSON에서 같은 기준으로 총점·우선순위를 계산하므로 예전 저장 점수와 현재 표시 점수의 불일치도 정리됩니다. 자료 누락·손상 행은 임의 분류하지 않고 기존 총점·미분류를 유지하며, 처리 완료 표시를 남겨 다음 시작 때 다시 검사하지 않습니다. 손상 자료 로그에는 분석 ID·건수만 남깁니다. 기존 보고서·발송 본문은 그대로이고 이후 새 보고서는 정규화된 점수를 사용합니다. AI 재분석이나 새로운 라이브러리는 필요하지 않습니다.

## 모니터링 중복 실행 차단

`POST /api/monitoring-runs`는 REQUESTED/ACCEPTED/RUNNING/COLLECTED 실행이 있으면 HTTP 409와 `MONITORING_RUN_409_1`을 반환합니다. 수동·예약 요청이 동시에 들어와도 DB 잠금으로 새 실행을 하나만 접수합니다. 분석·보고서 생성이 끝나 COMPLETED가 되거나 FAILED로 정리되면 다시 실행할 수 있습니다.

인증된 `GET /api/monitoring-runs/active`의 `data`는 `{ "running": true, "runId": 123, "status": "COLLECTED" }` 형태입니다. 진행 중 실행이 없으면 `running`은 false, 나머지는 null입니다. 실행 목록의 현재 페이지와 관계없이 전체에서 조회합니다. 화면에서는 표시 중 5초마다 확인하고 진행 중 또는 조회 실패 시 실행 버튼을 잠급니다.

중복 실행 차단은 그대로 유지합니다. COLLECTED 상태의 분석·제안 중단은 아래의 DB 작업 기반 복구가 처리합니다.

## API 확인과 테스트

- [Swagger UI](http://localhost:8080/swagger-ui.html): `Public API`는 화면용 API, `Internal API`는 모듈 간 통신입니다.
- `POST /api/auth/login` 응답의 `data.accessToken`을 Swagger의 **Authorize**에 입력하면 인증 API를 확인할 수 있습니다.
- 테스트는 H2와 외부 호출 대체 객체를 사용합니다. 로컬 Oracle·모델·Telegram에 의존하지 않습니다.

```powershell
.\gradlew.bat test
```

<details>
<summary>선택 기능: Telegram 설정</summary>

서버에 `TELEGRAM_BOT_TOKEN`을 설정하고 `/reports` 화면에서 수신자와 발송 여부를 관리합니다. 최초 저장 전 발송 여부는 `TELEGRAM_ENABLED`를 따르며, 수신자는 빈 목록으로 시작합니다. `TELEGRAM_CHAT_ID`·`TELEGRAM_RECIPIENT_NAME`으로 수신자를 자동 등록하지 않습니다. 기존에 저장한 수신자는 유지되며 화면에서 삭제할 수 있습니다.

개인 채팅의 `/start`에 채팅 ID를 답장하려면 `TELEGRAM_COMMANDS_ENABLED=true`로 설정합니다. 봇당 서버 한 대에서만 켜며 다른 `getUpdates` 수신기나 웹훅과 함께 사용하지 않습니다. 받은 ID를 관리 화면에 등록해야 보고서 수신자가 됩니다.

</details>


## Gmail·네이버 이메일 보고서

텔레그램과 이메일은 동일한 사업 요약·검토 내용을 보냅니다. 사업 유형, 담당기관, 사업명, 지원규모, 사업 설명, 제출기한, 기회점수, 종합 검토, 우선 확인사항, 준비 일정과 원문 링크를 기회점수 순으로 구성합니다. 최초 발송 시 이메일용 텍스트·HTML을 DB에 함께 확정하고 모든 채널·수신자·재전송에서 재사용합니다. 이메일은 표 형태의 HTML과 일반 텍스트를, 텔레그램은 같은 텍스트 전체를 전송합니다. 이메일 본문은 그대로 유지하며, 텔레그램 표시에는 공고별 구분선·📌와 주요 항목 이모지만 추가합니다. 텔레그램은 긴 내용을 생략하지 않고 4,096자 이내로 나눠 보내며, 부분 실패 후 명시적 재전송은 성공이 확인되어 저장된 다음 부분부터 진행합니다.

텔레그램 표시 버전 컬럼은 [추가 SQL](schema/telegram-report-format.sql)로 준비합니다. 기존 부분 발송은 이전 분할 기준을 유지하고 새 발송부터 이모지 표시를 적용합니다.

기존 `none/validate` DB에는 백엔드 반영 전에 [추가 컬럼 SQL](schema/report-delivery-content.sql)을 한 번 적용해야 합니다. `monitoring_reports`에 `delivery_text`, `delivery_html` CLOB 컬럼을, `telegram_deliveries`에 `sent_part_count`를 추가합니다. `update` 설정은 다음 시작 시 엔티티 기준으로 컬럼을 추가합니다. 데이터 초기화는 필요하지 않으며 이 작업에서 실제 DB에는 SQL을 실행하지 않았습니다. 이미 발송한 과거 내용은 자동 변경되지 않고, 스냅샷이 없는 기존 보고서는 다음 발송·재전송 때 내용을 확정합니다. 확정된 보고서는 이후 분석·템플릿 변경에도 같은 발송 내용을 유지합니다.

`/reports`에서 이메일 수신자를 등록하고 테스트 메일을 보낸 뒤 이메일 발송을 켭니다. 발신 서비스는 Gmail 또는 네이버 중 하나를 선택하며, 수신자는 두 서비스와 다른 유효한 이메일 주소를 함께 사용할 수 있습니다.

서버 프로세스의 환경변수로 설정합니다. `APP_EMAIL_*`는 Spring 설정에 직접 매핑되므로 기존 로컬 설정 파일에서도 동작합니다. 예시 설정 파일을 복사한 경우 `EMAIL_PROVIDER`·`EMAIL_USERNAME`·`EMAIL_PASSWORD`·`EMAIL_SENDER_NAME`도 사용할 수 있습니다. 비밀번호는 코드·문서·Git에 저장하지 않습니다.

| 환경변수 | 값 |
| --- | --- |
| `APP_EMAIL_PROVIDER` | `GMAIL`(기본) 또는 `NAVER` |
| `APP_EMAIL_USERNAME` | 전체 발신 이메일 주소. SMTP 인증 및 From 주소로 사용 |
| `APP_EMAIL_PASSWORD` | 서비스에서 발급한 앱 비밀번호 |
| `APP_EMAIL_SENDER_NAME` | 표시 이름. 기본 `GovInsight` |

- Gmail은 2단계 인증 후 [앱 비밀번호 안내](https://support.google.com/accounts/answer/185833?hl=ko)를 확인합니다. 조직 정책으로 앱 비밀번호를 사용할 수 없는 계정은 이 방식으로 연결할 수 없습니다. OAuth 로그인 연동은 이번 기능에 포함하지 않습니다.
- 네이버는 메일 환경설정에서 IMAP/SMTP 사용 설정과 계정의 앱 비밀번호 요구 사항을 확인합니다. [네이버 공식 연결 안내](https://help.naver.com/service/30029/contents/21351?osType=COMMONOS)를 따릅니다.
- [Gmail 공식 SMTP 안내](https://support.google.com/mail/answer/7104828?hl=ko) 및 네이버 공식 안내의 587/STARTTLS를 사용합니다. 인증·암호화와 서버 인증서 검증을 끌 수 없으며 서버 주소는 선택한 서비스에 고정합니다.
- 설정을 적용하려면 백엔드를 재시작합니다. 화면의 `설정됨`은 인증 정보 등록 여부이며, 실제 연결은 테스트 메일로 확인합니다. 메일 완료는 SMTP 접수를 뜻하므로 수신함·스팸함도 확인합니다.
- 새 `email_settings`, `email_recipients`, `email_deliveries` 테이블 및 이메일 발송 시퀀스가 필요합니다. 기존 `ddl-auto=none` DB에는 자동 생성되지 않습니다. 앞의 개발 DB 초기화 절은 **기존 데이터를 삭제**하므로 데이터 보존이 필요한 DB에 그대로 실행하지 마세요. 이번 작업은 로컬 DB 초기화를 수행하지 않았습니다.

### 이메일 및 통합 이력 API

모든 아래 API는 관리자 JWT를 요구합니다. 기존 `/api/telegram/**` API도 유지합니다. 실제 계약과 검증 제약은 Swagger에서 확인할 수 있습니다.

| 메서드·경로 | 내용 |
| --- | --- |
| `GET /api/email/settings` | version, enabled, configured, provider, senderAddress, senderName, recipients, updatedAt |
| `PUT /api/email/settings` | `{version, enabled, recipients: [{address, name, enabled}]}` 저장. 최대 20개, 주소 최대 254자, 이름 최대 100자 |
| `POST /api/email/test-message` | `{expectedAddress}`에 해당하는 저장된 수신자로 테스트 발송 |
| `POST /api/email/deliveries/{id}/retry` | `{expectedAddress, expectedAttemptCount}` 검증 후 실패한 한 건 재전송 |
| `GET /api/report-deliveries` | page, size(1~100), from, to, channel(ALL/TELEGRAM/EMAIL), status 필터. 보고서별 telegram/email 상태와 발송 수 |
| `GET /api/report-deliveries/{id}` | report, body, telegramDeliveries, emailDeliveries. 수신자별 발송 시각·오류·시도 횟수 |

설정 충돌·이미 처리된 재전송·변경된 수신자는 409, 중복 주소·잘못된 입력·기간은 400, 미설정 계정·발송 꺼짐은 422를 반환합니다. 발신 인증 비밀번호와 SMTP 원본 예외는 응답하지 않습니다.

## 기회 점수와 근거

분석 결과 콜백과 공고 상세 조회의 `opportunity.dimensions[]`는 `type`, `score`, `reason` 외에 선택 항목 `breakdown`을 지원합니다. 세부 항목은 최대 5개이며 `label`, `score`, `maximum`, `description`, `quote`를 포함합니다. 인용이 없으면 빈 문자열이고, 세부 항목이 없는 기존 결과는 빈 목록으로 반환합니다. 세부 합계에는 상한이 적용되기 전 점수가 담기므로 최종 가중 합계는 기존과 같이 각 지표의 `score`를 사용합니다.

`evaluationSettings.data.criteria.roles`는 최대 9개입니다. [선택지 목록](src/main/resources/opportunity-settings-catalog.json)에 지원사업 수혜기업·사업화 추진기업·기술 수요조사 제안기업을 추가했습니다. 사용자가 선택해 저장한 역할만 기존 설정에 추가합니다.

채점 정책 버전 19와 선택 필드 `comparisonSummary.applicationSchedule`은 기존 JSON에 저장합니다. 신규 접수 시작과 마감(`startDate`, `startTime`, `endDate`, `endTime`), 저장 건 수정 마감(`editDeadlineDate`, `editDeadlineTime`)은 ISO 날짜와 지역 시각으로 받습니다. `status`, `requiresPriorSave`, `earlyClosurePossible`은 접수 상태, 사전 저장 조건, 조기 마감 가능성을 나타냅니다. 기존 `applicationDeadline` 문장은 유지합니다. 정책 10에서 수정·저장 문구가 있는 기한을 긴급도에서 놓친 건과 예산 소진 안내에서 같은 마감 날짜를 요약에 반복한 건은 재수집 시 한 번 갱신합니다. 정책 9에서 날짜가 있는 기한과 현재 신청 가능·불가, 접수 종료, 과거형 기한 또는 수정 제출 문구가 함께 있는 결과를 다음 수집 시 한 번 갱신합니다. 정책 8에서 과업·역할 일치와 낮은 산업 점수, 관련 실적·과업 일치와 기술 대응 0점, 설비와 시설·입주 혼동이 기록된 결과는 다음 재수집 시 한 번 갱신합니다. 기존 가중치는 유지합니다. 정책 4~7의 일부 결과에서 법령이 포함된 기업 유형을 미확인으로 처리한 문구, 접수 상태 이중 부정, 지원 내용과 유형 점수의 불일치 또는 과업 예시를 직접 일치로 판단했을 가능성이 보이면 재수집 시 한 번 갱신합니다. 조기 마감 경고 때문에 고정 기한이 누락된 경우도 갱신 대상입니다. 정책 4~6에서 산업 0점과 과업 20점이 함께 기록된 경우와 ‘공급’이 없는 ‘참여기업’ 인용으로 공급기업 역할에 만점을 준 경우는 재분석 옵션이 꺼져 있어도 다음 재수집 시 한 번 갱신합니다. 설정을 저장했고 기존 자격이 추가 검토인 정책 버전 2·3·4의 사업 공고와 제안 요청은 다음 모니터링에서 다시 수집될 때 갱신합니다. 이전 정책에서 기한 뒤 서비스명 등의 붙임표로 긴급도가 기한 미확인으로 처리된 건은 일반 안내도 다시 수집될 때 한 번 갱신합니다. 상세 조회 시에는 기존 점수를 유지하고 누락된 기한과 미반영 사실을 표시합니다. 단순 조회 시 재분석하지 않습니다.

정책 12부터 전체 분석 콜백은 선택 필드 `opportunity.scoringEvidence`에 평가 근거와 입력 식별값을 담습니다. 같은 버전의 변경 없는 문서를 전체 재분석할 때 회사 설정 버전과 채점 정책이 일치하면 저장한 객체를 `documents[].scoringEvidence`로 전달합니다. AI 모듈이 실제 입력의 일치 여부를 다시 검사합니다. 정책 14부터 접수 일정, 설비 사업화, 기술 교육의 판정 기준이 변경되었습니다. 정책 13의 근거를 새 분석에 전달하지 않습니다. 재분석을 꺼두면 버전 13이라는 이유만으로 전체 분석을 다시 실행하지 않습니다.

정책 15에서는 채용·교육 지원과 운영기관 인건비를 구분합니다. 기존 가중치와 점수 상한을 유지합니다. 전체 재분석 시 정책 14의 판단 근거는 재사용하지 않습니다. 재분석이 꺼져 있으면 정책 14라는 이유만으로 다시 분석하지 않습니다.

정책 16은 선택적 협업, 기술 사업화 과업, 실행 가능성 설명의 판정 기준을 반영합니다. 다음 전체 분석에서 이전 정책의 판단 근거를 재사용하지 않습니다. 재분석이 꺼져 있으면 정책 버전 변경만으로 기존 결과를 일괄 갱신하지 않습니다.

정책 17은 현재 모집 단계의 근거와 복수 사업의 신청 기한을 구분합니다. 선택한 사업명은 긴급도 설명에 표시하고 기존 일정 필드에 해당 신청 기간을 저장합니다. 기존 가중치와 재분석 설정을 유지합니다. 정책 16의 근거는 다음 전체 분석에 전달하지 않습니다.

정책 18에서는 기존 `opportunity.scoringEvidence` 객체 안의 `notice`에 채점용 공고 사실과 절차별 인용을 보관합니다. 네 평가 항목, 가중치, 제안 준비안 생성 기준, 신청 자격과 제출 서류의 계약은 유지합니다. 이전 정책의 판단 근거를 다음 전체 분석에 넘기지 않습니다. 재분석이 꺼져 있으면 정책 변경만으로 재분석하지 않습니다.

정책 19는 별도 절차가 포함된 접수 일정과 참고용 첨부파일의 채점 방식을 보완합니다. 요청과 응답 형식은 유지하며, 다음 전체 분석에서 정책 18의 근거를 재사용하지 않습니다. 기존 저장 결과는 그대로 유지합니다.

## 사업 제안 실행안

`proposal.preparation.strategy.keyPhrases`는 선택적인 표시용 객체다. 자동·수동 제안 저장과 공고 상세 조회에 동일한 객체를 사용한다. 기존 준비안 JSON에 포함하며 이전 버전에서는 생략 또는 null일 수 있다. 배열별 한도는 `strategy` 4개, `idea` 5개, `roles` 3개, `materials` 7개, `actions` 5개, `agenda` 3개, `stops` 4개다. 각 구절은 3~40자로 제한한다. 빈 배열은 해당 영역에 강조할 구절이 없다는 뜻이다.

분석·제안 콜백과 문서 상세 응답에서 `proposal.preparation.strategy.plan`은 선택 항목이다. 기존 제안 JSON에 함께 저장한다. 준비안 버전 23과 테이블 구조는 유지한다. 이전 결과의 `plan`은 null일 수 있다.

| 필드 | 값 |
|---|---|
| goal, outcome | 각각 제안 목적과 활용 방안. 근거가 없으면 null |
| steps | 최대 3개의 title, detail |
| writing | 최대 3개의 title, detail, evaluationCriterion(선택) |
| roles | 최대 3개의 participant, responsibility, discussion |
| actions | 우선순위순 최대 5개의 title, detail, suggestedOwner, material, completionCriterion(선택) |

실행안이 있으면 각 목록은 빈 배열을 허용한다. 공고 평가항목과 실행 완료 기준은 이전 저장본에서 null일 수 있다. 최대 5건의 실행 계획을 수신할 수 있도록 백엔드를 먼저 반영한다. 업무 담당과 준비 자료는 AI 제안이며 공식 의무에 포함하지 않는다.

## 분석·제안 중단 복구

수집 커밋 전에 실행별 분석 작업을 DB에 남깁니다. Python 중단·접수 실패·콜백 유실은 최대 3회 재시도하고, 소진되면 실행을 FAILED로 정리해 다음 실행을 허용합니다. 분석 저장 후 제안 결과가 유실된 경우도 포함합니다. 이전 시도 또는 만료된 콜백은 409이며, 완료된 동일 시도는 결과·발송을 반복하지 않습니다.

기본 복구 주기는 10초, 접수 실패 대기는 10초, 처리 임대는 문서 수 × 15분(최소 30분)입니다. `app.analysis.recovery.minimum-lease`와 `per-document-lease`로 조정합니다. 서버 중단 복구에는 모델 재실행 비용이 생길 수 있습니다.

개발 DB를 `ddl-auto=create`로 초기화하면 `AnalysisTask` 엔티티에 따라 테이블·시퀀스·인덱스가 생성되므로 별도 SQL은 필요하지 않습니다. Python·백엔드는 함께 업데이트하세요. 기존 데이터를 유지하려면 스키마 생성 후 `ddl-auto=none`으로 실행합니다. `none/validate`는 새 테이블을 생성하지 않습니다.


문의 안내는 담당별로 이름을 굵게 표시하고 전화·이메일·추가 안내를 별도 행으로 나눕니다. 담당 수를 두 곳으로 제한하지 않으며, 같은 담당 안의 중복 연락처만 정리합니다. 줄이 나뉜 기관명과 후속 번호·이메일의 관계, 내선·상담 시간·제출 조건, 문의 게시판 링크를 유지합니다. 390px에서도 일반 길이의 이메일이 불필요하게 두 줄로 갈리지 않도록 연락처 칸을 확보합니다. 기존 저장 본문의 문서 글머리표는 의미가 있는 조건을 보존하며 정리하고, 참여 역할에 반복된 예산 문장은 금액 영역에 동일한 내용이 확인될 때만 제외합니다.

- 이메일은 모든 공고에서 유형·방식 행을 표시하며 일반 공지의 해당 없음, 사업 공고의 원문 확인 필요, 기존 보고서의 분류 정보 없음을 구분합니다. 문의처의 사업명 표제·중복 담당·전화 전체 괄호·내용 없는 문의 문구를 정리하고 담당별 채널과 제한 조건을 보존합니다. 핵심 요약은 별도 항목에 확인된 금액·일정·방법의 반복을 줄이고 공고 내용과 정책 변경의 핵심 수치를 유지합니다.

## 공고 상세의 참여 조건 분류

GET /api/document-detections/{id} 응답의 participationGuide.categories는 8개 분류를 고정 순서로 제공합니다. 기존 conditions, rules, variants는 유지합니다.

- 분류: { code, label, rows }
- 세부 항목: { code, label, status, entries }. 기본 40개 항목을 항상 반환하며 대응하지 않는 명시 조건은 분류 내부의 OTHER 행에 보존합니다.
- 상태: STATED(근거가 있는 조건), NOT_STATED(확인한 원문에서 기준을 찾지 못함), REVIEW_REQUIRED(원문 미확보·파싱 실패·손상·분류 불확실).
- 조건: { rule, context, relation, relatedCriteria }. rule은 기존 ParticipationRule 구조입니다. context는 분리 전 문장, relation은 LINKED/ALTERNATIVE/null, relatedCriteria는 연결된 세부 항목명입니다. 분리된 수치뿐 아니라 적용 범위·예외·연결 관계를 함께 읽어야 합니다.
- 기업 규모·형태는 업력·매출 등 대상 구분 조건을 유지합니다. 화면은 실제 유형·범위를 첫 문장에 통합하고 표 안내 문구를 숨깁니다. 명사·수치 조각은 완결된 context 문장으로 표시합니다. 수행 요건은 본문의 불릿·절·표 경계를 복원해 의무 문장만 표시하며 같은 조건의 복수 근거는 보존하여 합칩니다.
- 화면은 LINKED 배지와 REVIEW 진단 항목을 숨기고, 미확인 빈 항목을 ‘—’로 표시합니다. ALTERNATIVE 선택 관계와 원문·예외는 유지합니다. 조건은 문법상 안전한 경계에서 분리하며 일정·접수처·제출 목록 전체를 자격으로 사용하지 않습니다.
- 저장 원문 조회 시 계산하므로 DB 마이그레이션·AI 재분석은 필요하지 않습니다. 변경된 백엔드와 프런트엔드를 함께 반영해야 합니다.

참여 조건 분류 응답의 표시문은 조회 시 공통 정제를 거칩니다. 번호·참조 표기와 법령 정의의 혼입을 제거하고 확인된 소제목·유형·수치를 포함한 완결 문장으로 표시합니다. 구조와 단위가 확인된 지원금/자부담 표만 유형별 문장으로 복원하며 불확실한 표는 근거에 유지합니다. 정제 후 동일 조건은 출처를 합치고, 저장 원문·기존 응답 구조·DB 스키마는 바꾸지 않습니다.

## 신청 자격과 제한의 LLM 재작성 (2026-10-21)

앞선 규칙 기반 참여 조건 표시 정책을 대체합니다. 상세 조회는 원문 구역을 보존해 비동기 재작성하고 `participationGuide.rewriteStatus=PENDING/READY/UNAVAILABLE`, `entry.displayStatus=VERIFIED/EVIDENCE_ONLY`를 반환합니다. `conditions/rules`는 호환 자료이며 화면 표시문으로 사용하지 않습니다. 다른 상세 영역의 생성 방식은 그대로입니다.

- Python `POST /internal/monitoring/participation-rewrite`: sources(id, excerpt, group_label, criteria), criteria(code, label, category), business_types. 반환은 statements(source_ids, criterion, text, group_label, supporting_quotes, kind), evidence_only_ids, irrelevant_source_ids, status입니다. 검증 후 조건이 아닌 구역만 irrelevant로 제외합니다.
- 원문 지문과 파이프라인 버전으로 결과를 재사용합니다. 작업자 2개·대기 32개, HTTP 읽기 제한 620초이며 같은 문서 버전의 동시 요청은 합칩니다. 실패 결과도 보관해 상세 조회마다 모델을 반복 호출하지 않습니다. 원문 변경은 새 지문으로 재처리합니다.
- 기존 DB의 `ddl-auto=none/validate` 환경에서는 `schema/participation-rewrite.sql`을 먼저 적용합니다. 로컬 `update` 설정은 백엔드 시작 시 두 nullable 캐시 컬럼을 추가합니다. 기존 문서·분석 데이터 초기화는 필요하지 않습니다. Python·백엔드·프런트엔드를 함께 반영해야 합니다.

참여 조건 재작성은 AI의 `/internal/monitoring/participation-rewrite/stream`에서 검증된 중간 결과를 받습니다. `PENDING`에도 `VERIFIED` 문장이 포함될 수 있고 상세 화면은 처리 완료까지 자동 갱신합니다. HWP/PDF의 같은 원문은 한 번 처리하되 모든 근거를 유지합니다. 후속 장애가 먼저 검증된 문장을 지우지 않으며 최종 결과만 영속 캐시에 기록합니다. 일시적인 `UNAVAILABLE`은 5분 후 재조회나 서버 재시작 시 재시도할 수 있습니다.


## 첨부 쪽수 저장

수집 결과의 선택 필드 [pageTextsJson](../ai/README.md#첨부파일의-쪽별-텍스트)을 `document_attachments.page_texts_json`에 저장합니다. `ddl-auto=none/validate` 환경에서는 [컬럼 추가 SQL](schema/attachment-page-texts.sql)을 먼저 적용합니다. 로컬 `update` 환경은 다음 백엔드 시작 시 추가합니다. 이전 공고는 재수집과 상세 안내 갱신 후 쪽별 대조를 사용합니다. 원본 문서나 기존 분석을 삭제할 필요는 없습니다.

## 제출 유의사항 문맥 정리 (2026-11-04)

제출 안내는 코드가 먼저 서류명·수량과 필수 여부를 추출하고 모델이 누락을 검수합니다. `missingDocuments`는 원문에서 검증한 행 전체를 기준으로 코드가 제목을 만들고 중복을 확인해 원문 순서에 추가합니다. `conditionAdditions`는 원문과 ID를 대조해 기존 서류의 조건만 보완합니다. 기존 서류명·필수 여부·제출 시기는 검수로 바뀌지 않습니다. 개별 설명은 `submissionGuide.documents[].conditions`, 공통 안내는 `submissionGuide.notes`에 표시합니다. 대기·실패 시에도 기존 서류를 유지합니다. `notesStatus`는 PENDING, READY, PARTIAL, UNAVAILABLE 중 하나입니다. 메일용 상세 조회는 새 모델 작업을 시작하지 않습니다.

Python `POST /internal/monitoring/submission-notes`의 [요청·응답과 한도](../ai/README.md#제출-유의사항-전용-문맥-정리-2026-11-04)에 따라 서류별 `conditions`를 함께 보내고 `rewrites`를 받습니다. 서류 ID와 0부터 시작하는 조건 번호가 일치하고 원래 대상·수량·문구 순서가 보존될 때만 표시 문장을 교체합니다. 기존 상세 응답의 `submissionGuide.documents[].conditions` 구조는 유지합니다. 버전별 입력 SHA-256과 최종 결과를 저장하며 동시 조회는 DB의 이전 키 조건으로 선점해 중복 유료 호출을 방지합니다. 실패/중단된 같은 입력을 자동 재시도하지 않습니다.

`document_versions`에 `submission_notes_key`, `submission_notes_json` 컬럼이 필요합니다. 로컬 `ddl-auto=update` 설정은 다음 시작 시 자동 추가합니다. 기존 `none/validate` 환경은 [추가 컬럼 SQL](schema/submission-notes.sql)을 먼저 한 번 적용하세요. 데이터 초기화는 필요하지 않습니다. Python·백엔드·프런트엔드를 함께 반영합니다.

### 공고별 사업 제안 처리

- `POST /api/document-detections/{detectionId}/proposal-prepare`는 회사 적합도 40~59점 공고에 사용한다. 별도 요청 본문 없이 호출한다. 저장본 재사용 또는 생성·저장 성공 시 `data=true`를 반환하고 상세를 다시 조회한다. 대상이 아니거나 생성 도중 재분석된 경우 409, 생성 실패 시 502다. 저장된 설정 버전과 문서 버전으로 `POST /internal/monitoring/proposal-prepare`를 호출한다.
- 60점 이상은 전체 분석 중 자동 생성한다. 40점 미만은 생성 대상에서 제외한다. `draftStatus=STRATEGY_READY`는 신청 자격·제출서류 체크리스트가 없는 활용 전략이다. 제안서 초안 작성 기능은 별도다. `criticalGaps`는 확인할 조건이 없으면 빈 배열일 수 있다.
- `POST /internal/monitoring/proposal-results`의 `partial=true`는 현재 작업을 유지한 채 전달된 공고의 결과만 저장한다. 생략하거나 false이면 최종 전달로 처리하고 기존 보고서 절차를 실행한다. 백엔드를 먼저 배포한 뒤 AI와 프런트엔드를 함께 반영한다.
