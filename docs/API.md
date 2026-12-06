# API 계약

JSON, UTF-8, Bearer session 인증. 모든 응답은 Cache-Control: no-store. 데이터 오류 400, 미로그인 401, 권한 부족 403, 없음 404, 중복 409, 크기 초과 413, 요청 제한 429.

| 경로 | 메서드 | 권한 / 동작 |
|---|---|---|
| `/health` | GET | 공개, DB 연결 준비 확인 |
| `/auth/register` | POST | email/password/nickname/role(student,nurse)/consent; pending 계정 생성 |
| `/auth/login`, `/auth/logout` | POST | 세션 생성/폐기 |
| `/me` | GET | 본인의 상태 및 인증 신청 결과 |
| `/verification` | POST | pending; organization/evidence(base64 PNG,JPEG)/consent |
| `/boards`, `/posts?board=&q=` | GET | 인증 회원; 공개 글 및 본인의 검토 대기/반려 글 |
| `/posts` | POST | 인증 회원; board/title/body/privacy_ack; bullying은 pending |
| `/posts/{id}` | DELETE | 작성자 또는 운영자 |
| `/posts/{id}/comments` | GET,POST | 글 접근권한 검사; 공개된 글에만 댓글 등록 |
| `/posts/{id}/like` | POST | 인증 회원; 추천 토글 |
| `/hospitals?q=&region=` | GET | 인증 회원; 목록 및 미검증 범위 안내 |
| `/hospitals/{id}/reviews` | GET | 인증 회원; 개별 급여·작성자 식별자 제외, 3건 이상 집계 |
| `/hospitals/{id}/reviews` | POST | 인증 현직자; rating/body/experience/salary_year/annual_salary/salary_basis/ privacy_ack |
| `/reviews/{id}` | DELETE | 작성자 또는 운영자 |
| `/reviews/{id}/block-author` | POST | 작성자 신원을 공개하지 않고 차단 |
| `/reports` | POST | 인증 회원; target_type(post,comment,review)/target_id/reason |
| `/blocks` | POST | 인증 회원; user_id |
| `/account` | DELETE | 본인; pending도 탈퇴 가능 |
| `/placements` | GET | 인증 회원; 대상·기간·활성 상태에 맞는 광고/채용 |
| `/placements/{id}/click` | POST | 인증 회원; 집계 후 HTTPS URL 반환 |
| `/admin/queue` | GET | 운영자; 인증/태움/신고 대기함 |
| `/admin/verifications/{id}/evidence` | GET | 운영자; 이미지 열람 감사 기록 |
| `/admin/verifications/{id}/decision` | POST | 운영자; decision(approve,reject)/note; 승인 전에 해당 운영자의 증빙 열람 필요 |
| `/admin/posts/{id}/decision` | POST | 운영자; decision(approve,reject) |
| `/admin/reports/{id}/decision` | POST | 운영자; decision(remove,dismiss) |
| `/admin/users/{id}/suspend` | POST | 운영자; 다른 운영자를 제외한 이용자 정지 및 세션 폐기 |
| `/admin/placements` | GET,POST | 운영자; kind(sponsor,job)/audience(all,student,nurse)/sponsor/title/body/url/days/fee |
| `/admin/placements/{id}` | DELETE | 운영자; 구좌 중단 |

서버는 클라이언트의 role/status 필드로 권한을 갱신하지 않습니다. 인증된 nurse만 리뷰를 작성할 수 있고 admin도 간호사로 간주하지 않습니다.
연봉 비교 단위는 병원+간호 경력 연차+기준연도+급여기준이며, 같은 회원은 병원/연도당 리뷰 한 건입니다.
인증은 180일 후 재검토 대상입니다. DB의 재인증 상태 전환은 인증 요청 시 평가됩니다.
신원 확인, 이메일 복구, 실제 결제 처리, 자동 병원 데이터 수집은 이 API에 포함되지 않습니다.
