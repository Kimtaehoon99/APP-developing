# DAU 1,000 목표 서버 구축안

## 현재 상태

운영용 FastAPI/Uvicorn + PostgreSQL + 비공개 인증파일 저장 인터페이스와 서울 리전 Terraform 구성을 준비했습니다.
**클라우드 계정·결제계정이 없어 유료 리소스 생성, 실제 클라우드 배포, 실제 GCS 접근, HTTPS 공개 접속은 수행하지 않았습니다.**
Terraform은 형식/공급자 스키마 검증만 완료할 수 있습니다. 인증된 `plan`/실제 `apply`는 계정과 비용 승인을 받은 후 진행합니다.
기존 `python backend/server.py ...` SQLite 테스트 서버와 Android Studio의 `http://10.0.2.2:8787`은 유지합니다.

## 기준 구성

| 구성요소 | 초기 설정 |
|---|---|
| API | Cloud Run, 서울 asia-northeast3, 컨테이너당 1 vCPU/1GiB, worker 1 |
| 확장 | 최소 0~1개 선택, 최대 3개, 인스턴스당 동시 요청 8개 |
| DB 연결 | 인스턴스당 API 6개 + 독립 속도제한 연결 2개, 최대 API 합계 24개 + 관리 작업 여유 |
| DB | Cloud SQL PostgreSQL 16, 1 vCPU/3.75GiB, SSD 20GB, 확장 상한 100GB |
| 가용성 | 기본 ZONAL. REGIONAL HA는 비용 검토 후 선택 |
| 백업 | 일일 백업 7개, PITR 7일, 실제 복구 훈련 필요 |
| 인증 파일 | 서울 GCS 비공개 버킷, 공개 접근 방지, 균일 IAM, 버전관리·soft delete 미사용 |
| 보관 | 승인·반려 시 삭제 outbox 처리, 실패 시 재시도. 미검토 7일 + 시간별 정리, GCS 수명주기 7일 |
| 정리 작업 | Cloud Scheduler가 매시 Cloud Run maintenance Job 호출 |
| 관측 | 상태코드·지연 집계 로그, p95 500ms 초과 알림, 예산 50/90/100% 알림 |

이 구성은 수용 인원 보장이 아닙니다. Cloud SQL 초기 사양은 운영 관찰과 실제 부하 측정으로 조정합니다.
최소 인스턴스 0이면 콜드 스타트가 발생하며 로컬 예열 테스트의 지연 수치를 그대로 기대할 수 없습니다.
최대 인스턴스·디스크 확장 제한과 예산 알림은 월 요금의 강제 상한이 아닙니다.

## 예산 비교 — 공급업체의 확정 견적 아님

아래 금액은 구성 선택을 위한 대략적인 월 운영 예산입니다. 현행 Google Cloud 단가·환율·세금을 확정 조회한 견적이 아닙니다.
1개월 730시간, 파일 10GB, 외부 전송 30GB, 낮은 초기 요청량을 가정하며 문자 인증·도메인·인건비·마케팅은 제외합니다.

| 안 | 특징 | 계획 예산/월 |
|---|---|---|
| A 절약형 | API 최소 0, ZONAL DB, 기본 구성 | 약 10만~20만 원 |
| B 상시 대기 | API 최소 1, ZONAL DB | 약 15만~30만 원 |
| C 가용성 강화 | API 최소 1, REGIONAL DB | 약 25만~45만 원 |

최종 승인 전 Cloud Pricing Calculator에 서울 리전과 위 자원량을 입력해 API CPU/메모리·요청, DB CPU/RAM/SSD/백업, GCS/네트워크, Artifact Registry, Scheduler/로그 비용을 별도로 산정하세요.
결제계정 통화와 세금, 무료 크레딧 종료 후 요금을 확인합니다. 비용이 승인되기 전 `terraform apply`를 실행하지 않습니다.
DB를 생성하면 앱 배포 전이라도 DB 비용이 발생합니다.

## 먼저 로컬에서 전체 구성을 확인

Docker Desktop과 Compose가 필요합니다. 기존 SQLite 서버가 8787을 사용한다면 먼저 종료하고, 기존 DB를 보관합니다.

