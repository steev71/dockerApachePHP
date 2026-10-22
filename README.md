# PHP Apache Docker Image

Optimalizált Apache + PHP Docker image, támogatja az ARM64 (Apple Silicon, AWS Graviton) és AMD64 architektúrákat.

Az image célja, hogy stabilan újraépíthető legyen: a külső PHP extensionök verziózva kerülnek telepítésre, a Composer pedig a hivatalos Composer image-ből másolódik be.

A projekt most közös, paraméterezhető [Dockerfile.base](Dockerfile.base) fájlt használ. A konkrét PHP minor verziót a `PHP_VERSION` build argument adja meg, így a 8.2, 8.3, 8.4 és 8.5 ugyanabból a közös build alapból készíthető.
A támogatott ágak közös listája a `php-versions.sh` fájlban van.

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

A `Dockerfile.base` kizárólag a saját Apache runtime image-et építi.
A `Dockerfile.xdebug` ezt egészíti ki Xdebuggal: a közös kiterjesztéseket,
Apache-beállításokat és Composert változatlanul örökli.

Az `all` parancs előbb friss Apache-image-et épít és pushol.
A build `--metadata-file` eredményéből kiolvasott `containerimage.digest` alapján
az Xdebug alapja `docker-image://<saját-repository>@sha256:...` névvel kerül átadásra
az `apache-base` build contextben. A script nem kérdezi le újra a változó Apache-taget,
és hibás/hiányzó buildmetadata esetén nem indítja el az Xdebug-buildet.
Mindkét architektúra ugyanahhoz a frissen kiadott Apache manifest-indexhez kötött.

A `*-local` módok az Apache-buildet egyszerre töltik be a helyi Dockerbe és
exportálják egy ideiglenes OCI-könyvtárba. Az Xdebug ezt a helyi OCI-image-et
használja az ellenőrzött manifest-digesttel (`oci-layout://...@sha256:...`),
registry-push nélkül. A könyvtár siker és hiba esetén is törlődik.
Ehhez a helyi buildmódhoz Buildx és BuildKit **0.13 vagy újabb**, valamint
átmeneti lemezterület szükséges az Apache-image exportjához.

Az `all` / `all-local` az Apache-alapot egyszer építi fel, majd abból az Xdebug-image-et.
A régi `xdebug` és `xdebug-local` parancsnevek kompatibilitási aliasok:
`xdebug` = `all`, `xdebug-local` = `all-local`. A menüben nem szerepelnek.
A korábbi `WITH_XDEBUG` build argument helyett a script választja ki a külön
Dockerfile-t. Xdebug építéséhez a `make.sh` parancsait használd, mert ezek adják
át a kötelező, digesthez rögzített `apache-base` build contextet.

## Image építése

Az image-ek építéséhez a [make.sh](make.sh) script használható:

A script minden buildnél `--pull` kapcsolóval ellenőrzi és szükség esetén letölti
az alapképek friss változatát. A közös Dockerfile még a kiterjesztések fordítása
előtt ellenőrzi a tényleges PHP runtime verzióját minden célarchitektúrán.
A CVE-2026-109618 és CVE-2026-109619 javítása miatt a minimális stabil verziók:
PHP **8.2.35**, **8.3.36**, **8.4.27**, illetve **8.5.12**. Régebbi vagy előzetes kiadásnál,
illetve ismeretlen verzióágnál a build hibával leáll, így az nem kerülhet pusholásra.
Új PHP-verzióág támogatásakor a Dockerfile minimumverzió-táblázatát is frissíteni kell.
Egyedi `DOCKERFILE` használatakor abban is gondoskodni kell a verzióellenőrzésről.

A script minden build előtt automatikusan előkészíti a `BUILDER_NAME` nevű,
`docker-container` driverű buildert, és a buildet kifejezetten azon futtatja.
Az aktuálisan kiválasztott globális buildert nem módosítja. Ha a megadott név
már más driverű builderhez tartozik, válassz másik `BUILDER_NAME` értéket.
Paraméter nélkül a script az `all` módot futtatja, amely pushol;
push nélküli helyi építéshez használd a `./make.sh all-local` parancsot.

