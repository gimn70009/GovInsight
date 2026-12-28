# AI가 근거를 찾고 결과를 검증하는 과정

[GovInsight](../README.md) · [기능](FEATURES.md) · [설계](DESIGN.md) · [AI](AI.md) · [데이터](DATABASE.md) · [설치](SETUP.md) · [계획](PLAN.md)

공고는 본문 한 줄에 첨부가 여러 개인 경우도 있고, 여러 사업의 요건이 한 표에 들어 있는 경우도 있다. **어디를 더 읽을지**는 모델이 선택한다. **반드시 읽어야 할 자료, 허용된 도구, 호출 상한, 결과를 저장할 조건**은 코드가 정한다.

## 근거 조사와 생성

```mermaid
flowchart TD
    A["공고 · 첨부 · 회사 정보"] --> B["필수 자료와 범위 결정"]
    B --> C["조회 도구 선택"]
    C --> D["근거 누락 검사"]
    D -->|보완 가능| C
    D -->|조사 종료| E["구조화 응답 생성"]
    E --> F["인용 · 수치 · 범위 검증"]
    F --> G["채점 및 결과 전달"]
    F --> H["미확인 · 실패 구분"]
```

[분석 워크플로](../ai/app/domains/analysis/workflow/graph.py)는 변경 유형별 분기와 검증, 재시도, 종료를 관리한다. 그 안의 [근거 조사 에이전트](../ai/app/domains/analysis/evidence/agent.py)가 자료의 조회 순서를 고른다. 후속 생성 입력에는 실제로 읽은 원문을 넣는다.

| 도구 | 읽는 자료 |
| --- | --- |
| `get_document_content`, `get_attachment_texts` | 현재 공고 본문과 파싱된 첨부의 선택 구간 |
| `get_company_profile` | 전달된 회사 정보와 평가 설정 |
| `compare_previous_version`, `get_previous_analysis` | 수정 공고의 이전 버전 차이와 이전 분석 |
| `search_document_evidence`, `read_document_evidence` | 기본 입력에서 생략된 현재 문서의 표현 검색과 주변 문맥 |

도구는 해당 요청에 제공된 자료만 읽는다. 검색 범위는 현재 문서 내부로 제한한다. 에이전트에는 임의 파일 접근·DB 쓰기·메일 발송 도구를 제공하지 않는다. [도구 정의와 접근 범위 확인](../ai/app/domains/analysis/evidence/tools.py)

긴 첨부에서 중요한 구간이 빠지면 [보완 미들웨어](../ai/app/domains/analysis/evidence/recovery.py)가 허용된 범위의 검색과 읽기를 요구한다. 한도를 소진하면 미해결 항목을 남긴다. 모델이 입력에 섞인 명령을 실행하거나 임의의 URL을 열 수 있는 도구는 제공하지 않는다.

## 문서를 읽는 순서

1. **원문 추출**　[파서](../ai/app/domains/monitoring/parsers)가 PDF·HWP·HWPX·DOCX·XLSX와 ZIP 내부 문서의 텍스트와 표를 읽는다. 일부 파일이 실패해도 다른 파일에서 확보한 근거는 유지한다.
2. **선택적 OCR**　스캔 자료나 표의 가독성이 부족하면 HWP·HWPX·PDF에서 필요한 쪽을 고른다. 이미지로만 된 게시글에는 별도 본문 판독 규칙을 적용한다.
3. **쪽수 보존**　PDF와 변환된 한글 파일은 빈 쪽을 포함한 순서를 보존한다. `pageTextsJson`은 근거 위치 대조에, `extractedText`는 분석에 사용한다.
4. **원문 연결**　[쪽수 대조](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/AttachmentPageIndex.java)에서 인용과 페이지를 비교한다. 대응하는 PDF가 검증되면 바로가기를 제공한다. 근거가 약한 경우 쪽수를 추정하지 않는다.

<details>
<summary>이미지 본문과 중복 첨부의 처리 기준</summary>

| 상황 | 처리 기준 |
| --- | --- |
| 텍스트가 없는 게시글 | 본문에 실제 표시된 같은 출처의 JPG·JPEG·PNG·WebP·GIF 가운데 짧은 변 200px, 긴 변 400px 이상을 후보로 선택한다. 아이콘과 숨은 이미지는 제외한다. |
| 세로로 긴 이미지 | [본문 이미지 판독기](../ai/app/domains/monitoring/parsers/body_image.py)가 최대 4개 구역으로 분할한다. 파일당 10MiB, 2,400만 픽셀, 긴 변 24,000px 한도를 적용한다. |
| 일부 구역 판독 실패 | 부분 인식문을 완전한 결과로 저장하지 않는다. 같은 이미지에 이전 유효 추출문이 있으면 유지한다. |
| 같은 이름의 한글 문서와 PDF | 연속 다섯 글자 조합이 각각 100개 이상이고 공통 조합이 더 큰 집합의 75% 이상이면 두 번째 OCR을 생략한다. 파일별 본문과 주소는 유지한다. |

