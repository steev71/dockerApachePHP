"""Offline watcher integration tests; never invoke the real Docker CLI."""
import fcntl
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        project = Path(__file__).resolve().parents[1]
        for name in ('make.sh', 'watch-base-images.sh', 'php-versions.sh', 'watch-runtime.py', 'build-metadata.py'):
            shutil.copy2(project / name, self.root / name)
        self.log = self.root / 'calls.jsonl'
        self.state = self.root / 'state'
        self.env = {k: v for k, v in os.environ.items() if k not in (
            'BASE_TAG', 'XDEBUG_TAG', 'PHP_BASE_IMAGE', 'DOCKERFILE',
            'IMAGE_REPOSITORY', 'PLATFORMS', 'PHP_VERSION', 'BUILDER_NAME', 'PHP_WATCH_LOCKED', 'PYTHON_BIN', 'XDEBUG_DOCKERFILE')}
        self.env.update(PATH=str(self.bin) + os.pathsep + self.env['PATH'],
                        STATE_DIR=str(self.state), TEST_LOG=str(self.log),
                        TEST_DIGITS='0123', TEST_MODE='ok', PYTHON_BIN=sys.executable)
        self.command('docker', '''
args = sys.argv[1:]
with open(os.environ['TEST_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
mode = os.environ['TEST_MODE']
if args[:3] == ['buildx', 'imagetools', 'inspect']:
    branch = args[3].split(':')[1].split('-')[0]
    index = ['8.2', '8.3', '8.4', '8.5'].index(branch)
    if mode == 'registry-fail' and branch == '8.4': sys.exit(1)
    if mode == 'registry-timeout':
        import time
        time.sleep(1)
    print('invalid' if mode == 'invalid-digest' else 'sha256:' + os.environ['TEST_DIGITS'][index] * 64)
elif args[:2] == ['buildx', 'inspect']:
    print('Driver: docker-container')
elif args[:2] == ['buildx', 'build']:
    is_xdebug = args[args.index('--file') + 1] == 'Dockerfile.xdebug'
    version = next(a.split('=', 1)[1] for a in args if a.startswith('PHP_VERSION='))
    built_digest = 'sha256:' + 'a' * 62 + version.replace('.', '')
    if mode == 'base-fail' and not is_xdebug: sys.exit(1)
    if mode == 'build-fail' and 'PHP_VERSION=8.4' in args and is_xdebug:
        sys.exit(1)
    if '--metadata-file' in args:
        target = Path(args[args.index('--metadata-file') + 1])
        if mode != 'missing-metadata':
            target.write_text(json.dumps({'containerimage.digest': 'invalid' if mode == 'invalid-metadata' else built_digest}))
    if '--output' in args:
        output = args[args.index('--output') + 1]
        layout = Path(next(p[5:] for p in output.split(',') if p.startswith('dest=')))
        blob = ('{"schemaVersion":2,"php":"' + version + '"}').encode()
        digest = hashlib.sha256(blob).hexdigest()
        (layout / 'blobs/sha256').mkdir(parents=True)
        (layout / 'blobs/sha256' / digest).write_bytes(blob)
        (layout / 'index.json').write_text(json.dumps({'manifests': [{'digest': 'sha256:' + digest}]}))
else:
    sys.exit(99)
''')

    def command(self, name, body):
        path = self.bin / name
        path.write_text(f'#!{sys.executable}\nimport os, sys, json, subprocess, hashlib\nfrom pathlib import Path\n' + body)
        path.chmod(0o755)

    def run_watcher(self, *args, **env):
        self.log.write_text('')
        result = subprocess.run(['sh', str(self.root / 'watch-base-images.sh'), *args],
                                cwd='/', env={**self.env, **env},
                                capture_output=True, text=True, timeout=30)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return result, calls

    def builds(self, calls):
        return [c for c in calls if c[:2] == ['buildx', 'build']]

    def baseline(self, version='8.4'):
        return self.state / f'last-successful-build-{version}'

    def establish_baseline(self):
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 8)
        return self.baseline().read_bytes()

    def test_default_check_does_not_build_or_save_baseline(self):
        result, calls = self.run_watcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 4)
        self.assertFalse(self.builds(calls))
        self.assertFalse(self.baseline().exists())

    def test_first_build_pins_every_image_and_then_skips_unchanged(self):
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        builds = self.builds(calls)
        self.assertEqual(len(builds), 8)
        for index, branch in enumerate(('8.2', '8.3', '8.4', '8.5')):
            for offset in range(2):
                call = builds[index * 2 + offset]
                self.assertIn(f'PHP_VERSION={branch}', call)
                if offset == 0:
                    self.assertIn(f'PHP_BASE_IMAGE=php:{branch}-apache@sha256:' + str(index) * 64, call)
                else:
                    self.assertIn('apache-base=docker-image://dimenziokft/php@sha256:' + 'a' * 62 + branch.replace('.', ''), call)
                    self.assertFalse(any(a.startswith('PHP_BASE_IMAGE=') for a in call))
                self.assertIn('--push', call)
                self.assertIn('--pull', call)
                self.assertIn('--platform=linux/amd64,linux/arm64', call)
                self.assertEqual(call[call.index('--file') + 1], 'Dockerfile.xdebug' if offset else 'Dockerfile.base')
        previous = self.baseline().read_bytes()
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.builds(calls))
        self.assertEqual(previous, self.baseline().read_bytes())

    def test_one_changed_branch_rebuilds_only_its_two_images(self):
        previous = self.establish_baseline()
        unchanged = {v: self.baseline(v).read_bytes() for v in ('8.2', '8.3', '8.5')}
        result, calls = self.run_watcher('--build', TEST_DIGITS='0143')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertTrue(all('PHP_VERSION=8.4' in c for c in self.builds(calls)))
        self.assertNotEqual(previous, self.baseline().read_bytes())
        for version, content in unchanged.items():
            self.assertEqual(content, self.baseline(version).read_bytes())

    def test_check_does_not_accept_changed_baseline(self):
        previous = self.establish_baseline()
        result, calls = self.run_watcher('--check', TEST_DIGITS='0143')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.builds(calls))
        self.assertEqual(previous, self.baseline().read_bytes())

    def test_failed_build_retries_without_advancing_baseline(self):
        previous = self.establish_baseline()
        result, calls = self.run_watcher('--build', TEST_DIGITS='0143', TEST_MODE='build-fail')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertEqual(previous, self.baseline().read_bytes())
        result, calls = self.run_watcher('--build', TEST_DIGITS='0143')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)

    def test_registry_failures_never_build_or_advance_baseline(self):
        previous = self.establish_baseline()
        for mode in ('registry-fail', 'invalid-digest'):
            with self.subTest(mode=mode):
                result, calls = self.run_watcher('--build', TEST_MODE=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.builds(calls))
                self.assertEqual(previous, self.baseline().read_bytes())
                self.assertFalse(list(self.state.glob('.snapshot.*')))

    def test_failed_first_build_does_not_create_baseline(self):
        result, calls = self.run_watcher('--build', TEST_MODE='build-fail')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.builds(calls)), 6)
        self.assertFalse(self.baseline().exists())

    def test_partial_success_retries_only_unfinished_versions(self):
        self.establish_baseline()
        result, calls = self.run_watcher('--build', TEST_DIGITS='0456', TEST_MODE='build-fail')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.builds(calls)), 4)
        self.assertIn(b'sha256:' + b'4' * 64, self.baseline('8.3').read_bytes())
        self.assertIn(b'sha256:' + b'2' * 64, self.baseline('8.4').read_bytes())
        self.assertIn(b'sha256:' + b'3' * 64, self.baseline('8.5').read_bytes())
        result, calls = self.run_watcher('--build', TEST_DIGITS='0456')
        self.assertEqual(result.returncode, 0, result.stderr)
        builds = self.builds(calls)
        self.assertEqual(len(builds), 4)
        self.assertFalse(any('PHP_VERSION=8.3' in c for c in builds))

    def test_legacy_combined_state_is_reused_and_new_state_takes_precedence(self):
        self.establish_baseline()
        combined = ['# repository=dimenziokft/php', '# platforms=linux/amd64,linux/arm64']
        for version in ('8.2', '8.3', '8.4', '8.5'):
            combined.append(self.baseline(version).read_text().splitlines()[-1])
            self.baseline(version).unlink()
        legacy = self.state / 'last-successful-build'
        legacy.write_text('\n'.join(combined) + '\n')
        original = legacy.read_bytes()
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.builds(calls))
        result, calls = self.run_watcher('--build', TEST_DIGITS='0143')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertTrue(all('PHP_VERSION=8.4' in c for c in self.builds(calls)))
        self.assertEqual(original, legacy.read_bytes())
        result, calls = self.run_watcher('--build', TEST_DIGITS='0143')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.builds(calls))

    def test_registry_timeout_never_starts_build(self):
        result, calls = self.run_watcher('--build', TEST_MODE='registry-timeout', REGISTRY_TIMEOUT='0.2')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.builds(calls))
        self.assertFalse(self.baseline().exists())

    def test_parallel_run_skips_without_docker_calls(self):
        self.state.mkdir()
        with (self.state / 'watch.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result, calls = self.run_watcher('--build')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Another watcher', result.stdout)
            self.assertFalse(calls)

    def test_invalid_arguments_and_unsafe_overrides(self):
        for args in (('--invalid',), ('--check', 'extra')):
            result, calls = self.run_watcher(*args)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(calls)

        for key in ('BASE_TAG', 'XDEBUG_TAG', 'PHP_BASE_IMAGE', 'DOCKERFILE', 'XDEBUG_DOCKERFILE'):
            result, calls = self.run_watcher('--build', **{key: 'override'})
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(calls)

    def test_concurrent_watcher_keeps_lock_after_shell_exec(self):
        self.log.write_text('')
        first = subprocess.Popen(['sh', str(self.root / 'watch-base-images.sh'), '--check'],
                                 env={**self.env, 'TEST_MODE': 'registry-timeout'},
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 5
            while not self.log.read_text() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(self.log.read_text(), 'first watcher did not reach registry lookup')
            second = subprocess.run(['sh', str(self.root / 'watch-base-images.sh'), '--check'],
                                    env=self.env, capture_output=True, text=True, timeout=5)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn('Another watcher', second.stdout)
        finally:
            first.terminate()
            first.wait(timeout=10)

    def test_all_versions_commands_build_eight_unique_tags(self):
        for command, output in (('all-versions', '--push'), ('all-versions-local', '--load')):
            with self.subTest(command=command):
                self.log.write_text('')
                result = subprocess.run(['sh', str(self.root / 'make.sh'), command],
                                        cwd='/', env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = [json.loads(line) for line in self.log.read_text().splitlines()]
                builds = self.builds(calls)
                self.assertEqual(len(builds), 8)
                tags = []
                for index, version in enumerate(('8.2', '8.3', '8.4', '8.5')):
                    for offset in range(2):
                        call = builds[index * 2 + offset]
                        self.assertIn(f'PHP_VERSION={version}', call)
                        if offset == 0:
                            self.assertIn(f'PHP_BASE_IMAGE=php:{version}-apache' + ('@sha256:' + str(index) * 64 if output == '--push' else ''), call)
                        else:
                            context = call[call.index('--build-context') + 1]
                            self.assertIn('@sha256:', context)
                            self.assertTrue(context.startswith('apache-base=docker-image://' if output == '--push' else 'apache-base=oci-layout://'))
                            self.assertFalse(any(a.startswith('PHP_BASE_IMAGE=') for a in call))
                        self.assertIn(output, call)
                        self.assertNotIn('--load' if output == '--push' else '--push', call)
                        self.assertEqual(call[call.index('--file') + 1], 'Dockerfile.xdebug' if offset else 'Dockerfile.base')
                        tags.append(call[call.index('-t') + 1])
                self.assertEqual(len(set(tags)), 8)
                lookups = [c[3] for c in calls if c[:3] == ['buildx', 'imagetools', 'inspect']]
                self.assertEqual(lookups, [f'php:{v}-apache' for v in ('8.2', '8.3', '8.4', '8.5')] if output == '--push' else [])
                for call in builds:
                    if '--build-context' in call:
                        context = call[call.index('--build-context') + 1]
                        if 'oci-layout://' in context:
                            self.assertFalse(Path(context.split('oci-layout://', 1)[1].split('@', 1)[0]).exists())
                self.assertEqual(len([c for c in calls if '--bootstrap' in c]), 1)

    def test_all_versions_rejects_single_image_overrides(self):
        for key in ('BASE_TAG', 'XDEBUG_TAG', 'PHP_BASE_IMAGE'):
            result = subprocess.run(['sh', str(self.root / 'make.sh'), 'all-versions'],
                                    env={**self.env, key: 'override'}, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

    def test_apache_failure_or_bad_metadata_stops_before_xdebug(self):
        for mode in ('base-fail', 'missing-metadata', 'invalid-metadata'):
            with self.subTest(mode=mode):
                result, calls = self.run_watcher('--build', TEST_MODE=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(len(self.builds(calls)), 1)
                self.assertFalse(self.baseline('8.2').exists())

    def test_xdebug_cli_aliases_match_canonical_builds(self):
        for alias, canonical in (('xdebug', 'all'), ('xdebug-local', 'all-local')):
            results = []
            for command in (alias, canonical):
                self.log.write_text('')
                result = subprocess.run(['sh', str(self.root / 'make.sh'), command],
                                        env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = [json.loads(line) for line in self.log.read_text().splitlines()]
                builds = self.builds(calls)
                self.assertEqual(len(builds), 2)
                self.assertEqual(builds[0][builds[0].index('--file') + 1], 'Dockerfile.base')
                self.assertEqual(builds[1][builds[1].index('--file') + 1], 'Dockerfile.xdebug')
                self.assertIn('--build-context', builds[1])
                results.append([[re.sub(r'php-xdebug\.[^/]+', 'php-xdebug.TEMP', arg)
                                 for arg in call] for call in calls])
            self.assertEqual(results[0], results[1], alias)

    def test_menu_only_displays_canonical_commands(self):
        self.log.write_text('')
        result = subprocess.run(['sh', str(self.root / 'make.sh'), 'menu'],
                                input='1\n0\n', env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('xdebug', result.stdout.lower())
        for choice, command in enumerate(('base-local', 'all-local', 'base', 'all',
                                          'all-versions', 'all-versions-local', 'setup'), 1):
            self.assertIn(f'{choice}) {command}', result.stdout)
        self.assertFalse(self.log.read_text())

    def test_menu_numbers_select_canonical_commands(self):
        commands = ('base-local', 'all-local', 'base', 'all',
                    'all-versions', 'all-versions-local', 'setup')
        for choice, command in enumerate(commands, 1):
            with self.subTest(command=command):
                self.log.write_text('')
                result = subprocess.run(['sh', str(self.root / 'make.sh'), 'menu'],
                                        input=f'1\n{choice}\n', env=self.env,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'parancs: {command}', result.stdout)
                calls = [json.loads(line) for line in self.log.read_text().splitlines()]
                builds = self.builds(calls)
                expected = 0 if command == 'setup' else 8 if command.startswith('all-versions') else 2 if command.startswith('all') else 1
                self.assertEqual(len(builds), expected)
                for call in builds:
                    self.assertIn('--load' if command.endswith('-local') else '--push', call)

    def test_menu_selected_php_version_survives_manual_build_lock(self):
        self.log.write_text('')
        result = subprocess.run(['sh', str(self.root / 'make.sh'), 'menu'],
                                input='4\n4\n', env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertTrue(all('PHP_VERSION=8.2' in call for call in self.builds(calls)))
        self.assertTrue(self.baseline('8.2').exists())
        self.assertFalse(self.baseline('8.3').exists())

    def test_menu_rejects_old_alias_names(self):
        self.log.write_text('')
        result = subprocess.run(['sh', str(self.root / 'make.sh'), 'menu'],
                                input='1\nxdebug\nxdebug-local\n0\n', env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr.count('Ervenytelen valasztas.'), 2)
        self.assertFalse(self.log.read_text())

    def run_manual(self, command='all', **env):
        self.log.write_text('')
        result = subprocess.run(['sh', str(self.root / 'make.sh'), command],
                                env={**self.env, **env}, capture_output=True, text=True, timeout=30)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return result, calls

    def test_manual_all_records_used_source_then_watcher_skips_it(self):
        result, calls = self.run_manual(PHP_VERSION='8.4')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertIn('PHP_BASE_IMAGE=php:8.4-apache@sha256:' + '2' * 64, self.builds(calls)[0])
        self.assertIn(b'php:8.4-apache@sha256:' + b'2' * 64, self.baseline().read_bytes())
        result, calls = self.run_watcher('--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PHP 8.4 unchanged', result.stdout)
        self.assertFalse(self.builds(calls))

    def test_manual_all_versions_prevents_duplicate_watcher_builds(self):
        result, calls = self.run_manual('all-versions')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 8)
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.builds(calls))

    def test_manual_partial_failure_only_records_successful_versions(self):
        result, calls = self.run_manual('all-versions', TEST_MODE='build-fail')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.builds(calls)), 6)
        self.assertTrue(self.baseline('8.2').exists())
        self.assertTrue(self.baseline('8.3').exists())
        self.assertFalse(self.baseline('8.4').exists())
        self.assertFalse(self.baseline('8.5').exists())
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 4)
        self.assertFalse(any('PHP_VERSION=8.2' in c or 'PHP_VERSION=8.3' in c for c in self.builds(calls)))

    def test_local_and_base_only_builds_do_not_advance_published_state(self):
        previous = self.establish_baseline()
        for command in ('all-local', 'all-versions-local', 'base', 'base-local'):
            result, calls = self.run_manual(command, PHP_VERSION='8.4', TEST_DIGITS='0143')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(previous, self.baseline().read_bytes())

    def test_manual_failure_preserves_previous_successful_state(self):
        previous = self.establish_baseline()
        for mode in ('build-fail', 'base-fail', 'missing-metadata', 'invalid-metadata', 'registry-fail'):
            result, calls = self.run_manual(PHP_VERSION='8.4', TEST_MODE=mode, TEST_DIGITS='0143')
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(previous, self.baseline().read_bytes())

    def test_custom_build_does_not_mark_standard_tags_as_current(self):
        previous = self.establish_baseline()
        for override in ({'BASE_TAG': 'custom-apache'}, {'XDEBUG_TAG': 'custom-debug'},
                         {'DOCKERFILE': 'Custom.base'}, {'XDEBUG_DOCKERFILE': 'Custom.debug'},
                         {'PHP_BASE_IMAGE': 'custom/php:8.4'}):
            result, calls = self.run_manual(PHP_VERSION='8.4', **override)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(previous, self.baseline().read_bytes())

    def test_pinned_older_manual_source_is_not_replaced_by_current_registry_digest(self):
        source = 'php:8.4-apache@sha256:' + 'f' * 64
        result, calls = self.run_manual(PHP_VERSION='8.4', PHP_BASE_IMAGE=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'PHP_BASE_IMAGE={source}', self.builds(calls)[0])
        self.assertFalse(any(c[:3] == ['buildx', 'imagetools', 'inspect'] for c in calls))
        self.assertIn(source.encode(), self.baseline().read_bytes())
        result, calls = self.run_watcher('--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PHP 8.4 base image or build configuration changed', result.stdout)

    def test_only_changed_php82_branch_builds(self):
        self.establish_baseline()
        result, calls = self.run_watcher('--build', TEST_DIGITS='4123')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertTrue(all('PHP_VERSION=8.2' in c for c in self.builds(calls)))

    def test_upgrade_from_three_branch_state_builds_only_missing_php82(self):
        self.establish_baseline()
        self.baseline('8.2').unlink()
        result, calls = self.run_watcher('--build')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 2)
        self.assertTrue(all('PHP_VERSION=8.2' in c for c in self.builds(calls)))

    def test_repository_change_requires_new_build(self):
        self.establish_baseline()
        result, calls = self.run_watcher('--build', IMAGE_REPOSITORY='example/php')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.builds(calls)), 8)
        self.assertIn(b'# repository=example/php', self.baseline().read_bytes())


if __name__ == '__main__':
    unittest.main()