```bash
# Alapértelmezés: PHP 8.3
# Buildx előkészítése külön is kérhető (a build automatikusan elvégzi)
./make.sh setup

# Multi-platform image-ek építése (Docker registry szükséges a push-hoz)
./make.sh base    # Alap image XDebug nélkül
./make.sh all     # Mindkét image

# Helyi platform image-ek építése (nincs szükség registry-re)
./make.sh base-local    # Alap image XDebug nélkül
./make.sh all-local     # Mindkét image

# Minden támogatott PHP-verzió alap- és Xdebug-image-e, mindkét architektúrára:
./make.sh all-versions        # 8.2 + 8.3 + 8.4 + 8.5, push-sal
./make.sh all-versions-local  # Ugyanez a helyi platformra, push nélkül

# Külön PHP 8.2, a közös Dockerfile-ból:
PHP_VERSION=8.2 ./make.sh all-local

# Interaktiv menu a PHP verzio es a build tipus kivalasztasahoz
./make.sh menu

# PHP 8.4 és PHP 8.5 image-ek ugyanebből a közös Dockerfile-ból
PHP_VERSION=8.4 ./make.sh all-local
PHP_VERSION=8.5 ./make.sh all-local
```

### Registry beállítása

Ha eltérő repository-ba szeretnéd pusholni a képeket, add át az `IMAGE_REPOSITORY` környezeti változót:

```bash
IMAGE_REPOSITORY="docker.io/felhasznalonev/php" ./make.sh all
```

További használható változók:

- `PHP_VERSION` - a használt PHP minor verzió, alapértelmezésben `8.3`
- `PHP_BASE_IMAGE` - opcionális konkrét PHP-alapkép (digesttel is megadható); alapértelmezésben `php:${PHP_VERSION}-apache`
- `BASE_TAG` - az alap image tagje, alapértelmezésben `${PHP_VERSION}-apache`
- `XDEBUG_TAG` - az Xdebug image tagje, alapértelmezésben `${PHP_VERSION}-xdebug`
- `PLATFORMS` - buildx platform lista, alapértelmezésben `linux/amd64,linux/arm64`
- `LOCAL_PLATFORM` - a `*-local` parancsok platformja, alapértelmezésben a futtató gép platformja
- `BUILDER_NAME` - a buildx builder neve, alapértelmezésben `multiarch-builder`
- `DOCKERFILE` - az Apache Dockerfile-ja, alapértelmezésben `Dockerfile.base`
- `XDEBUG_DOCKERFILE` - az Xdebug Dockerfile-ja, alapértelmezésben `Dockerfile.xdebug`
- `PYTHON_BIN` - a digestellenőrzést futtató Python 3; alapértelmezés `python3`

### Interaktív menü

Ha a scriptet `menu` paraméterrel hívod meg, interaktívan kiválaszthatod:

- a generálandó PHP verziót (`8.2`, `8.3`, `8.4`, `8.5`)
- a futtatandó build parancsot (`base-local`, `all-local`, `base`, `all`, `all-versions`, `all-versions-local`, `setup`)

Példa:

```bash
./make.sh menu
```

## Image-ek funkcionális tesztelése

A `test-images.sh` már elkészült image-eket tesztel; **soha nem buildel és nem pushol**.
Alapértelmezésben nem is tölt le image-et (`--pull never`). Python 3,
futó Docker és a `--wait` kapcsolót támogató Docker Compose szükséges.

```sh
# Egy verzió Apache- és Xdebug-image-e, a futtató gép architektúráján:
./test-images.sh 8.5

# Minden verzió, mindkét architektúrán: összesen 16 image/platform teszteset.
./test-images.sh all --platform all

# Konkrét architektúra és változat:
./test-images.sh 8.4 --platform amd64 --variant apache
./test-images.sh 8.4 --platform arm64 --variant xdebug

# Kifejezetten engedélyezett registry-letöltés, ha a szükséges image hiányzik:
./test-images.sh all --platform all --pull missing
```

A `--platform` lehet `native` (alapértelmezés), `amd64`, `arm64`, `linux/amd64`,
`linux/arm64` vagy `all`. A `--variant` lehet `apache`, `xdebug` vagy `all`
(alapértelmezés). Az `IMAGE_REPOSITORY` és `PYTHON_BIN` a szokásos módon
felülírható. Másik architektúrát futtatni képes Docker/emuláció és az adott
platformhoz elérhető image szükséges; a teszt a tényleges futási architektúrát is
ellenőrzi. Hiányzó image esetén hiba keletkezik, automatikus build nem indul.
Régi, sérülékeny PHP-verziót tartalmazó image a biztonsági minimumteszten elbukik.

