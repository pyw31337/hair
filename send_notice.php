<?php
header('Content-Type: text/html; charset=utf-8');

require_once('admin_auth.php');

// 관리자 + POST + CSRF 검증(실패 시 종료)
admin_require_write('admin.php');

// 인증을 통과한 뒤에만 DB 에 연결한다
require_once('dbconn.php');

$notice = isset($_POST['anotice']) ? trim($_POST['anotice']) : '';

$update_query = "UPDATE `jhair` SET comment = ? WHERE id = 1";
$stmt = mysqli_prepare($conn, $update_query);
mysqli_stmt_bind_param($stmt, "s", $notice);
mysqli_stmt_execute($stmt);
mysqli_stmt_close($stmt);

mysqli_close($conn);

echo "<script>alert('공지사항이 성공적으로 등록되었습니다.'); location.href='admin.php';</script>";
