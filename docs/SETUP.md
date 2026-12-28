# 로컬 개발 환경 구축

[GovInsight](../README.md) · [기능](FEATURES.md) · [설계](DESIGN.md) · [AI](AI.md) · [데이터](DATABASE.md) · [설치](SETUP.md) · [계획](PLAN.md)

Windows PowerShell에서 저장소 루트를 기준으로 진행합니다. **화면 빌드와 단위 테스트만 할 때는 Oracle 계정이나 실제 모델 키가 필요하지 않습니다.** 전체 서비스 실행과 분리해 [테스트 명령](#외부-연결-없이-검증하기)을 사용할 수 있습니다.

## 1. 준비물

| 구성 | 기준 | 확인 명령 |
| --- | --- | --- |
| 프런트엔드 | Node.js 22.12 이상과 npm 권장 | `node --version`, `npm --version` |
| 백엔드 | JDK 21과 저장소의 Gradle Wrapper | `java -version`, `javac -version` |
| AI | Python 3.12와 Playwright Chromium | `py -3.12 --version` |
| DB | 접속 가능한 Oracle과 개발용 스키마 | 접속 주소의 호스트·포트·서비스명과 계정 확인 |

기관 수집에는 외부 사이트 접근이, 실제 AI 분석에는 사용 가능한 모델과 API 키가 필요합니다. OCR·분석·초안 생성은 비용이 발생할 수 있습니다. Telegram과 이메일은 선택 사항입니다.

## 2. 의존성과 설정 파일

다음 명령은 기존 설정 파일을 덮어쓰지 않습니다. 이미 사용하는 가상환경이 있으면 생성 단계를 건너뜁니다.

```powershell
# 저장소 루트
npm --prefix frontend ci

if (!(Test-Path ai/.venv/Scripts/python.exe)) {
    py -3.12 -m venv ai/.venv
}
.\ai\.venv\Scripts\python.exe -m pip install -r ai/requirements-dev.txt
.\ai\.venv\Scripts\python.exe -m playwright install chromium
.\ai\.venv\Scripts\python.exe ai/scripts/install_hwp_renderer.py

if (!(Test-Path ai/.env)) {
    Copy-Item ai/.env.example ai/.env
}
if (!(Test-Path backend/src/main/resources/application.properties)) {
    Copy-Item backend/src/main/resources/application.properties.example backend/src/main/resources/application.properties
}
```

### 백엔드

[설정 예시](../backend/src/main/resources/application.properties.example)를 복사했다면 백엔드를 실행할 터미널의 환경변수 또는 로컬 설정 파일에 값을 넣습니다. 기존 파일에 고정값이 있다면 예시의 변수 이름이 그대로 적용되는지 먼저 확인하세요.

| 변수 | 준비할 값 |
| --- | --- |
| `DB_URL`, `DB_USERNAME`, `DB_PASSWORD` | Oracle JDBC 주소와 계정. 예시 주소의 서비스명은 `XEPDB1`입니다. |
| `JWT_SECRET` | 최소 32바이트의 무작위 서명 키. 환경을 재시작해도 같은 값을 사용합니다. |
| `LOCAL_ADMIN_ENABLED` | 초기 관리자 생성 때만 `true`로 설정합니다. 기존 계정은 덮어쓰지 않습니다. |
| `LOCAL_ADMIN_LOGIN_ID`, `LOCAL_ADMIN_PASSWORD` | 최초 로그인에 사용할 관리자 ID와 비밀번호 |
| `PYTHON_MONITORING_BASE_URL` | 기본 `http://localhost:8000`. FastAPI가 실행되는 주소입니다. |

### AI

[AI 환경변수 예시](../ai/.env.example)를 복사한 `ai/.env`에서 `OPENAI_API_KEY`와 기능별 모델을 설정합니다. 백엔드 콜백 주소는 `SPRING_BOOT_BASE_URL`이며 기본은 `http://127.0.0.1:8080`입니다. 서비스 주소를 변경했다면 양쪽 설정과 [Vite 프록시](../frontend/vite.config.ts)를 함께 확인합니다.

실제 키나 계정은 예시 파일, 코드, PR 화면에 넣지 않습니다. `git check-ignore ai/.env backend/src/main/resources/application.properties`에서 두 경로가 모두 출력되는지 확인할 수 있습니다.

## 개발 DB 선택

| 사용 상황 | `ddl-auto` | 동작 |
| --- | --- | --- |
| 개발 중 엔티티 변경 반영 | `update` | 누락된 테이블·컬럼 등의 갱신을 시도합니다. |
| 기존 스키마로 재실행 | `none` | 자동 변경을 끕니다. 예시 설정의 기본값입니다. |
| 기존 스키마 검사 | `validate` | 매핑이 맞지 않으면 시작할 때 오류를 냅니다. |
| 초기화해도 되는 전용 DB | `create` | **기존 데이터를 삭제하고** 엔티티 기준으로 다시 생성합니다. |

공고와 분석 결과가 있는 DB라면 초기화 명령을 사용하지 마세요. `update`도 변경 전 백업과 매핑 확인을 권장합니다. [데이터 모델과 기존 SQL의 용도](DATABASE.md#개발-db-관리)

## 3. 서비스 실행

각 터미널을 저장소 루트에서 시작합니다. 아래 백엔드 예시는 로컬 개발 DB의 엔티티 변경을 반영합니다. 이미 스키마가 준비됐다면 `update`를 `none`으로 바꿀 수 있습니다.

**터미널 A · 수집과 AI**

```powershell
Set-Location ai
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**터미널 B · 백엔드**

```powershell
Set-Location backend
.\gradlew.bat bootRun --args="--spring.jpa.hibernate.ddl-auto=update"
```

**터미널 C · 웹**

```powershell
Set-Location frontend
npm run dev
```

## 4. 연결 확인

1. [AI 상태](http://127.0.0.1:8000/health)에서 `{"status":"UP"}`을 확인합니다. 이 응답은 서버 기동 여부만 알려줍니다.
2. [백엔드 API](http://localhost:8080/swagger-ui.html)와 [웹 화면](http://localhost:5173)을 엽니다. 관리자 계정으로 로그인한 뒤 설정 화면에서 회사 정보를 확인합니다.
3. 기존 DB라면 감지된 게시글에서 저장 결과를 먼저 확인합니다. 실제 수집을 시작하기 전에는 예약과 발송 설정, 모델 사용량을 확인하세요.
4. 작업을 마치면 각 실행 터미널에서 `Ctrl+C`로 종료합니다.

## 외부 연결 없이 검증하기

의존성과 Gradle 캐시를 준비한 뒤 저장소 루트에서 실행합니다. 백엔드 테스트는 H2를 사용하며 외부 서비스는 대체 객체로 검증합니다. AI 수집기 테스트에는 앞서 설치한 Chromium이 필요합니다.

```powershell
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build

Push-Location backend
try {
    .\gradlew.bat test --offline
} finally {
    Pop-Location
}

Push-Location ai
try {
    .\.venv\Scripts\ruff.exe check .
    .\.venv\Scripts\python.exe -m pytest -q
} finally {
    Pop-Location
}
```

Gradle 캐시가 비어 있다면 네트워크에 연결한 상태에서 `backend` 폴더의 `.\gradlew.bat test`를 먼저 실행합니다. [프런트엔드 브라우저 테스트](../frontend/README.md#검증)는 모의 API와 배포용 빌드를 사용해 별도로 실행합니다.

### 한글 문서 렌더링 통합 테스트

기본 pytest 실행에서는 HWP·HWPX 렌더링 검증을 건너뜁니다. Chromium과 [한글 렌더러](../ai/scripts/install_hwp_renderer.py)를 설치한 뒤 저장소 루트에서 아래 명령을 실행합니다. 실행이 끝나면 환경변수를 원래 값으로 되돌립니다.

```powershell
Push-Location ai
$previousRendererSetting = $env:HWP_RENDERER_INTEGRATION
try {
    $env:HWP_RENDERER_INTEGRATION = '1'
    .\.venv\Scripts\python.exe -m pytest -q tests/domains/monitoring/test_hwp_renderer_integration.py
} finally {
    $env:HWP_RENDERER_INTEGRATION = $previousRendererSetting
    Pop-Location
}
```

## 문제 해결

| 증상 | 먼저 확인할 곳 |
| --- | --- |
| 웹은 열리지만 로그인이 실패함 | 8080 포트, 관리자 생성 여부, DB 연결, JWT 설정 |
| `ORA-00942` 또는 컬럼 오류 | 접속한 스키마와 엔티티 일치 여부, 실제 적용한 DDL 설정 |
| AI 서버가 열리지만 분석 실패 | [AI 설정](../ai/README.md#분석-설정)의 모델 권한·시간 제한과 양방향 주소 |
| 한글 첨부의 쪽수가 보이지 않음 | Chromium, 한글 렌더러, 폰트, 파일 판독 상태와 쪽별 텍스트 보유 여부 |

[프런트엔드](../frontend/README.md) · [백엔드](../backend/README.md) · [수집·AI](../ai/README.md)
