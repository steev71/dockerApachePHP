#!/bin/sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
. "$SCRIPT_DIR/php-versions.sh"
export PHP_VERSIONS
exec "${PYTHON_BIN:-python3}" "$SCRIPT_DIR/test-images.py" "$@"