A teszt egy külön, véletlenszerű nevű Compose-projektben indít Apache-ot,
csak olvasható root fájlrendszerrel és fixture-mountokkal, írható `/tmp` tmpfs-sel.
Nincs publikált host-port; a valódi HTTP-kérést a tesztkonténerből a saját
Apache-jának küldi. A hálózat belső, nem használ alkalmazásadatbázist vagy
alkalmazásvolume-ot. A konténert és a saját hálózatát a futás végén, hiba vagy
szokásos megszakítás esetén is eltakarítja. A meglévő alkalmazáskonténerekhez,
image-ekhez, buildállapothoz és ütemezéshez nem nyúl.

CLI-ben és HTTP-n keresztül is ellenőrzi:

- a PHP-verzióágat, a javított minimumverziót, a SAPI-t és az architektúrát;
- minden elvárt kiterjesztés betöltését és az Xdebug jelenlétét/hiányát;
- az INTL magyar szám-, HUF pénz-, dátumformázását és ékezetes rendezését;
- a GD/Imagick PNG-kódolását és visszaolvasását, ZIP- és BZ2-körbefordítást;
- UTF-8 szövegműveleteket, DOM/XMLReader/XMLWriter működését;
- a PDO drivereket és egy SQLite memóriabeli lekérdezést, APCu írást/olvasást;
- a cURL-lel indított HTTP-kérést, LDAP escape-et, Redis/SOAP inicializálást;
- a feltöltési és OPcache-alapértékeket, az Xdebug beállításait és tényleges coverage-ét.

Ezenfelül ellenőrzi a Composer elindulását és az Apache document root / `.htaccess`
rewrite működését. A coverage-próbához a konténer `XDEBUG_MODE=develop,coverage`
környezettel indul, így nem keres IDE-debuggert; közben a változatlan INI-ben
beállított `develop,debug` módot is ellenőrzi. CLI-ben az APCu működési próbájához
`apc.enable_cli=1` kapcsolót használ. Külső PostgreSQL/MySQL/Firebird/Redis/LDAP
szerverkapcsolatokat ez a tesztkör nem ellenőriz.

Jelentések: `.test-results/<futás>/summary.json`, tesztesetenként külön JSON és
konténernapló. Másik könyvtár a `--output /abszolut/utvonal` kapcsolóval adható meg,
az Apache indulásának időkorlátja `--timeout 90` (másodperc).
A script folytatja a mátrixot egy sikertelen image után is. Kilépési kód:
`0` minden teszt sikeres, `1` teszt- vagy takarítási hiba, `2` argumentum-/előkészítési
hiba, `130` megszakítás.

## PHP-alapképek ütemezett figyelése macOS-on és Linuxon

A `watch-base-images.sh` a `php:8.2-apache`, `php:8.3-apache`, `php:8.4-apache` és
`php:8.5-apache` távoli, többplatformos manifest-digestjét hasonlítja össze
a verziónként utoljára sikeres **kézi vagy figyelő által indított** buildek állapotával.
Ez teljes image-letöltés nélkül működik. Azonos PHP-verzió mellett kiadott
alapképfrissítést (például Debian-csomagok javítását) is észlel.
Csak a PHP-alapképeket figyeli, a Composer- és PECL-kiadásokat nem.

Ha egy alapképnél eltérést talál, **csak ahhoz a PHP-verzióhoz** hívja meg
a `make.sh all` parancsot, tehát a verzió alap- és Xdebug-tagjét építi és pusholja,
alapértelmezésben AMD64 és ARM64 architektúrára. A buildhez a lekérdezett
PHP-digestet rögzíti az Apache-buildhez; az Xdebug az ebből készült saját Apache-image
pontos digestjére épül. Így az ellenőrzés és a build közötti tagváltozás nem
befolyásolja az elmentett állapot pontosságát. A PHP biztonsági minimumverziójának
ellenőrzése továbbra is lefut a Dockerfile-ban.

