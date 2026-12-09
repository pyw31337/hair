# 렛츠헤어 보안 설정 (2026-12-09 갱신)

> 비밀번호·해시·키 값은 이 문서에 적지 않습니다.

## 현재 상태 한눈에 (2026-12-09 17시 KST 기준)
| 항목 | 상태 |
| --- | --- |
| Firebase Auth 이메일/비밀번호 로그인 | ✅ 켜짐 (`firebase deploy --only auth`로 활성화) |
| 관리자 Auth 계정 `jhair-admin@letshair.app` | ⏳ 아직 없음 — 관리자가 사이트에서 **한 번 로그인하면 앱이 자동으로 만듭니다** |
| `firestore.rules`(최종 규칙) 배포 | ⏸ 보류 — 관리자 Auth 계정이 생긴 뒤 배포 |
| 점검용 매장 문서 `hairShops/audittest1209` | ✅ 삭제 완료 |
| 라이브 사이트 320·390·1280px 예약 화면 | ✅ 정상, 권한 오류 없음 |

### 왜 비밀번호 해시를 그대로 가져오지(import) 못했나
- 앱은 관리자 비밀번호를 PBKDF2-SHA256 **150,000회**로 해시합니다.
- Firebase Auth 가져오기(`auth:import` / uploadAccount)는 PBKDF2 반복 횟수를 **최대 120,000회**까지만 받습니다.
  시험용 계정으로 확인한 결과 서버가 `INVALID_HASH_ROUNDS`로 거부했습니다(시험 계정은 만들어지지 않았고, 실제 계정은 시도하지 않았습니다).
- 평문 비밀번호 없이 반복 횟수를 바꿀 방법은 없으므로, 앱의 **첫 로그인 자동 생성** 흐름을 그대로 씁니다. 비밀번호는 바뀌지 않습니다.

## 관리자 로그인 흐름 (앱 내부)
1. Firebase Auth 매장 관리자 계정(`{shopId}-admin@letshair.app`, 실제 메일함 아님)으로 로그인 시도
2. 계정이 아직 없으면 `hairShops/{shopId}/private/admin` 해시로 비밀번호를 확인하고, **같은 비밀번호로 Auth 계정을 자동 생성**
   (이메일/비밀번호 로그인이 켜져 있어야 함 → 지금 켜져 있음)
3. 이후에는 1번만으로 로그인합니다.

주의: Firebase Auth는 6자 미만 비밀번호로 계정을 만들지 않습니다. 관리자 로그인 뒤에도 계정이 생기지 않으면 비밀번호 길이를 의심하세요(이 경우 비밀번호 변경이 필요하며, 소유자와 상의 후 진행).

## 남은 순서
1. 관리자(제이헤어)가 평소처럼 사이트에서 관리자 로그인을 한 번 합니다. 비밀번호는 같습니다.
2. 계정 생성 확인: `firebase auth:export /tmp/u.json --project letshair-app` 결과에 `jhair-admin@letshair.app`이 있는지(파일은 확인 후 삭제).
3. 최종 규칙 배포(리포 루트): `firebase deploy --only firestore:rules --project letshair-app`
4. 배포 후 확인: 로그아웃 상태 예약 → 뒷번호 4자리 취소 → 관리자 로그인 후 예약자 이름·연락처 표시.
   테스트 예약은 먼 미래 날짜로 만들고 `firebase firestore:delete hairShops/jhair/reservations/<id>` 및 `.../slots/<id>`로 지웁니다.

> 2번 확인 전에 3번을 하면, 아직 Auth 계정이 없는 관리자는 해시 문서를 읽을 수 없어 로그인이 막힙니다.

### 선택지: 임시 규칙 `firestore.interim.rules`
- 최종 규칙과 같지만 `private/admin` 문서 **get 만** 허용합니다(현재 공개 상태와 같은 수준). 관리자 첫 로그인 자동 생성이 막히지 않습니다.
- 예약자 이름·연락처(`reservations`) 공개 읽기, 매장·해시 문서 무단 수정은 **즉시 차단**됩니다.
- 배포: `firebase deploy --only firestore:rules --project letshair-app --config <firestore.rules 경로를 firestore.interim.rules로 바꾼 firebase.json>`
- 관리자 Auth 계정이 생기면 최종 `firestore.rules`로 다시 배포합니다.

## 규칙 검증 (에뮬레이터)
`tests/firestore_rules_emulator.py` — 최종·임시 규칙 모두 18/18 통과(2026-12-09).
```
printf '{ "firestore": { "rules": "firestore.rules" }, "emulators": { "firestore": {"port":8080}, "auth": {"port":9099}, "ui": {"enabled": false} } }' > /tmp/fb.json
firebase emulators:exec --config /tmp/fb.json --only firestore,auth --project demo-letshair "python3 tests/firestore_rules_emulator.py final"
```
확인 항목: 방문자 매장·슬롯 읽기 허용 / 예약 원본·해시 읽기 차단 / 예약(원본+슬롯 동시) 생성 허용 / 슬롯 이름 1글자 초과·고아 슬롯 차단 /
뒷번호 4자리 틀리면 취소 차단·맞으면 허용 / 매장 문서·해시 무단 수정 차단 / 관리자 계정만 예약 원본 읽기·수정.

## 남은 위험
- **현재 배포된 규칙은 예전 공개 규칙**입니다: `hairShops` 하위 문서(예약 이름·연락처, 비밀번호 해시 포함)를 누구나 읽고 쓸 수 있습니다. 최종(또는 임시) 규칙 배포 전까지 유지됩니다.
- 규칙은 관리자 여부를 **로그인 이메일**(`{shopId}-admin@letshair.app`)로만 판단하고, 이메일/비밀번호 가입은 누구나 할 수 있습니다.
  관리자 Auth 계정이 생기기 전에 다른 사람이 같은 이메일로 먼저 가입하면 관리자 권한을 가로챌 수 있습니다. 관리자 계정을 빨리 만드는 것이 가장 좋은 대응입니다.
  새 매장 개설 기능을 계속 쓴다면, 이후 관리자 UID를 매장 문서에 고정하는 방식으로 바꾸는 것을 권장합니다(3단계).
- git 이력에는 예전 비밀번호 기본값과 개인 이메일이 남아 있습니다(이력 재작성은 하지 않음). 이력에 남은 값은 공개된 것으로 보고, 소유자와 상의해 관리자 비밀번호 변경을 권장합니다.
