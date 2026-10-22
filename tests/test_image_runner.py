"""Offline orchestration tests; Docker operations are replaced with a fake."""
import importlib.util
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('image_runner', Path(__file__).resolve().parents[1] / 'test-images.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ImageRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        self.commands = []
        self.env = patch.dict(os.environ, {'PHP_VERSIONS': '8.2 8.3 8.4 8.5'}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)

    def report(self, sapi='cli'):
        return {'ok': True, 'checks': {'probe': {'ok': True}}, 'sapi': sapi}

    def fake(self, command, env=None, timeout=30, required=True):
        self.commands.append((command, env))
        output = ''
        if 'exec' in command:
            if 'composer' in command:
                output = 'Composer version 2.8.0'
            elif command[-1] == runner.CLI_PROBE:
                output = json.dumps(self.report())
            elif command[-1] == runner.HTTP_PROBE:
                report = {**self.report('apache2handler'), 'rewrite': True}
                output = json.dumps({'status': 200, 'headers': 'X-Image-Test-Rewrite: yes\r\n',
                                     'body': json.dumps(report)})
        elif 'ps' in command:
            output = 'test-container-id'
        elif command[:2] == ['docker', 'inspect']:
            output = 'sha256:tested-image'
        elif 'logs' in command:
            output = 'test logs'
        return subprocess.CompletedProcess(command, 0, output, '')

    def args(self, *options):
        return runner.arguments(['8.4', *options])

    def test_default_uses_native_platform_and_both_variants(self):
        with patch.object(runner.platform, 'machine', return_value='arm64'):
            args = self.args()
        self.assertEqual(args.platforms, ['linux/arm64'])
        self.assertEqual(args.variants, ['apache', 'xdebug'])
        self.assertEqual(args.pull, 'never')

    def test_full_matrix_has_sixteen_image_platform_cases(self):
        args = runner.arguments(['all', '--platform', 'all'])
        matrix = list(itertools.product(args.versions, args.platforms, args.variants))
        self.assertEqual(len(matrix), 16)
        self.assertEqual(set(args.platforms), {'linux/amd64', 'linux/arm64'})

    def test_run_case_never_builds_or_pushes_and_cleans_its_project(self):
        args = self.args('--platform', 'amd64')
        with patch.object(runner, 'execute', side_effect=self.fake):
            result = runner.run_case('8.4', 'xdebug', 'linux/amd64', args, self.output)
        self.assertTrue(result['ok'], result)
        up, env = next((c, e) for c, e in self.commands if 'up' in c)
        self.assertIn('--no-build', up)
        self.assertEqual(up[up.index('--pull') + 1], 'never')
        self.assertEqual(env['TEST_PLATFORM'], 'linux/amd64')
        self.assertEqual(env['TEST_IMAGE'], 'dimenziokft/php:8.4-xdebug')
        self.assertEqual(self.commands[-1][0][-5:], ['down', '--volumes', '--remove-orphans', '--timeout', '5'])
        projects = {c[c.index('--project-name') + 1] for c, _ in self.commands if '--project-name' in c}
        self.assertEqual(projects, {result['project']})
        self.assertTrue(result['project'].startswith('php-image-test-'))
        self.assertFalse(any('build' in c or 'push' in c or '--rmi' in c for c, _ in self.commands))
        self.assertTrue(list(self.output.glob('*.json')))
        self.assertTrue(list(self.output.glob('*.log')))

    def test_startup_failure_still_collects_logs_and_cleans_up(self):
        def fake(command, *args, **kwargs):
            if 'up' in command:
                self.commands.append((command, kwargs.get('env')))
                raise RuntimeError('image missing')
            return self.fake(command, *args, **kwargs)
        with patch.object(runner, 'execute', side_effect=fake):
            result = runner.run_case('8.2', 'apache', 'linux/arm64', self.args(), self.output)
        self.assertFalse(result['ok'])
        self.assertIn('image missing', result['errors'][0])
        self.assertTrue(any('down' in c for c, _ in self.commands))

    def test_bad_probe_is_failure_but_other_checks_and_cleanup_run(self):
        def fake(command, *args, **kwargs):
            result = self.fake(command, *args, **kwargs)
            if command[-1] == runner.CLI_PROBE:
                result.stdout = json.dumps({'ok': False, 'checks': {'architecture': {'ok': False, 'error': 'wrong architecture'}}})
            return result
        with patch.object(runner, 'execute', side_effect=fake):
            result = runner.run_case('8.4', 'apache', 'linux/amd64', self.args(), self.output)
        self.assertFalse(result['ok'])
        self.assertTrue(any('wrong architecture' in error for error in result['errors']))
        self.assertIn('http', result)
        self.assertTrue(any('down' in c for c, _ in self.commands))

    def test_cleanup_failure_is_not_reported_as_success(self):
        def fake(command, *args, **kwargs):
            result = self.fake(command, *args, **kwargs)
            if 'down' in command:
                result.returncode, result.stderr = 1, 'cleanup error'
            return result
        with patch.object(runner, 'execute', side_effect=fake):
            result = runner.run_case('8.4', 'apache', 'linux/arm64', self.args(), self.output)
        self.assertFalse(result['ok'])
        self.assertTrue(any('Cleanup failed' in error for error in result['errors']))

    def test_interrupt_cleans_up(self):
        def fake(command, *args, **kwargs):
            if 'up' in command:
                raise KeyboardInterrupt
            return self.fake(command, *args, **kwargs)
        with patch.object(runner, 'execute', side_effect=fake):
            result = runner.run_case('8.4', 'apache', 'linux/arm64', self.args(), self.output)
        self.assertTrue(result['interrupted'])
        self.assertFalse(result['ok'])
        self.assertTrue(any('down' in c for c, _ in self.commands))

    def test_invalid_json_cannot_pass(self):
        for text in ('not json', '{}', '{"ok":true,"checks":{}}'):
            with self.assertRaises(RuntimeError):
                runner.decode_report(text, 'CLI')


if __name__ == '__main__':
    unittest.main()