```sh
chmod +x make.sh watch-base-images.sh

# Csak ellenőrzés; ez az alapértelmezés. Nem épít és nem pushol.
./watch-base-images.sh --check

# Csak a változott verziók all buildje és push-a:
./watch-base-images.sh --build
```

Állapot nélküli első `--build` futáskor mind a négy verziót újraépíti.
A kézi `all` és `all-versions` buildek (valamint az `xdebug` alias) sikeres push
után ugyanazt az állapotot mentik, így ezeket a figyelő nem építi újra változatlan
PHP-alapkép mellett. A kézi build induláskor lekéri és digesthez rögzíti a hivatalos
PHP-alapképet; a mentett állapot ezt a ténylegesen használt digestet tartalmazza,
nem a build végén éppen aktuális taget. A már digesttel megadott `PHP_BASE_IMAGE`
értéket változatlanul használja és menti. Az állapotot verziónként menti,
csak az adott verzió alap- és Xdebug-buildjének és push-ának sikere után,
a `last-successful-build-8.2`, `last-successful-build-8.3`, `last-successful-build-8.4` és
`last-successful-build-8.5` fájlokba. Hibánál leáll; a következő futás
csak a még nem sikeres vagy azóta változott verziókat próbálja újra.
Egy verzió két push-a nem egyetlen tranzakció: Xdebug-hibánál az alap-tag
már frissülhetett. A korábbi közös `last-successful-build` állapotfájlt
a script automatikusan felhasználja, ezért a frissítés önmagában nem indít
felesleges újraépítést. A régi állapotfájlt kézzel nem kell törölni.
A `base`, `base-local`, `all-local` és `all-versions-local` nem módosítja
az éles registryhez tartozó buildállapotot: egy helyi vagy csak Apache-build
nem igazolja mindkét image sikeres push-át. Egyedi Apache-/Xdebug-tagek,
egyedi Dockerfile-ok vagy nem a támogatott hivatalos PHP-ághoz tartozó alapkép
használatakor szintén megmarad a korábbi állapot. Eltérő `IMAGE_REPOSITORY` vagy
`PLATFORMS` a mentett fejlécben szerepel, ezért az eltérő beállítással futó figyelő
nem tekinti a saját konfigurációját frissnek.

Változatlan digestnél nem épít. A korábbi háromverziós állapot mellett csak
a még hiányzó 8.2-es ágat építi fel. Futó alkalmazáskonténerekhez nem nyúl.

A Docker + Buildx mellett Python 3 szükséges. A `watch-runtime.py` a Python
standard könyvtárával biztosítja a kernel által kezelt zárolást és a registry-
lekérdezések időkorlátját; nincs szükség `flock`, `timeout` vagy Homebrew telepítésére.
A feladatot futtató felhasználónak működő Docker-hozzáféréssel és registry-
bejelentkezéssel kell rendelkeznie (`docker login` ugyanazzal a felhasználóval).

Beállítások környezeti változókkal:

- `STATE_DIR`: állapot és futási zárolás könyvtára; alapértelmezés `.build-state` a projektben.
- `REGISTRY_TIMEOUT`: egy registry-lekérdezés időkorlátja másodpercben; alapértelmezés `120`.
- `PYTHON_BIN`: a használt Python 3 elérési útja; alapértelmezés `python3`.
- `IMAGE_REPOSITORY`, `PLATFORMS`, `BUILDER_NAME`: a build szokásos beállításai.

Az állapotkönyvtár legyen tartós és helyi fájlrendszeren. Ugyanazzal az
állapotkönyvtárral a figyelő és a kézi, pusholó `all` / `all-versions` buildek
is ugyanazt a zárolást használják. Ha másik ilyen feladat fut, az új hívás
naplózza és kihagyja a futást. A repository vagy
platformlista változása is teljes buildet indít. A figyelő nem támogat egyedi
`BASE_TAG`, `XDEBUG_TAG`, `PHP_BASE_IMAGE`, `DOCKERFILE` vagy `XDEBUG_DOCKERFILE` felülírást.

### macOS launchd ütemezés

A `launchd/manage.py` az aktuális felhasználó LaunchAgentjét kezeli, `sudo` nélkül:

