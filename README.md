# RN 라운지 — 간호학생·현직자 인증 커뮤니티

Android Kotlin/Jetpack Compose 앱과 실제 HTTP/SQLite 백엔드로 구성된 개발용 MVP입니다.
빈 저장소에서 구현했으며 앱 브랜드는 작업용 명칭입니다. 공개 서비스나 실제 자격 인증 기관으로 배포하지 않았습니다.

## 구현 범위

- 이메일/비밀번호 가입, 학생/현직 간호사 역할, 인증 대기·승인·정지 상태. 인증 전에는 커뮤니티 API에 접근할 수 없습니다.
- 마스킹한 PNG/JPEG 증빙(2MB 이하) 제출, 운영자 이미지 검토와 승인/반려, 증빙 열람 기록. 인증 유효기간 180일.
- 취업 상담, 취업 후기, 태움 신고·상담, 실습·국가고시, 신규 간호사 적응, 교대근무·커리어 게시판.
- 글 검색/작성/삭제, 댓글, 추천, 콘텐츠 신고, 작성자 차단, 운영자 콘텐츠 검토·삭제·계정 정지.
- 태움 접수는 작성자와 운영자에게만 보이며, 운영자가 공개를 승인해야 다른 인증 회원이 볼 수 있습니다. 외부 기관에 자동 전달하지 않습니다.
- 전국 지역별 병원 탐색, 병원별 리뷰. 리뷰 작성은 **서버가 인증된 현직 간호사 여부를 검사**합니다. 가입 요청의 role/status를 믿지 않습니다.
- 연차·기준연도·세전 기본급/수당·상여 포함 총액을 구분한 연봉 입력. 단위는 만원/년. 동일 집단 3건부터 평균/범위 공개. 개별 급여와 작성자 식별자는 리뷰 응답에서 제외합니다.
- 직접 광고·유료 채용 구좌: 운영자 등록/중단, 학생/현직자/전체 노출, 기간 설정, 계약금액 기록, 집계 클릭. 계약금액은 자동 청구되지 않습니다.
- 회원 탈퇴 시 계정, 작성 콘텐츠, 인증 증빙, 개인 광고 클릭 기록 삭제.

## Cloud에서 실행

기존 격리 체크아웃 `/workspace/APP-developing`을 사용하세요. 요청 없이 별도 Git worktree를 만들지 않습니다.

```bash
source /workspace/android-onboarding/env.sh
cd /workspace/APP-developing
python3 -m unittest discover -s backend/tests -v
./gradlew --no-daemon --max-workers=2 testDebugUnitTest assembleDebug lintDebug
python3 backend/server.py --db .runtime/demo.db --seed-demo
```

- **Android Studio 에뮬레이터의 앱 테스트 주소는 `http://10.0.2.2:8787`로 고정합니다.**
- 앱을 재시작해도 같은 주소를 사용합니다. 로그인 화면에서 변경하거나 ‘서버 주소 적용’을 누를 필요가 없습니다.
- Python 서버는 PC의 `127.0.0.1:8787`에서 실행합니다. 서버 바인딩 주소를 `10.0.2.2`로 변경하지 마세요.
- PC에서 준비 확인: `curl --fail http://127.0.0.1:8787/health` → `status: ok`
- 가상 휴대폰에서 준비 확인: Chrome에서 `http://10.0.2.2:8787/health`
- APK: `app/build/outputs/apk/debug/app-debug.apk`

### 사용자 PC의 Android Studio에서 테스트

1. 이 프로젝트를 Android Studio로 엽니다.
2. 같은 PC의 프로젝트 폴더 터미널에서 서버를 실행합니다. Windows에서는 다음 명령을 사용합니다.

```powershell
py -3 backend/server.py --db .runtime/demo.db --seed-demo
```

3. Device Manager에서 Android 가상 기기를 실행하고 `app`을 Run합니다.
4. 앱은 자동으로 `http://10.0.2.2:8787`에 연결합니다. USB 케이블과 `adb reverse` 설정은 필요하지 않습니다.
5. 아래 데모 계정으로 로그인합니다.

