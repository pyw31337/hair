# 렛츠헤어 보안 설정 (2026-12-09)

## 이번에 바뀐 것 (코드)
- 관리자 비밀번호 기본값 하드코딩과 `?testAdmin` 주소 진입을 제거했습니다.
- 관리자 비밀번호는 더 이상 공개 매장 문서(`hairShops/{shopId}`)에 두지 않습니다.
  - 비공개 문서 `hairShops/{shopId}/private/admin` 에 PBKDF2(SHA-256, 150,000회) 해시와 salt만 저장합니다.
  - 예전 평문 필드(`adminPw`)는 해시로 옮긴 뒤 삭제했습니다. 비밀번호 값 자체는 바꾸지 않았습니다.
- 방문자는 공개 슬롯(`slots`: 날짜·시간·시술·이름 첫 글자)만 구독합니다. 이름·연락처가 있는 `reservations` 는 관리자 인증 후에만 구독합니다.
- 예약 저장이 실패하면 성공으로 안내하던 로컬 임시 저장을 없앴습니다. 실패·지연을 그대로 안내합니다.
- 고객 취소 확인은 `sha256(예약ID:휴대폰 뒷번호 4자리)` 해시로 합니다(연락처를 내려받지 않음).
- PHP·Python·SQL·문서 파일은 GitHub Pages 배포물에서 제외합니다(`.github/workflows/deploy.yml`).

## 관리자 로그인 (지금)
- 화면 메뉴 → 관리자 로그인 → 기존과 같은 비밀번호를 입력합니다. 바뀐 것은 없습니다.
- 내부 순서: ① Firebase Auth 매장 관리자 계정(`{shopId}-admin@letshair.app`, 실제 메일함 아님)으로 로그인 시도
  → ② 계정이 아직 없으면 `private/admin` 해시로 확인하고, 같은 비밀번호로 Auth 계정을 자동으로 만듭니다
  (Firebase 콘솔에서 이메일/비밀번호 로그인이 켜져 있을 때만 생성됩니다).

## 소유자가 해야 할 일 (순서대로)
1. Firebase 콘솔 → letshair-app → Authentication → 시작하기 → 로그인 방법 → **이메일/비밀번호** 사용 설정.
2. 렛츠헤어 화면에서 관리자 로그인을 한 번 합니다. 이때 `jhair-admin@letshair.app` 계정이 같은 비밀번호로 만들어집니다.
   - 확인: Authentication → 사용자 목록에 `jhair-admin@letshair.app` 이 보이면 완료.
3. 보안 규칙 배포 (둘 중 하나)
   - 콘솔: Firestore Database → 규칙 탭 → 이 리포의 `firestore.rules` 내용을 붙여 넣고 게시.
   - CLI: `npm i -g firebase-tools && firebase login && firebase deploy --only firestore:rules --project letshair-app` (리포 루트에서).
4. 규칙 배포 후 확인: 로그아웃 상태에서 예약 → 취소(뒷번호 4자리) → 관리자 로그인 후 예약자 이름·연락처 표시.

> 3번을 2번보다 먼저 하면, 아직 Auth 계정이 없는 관리자는 로그인할 수 없습니다. 반드시 1 → 2 → 3 순서로 진행하세요.

## 남은 위험 (3단계)
- git 이력에는 예전 비밀번호 기본값과 개인 이메일이 남아 있습니다(이력 재작성은 하지 않았습니다). 이력에 남은 값은 공개된 것으로 보고 관리자 비밀번호 변경을 권장합니다.
- 규칙 배포 전까지는 Firestore가 열려 있어 API로 직접 읽기·쓰기가 가능합니다.
