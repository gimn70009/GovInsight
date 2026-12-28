# 시스템 설계

[GovInsight](../README.md) · [기능](FEATURES.md) · [설계](DESIGN.md) · [AI](AI.md) · [데이터](DATABASE.md) · [설치](SETUP.md) · [계획](PLAN.md)

GovInsight는 **이번에 무엇을 발견했는지**, **원문이 어떻게 달라졌는지**, **그 원문에서 어떤 분석을 얻었는지**를 따로 기록한다. 같은 공고를 매일 수집해도 실행 이력을 남길 수 있고, 회사 설정이 바뀐 날에는 원문을 복제하지 않고 분석만 갱신할 수 있다.

## 구성과 책임

```mermaid
flowchart LR
    Web["React · TypeScript"] -->|REST · JWT| Boot["Spring Boot"]
    Boot <-->|JPA| DB[(Oracle)]
    Boot -->|작업 요청| Py["FastAPI"]
    Py -->|응답 · 결과 콜백| Boot
    Py --> C["Playwright · 문서 파서"]
    C --> Sites["기관 게시판 · 첨부"]
    Py --> A["LangGraph · 근거 조사"]
    A --> Model["OpenAI API"]
    Boot --> Out["이메일 · Telegram"]
```

| 경계 | 설계 이유 | 구현 진입점 |
| --- | --- | --- |
| 화면 → 백엔드 | 한 API에서 로그인과 권한, 저장된 결과, 처리 상태를 함께 관리한다. | [API 클라이언트](../frontend/src/api/client.ts) |
| 백엔드 → Python | 수집 작업을 접수한 뒤 결과는 별도 요청으로 받는다. 모델 생성과 결과 저장 트랜잭션을 분리한다. | [분석 요청](../backend/src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisJobRequestService.java) · [라우터](../ai/app/api/router.py) |
| Python → 백엔드 | Python은 조회한 근거와 검증한 구조화 결과를 전달한다. Oracle 쓰기와 최신 결과 판정은 백엔드가 맡는다. | [결과 저장](../backend/src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisResultService.java) |
| 백엔드 → 알림 | 보고서 생성과 외부 전송을 분리해 채널별 실패를 추적한다. | [보고서 도메인](../backend/src/main/java/com/publicmonitor/backend/domain/report) |