`10.0.2.2`는 Android Emulator가 실행 중인 PC의 루프백 주소로 접근하는 별칭입니다.
Cloud 서버는 사용자 PC의 에뮬레이터에 자동 연결되지 않으므로 백엔드도 사용자 PC에서 실행하세요.
세션은 앱 메모리에만 유지하고 비밀번호/토큰은 로컬 설정에 저장하지 않습니다.
실기기·에뮬레이터에서의 UI 동작은 이 Cloud에서 아직 검증하지 않았습니다. API 통합 테스트와 Kotlin 컴파일, APK 패키징, Lint를 검증 대상으로 사용합니다.

### 명시적으로 생성하는 로컬 데모 계정

`--seed-demo`로 실행한 DB에만 생성되며, 정상 서버 시작은 계정을 자동 생성하지 않습니다.

| 계정 | 역할 |
|---|---|
| `student@example.test` | 인증된 학생 |
| `nurse@example.test` | 인증된 현직자 |
| `admin@example.test` | 운영자 |

공통 비밀번호는 **`DemoOnly!2026`** 입니다. 인터넷에 데모 DB를 노출하지 마세요. 예시 게시글은 `[예시]`라고 표시하며 실제 병원 리뷰/연봉/광고 실적을 생성하지 않습니다.
가입 → 증빙 → 운영자 승인 흐름을 확인하려면 데모 계정 대신 새 계정을 등록하세요.

### 일반 로컬 시작 / 운영자 생성

Python 3.10 이상, 외부 Python 의존성 없음. `python3 backend/server.py --db .runtime/local.db`로 시작합니다.
운영자는 별도 명령으로 생성하며, 비밀번호는 터미널의 숨김 입력으로 받습니다.

```bash
python3 backend/server.py --db .runtime/local.db --create-admin operator@example.org
python3 backend/server.py --db .runtime/local.db
```

## Android 도구

현재 검증 환경: JDK 21, Gradle 8.11.1, Android API 36 / Build Tools 35.0.0, AGP 8.10.1, Kotlin 2.1.20, Compose Material 3.
다른 컴퓨터에서는 Android SDK와 JDK를 설치하고 `ANDROID_HOME`을 설정한 다음 `./gradlew testDebugUnitTest assembleDebug lintDebug`를 사용합니다.
Gradle wrapper 배포본의 SHA256을 고정했습니다. Cloud의 SDK/Gradle 프록시·신뢰 저장소는 `env.sh`로 활성화하며 TLS 검증을 끄지 않습니다.

## 대학병원 목록 — 전수 검증 미완료

`backend/data/hospitals.csv`에는 부속·협력병원을 포함한 **81곳의 초기 수동 목록**이 있습니다.
`source_url`은 확인 대상으로 정리한 기관 홈페이지이며, 이 작업에서 실시간 대조한 출처를 의미하지 않습니다.
모든 행은 `curated_unverified` 상태입니다. 병원 폐업/개원/명칭 변경, 대학과의 현재 관계, 전국 누락 여부를 확인하지 않았습니다.
**이 목록을 '대한민국 모든 대학병원 최신 목록'으로 홍보하면 안 됩니다.** 공식 전수 자료 확보와 대조는 미완료 요구사항입니다.
리뷰 공간은 DB의 병원마다 자동 생성되므로 다음 명령으로 목록을 추가·갱신할 수 있습니다.

```bash
python3 backend/server.py --db .runtime/local.db --import-hospitals backend/data/hospitals.csv
```

CSV 필드: `id,name,region,university,source_url,provenance`. 병원 ID는 영구적인 영문 소문자/숫자/하이픈 식별자를 사용합니다.
동일 ID는 갱신하고, 기존 리뷰를 보호하기 위해 목록에서 빠진 병원을 자동 삭제하지 않습니다.
정식 공개 전 대학병원의 범위(부속/교육협력/위탁운영)를 정하고, 공식 기관 목록으로 대조·검수한 파일을 가져와야 합니다.

## 공개 출시 전에 필요한 작업

