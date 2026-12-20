<?php
/**
 * 관리자 인증 공통 모듈 (admin.php · send_admin.php · send_notice.php · script_backdrop_admin.php)
 *
 * - 비밀번호 비교는 항상 상수 시간(hash_equals / password_verify)
 * - 세션에는 비밀번호를 저장하지 않고 "로그인됨" 표식과 시각만 보관
 * - 로그인 실패 5회(15분 창) → 15분 잠금 (IP 기준, 서버 임시 폴더에 기록)
 * - 상태를 바꾸는 요청(POST)은 CSRF 토큰 필수
 * - 세션 쿠키: HttpOnly · SameSite=Strict · HTTPS 이면 Secure, 2시간 무활동 시 만료
 */

// 비밀번호 설정만 필요하므로 DB 연결 없이 config.php 만 읽는다(인증 실패 요청이 DB 까지 가지 않게).
$__cfg = __DIR__ . '/config.php';
if (is_file($__cfg)) require_once($__cfg);
unset($__cfg);

if (!defined('ADMIN_LOGIN_MAX_FAILS'))  define('ADMIN_LOGIN_MAX_FAILS', 5);
if (!defined('ADMIN_LOGIN_WINDOW'))     define('ADMIN_LOGIN_WINDOW', 15 * 60);
if (!defined('ADMIN_SESSION_IDLE'))     define('ADMIN_SESSION_IDLE', 2 * 60 * 60);

function admin_is_https() {
    return (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
        || (isset($_SERVER['HTTP_X_FORWARDED_PROTO']) && $_SERVER['HTTP_X_FORWARDED_PROTO'] === 'https');
}

function admin_session_start() {
    if (session_status() === PHP_SESSION_ACTIVE) return;
    session_set_cookie_params([
        'lifetime' => 0,
        'path'     => '/',
        'secure'   => admin_is_https(),
        'httponly' => true,
        'samesite' => 'Strict',
    ]);
    session_start();
}

function admin_security_headers() {
    if (headers_sent()) return;
    header('X-Frame-Options: DENY');
    header('X-Content-Type-Options: nosniff');
    header('Referrer-Policy: same-origin');
    header('Cache-Control: no-store');
}

/** 설정된 비밀번호(해시 우선, 없으면 평문 호환)와 입력값을 비교한다. */
function admin_verify_password($input) {
    if (!is_string($input) || $input === '') return false;
    if (defined('ADMIN_PASSWORD_HASH') && ADMIN_PASSWORD_HASH !== '') {
        return password_verify($input, ADMIN_PASSWORD_HASH);
    }
    if (defined('ADMIN_PASSWORD') && ADMIN_PASSWORD !== '') {
        return hash_equals((string)ADMIN_PASSWORD, $input);
    }
    return false;
}

// ---- 로그인 시도 제한 ---------------------------------------------------
function admin_rate_file() {
    $ip = isset($_SERVER['REMOTE_ADDR']) ? $_SERVER['REMOTE_ADDR'] : 'unknown';
    return rtrim(sys_get_temp_dir(), '/\\') . '/jhair_login_' . hash('sha256', $ip) . '.json';
}

function admin_rate_read() {
    $f = admin_rate_file();
    $now = time();
    $fails = [];
    if (is_file($f)) {
        $raw = json_decode((string)@file_get_contents($f), true);
        if (is_array($raw)) {
            foreach ($raw as $t) {
                if (is_int($t) && $now - $t < ADMIN_LOGIN_WINDOW) $fails[] = $t;
            }
        }
    }
    return $fails;
}

/** 잠금 중이면 남은 초, 아니면 0 */
function admin_locked_seconds() {
    $fails = admin_rate_read();
    if (count($fails) < ADMIN_LOGIN_MAX_FAILS) return 0;
    $left = ADMIN_LOGIN_WINDOW - (time() - min($fails));
    return $left > 0 ? $left : 0;
}

function admin_rate_record_fail() {
    $fails = admin_rate_read();
    $fails[] = time();
    @file_put_contents(admin_rate_file(), json_encode(array_values($fails)), LOCK_EX);
}

function admin_rate_clear() {
    $f = admin_rate_file();
    if (is_file($f)) @unlink($f);
}

// ---- 세션 · 로그인 ------------------------------------------------------
function admin_is_logged_in() {
    if (empty($_SESSION['admin_ok']) || $_SESSION['admin_ok'] !== true) return false;
    $last = isset($_SESSION['admin_last']) ? (int)$_SESSION['admin_last'] : 0;
    if (time() - $last > ADMIN_SESSION_IDLE) {
        admin_logout();
        return false;
    }
    $_SESSION['admin_last'] = time();
    return true;
}

/** @return string 'ok' | 'bad' | 'locked' */
function admin_login($input) {
    if (admin_locked_seconds() > 0) return 'locked';
    if (!admin_verify_password($input)) {
        admin_rate_record_fail();
        return 'bad';
    }
    admin_rate_clear();
    session_regenerate_id(true);
    $_SESSION['admin_ok']   = true;
    $_SESSION['admin_last'] = time();
    $_SESSION['csrf']       = bin2hex(random_bytes(32));
    unset($_SESSION['apw']); // 예전 방식 세션 값 제거
    return 'ok';
}

function admin_logout() {
    unset($_SESSION['admin_ok'], $_SESSION['admin_last'], $_SESSION['csrf'], $_SESSION['apw']);
}

// ---- CSRF ---------------------------------------------------------------
function admin_csrf_token() {
    if (empty($_SESSION['csrf'])) $_SESSION['csrf'] = bin2hex(random_bytes(32));
    return $_SESSION['csrf'];
}

function admin_csrf_field() {
    return '<input type="hidden" name="csrf" value="' . htmlspecialchars(admin_csrf_token(), ENT_QUOTES, 'UTF-8') . '">';
}

function admin_csrf_valid() {
    $sent = isset($_POST['csrf']) ? $_POST['csrf']
          : (isset($_SERVER['HTTP_X_CSRF_TOKEN']) ? $_SERVER['HTTP_X_CSRF_TOKEN'] : '');
    return is_string($sent) && $sent !== '' && !empty($_SESSION['csrf']) && hash_equals($_SESSION['csrf'], $sent);
}

/** 관리자 + POST + CSRF 를 한 번에 요구한다. 실패하면 응답하고 종료. */
function admin_require_write($redirect = 'admin.php') {
    admin_session_start();
    admin_security_headers();
    if (!admin_is_logged_in()) {
        echo "<script>alert('관리자 로그인이 필요합니다.'); location.href='" . $redirect . "';</script>";
        exit;
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST' || !admin_csrf_valid()) {
        http_response_code(403);
        echo "<script>alert('요청이 만료되었거나 올바르지 않습니다. 새로고침 후 다시 시도해 주세요.'); location.href='" . $redirect . "';</script>";
        exit;
    }
}

/** 읽기 전용 관리자 엔드포인트용(로그인만 확인, POST 요구) */
function admin_require_read() {
    admin_session_start();
    admin_security_headers();
    if (!admin_is_logged_in() || ($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST' || !admin_csrf_valid()) {
        http_response_code(403);
        exit;
    }
}
