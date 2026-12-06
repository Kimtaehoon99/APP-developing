# Android Studio에서 같은 프로젝트로 계속 개발하기

주요 저장소: https://github.com/Kimtaehoon99/APP-developing

## 처음 한 번

코드를 원격 저장소에 최초 게시한 뒤, Android Studio의 Get from Version Control / Clone Repository에서 위 URL을 사용합니다.
복제된 폴더를 계속 작업 폴더로 사용하세요. ZIP은 매번 받지 않습니다.
PC에 Git이 없다면 Git for Windows를 설치하고 Android Studio를 다시 시작합니다.

기존 ZIP 프로젝트에서 작성한 개인 코드와 `.runtime` DB는 별도로 보존하세요. 서버를 종료한 뒤 DB를 백업·복사하거나, 기존 서버를 그대로 사용합니다.
DB, local.properties, .env, APK, 빌드 캐시는 원격 저장소에 포함하지 않습니다. 운영용 비밀값은 커밋하지 마세요.

## 수정본 받기

Cloud에서 변경 사항을 커밋하고 원격 저장소에 게시한 다음, PC의 같은 프로젝트에서 Git → Pull을 실행합니다.
터미널에서는 `git pull --ff-only`를 사용할 수 있습니다. 파일을 새로 열거나 프로젝트를 다시 만들 필요가 없습니다.
앱 코드는 Pull 후 Run, Gradle 설정이 바뀌었으면 Sync 후 Run합니다.
백엔드 코드도 바뀌었으면 기존 서버를 Ctrl+C로 종료한 뒤 같은 DB 경로로 다시 실행합니다.

```powershell
py -3 backend/server.py --db .runtime/demo.db --seed-demo
```

앱 테스트 주소는 http://10.0.2.2:8787 로 고정되어 있습니다.

PC에서 직접 수정한 파일이 있으면 Pull 전에 Git 변경 목록을 확인하고 커밋하거나 임시 보관하세요.
충돌이 나면 해당 파일을 확인해 해결하며, 강제 초기화로 개인 수정 내용을 지우지 마세요.

항상 PC의 Android Studio에서 빌드하면 같은 로컬 디버그 키를 사용하므로, Cloud APK와 번갈아 설치하며 생기는 서명 충돌도 피할 수 있습니다.
Git을 통한 코드 반영은 자동 설치나 자동 Run을 의미하지 않습니다. Cloud와 PC의 파일은 원격 저장소를 거쳐 동기화됩니다.