```sh
# Telepítés/újrakonfigurálás: naponta 06:00, a Mac helyi időzónája szerint.
python3 launchd/manage.py install

# Más időpont:
python3 launchd/manage.py install --hour 9 --minute 30

# Állapot:
python3 launchd/manage.py status

# Eltávolítás; az állapotfájlokat és naplókat megtartja:
python3 launchd/manage.py uninstall
```

A telepített fájl: `~/Library/LaunchAgents/hu.dimenziokft.php-image-watch.plist`.
A telepítő az aktuális projekt abszolút útvonalát, a Python-interpretert,
Docker-kontextust és Docker-konfigurációkönyvtárat rögzíti. A PATH tartalmazza
az ismert Docker Desktop- és credential-helper útvonalakat, ezért nem függ
a terminál shell-konfigurációjától. A projekt vagy a Python helyének változásakor
futtasd újra a telepítőt. Egy éppen futó figyelőt a telepítő nem szakít meg.

A `RunAtLoad` és `KeepAlive` kikapcsolt: telepítéskor nem indul azonnali build,
és nincs folyamatos újraindítás. A `StartCalendarInterval` miatt az alvás közben
esedékes futást ébredés után pótolja a launchd. Bejelentkezett felhasználó és
futó Docker Desktop szükséges. A Docker automatikus indítása a Docker Desktop
Settings > General > Start Docker Desktop when you sign in beállításával kérhető.
Hiba esetén a következő napi futás újrapróbálja a még nem sikeres verziókat.
A LaunchAgent nem indítja újra a Dockert vagy az alkalmazáskonténereket.

Naplók (UTC-időbélyegekkel):

```sh
tail -n 100 "$HOME/Library/Logs/php-image-watch/stdout.log"
tail -n 100 "$HOME/Library/Logs/php-image-watch/stderr.log"
```

A beállítási fájl telepítés nélkül is ellenőrizhető:

```sh
python3 launchd/manage.py render > /tmp/php-image-watch.plist
plutil -lint /tmp/php-image-watch.plist
```

A `cron/php-base-images.example` a korábbi, opcionális Linuxos minta;
macOS-on a LaunchAgent helyettesíti, a cron-mintát nem kell telepíteni.

Offline regressziós tesztek, Docker-műveletek nélkül:

```sh
python3 -m unittest discover -s tests -v
```

## Javasolt struktúra

- A közös logika a [Dockerfile.base](Dockerfile.base) fájlban van.
- A 8.2, 8.3, 8.4 és 8.5 build ugyanazt a közös alapot használja.
- Az `all` továbbra is csak a kiválasztott PHP-verzió két image-ét építi; az `all-versions` épít minden támogatott verziót.
- Az `all-versions` módokban a `BASE_TAG`, `XDEBUG_TAG` és `PHP_BASE_IMAGE` felülírás tiltott, hogy az ágak ne írhassák felül egymás image-eit.
- Ha a 8.4-nek később eltérő extension vagy workaround kell, akkor érdemes külön `Dockerfile.8.4`-re szétválni, de ezt csak valódi eltérésnél érdemes meglépni.

## Megjegyzések

- A `base`, `all` és `all-versions` parancsok `--push` opcióval dolgoznak, ezért bejelentkezett Docker registry szükséges.
- A `base-local`, `all-local` és `all-versions-local` parancsok `--load` opciót használnak, ezért ezek csak az aktuális platformra töltenek be image-et.
- A `xdebug` és `xdebug-local` CLI aliasok az `all` és `all-local` viselkedését követik.
- A módosított buildlánc tesztjei Docker-hívások helyettesítésével futnak; a digestes Xdebug-lánccal teljes image-build még nem történt.

## A korábbi PHP 8.2 projekt beemelése

A külön `php8.2-apache` könyvtár Dockerfile-jai helyett a közös,
verziózott kiterjesztéseket telepítő Dockerfile építi a 8.2-es ágat is.
A korábbi kiterjesztések és a 100 MB-os feltöltési limitek megmaradnak;
a konfiguráció a többi ág közös alapértékeit követi. Az Apache jogosultságkezelése
`Require all granted`, az Xdebug alapértelmezett módja `develop,debug`
(a régi 8.2-es konfiguráció `coverage` és `profile` módot is engedélyezett).
Az eredeti könyvtár fájljai nincsenek módosítva.
