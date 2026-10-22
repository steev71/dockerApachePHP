# PHP Apache Docker Image

Optimalizált Apache + PHP Docker image helyi fejlesztéshez és szerveres használathoz.

Ez a repository verziózott, újraépíthető PHP image-eket készít a hivatalos `php:<verzio>-apache` alap image-re építve. A build támogatja az AMD64 és ARM64 platformokat, több gyakran használt PHP kiterjesztést tartalmaz, és opcionális Xdebug változatot is biztosít hibakereséshez.

## Főbb jellemzők

- Apache-alapú PHP image
- Több PHP minor verzió támogatása: `8.2`, `8.3`, `8.4`, `8.5`
- AMD64 és ARM64 támogatás
- Verzióra pinelt, reprodukálható extension telepítés
- Composer a hivatalos Composer image-ből másolva
- Opcionális Xdebug image változat

## Beépített PHP kiterjesztések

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

## Xdebug változat

Az Xdebug image a frissen buildelt saját Apache-image pontos digestjére épül,
a közös kiterjesztések újrafordítása nélkül. Alapértelmezett beállításai:

- `xdebug.mode=develop,debug`
- `xdebug.start_with_request=yes`
- `xdebug.client_port=9003`
- `xdebug.client_host=host.docker.internal`

## Példa tagek

- `dimenziokft/php:8.2-apache`
- `dimenziokft/php:8.2-xdebug`
- `dimenziokft/php:8.3-apache`
- `dimenziokft/php:8.3-xdebug`
- `dimenziokft/php:8.5-apache`
- `dimenziokft/php:8.5-xdebug`

## Példa használat

```bash
docker run --rm dimenziokft/php:8.5-apache php -v
docker run --rm dimenziokft/php:8.5-xdebug php -m
```

## Megjegyzések

- Az `-apache` tagek az alap runtime image-et adják.
- Az `-xdebug` tagek ugyanezt az image-et adják Xdebug támogatással.
- A PHP minor verzió kiválasztása build időben történik, ezért ugyanabból a közös alapból több PHP ág is fenntartható.