1. `.env.example`을 `.env`로 복사하고 URL-safe 임의 비밀번호를 `POSTGRES_PASSWORD`에 설정합니다. 공개 저장소에 올리지 마세요.
2. `docker compose up --build -d` 실행. DB 준비 → 마이그레이션/앱 권한 부여 → API 시작 순서입니다.
3. `curl --fail http://127.0.0.1:8787/health`로 준비 상태를 확인합니다.
4. `docker compose run --rm api python -m production.cli import-hospitals --file data/hospitals.csv`
5. `docker compose run --rm api python -m production.cli create-admin`로 운영자를 생성합니다. 비밀번호는 숨김 입력입니다.
6. Android Studio 앱을 Run합니다. 가입/인증 테스트는 새 계정으로 진행합니다. **PostgreSQL 운영형에는 데모 계정을 자동 생성하지 않습니다.**

로컬 Docker 파일 저장은 개발용 볼륨입니다. 운영 모드는 `APP_ENV=production`과 실제 GCS 버킷을 요구합니다.
기존 SQLite 데이터를 덮어쓰거나 자동으로 이관하지 않습니다. 운영 이관은 별도 백업·검증 후 수행합니다.
`docker compose down`은 컨테이너를 종료하고 데이터 볼륨은 유지합니다. `down -v`는 데이터를 삭제하므로 실사용 DB에 사용하지 마세요.

## Google Cloud 배포 순서 — 계정/비용 승인 후

### 0. 계정과 권한

Google Cloud 프로젝트와 결제계정, 운영 담당자 이메일이 필요합니다. Cloud Run/SQL/Storage/Secret Manager/IAM/Scheduler/Monitoring/예산을 생성할 권한이 있어야 합니다.
Google Cloud CLI와 Terraform을 설치하고, 사용자 PC에서 `gcloud auth login` 및 `gcloud auth application-default login`으로 인증합니다.
JSON 서비스 계정 키나 비밀번호를 채팅·저장소에 붙여넣지 않습니다. 초기 Terraform state는 민감한 운영 메타데이터로 취급해 접근을 제한하고 Git에서 제외합니다.
팀 운영 전에는 별도의 접근 제한 GCS state backend를 구성합니다.

### 1. 견적·인프라 확인

`infra/gcp/terraform.tfvars.example`을 로컬 `terraform.tfvars`로 복사해 프로젝트/결제계정/이메일을 설정합니다.
`deploy_jobs=false`, `deploy_app=false` 상태로 `terraform init`, `terraform plan`을 검토합니다.
계획과 비용 승인 후에만 `terraform apply`를 실행합니다. DB 인스턴스·비공개 버킷·Secret metadata·Registry·서비스 계정을 만듭니다.
DB 비밀번호는 Terraform에 넣지 않으며 이 단계에는 Secret value도 없습니다.

### 2. 자격증명과 이미지

프로젝트 루트에서 운영 의존성을 설치한 Python 환경을 사용합니다.

```text
python infra/gcp/bootstrap_credentials.py --project PROJECT_ID --instance rn-lounge-pg --connection PROJECT_ID:asia-northeast3:rn-lounge-pg --confirm-create-database-credentials
```

이 명령은 ADC로 DB owner를 생성하고, 무작위 owner/app 비밀번호를 메모리에서 Secret Manager에 바로 저장합니다.
비밀값은 출력·파일·Terraform state에 저장하지 않습니다. 기존 비밀번호를 임의로 재설정하지 않습니다. 일부만 성공한 경우 중단하고 복구를 검토합니다.

Artifact Registry에 `backend/Dockerfile` 이미지를 빌드·게시합니다. 아래 PROJECT_ID/TAG를 실제 값으로 바꾸고 실행합니다.

```text
gcloud auth configure-docker asia-northeast3-docker.pkg.dev
docker build --platform linux/amd64 -t asia-northeast3-docker.pkg.dev/PROJECT_ID/rn-lounge/api:TAG backend
docker push asia-northeast3-docker.pkg.dev/PROJECT_ID/rn-lounge/api:TAG
```

게시 후 불변 이미지 digest를 `image`에 지정합니다. 예:
`asia-northeast3-docker.pkg.dev/PROJECT_ID/rn-lounge/api@sha256:...`
이미지 게시도 클라우드 과금/외부 변경이므로 계정과 비용 승인 후 진행합니다.

### 3. DB 마이그레이션

`deploy_jobs=true`, `deploy_app=false`로 plan/apply 후:

```text
gcloud run jobs execute rn-lounge-migrate --region asia-northeast3 --wait
```

