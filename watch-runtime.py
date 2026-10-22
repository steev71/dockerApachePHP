"""Portable Unix locking and subprocess timeouts for the shell watcher."""
import argparse
from datetime import datetime, timezone
import fcntl
import math
import os
from pathlib import Path
import signal
import subprocess
import sys


def stop_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='action', required=True)
    lock = subparsers.add_parser('lock')
    lock.add_argument('path')
    lock.add_argument('command', nargs=argparse.REMAINDER)
    timed = subparsers.add_parser('timeout')
    timed.add_argument('seconds', type=float)
    timed.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error('a command is required')
    if args.action == 'lock':
        path = Path(args.path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                print(f'{stamp} Another watcher is running; skipping.', flush=True)
                return 0
            # The shell holds the same kernel lock after exec, including when
            # invoked manually alongside launchd. A crash releases it naturally.
            os.set_inheritable(handle.fileno(), True)
            os.execvpe(args.command[0], args.command,
                       {**os.environ, 'PHP_WATCH_LOCKED': '1'})
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error('timeout must be a positive finite number')
    process = subprocess.Popen(args.command, start_new_session=True)

    def interrupted(signum, _frame):
        stop_process_group(process)
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        result = process.wait(timeout=args.seconds)
        return result if result >= 0 else 128 - result
    except subprocess.TimeoutExpired:
        stop_process_group(process)
        print(f'Command timed out after {args.seconds:g}s.', file=sys.stderr)
        return 124


if __name__ == '__main__':
    try:
        sys.exit(main())
    except OSError as error:
        print(f'Watcher runtime error: {error}', file=sys.stderr)
        sys.exit(1)
