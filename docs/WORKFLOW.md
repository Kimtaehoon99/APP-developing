# Android Studio에서 같은 프로젝트로 계속 개발하기

저장소: https://github.com/Kimtaehoon99/APP-developing
기준 브랜치: `main`

현재 앱 코드가 원격 저장소에 게시되어 있습니다. 이후 수정 사항은 검증 후 커밋·Push하고, 사용자 PC는 같은 프로젝트에서 Pull로 받습니다. 매번 ZIP을 다운로드하거나 새 프로젝트를 만들지 않습니다.

## 처음 한 번 — ZIP 프로젝트에서 Git 프로젝트로 전환

1. PC에 Git이 없다면 Git for Windows를 설치하고 Android Studio를 다시 시작합니다.
2. Android Studio의 시작 화면에서 Clone Repository / Get from Version Control을 선택합니다. 열린 프로젝트에서는 File → New → Project from Version Control을 사용할 수 있습니다.
3. 위 저장소 URL을 입력하고 기존 ZIP 폴더와 다른 새 폴더를 지정해 Clone합니다. 비공개 저장소라면 본인의 GitHub 계정으로 로그인합니다. 토큰이나 비밀번호를 채팅에 붙여넣지 마세요.
4. 복제된 프로젝트의 `main` 브랜치를 엽니다. Gradle Sync가 끝나면 이 폴더를 앞으로 계속 사용합니다.
5. 기존 백엔드를 Ctrl+C로 종료한 뒤, 기존 프로젝트의 `.runtime` 폴더를 새 프로젝트 루트에 복사합니다. 기존 폴더는 백업으로 보관하세요. 서버가 DB를 사용하는 동안 복사하거나 새 DB로 덮어쓰지 마세요.
6. 새 프로젝트 폴더의 터미널에서 서버를 실행합니다.

```powershell
py -3 backend/server.py --db .runtime/demo.db --seed-demo
```

7. 기존 Android 가상 기기를 선택하고 `app`을 Run합니다. 앱 테스트 주소는 `http://10.0.2.2:8787`로 고정되어 있습니다.

기존 데이터가 필요하지 않다면 5번의 DB 복사 없이 새 테스트 DB를 생성해도 됩니다.
개인적으로 수정한 코드가 있다면 새 프로젝트와 비교해 필요한 변경을 옮기고, 기존 폴더를 삭제하지 마세요.

## 다음 수정부터 — 같은 프로젝트에서 Pull → Run

Cloud에서 수정본 Push가 완료됐다는 안내를 받은 후, PC에서 Git → Pull을 실행합니다.
터미널에서는 다음 명령으로 원격의 `main`을 받을 수 있습니다.

```powershell
git pull --ff-only
```

- 앱 코드 수정: Pull → Run
- Gradle 설정 수정: Pull → Sync → Run
- 백엔드 코드 수정: Pull → 기존 서버 Ctrl+C → 같은 DB 경로로 서버 재실행

PC에서 직접 수정한 파일이 있으면 Pull 전에 변경 목록을 확인하고 커밋하거나 임시 보관하세요. 충돌은 해당 파일을 검토해 해결하며, 강제 초기화로 개인 수정 내용을 지우지 마세요.
항상 PC의 Android Studio에서 빌드하면 같은 로컬 디버그 키를 사용합니다. Cloud APK와 번갈아 설치할 때 생기는 서명 충돌을 줄일 수 있습니다.

## Git에서 제외하는 파일

DB와 사용자 인증자료, `.runtime`, `local.properties`, `.env`, APK, 빌드 캐시는 업로드하지 않습니다. 운영용 비밀값을 커밋하지 마세요.
Git Pull은 코드 동기화이며 자동 설치나 자동 Run은 아닙니다. Cloud의 파일 변경만으로 PC의 파일이 바뀌지는 않으며 Push와 Pull이 필요합니다.
