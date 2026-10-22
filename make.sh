#!/bin/sh

set -eu
umask 077

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"
. "$SCRIPT_DIR/php-versions.sh"

IMAGE_REPOSITORY="${IMAGE_REPOSITORY:-dimenziokft/php}"
PHP_VERSION="${PHP_VERSION:-8.3}"
BASE_TAG_OVERRIDE="${BASE_TAG:-}"
XDEBUG_TAG_OVERRIDE="${XDEBUG_TAG:-}"
PLATFORMS="${PLATFORMS:-linux/amd64,linux/arm64}"
DOCKERFILE="${DOCKERFILE:-Dockerfile.base}"
XDEBUG_DOCKERFILE="${XDEBUG_DOCKERFILE:-Dockerfile.xdebug}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
STATE_DIR="${STATE_DIR:-$SCRIPT_DIR/.build-state}"
REGISTRY_TIMEOUT="${REGISTRY_TIMEOUT:-120}"
export STATE_DIR PYTHON_BIN PHP_VERSION
build_work_dir=''
trap '[ -z "$build_work_dir" ] || rm -rf "$build_work_dir"' 0
trap 'exit 130' INT
trap 'exit 143' TERM
BUILDER_NAME="${BUILDER_NAME:-multiarch-builder}"
LOCAL_PLATFORM="${LOCAL_PLATFORM:-linux/$(uname -m)}"

case "$LOCAL_PLATFORM" in
	linux/x86_64)
		LOCAL_PLATFORM="linux/amd64"
		;;
	linux/aarch64)
		LOCAL_PLATFORM="linux/arm64"
		;;
esac

refresh_tags() {
	BASE_TAG="${BASE_TAG_OVERRIDE:-${PHP_VERSION}-apache}"
	XDEBUG_TAG="${XDEBUG_TAG_OVERRIDE:-${PHP_VERSION}-xdebug}"
}

prompt_php_version() {
	while :; do
		printf 'Valaszd ki a PHP verziot:\n'
		printf '  1) 8.3\n'
		printf '  2) 8.4\n'
		printf '  3) 8.5\n'
		printf '  4) 8.2\n'
		printf '  0) Kilepes\n> '
		read -r choice

		case "$choice" in
			4|8.2)
				PHP_VERSION="8.2"
				break
				;;
			1|8.3)
				PHP_VERSION="8.3"
				break
				;;
			2|8.4)
				PHP_VERSION="8.4"
				break
				;;
			3|8.5)
				PHP_VERSION="8.5"
				break
				;;
			0)
				echo 'Megszakitva.'
				exit 0
				;;
			*)
				echo 'Ervenytelen valasztas.' >&2
				;;
		esac
	done

	refresh_tags
}

prompt_build_command() {
	while :; do
		printf '\nValaszd ki a build tipusat:\n'
		printf '  1) base-local\n'
		printf '  2) all-local\n'
		printf '  3) base\n'
		printf '  4) all\n'
		printf '  5) all-versions (8.2, 8.3, 8.4, 8.5; push)\n'
		printf '  6) all-versions-local (8.2, 8.3, 8.4, 8.5; nincs push)\n'
		printf '  7) setup\n'
		printf '  0) Kilepes\n> '
		read -r choice

		case "$choice" in
			1|base-local) command='base-local' ;;
			2|all-local) command='all-local' ;;
			3|base) command='base' ;;
			4|all) command='all' ;;
			5|all-versions) command='all-versions' ;;
			6|all-versions-local) command='all-versions-local' ;;
			7|setup) command='setup' ;;
			0) echo 'Megszakitva.'; exit 0 ;;
			*) echo 'Ervenytelen valasztas.' >&2; continue ;;
		esac
		break
	done
}

run_menu() {
	prompt_php_version
	prompt_build_command
	echo
	printf 'Kivalasztott build: PHP %s, parancs: %s\n' "$PHP_VERSION" "$command"
}

