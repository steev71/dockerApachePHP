<?php
declare(strict_types=1);
namespace ImageTests;

function ensure(bool $condition, string $message): void
{
    if (!$condition) {
        throw new \RuntimeException($message);
    }
}

/** Runtime test fixtures shared by the CLI and real Apache requests. */
function runChecks(string $expectedSapi): array
{
    ini_set('display_errors', '0');
    error_reporting(E_ALL);
    $version = getenv('PHP_TEST_VERSION');
    $variant = getenv('PHP_TEST_VARIANT');
    $platform = getenv('PHP_TEST_PLATFORM');
    $checks = [];
    $test = static function (string $name, callable $probe) use (&$checks): void {
        set_error_handler(static function (int $severity, string $message, string $file, int $line): never {
            throw new \ErrorException($message, 0, $severity, $file, $line);
        });
        try {
            $probe();
            $checks[$name] = ['ok' => true];
        } catch (\Throwable $error) {
            $checks[$name] = ['ok' => false, 'error' => $error->getMessage()];
        } finally {
            restore_error_handler();
        }
    };
    $test('version-and-sapi', static function () use ($version, $expectedSapi): void {
        $minimum = ['8.2' => '8.2.35', '8.3' => '8.3.36', '8.4' => '8.4.27', '8.5' => '8.5.12'];
        ensure(PHP_MAJOR_VERSION . '.' . PHP_MINOR_VERSION === $version, 'Unexpected PHP branch: ' . PHP_VERSION);
        ensure(isset($minimum[$version]) && preg_match('/^\d+\.\d+\.\d+$/D', PHP_VERSION) === 1
            && version_compare(PHP_VERSION, $minimum[$version], '>='), 'PHP security minimum not met: ' . PHP_VERSION);
        ensure(PHP_SAPI === $expectedSapi, 'Unexpected SAPI: ' . PHP_SAPI);
    });
    $test('architecture', static function () use ($platform): void {
        $architecture = ['x86_64' => 'linux/amd64', 'aarch64' => 'linux/arm64', 'arm64' => 'linux/arm64'][php_uname('m')] ?? '';
        ensure($architecture === $platform, 'Requested ' . $platform . ', running ' . php_uname('m'));
        ensure(PHP_INT_SIZE === 8, 'Expected a 64-bit PHP runtime');
    });
    $test('required-extensions', static function (): void {
        $required = ['apcu', 'bz2', 'curl', 'dom', 'gd', 'imagick', 'intl', 'ldap', 'mbstring',
            'pcntl', 'PDO', 'pdo_firebird', 'pdo_mysql', 'pdo_pgsql', 'redis', 'soap', 'xmlreader',
            'xmlwriter', 'zip', 'Zend OPcache'];
        $missing = array_values(array_filter($required, static fn(string $name): bool => !extension_loaded($name)));
        ensure($missing === [], 'Missing extensions: ' . implode(', ', $missing));
    });
    $test('intl-hungarian-numbers', static function (): void {
        $formatter = new \NumberFormatter('hu_HU', \NumberFormatter::DECIMAL);
        $formatted = $formatter->format(1234.5);
        ensure(is_string($formatted) && str_contains($formatted, ','), 'Hungarian decimal separator missing');
        ensure(abs($formatter->parse($formatted, \NumberFormatter::TYPE_DOUBLE) - 1234.5) < 0.00001, 'Number round trip failed');
        $currency = (new \NumberFormatter('hu_HU', \NumberFormatter::CURRENCY))->formatCurrency(1234.5, 'HUF');
        ensure(is_string($currency) && str_contains($currency, 'Ft'), 'Hungarian currency formatting failed');
    });
    $test('intl-hungarian-date-and-sort', static function (): void {
        $formatter = new \IntlDateFormatter('hu_HU', \IntlDateFormatter::FULL, \IntlDateFormatter::SHORT,
            'Europe/Budapest', \IntlDateFormatter::GREGORIAN, 'yyyy. MMMM d. HH:mm');
        $date = $formatter->format(new \DateTimeImmutable('2024-03-15T12:00:00+01:00'));
        ensure(is_string($date) && str_contains($date, 'március') && str_contains($date, '12:00'), 'Hungarian date/time failed');
        $words = ['őz', 'páva', 'oroszlán'];
        ensure((new \Collator('hu_HU'))->sort($words), 'Collator sort failed');
        ensure($words === ['oroszlán', 'őz', 'páva'], 'Hungarian accented sorting failed');
    });
    $test('gd-png-round-trip', static function (): void {
        $image = imagecreatetruecolor(16, 16);
        imagefill($image, 0, 0, imagecolorallocate($image, 12, 34, 56));
        ob_start();
        try {
            ensure(imagepng($image), 'PNG encoding failed');
            $blob = ob_get_contents();
        } finally {
            ob_end_clean();
        }
        $decoded = imagecreatefromstring($blob);
        ensure(imagesx($decoded) === 16 && imagesy($decoded) === 16, 'PNG decoding failed');
        ensure((imagecolorat($decoded, 0, 0) & 0xffffff) === 0x0c2238, 'PNG pixel changed');
    });
    $test('imagick-png-round-trip', static function (): void {
        $image = new \Imagick();
        $image->newImage(8, 8, new \ImagickPixel('white'));
        $image->setImageFormat('png');
        $decoded = new \Imagick();
        $decoded->readImageBlob($image->getImagesBlob());
        ensure($decoded->getImageWidth() === 8 && $decoded->getImageHeight() === 8, 'Imagick round trip failed');
    });
    $test('zip-round-trip', static function (): void {
        $path = tempnam(sys_get_temp_dir(), 'php-image-zip-');
        try {
            $zip = new \ZipArchive();
            ensure($zip->open($path, \ZipArchive::CREATE | \ZipArchive::OVERWRITE) === true, 'ZIP open failed');
            ensure($zip->addFromString('sample.txt', 'árvíztűrő tükörfúrógép'), 'ZIP write failed');
            ensure($zip->close(), 'ZIP close failed');
            ensure($zip->open($path) === true, 'ZIP reopen failed');
            ensure($zip->getFromName('sample.txt') === 'árvíztűrő tükörfúrógép', 'ZIP content differs');
            $zip->close();
        } finally {
            if (is_string($path) && is_file($path)) {
                unlink($path);
            }
        }
    });
    $test('bz2-and-mbstring', static function (): void {
        $sample = 'árvíztűrő tükörfúrógép';
        $compressed = bzcompress($sample);
        ensure(is_string($compressed) && bzdecompress($compressed) === $sample, 'BZ2 round trip failed');
        ensure(mb_strtoupper('árvíztűrő', 'UTF-8') === 'ÁRVÍZTŰRŐ', 'UTF-8 conversion failed');
    });
    $test('xml-round-trip', static function (): void {
        $writer = new \XMLWriter();
        $writer->openMemory();
        $writer->writeElement('sample', 'árvíz');
        $xml = $writer->outputMemory();
        $document = new \DOMDocument();
        ensure($document->loadXML($xml) && $document->documentElement->textContent === 'árvíz', 'DOM parsing failed');
        $reader = new \XMLReader();
        ensure($reader->XML($xml) && $reader->read() && $reader->name === 'sample', 'XMLReader parsing failed');
        $reader->close();
    });
    $test('pdo-drivers-and-sqlite', static function (): void {
        foreach (['mysql', 'pgsql', 'firebird', 'sqlite'] as $driver) {
            ensure(in_array($driver, \PDO::getAvailableDrivers(), true), 'Missing PDO driver: ' . $driver);
        }
        $pdo = new \PDO('sqlite::memory:');
        $statement = $pdo->prepare('SELECT :sample');
        $statement->execute(['sample' => 'árvíz']);
        ensure($statement->fetchColumn() === 'árvíz', 'PDO round trip failed');
    });
    $test('apcu-store-fetch', static function (): void {
        $key = 'php-image-test-' . bin2hex(random_bytes(8));
        try {
            ensure(apcu_store($key, 'sample', 30), 'APCu store failed');
            ensure(apcu_fetch($key, $found) === 'sample' && $found, 'APCu fetch failed');
        } finally {
            apcu_delete($key);
        }
    });
    $test('curl-http', static function (): void {
        $curl = curl_init('http://127.0.0.1/health.php');
        curl_setopt_array($curl, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 5, CURLOPT_PROXY => '']);
        ensure(curl_exec($curl) === 'php-image-test-ready' && curl_getinfo($curl, CURLINFO_RESPONSE_CODE) === 200, 'cURL HTTP failed');
    });
    $test('ldap-redis-soap', static function (): void {
        ensure(ldap_escape('a*b', '', LDAP_ESCAPE_FILTER) === 'a\\2ab', 'LDAP filter escaping failed');
        ensure(new \Redis() instanceof \Redis, 'Redis initialization failed');
        ensure(new \SoapClient(null, ['location' => 'http://127.0.0.1/', 'uri' => 'urn:image-test']) instanceof \SoapClient, 'SOAP initialization failed');
    });
    $test('uploads-and-opcache', static function (): void {
        ensure(ini_get('upload_max_filesize') === '100M' && ini_get('post_max_size') === '100M', 'Upload defaults differ');
        ensure(ini_get('opcache.enable') === '1', 'OPcache is disabled');
    });
    $test('xdebug-variant', static function () use ($variant): void {
        ensure(extension_loaded('xdebug') === ($variant === 'xdebug'), 'Unexpected Xdebug presence/absence');
        if ($variant === 'xdebug') {
            $modes = explode(',', (string) ini_get('xdebug.mode'));
            ensure(in_array('develop', $modes, true) && in_array('debug', $modes, true), 'Xdebug INI mode differs');
            ensure((int) ini_get('xdebug.client_port') === 9003, 'Xdebug port differs');
            ensure(ini_get('xdebug.idekey') === 'docker', 'Xdebug IDE key differs');
        }
    });
    if ($variant === 'xdebug') {
        $test('xdebug-code-coverage', static function (): void {
            ensure(function_exists('xdebug_start_code_coverage'), 'Xdebug coverage API missing');
            xdebug_start_code_coverage(XDEBUG_CC_UNUSED | XDEBUG_CC_DEAD_CODE);
            try {
                require_once __DIR__ . '/coverage.php';
                ensure(coverageFixture(3) === 6, 'Coverage fixture failed');
                $coverage = xdebug_get_code_coverage();
                ensure(in_array(1, $coverage[realpath(__DIR__ . '/coverage.php')] ?? [], true), 'No executed coverage lines recorded');
            } finally {
                xdebug_stop_code_coverage();
            }
        });
    }
    return ['ok' => !in_array(false, array_column($checks, 'ok'), true),
        'php' => PHP_VERSION, 'sapi' => PHP_SAPI, 'machine' => php_uname('m'),
        'icu' => defined('INTL_ICU_VERSION') ? INTL_ICU_VERSION : null, 'checks' => $checks];
}
