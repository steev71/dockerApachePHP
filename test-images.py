"""Exercise existing PHP images through isolated Compose projects; never build/push."""
import argparse
from datetime import datetime, timezone
import itertools
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
COMPOSE_FILE = ROOT / 'image-tests/compose.yaml'
CLI_PROBE = r'require "/image-tests/checks.php"; echo json_encode(\ImageTests\runChecks("cli"), JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE);'
HTTP_PROBE = r'''
$curl = curl_init("http://127.0.0.1/rewrite-check");
curl_setopt_array($curl, [CURLOPT_RETURNTRANSFER => true, CURLOPT_HEADER => true, CURLOPT_TIMEOUT => 20, CURLOPT_PROXY => ""]);
$response = curl_exec($curl);
if ($response === false) { fwrite(STDERR, curl_error($curl)); exit(1); }
$size = curl_getinfo($curl, CURLINFO_HEADER_SIZE);
echo json_encode(["status" => curl_getinfo($curl, CURLINFO_RESPONSE_CODE), "headers" => substr($response, 0, $size), "body" => substr($response, $size)], JSON_THROW_ON_ERROR);
'''


def native_platform():
    architecture = {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64'}.get(platform.machine().lower())
    if architecture is None:
        raise ValueError('Unknown native architecture; specify --platform linux/amd64 or linux/arm64')
    return 'linux/' + architecture


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    versions = os.environ.get('PHP_VERSIONS', '').split()
    if not versions:
        parser.error('use ./test-images.sh so the shared PHP version list is loaded')
    parser.add_argument('version', choices=versions + ['all'])
    parser.add_argument('--platform', default='native', choices=('native', 'all', 'linux/amd64', 'linux/arm64', 'amd64', 'arm64'))
    parser.add_argument('--variant', default='all', choices=('all', 'apache', 'xdebug'))
    parser.add_argument('--pull', default='never', choices=('never', 'missing'), help='default: use local images only')
    parser.add_argument('--timeout', type=int, default=90, help='Apache startup timeout in seconds')
    parser.add_argument('--output', type=Path, help='report directory (default: a new .test-results subdirectory)')
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    args.versions = versions if args.version == 'all' else [args.version]
    args.platforms = ['linux/amd64', 'linux/arm64'] if args.platform == 'all' else [
        native_platform() if args.platform == 'native' else args.platform if args.platform.startswith('linux/') else 'linux/' + args.platform]
    args.variants = ['apache', 'xdebug'] if args.variant == 'all' else [args.variant]
    return args


def execute(command, env=None, timeout=30, required=True):
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=timeout)
    if required and result.returncode:
        raise RuntimeError(f'{" ".join(command)}\n{result.stderr.strip() or result.stdout.strip()}')
    return result


def decode_report(text, transport):
    try:
        report = json.loads(text)
    except ValueError as error:
        raise RuntimeError(f'{transport} returned invalid JSON: {text[:1000]}') from error
    if not isinstance(report, dict) or not isinstance(report.get('checks'), dict) or not report['checks']:
        raise RuntimeError(f'{transport} returned an incomplete test report')
    if not isinstance(report.get('ok'), bool):
        raise RuntimeError(f'{transport} report has no boolean result')
    return report


