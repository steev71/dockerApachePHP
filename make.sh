#!/bin/sh

set -eu

IMAGE_REPOSITORY="${IMAGE_REPOSITORY:-dimenziokft/php}"
PHP_VERSION="${PHP_VERSION:-8.3}"
BASE_TAG_OVERRIDE="${BASE_TAG:-}"
XDEBUG_TAG_OVERRIDE="${XDEBUG_TAG:-}"
PLATFORMS="${PLATFORMS:-linux/amd64,linux/arm64}"
DOCKERFILE="${DOCKERFILE:-Dockerfile.base}"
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
		printf '  0) Kilepes\n> '
		read -r choice

		case "$choice" in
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
		printf '  2) xdebug-local\n'
		printf '  3) all-local\n'
		printf '  4) base\n'
		printf '  5) xdebug\n'
		printf '  6) all\n'
		printf '  7) setup\n'
		printf '  0) Kilepes\n> '
		read -r choice

		case "$choice" in
			1|base-local)
				command='base-local'
				break
				;;
			2|xdebug-local)
				command='xdebug-local'
				break
				;;
			3|all-local)
				command='all-local'
				break
				;;
			4|base)
				command='base'
				break
				;;
			5|xdebug)
				command='xdebug'
				break
				;;
			6|all)
				command='all'
				break
				;;
			7|setup)
				command='setup'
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
}

run_menu() {
	prompt_php_version
	prompt_build_command
	echo
	printf 'Kivalasztott build: PHP %s, parancs: %s\n' "$PHP_VERSION" "$command"
}

setup_builder() {
	if ! docker buildx inspect "$BUILDER_NAME" >/dev/null 2>&1; then
		docker buildx create --name "$BUILDER_NAME" --driver docker-container --use
	else
		docker buildx use "$BUILDER_NAME"
	fi

	docker buildx inspect --bootstrap >/dev/null
}

build_image() {
	tag="$1"
	output_flag="$2"
	platforms="$3"
	shift 3

	docker buildx build \
		--platform="$platforms" \
		--build-arg "PHP_VERSION=$PHP_VERSION" \
		"$@" \
		-t "${IMAGE_REPOSITORY}:${tag}" \
		"$output_flag" \
		--file "$DOCKERFILE" \
		.
}

run_command() {
case "$command" in
	setup)
		setup_builder
		;;
	base)
		build_image "$BASE_TAG" --push "$PLATFORMS"
		;;
	xdebug)
		build_image "$XDEBUG_TAG" --push "$PLATFORMS" --build-arg WITH_XDEBUG=true
		;;
	all)
		build_image "$BASE_TAG" --push "$PLATFORMS"
		build_image "$XDEBUG_TAG" --push "$PLATFORMS" --build-arg WITH_XDEBUG=true
		;;
	base-local)
		build_image "$BASE_TAG" --load "$LOCAL_PLATFORM"
		;;
	xdebug-local)
		build_image "$XDEBUG_TAG" --load "$LOCAL_PLATFORM" --build-arg WITH_XDEBUG=true
		;;
	all-local)
		build_image "$BASE_TAG" --load "$LOCAL_PLATFORM"
		build_image "$XDEBUG_TAG" --load "$LOCAL_PLATFORM" --build-arg WITH_XDEBUG=true
		;;
	*)
		echo "Usage: $0 {setup|base|xdebug|all|base-local|xdebug-local|all-local|menu}" >&2
		exit 1
		;;
esac
}

refresh_tags
command="${1:-all}"

if [ "$command" = 'menu' ]; then
	run_menu
fi

run_command
