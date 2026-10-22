#!/bin/sh

# macOS/Linux: check registry manifests; rebuild and push only with --build.
set -eu
umask 077

mode="${1:---check}"
if [ "$#" -gt 1 ]; then
	printf 'Usage: %s [--check|--build]\n' "$0" >&2
	exit 2
fi
case "$mode" in
	--check|--build) ;;
	*) printf 'Usage: %s [--check|--build]\n' "$0" >&2; exit 2 ;;
esac

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"
. "$SCRIPT_DIR/php-versions.sh"
STATE_DIR="${STATE_DIR:-$SCRIPT_DIR/.build-state}"
IMAGE_REPOSITORY="${IMAGE_REPOSITORY:-dimenziokft/php}"
PLATFORMS="${PLATFORMS:-linux/amd64,linux/arm64}"
REGISTRY_TIMEOUT="${REGISTRY_TIMEOUT:-120}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
export IMAGE_REPOSITORY PLATFORMS PYTHON_BIN STATE_DIR

log() {
	printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"
}

# These overrides could make different PHP branches overwrite the same image,
# or bypass the standard Dockerfile and its security version check.
if [ -n "${BASE_TAG:-}${XDEBUG_TAG:-}${PHP_BASE_IMAGE:-}" ] ||
	[ "${DOCKERFILE:-Dockerfile.base}" != 'Dockerfile.base' ] ||
	[ "${XDEBUG_DOCKERFILE:-Dockerfile.xdebug}" != 'Dockerfile.xdebug' ]; then
	log 'ERROR: BASE_TAG, XDEBUG_TAG, PHP_BASE_IMAGE and custom DOCKERFILE/XDEBUG_DOCKERFILE are unsupported.' >&2
	exit 1
fi

for dependency in docker "$PYTHON_BIN" mktemp cmp awk; do
	if ! command -v "$dependency" >/dev/null 2>&1; then
		log "ERROR: missing command: $dependency" >&2
		exit 1
	fi
done

if [ "${PHP_WATCH_LOCKED:-}" != '1' ]; then
	exec "$PYTHON_BIN" "$SCRIPT_DIR/watch-runtime.py" lock "$STATE_DIR/watch.lock" \
		/bin/sh "$SCRIPT_DIR/watch-base-images.sh" "$mode"
fi

snapshot="$(mktemp "$STATE_DIR/.snapshot.XXXXXX")"
previous=''
candidate=''
trap 'rm -f "$snapshot"; [ -z "$previous" ] || rm -f "$previous"; [ -z "$candidate" ] || rm -f "$candidate"' 0
previous="$(mktemp "$STATE_DIR/.previous.XXXXXX")"
trap 'exit 130' INT
trap 'exit 143' TERM

printf '# repository=%s\n# platforms=%s\n' "$IMAGE_REPOSITORY" "$PLATFORMS" > "$snapshot"

# Read all manifests before starting any build. A registry failure must
# never be interpreted as an upstream update or saved as a successful baseline.
for version in $PHP_VERSIONS; do
	image="php:${version}-apache"
	if ! digest="$("$PYTHON_BIN" "$SCRIPT_DIR/watch-runtime.py" timeout "$REGISTRY_TIMEOUT" docker buildx imagetools inspect \
		"$image" --format '{{.Manifest.Digest}}')"; then
		log "ERROR: cannot query $image; successful-build state is unchanged." >&2
		exit 1
	fi
	hex="${digest#sha256:}"
	case "$hex" in
		''|*[!0-9a-f]*) log "ERROR: invalid digest for $image: $digest" >&2; exit 1 ;;
	esac
	if [ "$digest" = "$hex" ] || [ "${#hex}" -ne 64 ]; then
		log "ERROR: invalid digest for $image: $digest" >&2
		exit 1
	fi
	printf '%s %s@%s\n' "$version" "$image" "$digest" >> "$snapshot"
	log "$image -> $digest"
done

# Each branch is committed separately, only after its base AND Xdebug pushes.
# Reuse the original combined state as a read-only fallback after upgrading.
legacy_baseline="$STATE_DIR/last-successful-build"
changed=0
while read -r version image; do
	case " $PHP_VERSIONS " in
		*" $version "*) ;;
		*) continue ;;
	esac
	baseline="$STATE_DIR/last-successful-build-$version"
	candidate="$(mktemp "$STATE_DIR/.candidate.XXXXXX")"
	printf '# repository=%s\n# platforms=%s\n%s %s\n' \
		"$IMAGE_REPOSITORY" "$PLATFORMS" "$version" "$image" > "$candidate"
	if [ -f "$baseline" ]; then
		cp "$baseline" "$previous"
	elif [ -f "$legacy_baseline" ]; then
		awk -v version="$version" '/^#/ || $1 == version' "$legacy_baseline" > "$previous"
	else
		: > "$previous"
	fi
	if cmp -s "$candidate" "$previous"; then
		log "PHP $version unchanged; skipping base and Xdebug builds."
		rm -f "$candidate"
		continue
	fi
	changed=1
	log "PHP $version base image or build configuration changed (or no successful build recorded)."
	if [ "$mode" = '--check' ]; then
		log "Check only: PHP $version needs an all build; no build, push or state update."
		rm -f "$candidate"
		continue
	fi
	# Pin the checked manifest for both builds, even if the upstream tag moves.
	log "Building and pushing PHP $version (all), base: $image"
	if ! PHP_VERSION="$version" PHP_BASE_IMAGE="$image" ./make.sh all; then
		log "ERROR: PHP $version build/push failed; its baseline is unchanged. Earlier successful versions remain recorded." >&2
		exit 1
	fi
	# make.sh commits the same state for manual and watcher builds.
	if ! cmp -s "$candidate" "$baseline"; then
		log "ERROR: PHP $version build finished without the expected saved state." >&2
		exit 1
	fi
	rm -f "$candidate"
	log "PHP $version base and Xdebug built and pushed successfully; state saved."
done < "$snapshot"

if [ "$changed" -eq 0 ]; then
	log 'No PHP base-image changes since the last successful builds.'
fi
