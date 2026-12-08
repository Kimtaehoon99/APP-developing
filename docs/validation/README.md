# 배포 구성의 검증 범위

검증일: 2026-12-08 (KST)

## 수행한 검증

- SQLite API 17개, PostgreSQL API/운영 동작 19개, ASGI 4개, Android JVM 6개가 통과했습니다.
- Android debug APK 빌드와 Lint도 통과했습니다. debug 주소는 `http://10.0.2.2:8787`입니다.
- 컨테이너에서 가입/본인 조회/인증 대기 접근 차단을 확인했고, 별도 DB에 pg_dump/pg_restore 후 병원 81건·합성 회원 1건의 일치를 확인했습니다.
- superuser가 아닌 CREATEDB/CREATEROLE 소유자로 새 DB와 앱 역할을 구성하고, 앱 역할의 DDL이 거부되는 것을 확인했습니다.
- Cloud 세션의 Docker 빌드에는 프록시 신뢰 CA를 BuildKit secret으로 임시 마운트했습니다. TLS 검증을 끄거나 CA를 이미지에 복사하지 않았습니다.


- 기존 SQLite API 통합 테스트와 새 PostgreSQL API 테스트에서 가입/로그인, 인증, 권한, 태움 비공개 처리, 연봉 표본 제한, 신고/차단/삭제, 광고 구좌를 검사합니다.
- PostgreSQL에서는 속도 제한의 트랜잭션 rollback 후 유지/다른 인스턴스 공유와 파일 삭제 outbox의 저장소 실패 후 재시도를 추가로 검사합니다.
- FastAPI ASGI 진입점의 요청 크기 제한, JSON 오류, 인증 대기 권한, health 응답을 검사합니다.
- 컨테이너 구성의 실제 PostgreSQL 연결, migration, 제한된 앱 역할, health, 로컬 백업/복원 검증을 수행합니다.
- Terraform fmt/init/validate는 공급자 스키마까지의 로컬 검증입니다. 인증된 plan/apply 및 클라우드 IAM/네트워크 검증은 아닙니다.

## 부하 테스트

실제 Uvicorn 프로세스와 Docker PostgreSQL 16을 사용했습니다. 합성 회원 1,000명, 합성 게시글 10,000건을 독립 스키마에 만들고 종료 후 삭제했습니다.
실제 사용자·병원 후기·연봉 데이터가 아닙니다. 원본 서비스 DB에는 넣지 않았습니다.

| 목표 부하 | 기간 | 요청 | 실패 | p95 |
|---|---:|---:|---:|---:|
| 10 RPS | 30초 | 300 | 0 | 15.52ms |
| 50 RPS | 30초 | 1,500 | 0 | 12.85ms |

원본 측정값: `load-local-10rps.json`, `load-local-50rps.json`.
워크로드: 글 목록 60%, 병원 목록 20%, 리뷰/연봉 조회 15%, 글 작성 5%.
로그인·이미지 업로드·콜드 스타트는 부하에 포함하지 않았습니다. 서버 시작과 예열 이후 측정했습니다.
로컬 호스트의 API 프로세스/DB이며 Cloud Run 1vCPU/1GiB로 자원을 제한해 측정한 결과가 아닙니다.
30초 테스트는 장시간 안정성 테스트가 아니며 이 수치로 클라우드의 수용 인원이나 SLA를 보장하지 않습니다.

재현:

```bash
python -m pip install -r backend/requirements-production.txt
# Local disposable PostgreSQL on 127.0.0.1 only. Use your own local test DB credential.
TEST_DATABASE_URL='postgresql://...' PYTHONPATH=backend python -m unittest backend.production.test_postgres.PostgresApiTests -v
PYTHONPATH=backend python -m unittest backend.production.test_asgi -v
TEST_DATABASE_URL='postgresql://...' python backend/loadtest/run.py --rps 10 --seconds 30 --output .runtime/load-10.json
```

원격 DB를 대상으로 테스트를 실행하지 않습니다. 실제 클라우드 환경의 동시 로그인·파일 업로드·복구·삭제 정책은 배포 후 다시 검증합니다.
