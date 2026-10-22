# PHP Apache Docker Image

Optimized Apache + PHP Docker image for local development and server deployments.

This repository provides reproducible, versioned PHP images built on top of the official `php:<version>-apache` base image. The build supports both AMD64 and ARM64 platforms and includes a curated set of commonly used PHP extensions, with an optional Xdebug variant for debugging.

## Highlights

- Apache-based PHP image
- Multi-version build flow for PHP `8.2`, `8.3`, `8.4`, and `8.5`
- AMD64 and ARM64 support
- Reproducible extension installation with pinned versions
- Composer copied from the official Composer image
- Optional Xdebug image variant

## Included PHP extensions

- apcu
- bz2
- curl
- dom
- gd
- imagick
- intl
- ldap
- mbstring
- opcache
- pcntl
- pdo
- pdo_firebird
- pdo_mysql
- pdo_pgsql
- redis
- soap
- xmlreader
- xmlwriter
- zip

## Xdebug variant

The Xdebug image extends the freshly built Apache image pinned to its exact
digest, without recompiling common extensions. It includes these defaults:

- `xdebug.mode=develop,debug`
- `xdebug.start_with_request=yes`
- `xdebug.client_port=9003`
- `xdebug.client_host=host.docker.internal`

## Example tags

- `dimenziokft/php:8.2-apache`
- `dimenziokft/php:8.2-xdebug`
- `dimenziokft/php:8.3-apache`
- `dimenziokft/php:8.3-xdebug`
- `dimenziokft/php:8.5-apache`
- `dimenziokft/php:8.5-xdebug`

## Example usage

```bash
docker run --rm dimenziokft/php:8.5-apache php -v
docker run --rm dimenziokft/php:8.5-xdebug php -m
```

## Notes

- The `-apache` tags provide the base runtime image.
- The `-xdebug` tags provide the same image with Xdebug enabled.
- PHP minor version selection is handled during the build process, so the repository can maintain multiple PHP lines from a shared base.
