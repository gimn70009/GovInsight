# GovInsight 기여 가이드

[프로젝트](README.md) · [개발 환경](docs/SETUP.md) · [현재 계획](docs/PLAN.md) · [PR 템플릿](.github/pull_request_template.md)

## 작업 시작

1. [현재 계획](docs/PLAN.md)과 [설계](docs/DESIGN.md)에서 변경할 동작을 확인합니다.
2. `git status -sb`로 기존 변경 사항을 확인합니다. 새 작업은 업데이트한 `develop`에서 목적별로 분리합니다.
3. 수정할 모듈의 README와 테스트를 확인하고 구현과 관련 문서를 함께 갱신합니다.

```powershell
git switch develop
git pull --ff-only origin develop
git switch -c docs/refine-project-guide
```

브랜치 이름은 저장소에서 사용하는 `유형/영문-설명` 형식을 권장합니다. 아래는 예시입니다.

| 작업 | 브랜치 예시 |
| --- | --- |
| 기능 | `feat/notice-comparison` |
| 오류 수정 | `fix/attachment-page-index` |
| 문서 | `docs/refine-project-guide` |
| 개발 환경과 저장소 정리 | `chore/refine-project-docs` |

## 커밋 메시지 형식

커밋 메시지는 다음 형식으로 작성한다.

```text
type: 한글 설명
```

예시:

```text
feat: 모니터링 소스 등록 기능 추가
fix: 게시글 중복 저장 문제 수정
docs: 모니터링 처리 흐름 문서 작성
```

## 커밋 타입

| 타입 | 사용 시점 |
|---|---|
| `feat` | 새로운 기능을 추가할 때 |
| `fix` | 버그를 수정할 때 |
| `docs` | 문서만 추가하거나 수정할 때 |
| `refactor` | 기능 변화 없이 코드 구조를 개선할 때 |
| `test` | 테스트를 추가하거나 수정할 때 |
| `chore` | 프로젝트 구조, 설정 등 기타 작업을 할 때 |
| `build` | Gradle, 의존성, 빌드 설정을 변경할 때 |
| `ci` | GitHub Actions 등 자동화 설정을 변경할 때 |
| `style` | 코드 동작에 영향 없는 형식이나 스타일을 수정할 때 |

## 작성 규칙

- 타입은 영어 소문자로 작성한다.
- 타입 뒤에 콜론과 공백을 넣는다.
- 설명은 한글로 간결하게 작성한다.
- 설명 끝에는 마침표를 붙이지 않는다.
- 한 커밋에는 하나의 목적만 담는다.
- `수정`, `작업`, `변경`처럼 내용이 불분명한 설명만 단독으로 사용하지 않는다.

## 프로젝트 예시

```text
chore: 모노레포 초기 구조 구성
docs: 영역별 개발 지침과 모니터링 아키텍처 작성
feat: 모니터링 소스 등록 API 구현
feat: Python 비동기 수집 작업 접수 기능 구현
fix: 자동 스케줄 중복 실행 문제 수정
refactor: 텔레그램 전송 로직을 별도 서비스로 분리
test: 게시글 변경 감지 단위 테스트 추가
build: Oracle JDBC 의존성 추가
```

## 검증과 문서

| 변경 영역 | 확인할 곳 |
| --- | --- |
| 웹 화면 | [린트·단위 테스트·빌드](frontend/README.md#검증), 데스크톱과 모바일의 사용자 흐름 |
| API·저장 구조 | [Gradle 테스트](backend/README.md#실행과-테스트), 응답 호환성과 기존 데이터 영향 |
| AI·문서 처리 | [pytest](ai/README.md#테스트와-문제-해결), 원문 근거와 미확인 상태, 모델 호출 범위 |
| 문서 | 상대 경로, 제목 링크, 다이어그램, 설치 명령과 설정 기본값 |

변경한 영역에 맞는 검증을 수행합니다. 테스트용 데이터, 기존 저장 결과 재확인, 실제 모델 실행은 구분해 기록합니다. 운영 데이터와 비밀정보는 예시나 캡처에 넣지 않습니다.

## Pull Request 작성

- 제목은 커밋과 같은 `type: 한글 설명` 형식을 사용합니다. [본문 템플릿](.github/pull_request_template.md)의 네 영역을 유지합니다.
- 대상 브랜치와 전체 차이를 확인합니다. 기본 비교 예시는 `git diff --stat origin/develop...HEAD`입니다.
- 최종 동작과 변경 이유, 수행한 검증과 미검증 사유를 간결하게 적습니다.
- 설정·DB·서비스 간 계약에 영향이 있으면 적용 순서와 기존 데이터에 미치는 영향을 설명합니다.
