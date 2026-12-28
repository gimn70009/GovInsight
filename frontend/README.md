# GovInsight 웹

[프로젝트](../README.md) · [전체 설치](../docs/SETUP.md) · [기능과 점수](../docs/FEATURES.md)

React와 TypeScript로 만든 관리자 화면입니다. Vite가 개발 서버와 빌드를 담당하며, 브라우저는 Spring Boot의 `/api`를 통해 데이터를 조회합니다.

## 실행

Node.js 22.12 이상을 권장합니다. 아래 명령은 `frontend`에서 실행합니다.

```powershell
npm ci
npm run dev
```

[개발 서버](http://localhost:5173)는 5173 포트를 고정으로 사용합니다. [vite.config.ts](vite.config.ts)의 `/api` 요청은 `http://localhost:8080`으로 전달됩니다. 로그인과 저장 데이터 조회에는 백엔드가 필요합니다.

## 화면과 코드

| 경로 | 담당 화면 | 구현에서 확인할 부분 |
| --- | --- | --- |
| `/login` | [관리자 로그인](src/pages/LoginPage.tsx) | 인증 성공 후 세션과 경로 전환 |
| `/monitoring` | [모니터링](src/pages/MonitoringPage.tsx) | 게시판, 실행 이력, 예약과 대기 상태 |
| `/documents` | [감지된 게시글](src/pages/DocumentsPage.tsx) | 검색, 북마크, 분석 상태 갱신과 상세 탭 |
| `/reports` | [보고서 발송](src/pages/ReportDeliveryPage.tsx) | 채널별 수신자와 발송 이력 |
| `/settings` | [설정](src/pages/SettingsPage.tsx) | 회사 정보, 기회점수 기준, 분석 설정 |

[라우터](src/App.tsx)가 세션을 확인하고 [API 클라이언트](src/api/client.ts)가 요청 헤더와 오류를 처리합니다. 일반 응답은 [types.ts](src/api/types.ts), 회사 설정은 [evaluationSettings.ts](src/api/evaluationSettings.ts)를 확인하세요.

기존 `/telegram` 주소는 `/reports`로 이동합니다. [텔레그램 수신자](src/components/TelegramRecipients.tsx)와 [이메일 수신자](src/components/EmailRecipients.tsx)는 채널별 설정과 테스트 발송을 담당합니다. 두 채널의 이력 조회와 수신자별 재전송은 [보고서 발송 화면](src/pages/ReportDeliveryPage.tsx)에서 처리합니다.

## 게시글 화면을 수정할 때

| 변경할 부분 | 먼저 볼 파일 |
| --- | --- |
| 검색·정렬·북마크 상태와 목록 표시 | [DocumentsPage](src/pages/DocumentsPage.tsx)에서 상태를 관리하고 [DocumentList](src/components/documents/DocumentList.tsx)에서 행을 그립니다. |
| 상세 조회와 탭 | [DocumentDrawer](src/components/documents/DocumentDrawer.tsx)가 조회와 자동 갱신을 담당하고 [DocumentContent](src/components/documents/DocumentContent.tsx)가 탭을 구성합니다. |
| 공고 분석과 기회 점수 | [DocumentAnalysisTab](src/components/documents/DocumentAnalysisTab.tsx)에서 분석 결과를, [OpportunityScore](src/components/documents/OpportunityScore.tsx)에서 점수와 산정 기준을 표시합니다. |
| 유사 공고와 법률 검토 | [SimilarNoticeComparison](src/components/documents/SimilarNoticeComparison.tsx)에서 공고를 선택하고 [LegalReview](src/components/documents/LegalReview.tsx)에서 근거와 요약을 표시합니다. [브라우저 테스트](tests/documentComparison.browser.py)로 비교 대상을 바꾼 뒤 이전 요약이 남지 않는지 확인합니다. |
| 날짜·파일 크기·변경 영향과 원문 표시 | [documentPresentation.ts](src/utils/documentPresentation.ts)에서 표시용 값을 만듭니다. |

[styles.css](src/styles.css)는 스타일을 불러오는 순서를 정합니다. 공통 규칙은 [기본 레이아웃](src/styles/base.css)과 [공통 UI](src/styles/shared.css), 게시글 화면 규칙은 [기능별 스타일](src/styles/documents)에서 찾을 수 있습니다.

## 화면별 확인 사항

- **신청 자격**은 [회사 조건 표시 로직](src/utils/companyParticipation.ts)에서 서버가 검증한 문장을 추리고 [신청 자격 화면](src/components/ParticipationConditions.tsx)에서 표시합니다. 기존 저장본과의 호환성은 [단위 테스트](tests/companyParticipation.test.mjs)와 [브라우저 테스트](tests/participationRewrite.browser.py)에서 확인합니다.
- **점수와 순위**는 서버에 저장된 값과 분석 당시 가중치를 표시합니다. 화면의 강조 규칙이 점수를 바꾸지 않습니다.
- **사업 제안**은 [상세 탭](src/components/documents/DocumentContent.tsx)에서 생성 상태에 따라 대기 화면, 선택 생성, 이전 저장본, [참여 전략과 실행 계획](src/components/ProposalBrief.tsx)을 표시합니다.
- **제안서 초안**은 [ProposalWriter](src/components/ProposalWriter.tsx)에서 양식별 작성 항목과 수정 요청을 관리합니다. [브라우저 테스트](tests/proposalAttachments.browser.py)로 탭 전환 후 입력값 유지와 새 첨부 판독 결과가 도착했을 때의 동작을 확인합니다.
- **인증·자격**은 [SettingsCertifications](src/components/SettingsCertifications.tsx)와 [카드 스타일](src/components/SettingsRecordCards.css)에서 관리합니다. 상태 선택란은 오른쪽 12px에 화살표를 두고 강제 색상 모드에서 기본 화살표를 사용합니다.
- **접근성**은 키보드 이동, 포커스 복원, 작은 화면의 줄바꿈, 동작 줄이기 설정까지 확인합니다.

## 검증

| 명령 | 확인 범위 |
| --- | --- |
| `npm run lint` | ESLint 규칙 |
| `npm test` | Node 테스트 러너로 `tests/*.test.mjs` 실행 |
| `npm run build` | TypeScript 검사와 Vite 배포용 번들 생성 |
| `npm run preview` | 빌드 결과를 로컬에서 확인 |

브라우저 회귀 테스트는 별도로 실행합니다. 먼저 `npm run build` 후 `npm run preview -- --host 127.0.0.1 --port 4173 --strictPort`를 실행합니다. 다음 명령은 다른 터미널의 `frontend`에서 실행하는 설정 화면 예시입니다.

```powershell
..\ai\.venv\Scripts\python.exe tests/analysisSettings.browser.py
```

[설정 테스트](tests/analysisSettings.browser.py)는 모의 API와 Chromium을 사용합니다. 다른 [브라우저 테스트](tests)는 파일별로 미리보기 주소와 브라우저가 다르므로 상단의 환경변수와 실행 조건을 확인하세요.