마이그레이션 전용 계정만 owner Secret에 접근합니다. 이 Job이 rn_owner 소유의 rn_lounge DB를 생성하고 스키마를 구성합니다. 기존 DB 소유자가 다르면 자동 변경하지 않고 중단합니다. 앱 계정은 별도의 `rn_app` DB 역할로 DML/sequence 사용만 허용하고 DDL 권한은 부여하지 않습니다.
실패 시 앱을 시작하지 않고 원인을 검토합니다. 마이그레이션은 버전 표와 advisory lock으로 중복 적용을 방지합니다.

병원 초기 목록 가져오기(실행 override이며 정리 Job의 기본 동작을 변경하지 않습니다):

```text
gcloud run jobs execute rn-lounge-maintenance --region asia-northeast3 --args=-m,production.cli,import-hospitals,--file,data/hospitals.csv --wait
```

공식 전수 병원 목록 검증은 별도입니다. 현재 CSV는 81곳의 초기 자료입니다.

### 4. 운영자 생성

운영 담당자 PC에서 공식 Cloud SQL Auth Proxy로 해당 인스턴스를 `127.0.0.1:55434`에 연결합니다.
그 다음 다음 명령을 실행하면 앱 DB Secret을 메모리에서 읽고 숨김 입력으로 운영자 비밀번호를 설정합니다.

```text
python infra/gcp/create_admin.py --project PROJECT_ID --port 55434
```

DB 비밀값을 명령 인자나 터미널에 출력할 필요가 없습니다.

### 5. API 배포·검증

알림 이메일과 결제계정 통화를 검토하고 `deploy_app=true`로 plan/apply합니다.
`terraform output api_url`의 HTTPS 주소에서 `/health`, 실제 가입·인증·권한 차단·파일 삭제를 검증합니다.
Cloud Run 서비스는 앱의 Bearer 인증을 사용하므로 플랫폼 invoker는 공개입니다. `/health`와 가입/로그인을 제외한 데이터는 서버 인증/권한 검사를 거칩니다.
기본 `TRUSTED_PROXY_HOPS=1`은 직접 Cloud Run ingress를 가정합니다. 별도 프록시/LB를 추가하면 전달 헤더 체인을 확인해 수정하세요. 임의 헤더 전체를 로그로 출력하지 않습니다.
실제 GCS IAM 접근, Scheduler 실행, 이메일 알림 수신과 백업 복원도 검증해야 합니다.

앱 release HTTPS 주소 설정 예시:

```text
./gradlew assembleRelease -PproductionApiUrl=https://ACTUAL_CLOUD_RUN_URL
```

Play 배포용 서명은 별도로 설정해야 합니다. debug는 계속 `http://10.0.2.2:8787`로 고정됩니다.

## 성능·운영 검증

[검증 결과](validation/README.md)에 로컬 실행 범위와 결과를 기록합니다. 로그인/파일 업로드/콜드 스타트/실제 서울 리전 네트워크를 포함한 배포 후 검증을 별도로 실시합니다.
초기 운영 목표 예시: 일반 API의 p95 500ms 이내, 오류율 1% 미만. 사용자/콘텐츠 증가, 검색, 로그인 급증, 정리 작업이 겹치는 경우도 관찰합니다.
새 버전 전에는 백업/PITR 상태를 확인하고, DB 변경이 있으면 앱 revision만 되돌려도 호환되는지 검토합니다.

백업 훈련 예시: `pg_dump -Fc`로 로컬 개발 DB를 백업 → 별도 DB에 `pg_restore` → 회원/게시글/리뷰 수·대표 권한 동작 확인. 원본 DB에 덮어쓰지 않습니다.
Cloud SQL의 관리형 복구는 별도 인스턴스로 복원 후 검증합니다. 이 작업에서 실제 Cloud SQL 복구를 실행하지 않았습니다.
인증 이미지 삭제 요청은 outbox로 재시도하며, GCS 수명주기는 삭제 지연/고아 파일에 대한 보완 장치입니다. 배포 중단·스케줄러 실패 시의 보관기간과 백업 보관 정책도 운영 약관에 반영합니다.

## 아직 공개 출시 전에 필요한 항목

실제 클라우드 계정/가격 승인/배포, 운영자 MFA·비밀번호 복구·이메일 소유 확인, 실제 운영자 정보가 들어간 약관/개인정보 처리방침, 인증 업무 기준, 공식 병원 목록 전수 검수, 실기기·클라우드 부하/복구 검증이 남아 있습니다.
현재는 배포 준비 및 로컬 검증이며, DAU 1,000명의 무중단 운영이나 특정 SLA를 보장하지 않습니다.