한글 문서에 자격이나 제출서류 문구가 있으면 OCR을 생략해도 쪽수 대조를 위한 로컬 변환을 게시글당 최대 2개 파일까지 시도한다. ZIP 내부 파일과 본문 이미지는 제외한다.

</details>

## 어떤 결과를 믿을 수 있는가

| 대상 | 모델이 제안하는 정보 | 코드로 확인하는 범위 |
| --- | --- | --- |
| 신청 자격 | 주체별 조건, 세부사업, 예외와 인용 | 원문의 연속 구간, 수치, 비교 방향, 사업 범위, 연결된 각주 |
| 제출 안내 | 빠진 서류 후보와 읽기 쉬운 제출 조건 | 원문 행과 서류 ID, 중복, 수량·시기·예외 보존 |
| 기회 점수 | 관심 산업·과업·역할과 공고 사이의 근거 | 회사 설정과 대조, 일정 판정, 배점·상한, 백엔드의 가중 합계 |
| 사업 제안 | 참여 방식, 추천 아이템, 협력 역할, 실행 계획 | 원문 평가 문구와 공식 중단 조건의 출처, 본문과 강조 구절의 일치 |
| 제안서 초안 | 선택 항목의 국문·영문 문안 | 작성란, 원문 지침과 언어, 선택 제목, 응답 형식 |

### 한 표에 두 마감이 있을 때

‘18시까지 신청’과 ‘18시 이전 저장 건에 한해 20시까지 수정 제출’이 함께 있으면 신규 신청에 쓰는 기한은 **18시**다. [접수 일정 판정](../ai/app/domains/analysis/workflow/application_schedule.py)은 신규 접수와 저장 건 수정 마감을 따로 기록한다. 최초 신청 마감을 요약·긴급도·준비 기간 계산에 함께 사용한다. 여러 세부사업의 기한이 충돌하면 공통 기한을 임의로 고르지 않는다.

### 회사에 등록된 정보가 부족할 때

[회사 조건 대조](../ai/app/domains/analysis/workflow/profile_checks.py)는 공고의 필수 요건과 적용 주체를 확인한다. 우대 조건이나 다른 역할의 의무는 분리한다. 인증 상태가 ‘확인 필요’이면 보유 여부가 미확인인 상태로 남는다. ‘보유’로 등록한 경우도 증빙 파일 제출과 심사 통과 여부는 별도다.

<details>
<summary>신청 자격과 제출 안내의 검증 단계</summary>

**신청 자격**

1. 백엔드가 자격 구간과 연결된 표 행·각주·예외를 전달한다. Python은 [추출 스키마](../ai/app/domains/participation/focused.py)와 입력 예산에 맞춰 최대 64개 출처를 선택한다.
2. 모델이 일곱 분야의 조건과 인용을 반환한다. 코드가 원문 안에서 인용의 위치, 세부사업 범위, 수치와 비교 방향을 확인한다.
3. 독립 조건은 분리하고 대안과 정의는 해당 조건에 연결한다. `READY`는 현재 검사를 통과한 상태다. 결과가 비어 있어도 원문에 조건이 없다고 단정하지 않는다.

| 상태 | 해석 |
| --- | --- |
| `PENDING` | 처리 중 |
| `READY` | 현재 검사 통과 |
| `PARTIAL` | 일부 미해결 |
| `UNAVAILABLE` | 결과 제공 불가 |

**제출 안내**

[제출 안내 모듈](../ai/app/domains/submission/service.py)은 백엔드가 먼저 추출한 서류 목록을 검토한다. 모델 호출 한 번에 아래 세 종류의 보완 정보를 받는다.

| 응답 | 검증과 표시 |
| --- | --- |
| `missingDocuments` | 원문의 제출 구역과 행 전체를 확인하고 코드가 서류명을 만든다. 중복 행은 제외한다. |
| `conditionAdditions` | 서류 ID·조건 순번·수량·기한을 대조한다. 기존 서류의 필수 여부와 제출 시기를 유지한다. |
| `notes` | 여러 서류에 공통인 주의사항을 묶는다. |

