<?php
declare(strict_types=1);
require '/image-tests/checks.php';
$result = \ImageTests\runChecks('apache2handler');
$result['rewrite'] = ($_GET['rewrite'] ?? '') === '1';
header('Content-Type: application/json; charset=utf-8');
header('X-Image-Test-Rewrite: ' . ($result['rewrite'] ? 'yes' : 'no'));
http_response_code($result['ok'] ? 200 : 500);
echo json_encode($result, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE);
