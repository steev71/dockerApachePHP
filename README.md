# PHP Apache Docker Image

Optimalizált Apache + PHP Docker image, támogatja az ARM64 (Apple Silicon, AWS Graviton) és AMD64 architektúrákat.

Az image célja, hogy stabilan újraépíthető legyen: a külső PHP extensionök verziózva kerülnek telepítésre, a Composer pedig a hivatalos Composer image-ből másolódik be.

A projekt most közös, paraméterezhető [Dockerfile.base](Dockerfile.base) fájlt használ. A konkrét PHP minor verziót a `PHP_VERSION` build argument adja meg, így a 8.3 és 8.4 ugyanabból a közös build alapból készíthető.

## Telepített PHP kiterjesztések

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
- xdebug (opcionális)
- xmlreader
- xmlwriter
- zip

## Egyéb telepített eszközök

- composer

## XDebug konfiguráció

- xdebug.mode=develop,debug
- xdebug.idekey=docker
- xdebug.start_with_request=yes
- xdebug.log=/dev/stdout
- xdebug.log_level=0
- xdebug.client_port=9003
- xdebug.client_host=host.docker.internal

Az Xdebug csak akkor kerül bele az image-be, ha a build `WITH_XDEBUG=true` build argumenttel fut.

## Image építése

Az image-ek építéséhez a [make.sh](make.sh) script használható:

```bash
# Alapértelmezés: PHP 8.3
# Buildx beállítása (csak egyszer szükséges)
./make.sh setup

# Multi-platform image-ek építése (Docker registry szükséges a push-hoz)
./make.sh base    # Alap image XDebug nélkül
./make.sh xdebug  # Image XDebug-gal
./make.sh all     # Mindkét image

# Helyi platform image-ek építése (nincs szükség registry-re)
./make.sh base-local    # Alap image XDebug nélkül
./make.sh xdebug-local  # Image XDebug-gal
./make.sh all-local     # Mindkét image

# Interaktiv menu a PHP verzio es a build tipus kivalasztasahoz
./make.sh menu

# PHP 8.4 és PHP 8.5 image-ek ugyanebből a közös Dockerfile-ból
PHP_VERSION=8.4 ./make.sh base-local
PHP_VERSION=8.4 ./make.sh xdebug-local
PHP_VERSION=8.5 ./make.sh base-local
PHP_VERSION=8.5 ./make.sh xdebug-local
PHP_VERSION=8.5 ./make.sh all-local
```

### Registry beállítása

Ha eltérő repository-ba szeretnéd pusholni a képeket, add át az `IMAGE_REPOSITORY` környezeti változót:

```bash
IMAGE_REPOSITORY="docker.io/felhasznalonev/php" ./make.sh all
```

További használható változók:

- `PHP_VERSION` - a használt PHP minor verzió, alapértelmezésben `8.3`
- `BASE_TAG` - az alap image tagje, alapértelmezésben `${PHP_VERSION}-apache`
- `XDEBUG_TAG` - az Xdebug image tagje, alapértelmezésben `${PHP_VERSION}-xdebug`
- `PLATFORMS` - buildx platform lista, alapértelmezésben `linux/amd64,linux/arm64`
- `LOCAL_PLATFORM` - a `*-local` parancsok platformja, alapértelmezésben a futtató gép platformja
- `BUILDER_NAME` - a buildx builder neve, alapértelmezésben `multiarch-builder`
- `DOCKERFILE` - a használt Dockerfile, alapértelmezésben `Dockerfile.base`

### Interaktív menü

Ha a scriptet `menu` paraméterrel hívod meg, interaktívan kiválaszthatod:

- a generálandó PHP verziót (`8.3`, `8.4`, `8.5`)
- a futtatandó build parancsot (`base-local`, `xdebug-local`, `all-local`, `base`, `xdebug`, `all`, `setup`)

Példa:

```bash
./make.sh menu
```

## Javasolt struktúra

- A közös logika a [Dockerfile.base](Dockerfile.base) fájlban van.
- A `PHP_VERSION=8.3` és `PHP_VERSION=8.4` build ugyanazt a közös alapot használja.
- Ha a 8.4-nek később eltérő extension vagy workaround kell, akkor érdemes külön `Dockerfile.8.4`-re szétválni, de ezt csak valódi eltérésnél érdemes meglépni.

## Megjegyzések

- A `base` és `xdebug` parancsok `--push` opcióval dolgoznak, ezért bejelentkezett Docker registry szükséges.
- A `base-local`, `xdebug-local` és `all-local` parancsok `--load` opciót használnak, ezért ezek csak az aktuális platformra töltenek be image-et.
- A `PHP_VERSION=8.5` `base-local` és `xdebug-local` build útvonalak validálva vannak a jelenlegi pinelt extension verziókkal.
