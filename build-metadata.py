"""Read immutable build digests and record successfully published image pairs."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def validated_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', value):
        raise ValueError('missing or invalid Apache image sha256 digest')
    return value


def image_digest(kind, path):
    if kind == 'digest':
        return validated_digest(path)
    path = Path(path)
    if kind == 'registry':
        return validated_digest(json.loads(path.read_text()).get('containerimage.digest'))
    if kind != 'oci':
        raise ValueError('expected registry or oci')
    index = json.loads((path / 'index.json').read_text())
    descriptors = index.get('manifests', [])
    if len(descriptors) != 1:
        raise ValueError('expected exactly one root descriptor in the Apache OCI layout')
    digest = validated_digest(descriptors[0].get('digest'))
    blob = (path / 'blobs/sha256' / digest.split(':', 1)[1]).read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest.split(':', 1)[1]:
        raise ValueError('Apache OCI manifest content does not match its digest')
    return digest


def record_state(directory, version, repository, platforms, source):
    if not re.fullmatch(r'[0-9]+\.[0-9]+', version):
        raise ValueError('invalid PHP branch for build state')
    prefix = f'php:{version}-apache@'
    if not source.startswith(prefix):
        raise ValueError('build state requires the official PHP branch and a pinned digest')
    validated_digest(source[len(prefix):])
    if any('\n' in value or '\r' in value for value in (repository, platforms)):
        raise ValueError('invalid build state configuration')
    state = Path(directory)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    content = f'# repository={repository}\n# platforms={platforms}\n{version} {source}\n'
    with tempfile.NamedTemporaryFile(mode='w', dir=state, prefix='.candidate.', delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temporary, state / f'last-successful-build-{version}')
    finally:
        temporary.unlink(missing_ok=True)
    print(f'==> PHP {version}: sikeres Apache + Xdebug buildallapot elmentve.')


if __name__ == '__main__':
    try:
        if len(sys.argv) == 7 and sys.argv[1] == 'record':
            record_state(*sys.argv[2:])
        elif len(sys.argv) == 3:
            print(image_digest(*sys.argv[1:]))
        else:
            raise ValueError('usage: build-metadata.py registry|oci PATH, digest SHA256, or record STATE_DIR VERSION REPOSITORY PLATFORMS SOURCE')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Apache build metadata error: {error}', file=sys.stderr)
        sys.exit(1)