AI 서버는 [공고 분석](../ai/app/domains/analysis/workflow/graph.py), [사업 제안 생성](../ai/app/domains/analysis/proposals/drafting.py), [양식별 초안 작성](../ai/app/domains/analysis/proposals/writer.py)에서 각각 실행 순서와 실패 처리를 관리한다. 단계별 검증 규칙과 모델 입출력은 [분석 모듈 안내](../ai/README.md#제안과-분석-로직을-수정할-때)에서 확인할 수 있다.

## 실행 한 건의 생명주기

```mermaid
sequenceDiagram
    participant UI as 사용자 화면
    participant B as Spring Boot
    participant D as Oracle
    participant P as FastAPI
    UI->>B: 모니터링 실행
    B->>D: 실행과 대상 게시판 기록
    B->>P: 수집 작업 요청
    B-->>UI: 실행 ID와 상태
    P-->>B: 게시글과 첨부 수집 결과
    B->>D: 버전 판정 및 실행별 감지 저장
    opt 분석 대상이 있는 경우
        B->>P: 원문과 회사 설정으로 분석 요청
        P-->>B: 기본 분석과 제안 진행 상태
        B->>D: 분석 결과 저장
        loop 준비가 끝난 공고별로
            P-->>B: 제안 중간 결과
            B->>D: 해당 공고만 갱신
        end
        P-->>B: 최종 결과 또는 빈 목록
    end
    B->>D: 보고서 처리와 발송 상태 기록
    UI->>B: 실행 및 공고 상세 조회
    B-->>UI: 저장된 결과와 진행 상태
```

- **예약**은 한국 시간 기준이다. 실행이 겹치면 한 회차만 대기시킨다. DB에 저장한 대기는 재시작 후에도 유지한다.
- **수집 완료**인 `COLLECTED`에서는 후속 작업이 남아 있을 수 있다. 분석과 제안, 보고서 처리가 끝난 뒤 전체 실행이 `COMPLETED`가 된다.
- 사용자가 따로 요청한 사업 제안 생성과 제안서 초안 작성은 이미 완료된 모니터링을 다시 실행하지 않는다.

### 분석과 제안을 나눠 저장하는 이유

한 회차에 여러 공고를 수집하면 첨부 분량과 제안 생성 여부에 따라 처리 시간이 달라진다. 사용자는 먼저 끝난 분석부터 검토할 수 있어야 하고, 보고서에는 같은 회차의 결과가 모두 필요하다.

1. Python이 기본 분석과 제안 진행 상태를 먼저 전달한다. 백엔드는 이 결과를 저장해 상세 화면에 제공한다.
2. 제안이 완성되면 Python이 `partial=true`로 보낸다. 백엔드는 해당 공고의 제안만 갱신하고 보고서 생성을 보류한다.
3. 마지막 콜백에서 분석 작업을 마치고 보고서 처리를 시작한다. 제안 대상이 없는 회차도 빈 목록으로 완료를 알린다.

재시도 후 이전 응답이 늦게 도착하면 백엔드는 현재 시도 ID와 대조해 반영 여부를 결정한다. [결과 저장 코드](../backend/src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisResultService.java)와 [부분 저장 테스트](../backend/src/test/java/com/publicmonitor/backend/domain/analysis/service/AnalysisResultServiceTest.java)에서 중간 결과가 완료 이벤트를 발생시키지 않는지 확인할 수 있다.

## 공고가 바뀌었는지 판단하는 방법

하나의 게시판에서 같은 원문 URL을 다시 발견하면 제목·본문·첨부 정보와 파일 해시를 비교한다. 핵심은 **파일을 못 읽은 것과 실제로 바뀐 것을 구분하는 일**이다.

| 관찰한 상황 | 문서 버전 | 분석 처리 |
| --- | --- | --- |
| 처음 발견한 공고 | 첫 버전 생성 | 읽을 수 있는 본문·첨부를 분석 |
| 제목·본문 또는 파일 내용 변경 | 새 버전 생성 | 직전 버전과 비교해 변경 전후와 영향을 설명 |
| 같은 첨부의 일시적 다운로드 실패 | 파일명과 주소가 하나씩 대응하면 기존 해시와 추출문 보존 | 경고를 남기고 다른 변경은 계속 검사 |
| 실패한 파일 복구 | 마지막 정상 해시와 다르면 새 버전, 같거나 이전 해시가 없으면 기존 버전 보완 | 이전에 읽지 못한 본문을 확보하면 재분석 |
| 원문은 동일하고 회사 설정만 갱신 | 기존 버전 유지 | 설정 버전과 분석 정책을 대조해 갱신 |

첨부 개정본 비교는 같은 이름의 파일이 양쪽에 하나씩 있을 때 수행한다. 중복 이름, 추가·삭제, 읽기 실패는 따로 표시한다. [테이블 관계와 고유 키](DATABASE.md)

<details>
<summary>수집 범위와 일부 실패 처리</summary>

기관별 수집 규칙은 [수집기](../ai/app/domains/monitoring/collectors), 기본 게시판은 [MonitoringSourceDefaults](../backend/src/main/java/com/publicmonitor/backend/domain/monitoring/service/MonitoringSourceDefaults.java)에 있다.

- [페이지 이동](../ai/app/domains/monitoring/collectors/pagination.py)은 게시판과 검색 조건을 유지하고 고정 공고의 중복을 제거한다. 단일 상세 주소에는 적용하지 않는다.
- 요청 건수를 채우거나 다음 페이지가 없을 때, 같은 목록이 반복될 때, 소스당 100페이지에 도달할 때 탐색을 끝낸다.
- 일부 상세나 후속 페이지 조회에 실패해도 읽은 게시글을 저장한다. `shortfall`에 요청 건수와 종료 사유를 기록한다. 첫 목록을 읽지 못하거나 선택한 상세가 모두 실패하면 해당 소스는 실패로 처리한다.
- 수집 완료 여부와 기관 게시판 전체의 수집률은 별도로 해석한다.

</details>

## 모니터링 시 AI 재분석

회사 공통 설정의 기본값은 꺼짐이다. 관리자가 전환하면 즉시 저장한다. 수동·예약 실행을 생성할 때 설정을 복사하므로 실행 도중 변경하더라도 같은 작업의 재시도에는 처음 값을 사용한다.

| 설정 | 분석 대상 |
| --- | --- |
| 꺼짐 | 신규·수정, 분석 누락, 첨부 복구, 회사 설정·정책·제안 형식 갱신 대상. 법령 검토만 필요한 경우 해당 부분만 갱신한다. |
| 켜짐 | 이번 실행에서 수집한 버전 중 읽을 본문 또는 첨부가 있는 모든 버전. 같은 버전은 실행 안에서 한 번만 요청한다. |

기존 공고까지 다시 분석하면 모델 비용과 처리 시간이 늘 수 있다. 재분석 중이거나 실패한 경우 직전 성공 결과를 유지한다. 기존 보고서의 발송 내용도 그대로 보존한다.

## 데이터와 상세 조회

웹에서는 [게시글 페이지](../frontend/src/pages/DocumentsPage.tsx)가 검색 조건과 선택한 게시글을 관리한다. [상세 패널](../frontend/src/components/documents/DocumentDrawer.tsx)은 게시글을 닫거나 다른 글로 전환할 때 이전 조회와 갱신 타이머를 정리한다. [법률 검토](../frontend/src/components/documents/LegalReview.tsx)는 현재 공고와 비교 대상의 조합별로 요약 상태를 관리한다.

공고를 여는 요청과 원문을 해석하는 작업은 분리한다. [상세 조회](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/DocumentDetailSnapshotReader.java)는 저장된 신청 자격·제출 안내·사업 유형·담당기관과 진행 상태를 읽는다. [백그라운드 작업자](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/DocumentDetailSnapshotWorker.java)는 원문이나 분석이 바뀐 버전을 다시 처리한다.

- 문서 버전당 표시 결과를 하나만 두고 갱신 중에는 직전 내용을 보존한다.
- 최대 2개를 동시에 처리하며 시도는 최대 3회다. 임대 만료 작업은 다시 가져온다.
- 저장 직전에 revision과 작업 토큰을 검사해 이전 요청이 최신 결과를 덮어쓰지 않게 한다.
- 화면을 구성할 수 있어도 개별 항목의 자료는 부족할 수 있다. [신청 자격과 근거 표시](FEATURES.md#신청-자격과-제출서류)
- 신청 자격 화면은 서버가 검증한 문장을 회사 조건 7개 분야 중 해당하는 항목에 표시한다. 지원 제외 대상과 접수 준비 안내는 별도로 구분하며 이전 저장본의 미검증 문장을 신청 요건으로 사용하지 않는다.

## 실패 처리와 결과 전달

| 장애 | 복구 방식 | 보호할 결과 |
| --- | --- | --- |
| 수집 콜백 유실 | 기본 대기 한도인 1시간을 넘긴 수집 작업을 실패로 정리 | 다음 예약 실행 |
| 분석 서버 중단 | [분석 작업](../backend/src/main/java/com/publicmonitor/backend/domain/analysis/service/AnalysisTaskService.java)의 임대가 만료되면 다시 시도. 최초 실행 포함 최대 3회 | 현재 시도 ID의 결과 |
| 결과 형식 거절 | [전달 클라이언트](../ai/app/domains/analysis/clients/analysis_result_client.py)가 429 외 4xx를 별도 실패 경로로 통지 | 불필요한 모델 재호출 방지 |
| 제안 생성 도중 재분석 | 저장 직전에 분석 시각과 기존 제안을 다시 대조 | 새 분석과 기존 사용자 초안 |
| 알림 전송 결과 불명 | 수신자·채널별 상태를 보존하고 불확실한 전송은 자동 반복하지 않음 | 동일 보고서의 중복 발송 억제 |

외부 전송 성공 직후 DB 기록이 실패할 수 있어 정확히 한 번 수신을 보장하지 않는다. [보고서 저장 및 전송](DATABASE.md#보고서와-발송-이력) · [백엔드 운영 안내](../backend/README.md)

이메일과 Telegram은 `/reports`에서 발송 이력과 상세 조회를 공유한다. 이전 `/telegram` 주소도 이 화면으로 연결된다. 수신자별 재전송은 원래 채널의 API를 사용한다.

발송 상세는 해당 보고서의 `delivery_html`을 읽어 메일을 미리 보여준다. 조회 시 메일을 다시 생성하지 않으며 첨부 로고만 브라우저에서 표시할 수 있게 응답에 포함한다. 화면은 스크립트 실행과 외부 리소스 로딩을 차단한 별도 프레임에 본문을 표시한다. 저장된 HTML이 없는 경우에는 기존 보고서 요약을 표시한다.

## 접근 권한과 구현 한계

사용자 API는 JWT로 인증한다. 회사 평가 설정과 알림 설정, 통합 발송 이력은 관리자 권한으로 관리한다. **현재 `/internal/**` 경로는 사용자 JWT 검사 대상에서 제외된다.** 외부에 노출하지 않고 신뢰할 수 있는 네트워크에서 서비스끼리 통신하도록 구성한다.

기관 사이트의 구조 변화, 스캔 문서, 긴 표의 각주, 여러 세부사업이 섞인 조건은 누락과 오판의 원인이 된다. [근거 검증과 한계](AI.md)에서 모델과 코드의 책임을, [검증 계획](PLAN.md)에서 남은 확인 사항을 설명한다.