1. 실제 기관 소속·자격을 판별하는 운영 기준, 재인증·이의신청 절차 수립. 데모 계정은 실제 자격 인증을 대체하지 않습니다.
2. 실제 운영자 정보·연락처를 포함한 약관/개인정보 처리방침과 웹 계정 삭제 안내. 앱 내 현재 안내는 개발용 요약입니다.
3. 병원 목록 전수 검수. 연봉은 자가보고이며 실제 보수를 보장하지 않습니다. 3건 집계는 완전한 익명성을 보장하지 않습니다.
4. HTTPS 운영 API, 암호화 저장장치·백업·보관기한, 접근통제, 중앙 속도 제한·접속 감사, 침해 대응. Python 기본 HTTP 서버는 공개 운영용이 아닙니다.
5. release `API_URL`을 실제 HTTPS 주소로 설정. 현재는 의도적으로 `https://api.invalid`여서 실서비스에 연결되지 않습니다. debug에서만 에뮬레이터 호스트로의 평문 개발 통신을 허용합니다.
6. AdMob 등 광고망 SDK·실제 앱 ID·개인정보 동의 및 광고 정책 검토. 현재는 직접 계약 구좌만 구현했고 광고망과 자동 결제/인보이스 발행은 미연동입니다.
7. 운영자 MFA, 비밀번호 복구/이메일 소유 확인, 게시판 페이지네이션·운영 모니터링, 접근성·실기기 UI 검증을 포함한 출시 점검.

인증 증빙은 DB의 비공개 BLOB이며 승인/반려 즉시 논리 삭제됩니다. 미검토 증빙은 최대 7일 후 API 요청/정리 작업에서 삭제합니다.
정확한 시점에 삭제하려면 `backend/purge_evidence.py`를 매시간 예약 실행하세요. DB는 파일 권한 0600을 사용하며 운영 시 저장장치 암호화는 별도로 제공해야 합니다.
광고 클릭은 이용자·구좌·UTC 날짜별 한 건으로 집계되는 내부 통계이며 광고망이 인정한 과금 실적이나 지원 완료 수가 아닙니다.

## 0.1.1 — 구좌 등록 입력 안내 개선

- 필수 입력이 빠져도 등록 버튼을 누르면 항목별 오류를 표시합니다. 서버 요청 중에만 버튼을 비활성화합니다.
- 광고주/제목/안내 내용의 길이, 정상 HTTPS 링크, 계약금액, 노출 기간을 검사합니다.
- 금액 `100,000`과 앞뒤 공백을 정규화하고 API에는 정수를 보냅니다. 무료 테스트는 반드시 `0`을 입력합니다.
- 서버 오류를 등록 대화상자 안에 표시하고, 여러 요청이 있을 때 처리 중 상태를 유지합니다.
- 입력 검증 JVM 테스트는 `./gradlew testDebugUnitTest`로 실행합니다. 실제 에뮬레이터 조작 검증은 별도로 필요합니다.

## 0.1.2 — Android Studio 에뮬레이터 주소 고정

사용자 요청에 따라 debug API URL을 `http://10.0.2.2:8787`로 고정했습니다.
주소 입력·적용 버튼을 읽기 전용 서버 안내로 교체했습니다. release의 HTTPS 주소 설정은 별도입니다.
기존 개발 PC의 디버그 서명을 유지하려면 수정 소스를 Android Studio에서 빌드하세요.
Cloud APK와 개발 PC APK의 서명이 다르면 덮어쓰기 설치가 불가능하므로, 소스 빌드를 권장합니다.

## 개발 중 수정본 동기화

매번 ZIP을 받는 대신 같은 Android Studio 프로젝트에서 Git Pull 후 Run하는 방식을 사용합니다.
`main` 브랜치에 코드가 게시되어 있으며, 처음 연결과 이후 업데이트 절차는 [개발 동기화 안내](docs/WORKFLOW.md)를 확인하세요.

## DAU 1,000 목표 운영 서버 구성

기존 SQLite 에뮬레이터 서버를 유지하면서 `backend/production`에 FastAPI/Uvicorn + pooled PostgreSQL + 비공개 GCS 인증자료 저장을 추가했습니다.
로컬 Docker 전체 구성은 `compose.yaml`, 서울 리전 Cloud Run/Cloud SQL/GCS 구성은 `infra/gcp`에 있습니다.
**계정과 비용 승인이 없어 실제 유료 클라우드 서버는 아직 생성하지 않았습니다.**
[배포·예산·백업 안내](docs/DEPLOYMENT.md)와 [검증 결과/한계](docs/validation/README.md)를 먼저 확인하세요.
debug 테스트 주소는 `http://10.0.2.2:8787` 그대로이며, 운영 release 주소는 `-PproductionApiUrl=https://...`로 별도 지정합니다.
