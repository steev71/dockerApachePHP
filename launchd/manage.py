"""Render/install the current user's daily PHP image watcher LaunchAgent."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

LABEL = 'hu.dimenziokft.php-image-watch'
PROJECT = Path(__file__).resolve().parents[1]


def configuration(hour=6, minute=0):
    docker = shutil.which('docker')
    if docker is None:
        raise RuntimeError('Docker CLI is not on PATH')
    context = os.environ.get('DOCKER_CONTEXT') or subprocess.check_output(
        [docker, 'context', 'show'], text=True, timeout=15).strip()
    home = Path.home()
    logs = home / 'Library/Logs/php-image-watch'
    paths = [str(Path(sys.executable).parent), str(Path(docker).parent),
             str(home / '.docker/bin'), '/Applications/Docker.app/Contents/Resources/bin',
             '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', '/usr/sbin', '/sbin']
    environment = {
        'HOME': str(home), 'PATH': ':'.join(dict.fromkeys(paths)),
        'PYTHON_BIN': sys.executable, 'DOCKER_CONTEXT': context,
        'DOCKER_CONFIG': str(Path(os.environ.get('DOCKER_CONFIG', home / '.docker')).expanduser().resolve()),
    }
    for name in ('STATE_DIR', 'IMAGE_REPOSITORY', 'PLATFORMS', 'BUILDER_NAME', 'REGISTRY_TIMEOUT'):
        if name in os.environ:
            environment[name] = os.environ[name]
    return {
        'Label': LABEL,
        'ProgramArguments': ['/bin/sh', str(PROJECT / 'watch-base-images.sh'), '--build'],
        'WorkingDirectory': str(PROJECT),
        'EnvironmentVariables': environment,
        'StartCalendarInterval': {'Hour': hour, 'Minute': minute},
        'RunAtLoad': False,
        'KeepAlive': False,
        'ProcessType': 'Background',
        'StandardOutPath': str(logs / 'stdout.log'),
        'StandardErrorPath': str(logs / 'stderr.log'),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('render', 'install', 'uninstall', 'status'), default='render', nargs='?')
    parser.add_argument('--hour', type=int, default=6, choices=range(24))
    parser.add_argument('--minute', type=int, default=0, choices=range(60))
    args = parser.parse_args()
    domain = f'gui/{os.getuid()}'
    target = f'{domain}/{LABEL}'
    destination = Path.home() / 'Library/LaunchAgents' / f'{LABEL}.plist'
    if args.action == 'status':
        return subprocess.run(['/bin/launchctl', 'print', target]).returncode
    if args.action == 'uninstall':
        subprocess.run(['/bin/launchctl', 'bootout', target], check=False)
        destination.unlink(missing_ok=True)
        print(f'Removed {destination}; build state and logs retained.')
        return 0
    config = configuration(args.hour, args.minute)
    content = plistlib.dumps(config)
    if args.action == 'render':
        sys.stdout.buffer.write(content)
        return 0
    if sys.platform != 'darwin':
        raise RuntimeError('LaunchAgent installation requires macOS')
    existing = subprocess.run(['/bin/launchctl', 'print', target], capture_output=True, text=True)
    if existing.returncode == 0 and 'state = running' in existing.stdout:
        raise RuntimeError('The watcher is running; wait for it to finish before reinstalling')
    destination.parent.mkdir(parents=True, exist_ok=True)
    Path(config['StandardOutPath']).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        subprocess.run(['/usr/bin/plutil', '-lint', str(temporary)], check=True)
        if existing.returncode == 0:
            subprocess.run(['/bin/launchctl', 'bootout', target], check=True)
        os.replace(temporary, destination)
        subprocess.run(['/bin/launchctl', 'enable', target], check=True)
        subprocess.run(['/bin/launchctl', 'bootstrap', domain, str(destination)], check=True)
    finally:
        temporary.unlink(missing_ok=True)
    print(f'Installed {destination}')
    print(f'Daily at {args.hour:02}:{args.minute:02} in the Mac local timezone. No immediate build started.')
    print(f'Logs: {Path(config["StandardOutPath"]).parent}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'LaunchAgent error: {error}', file=sys.stderr)
        sys.exit(1)
