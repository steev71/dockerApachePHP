"""Configuration tests without installing or starting any LaunchAgents."""
import importlib.util
import os
from pathlib import Path
import plistlib
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('launchd_manage', Path(__file__).resolve().parents[1] / 'launchd/manage.py')
manage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manage)


class LaunchdTests(unittest.TestCase):
    def config(self, **kwargs):
        with patch.dict(os.environ, {'HOME': '/Users/Test User', 'DOCKER_CONTEXT': 'desktop-linux'}, clear=True), \
                patch.object(manage.shutil, 'which', return_value='/usr/local/bin/docker'):
            return manage.configuration(**kwargs)

    def test_default_daily_schedule_does_not_run_on_load(self):
        config = self.config()
        self.assertEqual(config['StartCalendarInterval'], {'Hour': 6, 'Minute': 0})
        self.assertIs(config['RunAtLoad'], False)
        self.assertIs(config['KeepAlive'], False)
        self.assertEqual(config['ProgramArguments'], ['/bin/sh', str(manage.PROJECT / 'watch-base-images.sh'), '--build'])

    def test_explicit_paths_credentials_context_and_python(self):
        config = self.config()
        env = config['EnvironmentVariables']
        self.assertEqual(env['HOME'], '/Users/Test User')
        self.assertEqual(env['PYTHON_BIN'], sys.executable)
        self.assertEqual(env['DOCKER_CONTEXT'], 'desktop-linux')
        self.assertEqual(env['DOCKER_CONFIG'], '/Users/Test User/.docker')
        self.assertIn('/usr/local/bin', env['PATH'].split(':'))
        self.assertIn('/Applications/Docker.app/Contents/Resources/bin', env['PATH'].split(':'))
        self.assertEqual(plistlib.loads(plistlib.dumps(config)), config)

    def test_custom_schedule(self):
        self.assertEqual(self.config(hour=12, minute=35)['StartCalendarInterval'], {'Hour': 12, 'Minute': 35})

    def test_only_supported_build_environment_is_persisted(self):
        with patch.dict(os.environ, {'DOCKER_CONTEXT': 'desktop-linux', 'IMAGE_REPOSITORY': 'example/php', 'PHP_BASE_IMAGE': 'unsafe'}, clear=True), \
                patch.object(manage.shutil, 'which', return_value='/usr/local/bin/docker'):
            env = manage.configuration()['EnvironmentVariables']
        self.assertEqual(env['IMAGE_REPOSITORY'], 'example/php')
        self.assertNotIn('PHP_BASE_IMAGE', env)


if __name__ == '__main__':
    unittest.main()