setup_builder() {
	if builder_info="$(docker buildx inspect "$BUILDER_NAME" 2>/dev/null)"; then
		builder_driver="$(printf '%s\n' "$builder_info" | awk '$1 == "Driver:" { print $2; exit }')"
		if [ "$builder_driver" != 'docker-container' ]; then
			printf 'A(z) %s builder drivere: %s; docker-container szukseges. Adj meg masik BUILDER_NAME erteket.\n' \
				"$BUILDER_NAME" "$builder_driver" >&2
			return 1
		fi
	else
		docker buildx create --name "$BUILDER_NAME" --driver docker-container
	fi

	docker buildx inspect "$BUILDER_NAME" --bootstrap >/dev/null
}

build_image() {
	tag="$1"
	output_flag="$2"
	platforms="$3"
	build_dockerfile="$4"
	shift 4

	docker buildx build \
		--builder "$BUILDER_NAME" \
		--pull \
		--platform="$platforms" \
		--build-arg "PHP_VERSION=$PHP_VERSION" \
		--progress=plain \
		"$@" \
		-t "${IMAGE_REPOSITORY}:${tag}" \
		"$output_flag" \
		--file "$build_dockerfile" \
		.
}

build_base() {
	base_output="$1"
	base_platforms="$2"
	base_php_image="$3"
	shift 3
	build_image "$BASE_TAG" "$base_output" "$base_platforms" "$DOCKERFILE" \
		--build-arg "PHP_BASE_IMAGE=$base_php_image" "$@"
}

build_pair() {
	pair_output="$1"
	pair_platforms="$2"
	command -v "$PYTHON_BIN" >/dev/null 2>&1 || {
		echo 'Python 3 szukseges a build digest ellenorzesehez.' >&2
		return 1
	}
	pair_php_image="${PHP_BASE_IMAGE:-php:${PHP_VERSION}-apache}"
	record_pair_state=false
	if [ "$pair_output" = '--push' ] && \
		[ "$BASE_TAG" = "${PHP_VERSION}-apache" ] && [ "$XDEBUG_TAG" = "${PHP_VERSION}-xdebug" ] && \
		[ "$DOCKERFILE" = 'Dockerfile.base' ] && [ "$XDEBUG_DOCKERFILE" = 'Dockerfile.xdebug' ]; then
		case " $PHP_VERSIONS " in
			*" $PHP_VERSION "*)
				case "$pair_php_image" in
					"php:${PHP_VERSION}-apache")
						# Resolve once, before building, and pin the actual PHP source.
						upstream_digest="$("$PYTHON_BIN" "$SCRIPT_DIR/watch-runtime.py" timeout "$REGISTRY_TIMEOUT" \
							docker buildx imagetools inspect "$pair_php_image" --format '{{.Manifest.Digest}}')"
						upstream_digest="$("$PYTHON_BIN" "$SCRIPT_DIR/build-metadata.py" digest "$upstream_digest")"
						pair_php_image="$pair_php_image@$upstream_digest"
						record_pair_state=true
						;;
					"php:${PHP_VERSION}-apache@sha256:"*)
						"$PYTHON_BIN" "$SCRIPT_DIR/build-metadata.py" digest "${pair_php_image##*@}" >/dev/null
						record_pair_state=true
						;;
				esac
				;;
		esac
	fi
	build_work_dir="$(mktemp -d "${TMPDIR:-/tmp}/php-xdebug.XXXXXX")"
	if [ "$pair_output" = '--push' ]; then
		build_base "$pair_output" "$pair_platforms" "$pair_php_image" --metadata-file "$build_work_dir/apache.json"
		apache_digest="$("$PYTHON_BIN" "$SCRIPT_DIR/build-metadata.py" registry "$build_work_dir/apache.json")"
		apache_context="docker-image://${IMAGE_REPOSITORY}@${apache_digest}"
	else
		# Export the same build to Docker and a local OCI layout. The isolated
		# docker-container builder cannot use Docker Engine's local image store.
		build_base "$pair_output" "$pair_platforms" "$pair_php_image" --provenance=false \
			--output "type=oci,dest=$build_work_dir/apache-oci,tar=false"
		apache_digest="$("$PYTHON_BIN" "$SCRIPT_DIR/build-metadata.py" oci "$build_work_dir/apache-oci")"
		apache_context="oci-layout://${build_work_dir}/apache-oci@${apache_digest}"
	fi
	printf '==> Xdebug Apache alap: %s\n' "$apache_context"
	build_image "$XDEBUG_TAG" "$pair_output" "$pair_platforms" "$XDEBUG_DOCKERFILE" \
		--build-context "apache-base=$apache_context"
	if [ "$record_pair_state" = true ]; then
		"$PYTHON_BIN" "$SCRIPT_DIR/build-metadata.py" record "$STATE_DIR" "$PHP_VERSION" \
			"$IMAGE_REPOSITORY" "$pair_platforms" "$pair_php_image"
	elif [ "$pair_output" = '--push' ]; then
		echo '==> Egyedi tag, Dockerfile vagy PHP-alapkep: a figyelo allapota nem frissul.'
	fi
	rm -rf "$build_work_dir"
	build_work_dir=''
}