def run_case(version, variant, target, args, directory):
    image = f'{os.environ.get("IMAGE_REPOSITORY", "dimenziokft/php")}:{version}-{variant}'
    project = 'php-image-test-' + uuid.uuid4().hex[:16]
    name = f'{version}-{variant}-{target.replace("/", "-")}'
    result = {'version': version, 'variant': variant, 'platform': target, 'image': image,
              'project': project, 'ok': False, 'errors': []}
    env = {**os.environ, 'TEST_IMAGE': image, 'TEST_PLATFORM': target, 'TEST_VERSION': version,
           'TEST_VARIANT': variant, 'TEST_FIXTURES': str(ROOT / 'image-tests'), 'COMPOSE_MENU': 'false'}
    compose = ['docker', 'compose', '--project-name', project, '--file', str(COMPOSE_FILE)]
    started = time.monotonic()
    try:
        execute(compose + ['up', '--detach', '--no-build', '--pull', args.pull,
                          '--wait', '--wait-timeout', str(args.timeout)], env, args.timeout + 120)
        cli = execute(compose + ['exec', '-T', 'web', 'php', '-d', 'apc.enable_cli=1', '-r', CLI_PROBE], env)
        result['cli'] = decode_report(cli.stdout, 'CLI')
        composer = execute(compose + ['exec', '-T', 'web', 'composer', '--version', '--no-ansi'], env)
        result['composer'] = composer.stdout.strip()
        if 'Composer version' not in result['composer']:
            raise RuntimeError('Composer version output is missing')
        response = json.loads(execute(compose + ['exec', '-T', 'web', 'php', '-d', 'opcache.enable_cli=0', '-r', HTTP_PROBE], env).stdout)
        result['http'] = decode_report(response['body'], 'HTTP')
        if response['status'] != 200:
            result['errors'].append(f'HTTP status: {response["status"]}')
        headers = [line.strip().lower() for line in response['headers'].splitlines()]
        if 'x-image-test-rewrite: yes' not in headers or result['http'].get('rewrite') is not True:
            result['errors'].append('Apache .htaccess/rewrite check failed')
        container = execute(compose + ['ps', '--quiet', 'web'], env).stdout.strip()
        result['image_id'] = execute(['docker', 'inspect', container, '--format', '{{.Image}}']).stdout.strip()
        for transport in ('cli', 'http'):
            report = result[transport]
            for check, detail in report['checks'].items():
                if detail.get('ok') is not True:
                    result['errors'].append(f'{transport}/{check}: {detail.get("error", "failed")}')
            if not report['ok']:
                result['errors'].append(f'{transport} probes failed')
        result['ok'] = not result['errors']
    except KeyboardInterrupt:
        result['interrupted'] = True
        result['errors'].append('Interrupted')
    except Exception as error:
        result['errors'].append(str(error))
    finally:
        try:
            logs = execute(compose + ['logs', '--no-color', 'web'], env, required=False)
            (directory / f'{name}.log').write_text(logs.stdout + logs.stderr)
        except Exception as error:
            result['errors'].append(f'Cannot collect logs: {error}')
        try:
            cleanup = execute(compose + ['down', '--volumes', '--remove-orphans', '--timeout', '5'], env, timeout=45, required=False)
            if cleanup.returncode:
                result['errors'].append(f'Cleanup failed for {project}: {cleanup.stderr.strip()}')
        except Exception as error:
            result['errors'].append(f'Cleanup failed for {project}: {error}')
        result['ok'] = result['ok'] and not result['errors']
        result['seconds'] = round(time.monotonic() - started, 2)
        (directory / f'{name}.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    return result


def main(argv=None):
    args = arguments(argv)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory = (args.output or ROOT / '.test-results' / f'{stamp}-{uuid.uuid4().hex[:8]}').resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    execute(['docker', 'compose', 'version', '--short'])
    execute(['docker', 'info', '--format', '{{.ServerVersion}}'])
    results = []
    for version, target, variant in itertools.product(args.versions, args.platforms, args.variants):
        print(f'==> PHP {version} / {variant} / {target}', flush=True)
        result = run_case(version, variant, target, args, directory)
        results.append(result)
        print('PASS' if result['ok'] else 'FAIL: ' + '; '.join(result['errors']), flush=True)
        (directory / 'summary.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
        if result.get('interrupted'):
            break
    failed = sum(not result['ok'] for result in results)
    print(f'{len(results) - failed}/{len(results)} image tests passed. Reports: {directory}', flush=True)
    return 130 if any(result.get('interrupted') for result in results) else 1 if failed else 0


if __name__ == '__main__':
    def interrupted(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(f'Image test runner error: {error}', file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
