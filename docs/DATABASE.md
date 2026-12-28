# 데이터 모델과 저장 경계

[GovInsight](../README.md) · [기능](FEATURES.md) · [설계](DESIGN.md) · [AI](AI.md) · [데이터](DATABASE.md) · [설치](SETUP.md) · [계획](PLAN.md)

**공고 하나를 두 번 수집해도 원문이 같다면 문서 1건, 문서 버전 1건, 감지 이력 2건이 남는다.** 회사 설정이 바뀌어 다시 분석하면 같은 버전의 분석 결과가 갱신된다. 과거에 어떤 보고서를 발송했는지는 그 보고서의 확정본에서 확인한다.

Oracle 테이블은 Spring Data JPA 엔티티를 기준으로 설명한다. 아래 ERD는 읽기 쉽도록 관계를 두 개로 나누고 상태값·인덱스·감사 컬럼은 생략했다. `||`는 한 건, `o|`는 없거나 한 건, `o{`는 0건 이상을 뜻한다.

## 수집과 분석

```mermaid
erDiagram
    monitoring_runs ||--o{ monitoring_run_sources : includes
    monitoring_sources ||--o{ monitoring_run_sources : monitored
    monitoring_sources ||--o{ documents : publishes
    monitoring_run_sources ||--o{ document_detections : records
    documents ||--o{ document_detections : observed
    documents ||--o{ document_versions : versions
    document_versions ||--o{ document_detections : detected
    document_versions ||--o{ document_attachments : includes
    document_versions ||--o| document_analyses : analyzed
    document_versions ||--o| document_detail_snapshots : displayed
    monitoring_runs ||--o| analysis_tasks : schedules
```

| 저장 단위 | 중복을 막는 키 | 의미 |
| --- | --- | --- |
| `monitoring_sources` | `list_url` | 모니터링 대상 게시판 |
| `monitoring_run_sources` | `run_id + source_id` | 이번 실행에서 해당 게시판의 처리 상태와 경고 |
| `documents` | `source_id + original_url` | 같은 게시판의 원문 식별 |
| `document_versions` | `document_id + version_no` | 제목·본문·첨부의 변경 시점 |
| `document_detections` | `run_source_id + document_id` | 감지 시각, 변경 유형, 해당 회차의 분석 작업 |
| `document_attachments` | `version_id + download_url` | 다운로드 결과, 해시, 추출문, 쪽별 텍스트 |
| `document_analyses` | `version_id` | 해당 버전의 최신 분석과 기회 점수, 제안 |
| `document_detail_snapshots` | `version_id` | 화면용 표시 결과와 갱신 상태 |
| `analysis_tasks` | `run_id` | 작업 요청, 시도 ID, 다음 처리 가능 시각 |

`document_versions`의 신청 자격·제출 안내 결과, `document_analyses`의 분석 결과, `document_detail_snapshots`의 화면용 JSON은 수명이 다르다. 표시 방식만 바뀌면 저장 근거를 다시 조합할 수 있다. 추출 입력이나 정책이 바뀌면 해당 작업의 재처리 조건을 판단한다.

[문서 엔티티](../backend/src/main/java/com/publicmonitor/backend/domain/document/entity) · [분석 엔티티](../backend/src/main/java/com/publicmonitor/backend/domain/analysis/entity) · [실행과 예약](../backend/src/main/java/com/publicmonitor/backend/domain/monitoring/entity)

## 사용자별 저장과 공유 범위

```mermaid
erDiagram
    app_users ||--o{ document_bookmarks : saves
    document_versions ||--o{ document_bookmarks : bookmarked
    app_users ||--o{ document_proposal_drafts : edits
    document_attachments ||--o{ document_proposal_drafts : supplies
    monitoring_runs ||--o| monitoring_reports : summarizes
    monitoring_reports ||--o| report_tasks : processes
    monitoring_reports ||--o{ email_deliveries : emails
    monitoring_reports ||--o{ telegram_deliveries : sends
```

