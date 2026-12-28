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

## 상세 화면을 수정할 때

- **점수와 순위**는 서버에 저장된 값과 분석 당시 가중치를 표시합니다. 화면의 강조 규칙이 점수를 바꾸지 않습니다.
- **사업 제안**은 [ProposalBrief](src/components/ProposalBrief.tsx)에서 진행 중, 선택 생성, 기존 저장본, 생성 완료를 구분합니다. 후속 응답이 도착해도 선택한 양식과 작성 중인 내용을 유지합니다.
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