run_command() {
case "$command" in
	all-versions|all-versions-local)
		if [ -n "${BASE_TAG_OVERRIDE}${XDEBUG_TAG_OVERRIDE}${PHP_BASE_IMAGE:-}" ]; then
			echo 'Az osszes verzio epitesehez BASE_TAG, XDEBUG_TAG es PHP_BASE_IMAGE nem adhato meg.' >&2
			exit 1
		fi
		;;
esac

case "$command" in
	base|all|base-local|all-local|all-versions|all-versions-local)
		setup_builder
		;;
esac

case "$command" in
	all-versions|all-versions-local)
		if [ "$command" = 'all-versions' ]; then
			versions_output='--push'
			versions_platforms="$PLATFORMS"
		else
			versions_output='--load'
			versions_platforms="$LOCAL_PLATFORM"
		fi
		for PHP_VERSION in $PHP_VERSIONS; do
			refresh_tags
			printf '==> PHP %s: base + Xdebug\n' "$PHP_VERSION"
			build_pair "$versions_output" "$versions_platforms"
		done
		;;
	setup)
		setup_builder
		;;
	base)
		build_base --push "$PLATFORMS" "${PHP_BASE_IMAGE:-php:${PHP_VERSION}-apache}"
		;;
	all)
		build_pair --push "$PLATFORMS"
		;;
	base-local)
		build_base --load "$LOCAL_PLATFORM" "${PHP_BASE_IMAGE:-php:${PHP_VERSION}-apache}"
		;;
	all-local)
		build_pair --load "$LOCAL_PLATFORM"
		;;
	*)
		echo "Usage: $0 {setup|base|all|base-local|all-local|all-versions|all-versions-local|menu}" >&2
		echo 'Compatibility aliases: xdebug=all, xdebug-local=all-local' >&2
		exit 1
		;;
esac
}

refresh_tags
command="${1:-all}"

if [ "$command" = 'menu' ]; then
	run_menu
fi

# Preserve old CLI names; the interactive menu only exposes canonical modes.
case "$command" in
	xdebug) command='all' ;;
	xdebug-local) command='all-local' ;;
esac

# Watcher and manual published pairs share the same lock. A watcher child
# inherits PHP_WATCH_LOCKED and must not acquire the lock a second time.
case "$command" in
	all|all-versions)
		if [ "${PHP_WATCH_LOCKED:-}" != '1' ]; then
			exec "$PYTHON_BIN" "$SCRIPT_DIR/watch-runtime.py" lock "$STATE_DIR/watch.lock" \
				/bin/sh "$SCRIPT_DIR/make.sh" "$command"
		fi
		;;
esac

run_command