| 데이터 | 식별 기준 | 공유 범위 |
| --- | --- | --- |
| 북마크 | 사용자 + 문서 버전 | 사용자별로 저장한 버전 |
| 제안서 초안 | 사용자 + 첨부 + `part_index` | ZIP 내부 항목까지 구분한 작성 결과와 직전 초안 |
| 양식 판독 | `proposal_template_snapshots.input_hash` | 동일 입력의 작성란·인용. 회사 설정과 사용자 초안은 제외 |
| 평가 설정 | `evaluation_settings`와 `evaluation_settings_revisions.settings_revision` | 회사 공통 설정과 분석 당시 설정의 사본 |
| 재분석 설정 | `analysis_settings` | 회사 공통 스위치. 실행 생성 시 `monitoring_runs.reanalysis_enabled`에 복사 |
| 예약 | `monitoring_schedules` | 예약 시각과 대기 중인 회차 |

### 분석 당시와 초안 작성 당시

기본 회사 설정은 revision 0으로 전달한다. 이후 사용자가 저장한 버전을 분석 결과와 연결한다. **선택 생성하는 사업 제안**은 저장된 분석과 당시 설정을 사용한다. **신청서 초안 생성·재작성**은 현재 설정을 사용한다.

| 작업 | 충돌을 막는 방법 |
| --- | --- |
| 분석 재시도 | `analysis_tasks.attempt_id`가 현재 시도와 일치하는 결과만 반영 |
| 상세 갱신 | `revision`과 작업 토큰을 확인한 뒤 표시 결과 교체 |
| 초안 재작성 | 요청 식별자와 저장 버전 확인. 새 결과가 검증될 때까지 저장본 유지 |

[양식 판독](../backend/src/main/java/com/publicmonitor/backend/domain/document/entity/ProposalTemplateSnapshot.java) · [초안](../backend/src/main/java/com/publicmonitor/backend/domain/document/entity/DocumentProposalDraft.java) · [설정 이력](../backend/src/main/java/com/publicmonitor/backend/domain/settings/entity/EvaluationSettingsRevision.java)

## 보고서와 발송 이력

1. 실행별 `monitoring_reports`에 보고서를 저장하고 `report_tasks`에서 생성과 발송 진행 상태를 관리한다.
2. 최초 발송 전에 공통 문안을 `delivery_text`와 `delivery_html`로 확정한다. 같은 보고서를 재전송할 때도 저장된 문안을 사용한다.
3. 이메일은 보고서와 이메일 주소, Telegram은 보고서와 채팅 ID의 조합으로 발송 이력을 분리한다. 설정의 수신자 목록과 실제 발송 이력은 별도로 관리한다.

[보고서](../backend/src/main/java/com/publicmonitor/backend/domain/report/entity) · [이메일](../backend/src/main/java/com/publicmonitor/backend/domain/email/entity) · [Telegram](../backend/src/main/java/com/publicmonitor/backend/domain/telegram/entity)

## 개발 DB 관리

[백엔드 설정 예시](../backend/src/main/resources/application.properties.example)의 기본값은 `none`이다. 개발 시 엔티티 변경을 반영하려면 [설치 가이드](SETUP.md#개발-db-선택)의 실행 옵션을 확인한다.

- `update`는 기존 스키마와 매핑을 대조해 갱신을 시도한다. 컬럼 이름 변경이나 데이터 변환은 별도 검토한다.
- **`create`는 기존 테이블과 데이터를 초기화한다.** 저장된 공고와 유료 분석 결과를 유지할 DB에서는 사용하지 않는다.
- [기존 SQL 디렉터리](../backend/schema)는 과거 스키마별 보완 자료다. 전체 설치 순서로 일괄 실행하지 않는다.
- 제안 양식 판독, 첨부 쪽별 텍스트, 재분석 설정도 각각 엔티티에 매핑돼 있다. `none`과 `validate` 환경에서는 실행 전 스키마 일치 여부를 확인한다.