모델이 반환한 후보 수와 화면에 표시되는 서류 수는 다를 수 있다. 누락이 의심되면 원문 표의 행을 기준으로 [AI 응답](../ai/app/domains/submission/service.py), [백엔드 검증과 병합](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/SubmissionNotesProjection.java), [화면 표시 조건](../frontend/src/utils/businessSummary.ts)을 차례로 대조한다. [저장본 점검 사례](PLAN.md#저장본으로-재현할-문제)

모델이 실패해도 기존 목록은 유지한다. 같은 입력과 정책의 결과를 재사용해 화면 조회마다 유료 검수를 반복하지 않는다.

</details>

### 제안을 생성하고 초안을 작성할 때

- [사업 제안](../ai/app/domains/analysis/proposals/drafting.py)은 자동·수동 모두 제안 한 건에 한 번의 모델 호출을 사용한다. 전략, 아이템, 역할, 작성 방향, 행동, 안건, 중단 기준의 강조 구절도 같은 응답에서 받는다.
- [실행 계획](../ai/app/domains/analysis/proposals/plan_output.py)의 단계·역할·작성 방향은 각각 최대 3건, 우선순위에 따른 준비 행동은 최대 5건이다. 공고 필수사항과 내부 권장 행동을 구분한다.
- [양식 판독](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/ProposalInspectionService.java)은 작성해야 할 칸과 지침을 구분한다. [초안 작성](../ai/app/domains/analysis/proposals/writer.py)은 선택한 항목과 현재 회사 설정을 사용한다. 판독 결과를 공유해도 작성 중인 초안은 사용자별로 저장한다.

<details>
<summary>양식 판독 시 원본 보관과 재작성</summary>

[추가 OCR](../ai/app/domains/monitoring/parsers/proposal_ocr.py)은 수집 프로세스에 원본이 남아 있고 VLM을 사용할 수 있을 때 필요한 HWP·HWPX·PDF를 대상으로 한다. 원본은 메모리에 최대 1시간, 파일당 20MiB, 전체 128개·64MiB 이내로 보관한다. ZIP 내부 파일, 원본 만료, 서버 재시작 또는 판독 실패 시에는 저장된 추출문을 사용한다. 외부 파일을 다시 다운로드하지 않는다.

재작성 중에도 기존 저장본을 보존하며 새 결과가 검증된 경우 교체한다. 요청 식별자와 저장 버전으로 중복 요청·동시 덮어쓰기를 제어하고 직전 초안 복원을 제공한다. [양식과 초안 스키마](../ai/app/domains/analysis/proposals/writing_models.py)가 생성 요청과 응답 형식을 정의한다. [본문 검증](../ai/app/domains/analysis/proposals/writing_validation.py)을 통과한 결과는 [ProposalDraftStore](../backend/src/main/java/com/publicmonitor/backend/domain/document/service/ProposalDraftStore.java)가 저장한다.

</details>

## 호출 한도와 비용

| 범위 | 상한 또는 기본 동작 |
| --- | --- |
| 근거 조사 한 번 | 모델 최대 8회, 도구 최대 8회, 전체 45초 |
| 생략 구간 추가 탐색 | 도구 한도 안에서 최대 2회, 추가 원문 최대 3,000자 |
| 수집 단계의 첨부 OCR | 기본 게시글당 2파일, 파일당 4쪽, 최대 8회. 자동 재시도 없음 |
| 신청 자격 일곱 분야 | 한 번 호출, 재시도 없음. 원문 32,000바이트, 전체 입력 48,000바이트 |
| 양식 판독과 초안 | 파일별 추가 OCR 최대 2쪽. 초안은 최대 32개 항목을 4개씩 처리 |

각 한도는 해당 단계에 적용한다. 공고 전체 비용에는 별도의 구조화 생성, 조건부 검토, OCR과 사용자 요청도 영향을 준다. 모델과 시도별 시간은 [AI 실행 설정](../ai/README.md#분석-설정)을 따른다.

**검증의 한계**　정확한 인용이 있어도 다른 세부사업의 조건을 잘못 연결할 수 있다. 특히 통합 공고에서는 사업명, 신청 주체, 과업이 같은 범위에 속하는지 확인해야 한다. 근거와 날짜를 확인하고 실제 평가 결과나 채택 가능성으로 해석하지 않는다.

[신청 자격 구현](../ai/app/domains/participation/focused.py) · [호출 계측](../ai/app/observability/model_calls.py) · [설정 기반 채점](../ai/app/domains/analysis/workflow/configured_scoring.py)
