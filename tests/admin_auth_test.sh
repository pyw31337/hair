#!/usr/bin/env bash
# 관리자 인증 점검 (DB 없이): 로그인 실패 잠금 · 세션 쿠키 속성 · CSRF · 미인증 차단 · 해시 비밀번호
# 사용: bash tests/admin_auth_test.sh   (php 8+ 필요)
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'kill $SRV 2>/dev/null; rm -rf "$TMP"' EXIT
cp -r "$ROOT"/*.php "$TMP"/
HASH=$(php -r "echo password_hash('s3cret-pass', PASSWORD_DEFAULT);")
cat > "$TMP/config.php" <<PHP
<?php
define('DB_SERVER','127.0.0.1'); define('DB_USER','x'); define('DB_PASSWORD','x'); define('DB_DATABASE','x'); define('DB_PORT',1);
define('ADMIN_PASSWORD_HASH', '$HASH');
define('ADMIN_PASSWORD', 'plain-should-not-work');
PHP
export TMPDIR="$TMP/rate"; mkdir -p "$TMPDIR"
PORT=$((20000 + RANDOM % 20000))
php -d sys_temp_dir="$TMPDIR" -S 127.0.0.1:$PORT -t "$TMP" >/dev/null 2>&1 & SRV=$!
sleep 1
U="http://127.0.0.1:$PORT"; FAIL=0
ok(){ echo "  ✓ $1"; }; ng(){ echo "  ✗ $1"; FAIL=1; }
chk(){ if [ "$2" = "$3" ]; then ok "$1"; else ng "$1 (기대 $3, 실제 $2)"; fi; }

echo "[1] 미인증 차단"
chk "send_notice POST 미인증 → 로그인 안내" "$(curl -s -X POST -d anotice=x $U/send_notice.php | grep -c '로그인이 필요')" 1
chk "send_admin POST 미인증 → 로그인 안내" "$(curl -s -X POST -d holidate=2026-01-01 -d method=set $U/send_admin.php | grep -c '로그인이 필요')" 1
chk "script_backdrop_admin 미인증 → 403" "$(curl -s -o /dev/null -w '%{http_code}' -X POST -d date=2026-01-01 $U/script_backdrop_admin.php)" 403
chk "send_admin GET(휴무 지정) 미인증 → 로그인 안내" "$(curl -s -o /dev/null -w '%{http_code}' "$U/send_admin.php?holidate=2026-01-01&method=set")" 200
chk "미인증 응답에 DB 오류 노출 없음" "$(curl -s -X POST $U/send_admin.php | grep -c '데이터베이스')" 0

echo "[2] 로그인"
J="$TMP/jar"
chk "평문 비밀번호는 해시 설정 시 거부" "$(curl -s -c $J -X POST -d apw=plain-should-not-work $U/admin.php | grep -c '일치하지 않습니다')" 1
HDR=$(curl -s -i -c $J -X POST -d apw=s3cret-pass $U/admin.php)
chk "올바른 비밀번호 → 302 admin.php" "$(echo "$HDR" | head -1 | grep -c ' 302')" 1
COOKIE=$(echo "$HDR" | grep -i '^set-cookie:' | head -1)
chk "세션 쿠키 HttpOnly" "$(echo "$COOKIE" | grep -ic httponly)" 1
chk "세션 쿠키 SameSite=Strict" "$(echo "$COOKIE" | grep -ic 'samesite=strict')" 1
chk "응답 X-Frame-Options" "$(echo "$HDR" | grep -ic '^x-frame-options: deny')" 1

echo "[3] CSRF (로그인된 세션)"
chk "토큰 없이 POST → 403" "$(curl -s -o /dev/null -w '%{http_code}' -b $J -X POST -d anotice=x $U/send_notice.php)" 403
chk "잘못된 토큰 → 403" "$(curl -s -o /dev/null -w '%{http_code}' -b $J -X POST -d anotice=x -d csrf=bad $U/send_notice.php)" 403

echo "[4] 로그인 시도 제한"
for i in 1 2 3 4 5; do curl -s -o /dev/null -X POST -d apw=wrong$i $U/admin.php; done
chk "5회 실패 후 올바른 비밀번호도 잠김" "$(curl -s -X POST -d apw=s3cret-pass $U/admin.php | grep -c '너무 많습니다')" 1

[ $FAIL = 0 ] && echo "OK 관리자 인증 점검 통과" || { echo "FAIL"; exit 1; }
