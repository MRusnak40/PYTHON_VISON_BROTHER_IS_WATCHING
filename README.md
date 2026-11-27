# Python Vision Detector

Samostatné aplikace `frontend`, `backend` a `edge`. Docker Compose spouští
frontend a backend pro **lokální vývoj**, včetně automatického načítání změn
kódu. EDGE běží nativně ve vlastním Python prostředí.

Pro převzetí a pochopení kódu začni průvodcem [Jak funguje EDGE](docs/EDGE_CODE_GUIDE.md):
pořadí spuštění, tři souběžné smyčky, zpracování snímku a slovník proměnných.

Komerční použití je závazný cíl projektu. Ověřené licence a dosud otevřené
podmínky konkrétních vah/distribuce jsou v [licenčním přehledu](docs/COMMERCIAL_USE.md).
Porovnání budoucích modelů je v [doporučení pro 8GB EDGE](docs/MODEL_RECOMMENDATIONS.md),
návrh výšky v [kalibraci kamery](docs/HEIGHT_CALIBRATION.md). Žádný nový model
se těmito návrhy neinstaluje.

Volitelný základ backendového API pro programovací úkoly popisuje
[kontrakt coding API](docs/CODING_TASKS_API.md). Výchozí je vypnutý bez tokenů,
neprovádí příkazy ani aplikaci změn a není součástí vision pipeline.

## Předpoklady

Na Windows nainstaluj a spusť [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
s WSL 2 a Linux kontejnery. Ověř `docker version` a `docker compose version`.
Pro frontend a backend v Dockeru nepotřebuješ lokální Python virtualenv ani
Node.js. EDGE potřebuje lokální Python a vlastní virtuální prostředí.

## Samostatné spuštění frontendu a backendu

Každá aplikace má vlastní `Dockerfile`, `.dockerignore` a `compose.yaml`.
Kořenový Compose se nepoužívá. Docker Desktop musí běžet s Linux kontejnery.

Frontend spusť z kořene projektu v jednom terminálu:

```powershell
cd frontend
docker compose up
```

Otevři http://localhost:5173. Backend spusť z kořene v druhém terminálu:

```powershell
cd backend
docker compose up
```

Backend: http://localhost:8000, Swagger: http://localhost:8000/docs.
Při prvním spuštění se chybějící image sestaví automaticky; je potřeba internet.
Ctrl+C zastaví příslušnou aplikaci. Pro běh na pozadí použij `docker compose up -d`.
V odpovídající složce můžeš použít `docker compose logs -f`, `docker compose stop`
a `docker compose down`. Zastavení jedné aplikace nezastaví druhou.
Po změně závislostí použij v její složce `docker compose up --build`.

### Místní certifikáty při sestavení

Na tomto Windows počítači build původně selhal na ověření HTTPS certifikátu
při stahování z PyPI. Lokální `backend/compose.override.yaml` a
`frontend/compose.override.yaml` předávají `.docker/local-ca.pem` jako build
secret `local_ca`. PEM obsahuje veřejné důvěryhodné kořenové certifikáty
exportované z Windows; tyto tři místní soubory jsou ignorované Gitem.
Dockerfile používá certifikáty jen při instalaci balíčků přes `PIP_CERT`
a `NODE_EXTRA_CA_CERTS`; ověřování HTTPS zůstává zapnuté. Secret se neukládá
do výsledného image. Bez secretu se použije běžná důvěra základního image.

Příkaz `docker compose up --build` spuštěný ve složce backend nebo frontend
načte místní override automaticky. Při použití explicitního `-f compose.yaml`
přidej také `-f compose.override.yaml`, pokud chceš tuto místní konfiguraci.
Na jiném počítači export místních certifikátů přebírat nemusíš; záleží na síti.

Po práci spusť `docker compose down` v obou složkách a ukonči Docker Desktop
přes nabídku Quit nebo `docker desktop stop`. Image zůstanou uložené na disku,
ale nejsou to běžící procesy. `docker compose up` bez `-d` běží v popředí;
Ctrl+C zastaví kontejnery, Docker Desktop se tím sám nevypne.

### Co jednotlivé soubory dělají

`Dockerfile` sestavuje image, tedy prostředí s runtime, závislostmi a aplikací.
Kontejner je jeho spuštěná instance. Frontend používá Node.js a Vite, backend
Python a Uvicorn. `.dockerignore` vynechává z podkladů pro sestavení lokální
závislosti, cache a `.env` soubory. Lokální npm ani Python nejsou pro tyto
kontejnery potřeba.

Každý `compose.yaml` spravuje jednu službu jako samostatný projekt:
`vision-frontend` nebo `vision-backend`. Porty 5173 a 8000 jsou dostupné pouze
přes localhost. `volumes` připojují zdrojové soubory z počítače do kontejneru
(bind mounts); změny kódu se načítají automaticky. Závislosti jsou uvnitř image.
`VITE_USE_POLLING` a `WATCHFILES_FORCE_POLLING` zapínají sledování změn souborů
v prostředí Windows. Backend má navíc kontrolu dostupnosti `/health`.

### Komunikace aplikací při vývoji

Projekty mají samostatné Docker sítě. Frontend na Docker Desktop používá
`API_PROXY_TARGET=http://host.docker.internal:8000`: přes hostitelský počítač
se připojuje na publikovaný port backendu. Název `backend` mezi těmito
oddělenými sítěmi nefunguje. Toto propojení je určené pro lokální Docker Desktop;
pro VPS s nativním Linux Docker Engine bude potřeba samostatná síťová konfigurace.

Prohlížeč volá například `fetch('/api/health')` přes localhost:5173. Vite předá
požadavek backendu jako `/health`. UI může běžet samo, ale `/api` vyžaduje
spuštěný backend. Konfigurace sama do UI žádná API volání nepřidává.

## Edge

EDGE běží přímo na operačním systému kvůli přístupu ke kamerám, síťovým
adaptérům a systémovým službám. Cílový systém je Linux / Debian / Raspberry Pi
OS, později se spouštěním přes systemd. Aplikace `edge/main.py` nyní zpracovává
živé RTSP i USB webkamery a udržuje lokální profily; přesnost identity zatím nebyla ověřená.

### Spuštění živého zpracování ve Windows

Z kořene projektu jednorázově připrav konfiguraci:

```powershell
Set-Location C:\Users\matya\Desktop\PYTHON_VISION_DETECTOR
Copy-Item .\edge\config\.env.example .\edge\config\.env
notepad .\edge\config\.env
```

Kopírování vynech, pokud už `edge/config/.env` existuje. V něm vyplň
`CAMERA_RTSP_URL=rtsp://UZIVATEL:HESLO@IP_KAMERY:554/CESTA_STREAMU` skutečným
lokálním účtem kamery; cestu streamu převezmi z jejího nastavení nebo návodu.
Speciální znaky v uživateli/hesle URL zakóduj.
Proměnná prostředí má přednost před `.env`. Na topologii sítě nezáleží,
podstatná je dosažitelnost nakonfigurovaného endpointu. Soubor je ignorovaný Gitem.
Konfigurace celé EDGE aplikace je v `edge/config/`: `settings.py` obsahuje
nastavení zpracování a matchingu, `.env` místní přístupové údaje a `.env.example`
sdílenou šablonu bez hesel. `.env` se načítá nezávisle na pracovní složce.

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_occlusion_model.py
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_body_models.py
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_eye_model.py
.\edge\.venv\Scripts\python.exe -X utf8 .\edge\main.py
```

První příkaz jednorázově stáhne přibližně 57MB model kontroly zakrytí z oficiálního
balíku OFIQ a ověří jeho SHA-256. Při dalším spuštění ověří existující soubor.
Váhy jsou ignorované Gitem; původ a licence jsou v [edge/models](edge/models/README.md).
Modely postavy a ramen přidají přibližně 18 MB, s ověřeným SHA-256 a licencí
Apache-2.0. Používají existující OpenCV/NumPy, bez další Python knihovny.
`EDGE_BODY_ENABLED=0` vypne jejich použití. Chybějící model postavy je viditelná
chyba této funkce; rozpoznávání obličeje pokračuje.

Model MediaPipe FaceMesh V2 pro doplňující korekci očí má 2,55 MB a používá
stávající TensorFlow Lite s jedním CPU vláknem, bez instalace dalšího SDK.
Sdílí se mezi kamerami a běží nejvýše čtyřikrát za sekundu dohromady;
na pomalejším zařízení se rozestup automaticky prodlouží. `EDGE_EYE_INTERVAL=0.5`
omezí pokusy na dva za sekundu, `EDGE_EYES_ENABLED=0` korekci vypne.
Přeskočený pokus zachová aktuální MTCNN body, nikdy staré souřadnice očí.
Původní kontrola zakrytí platí dál. Nejde o rozpoznávání člověka podle duhovky.

Nové vybrané fotografie se ukládají jako bezztrátové PNG z původních dekódovaných
pixelů, bez zmenšení a rámečků. K tváři se při současně viditelných ramenou uloží
i původní portrét s rameny. Staré JPEG a embeddingy zůstávají čitelné.
Limit je 20 vzorků na osobu, nejvýše pět pro každý hlavní pohled
`front`/`left`/`right`/`above`; galerie se plní postupně kvalitními odlišnými snímky.
USB výchozí požadavek je 1280×720 a 30 snímků/s, s pokusem použít MJPG.
Ovladač může požadavek odmítnout: místní Lorgar dodala YUY2 a přibližně 10 snímků/s,
zatímco v 1080p jen 4,3 snímku/s. Uložené PNG stále používá původní pixely zdroje.
PNG nezlepší rozmazaný ani nízce kvalitní zdrojový stream. RTSP rozlišení určuje
zvolený stream a nastavení kamery.

Pro budoucí web je připravené samostatné `EdgeApplication.camera_preview(id)`:
JPEG nejvýše 480 px, 5 snímků/s, kvalita 45, oddělená metadata tváří a postav.
Parametry mění `EDGE_WEB_PREVIEW_*`; archivní snímky ani vstup modelů neovlivňují.
Jde o lokální datové rozhraní pro pozdější HTTP adaptér, frontend jej zatím nevolá.
Podrobnosti a odhad další práce: [rozbor rozpoznávání](docs/FACE_RECOGNITION_REVIEW.md).

Stejný vstup lze spustit pomocí `-m edge.main` nebo otevřením `edge/main.py`
a VS Code Run s vybraným `edge/.venv/Scripts/python.exe`. F5 / Ctrl+F5 používá
konfiguraci `EDGE: aplikace`, která také spouští přímo `edge/main.py`.
Další vývoj probíhá v aplikačních modulech; historická dema jsou archivovaná
v `TRASH/edge-cleanup-2026-11-10/edge/demo/`.
Zobrazí se jedno okno rozdělené podle počtu nastavených/nalezených kamer.
Každá dlaždice ukazuje způsob připojení, zda je kamera nastavená či automaticky
nalezená, a stav `OVERUJI`, `FUNGUJE` nebo `NEDOSTUPNA`. Dostupnost potvrzuje
skutečný aktuální obraz. Odpojená kamera neukončí aplikaci; připojení se opakuje.
Q, Esc, zavření okna a Ctrl+C ukončí aplikaci.

Vpravo nahoře je `Pridat cil (foto)` pro fotografii s jediným čitelným
obličejem. Po opakované jasné shodě se zobrazí `CIL` a kamera nálezu;
nejistá shoda zůstane oranžová. Fotografie se zpracovává pouze místně.
`Odstranit vse` → `Potvrdit smazani` vyčistí osoby, cíle, jejich fotky,
pozorování i neodeslané události a obnoví rozpoznávání od nuly.
Příjem kamer pokračuje, modely/nastavení a původní vybraná fotka zůstanou.

Detekce tváří, embeddingy a sekundární postavy/PNG mají oddělené pracovní
toky. Cílová odezva po přípravě modelů je známá osoba 1–5 s a nová 3–10 s;
není to časem vynucené potvrzení ani záruka pro každou kameru a počet lidí.

Rámeček tváře je červený pro neznámou/nepotvrzenou identitu, oranžově blikající
pro možnou shodu či nové ověřování a zelený pro potvrzený track. Blikání řeší
jen renderer. Kolem postavy se obdélník nekreslí; zůstávají tři podpůrné body.
Tato poslední úprava byla připravená bez spouštění a čeká na živé ověření.

Fyzické webkamery se automaticky hledají v inventáři OS na indexech 0–3; virtuální
zdroje (například AMD Privacy View) se neotevírají. Rozsah mění
`EDGE_USB_SCAN_LIMIT` (0 vypne hledání, nejvýše 16 indexů). Pro samotnou webkameru
může být `CAMERA_RTSP_URL` prázdná. Nalezená kamera není trvale nastavená:
pro stálý název a dlaždici i před prvním úspěšným připojením ji přidej do
`EDGE_CAMERAS` v místním `.env`, například:

```dotenv
EDGE_CAMERAS='[{"id":"webcam-front","name":"Webkamera","type":"usb","index":0}]'
```

Seznam může obsahovat také další RTSP kamery s `type: "rtsp"` a `url` místo `index`.
Původní `CAMERA_RTSP_URL` se přidá jako síťová kamera, pokud v seznamu ještě není.
USB index závisí na pořadí zařízení v OS a může se po změně zapojení změnit.
USB žádá nativních 1280×720; požadavek mění `EDGE_USB_WIDTH` a `EDGE_USB_HEIGHT`.
Skutečný rozměr závisí na ovladači a je uvedený ve stavových datech.

### Připojení jiné RTSP kamery

Pro jinou značku nebo model změň pouze `CAMERA_RTSP_URL` v `edge/config/.env`
a znovu spusť aplikaci. Pokud máš stejnou proměnnou nastavenou v terminálu,
změň ji také tam, protože má přednost před `.env`.
Kamera musí poskytovat dosažitelný RTSP stream v kodeku podporovaném místním
OpenCV/FFmpeg a mít povolený přístup k videu. Shoda protokolu neznamená
ověřenou kompatibilitu všech modelů a kodeků.

Aplikace pouze přijímá obraz. Nastavení kamery, povolení streamu, polohu
a případný soukromý režim spravuj ručně v jejím vlastním rozhraní.
Při ukončení aplikace se stream odpojí; fyzická kamera se tím nevypíná.
Ovladač původní značky a jeho testy/demo jsou odpojené a uložené pro případné
vrácení v lokálním `TRASH/tapo-2026-11-10/README.md`, včetně původních verzí
upravených souborů. `TRASH/` je ignorovaný Gitem.

Náhled EDGE běží odděleně od inference; čtecí vlákno mezitím
uchovává jen poslední snímek. Výkon živého běhu není změřený.
Rámečky se publikují hned po detekci; mezi detekcemi je v malém obraze posouvá
optický tok. Text identity se může doplnit později. Výpočet polohy pro GUI
nepotvrzuje identitu ani neukládá pozorování.

Pro notebook i Raspberry Pi 5 lze nastavit rozlišení, interval a běh bez okna
proměnnými `EDGE_*` v `.env.example`. Vstup pro budoucí backend je
`EdgeApplication.apply_command({"operation": "set_vision", "face_recognition_enabled": False})`.
Formát, chování mezi snímky, režim bez GUI a omezení jsou popsané v
[průvodci EDGE](docs/EDGE_CODE_GUIDE.md#8-vstup-pro-budoucí-backend-a-nastavení-zařízení).
Síťový klient ani backend příkazů zatím nejsou implementované.

### Živá identita, tracking a odezva

`main.py` přebírá aktuální obrazy od `CameraManager` a předává je do mřížky.
Omezený fond v `vision/live.py` obsluhuje právě online kamery. Každá má vlastní
`VisionPipeline` a tracking; každé výpočetní vlákno má vlastní měnitelné modelové
kontexty. Galerie je společná a její operace chrání zámek.
Každá kamera má právě jedno čekající místo: nový snímek starý čekající přepíše.
`EDGE_PROCESS_INTERVAL` má výchozí hodnotu 0: další nejnovější snímek se
zpracuje ihned po dokončení výpočtu. Kladná hodnota omezuje začátky výpočtů
pro každou kameru zvlášť. `EDGE_VISION_WORKERS` je strop souběhu; aktivuje se
jen tolik výpočetních vláken, kolik je online kamer, nejvýše do tohoto stropu.
Po odpojení kamery se přebytečná vlákna po dokončení snímku uspí.
Během její pauzy může worker zpracovat jinou kameru; rychlá kamera nepředbíhá
ostatní přepisováním svého slotu. Při odpojení se čekající snímky, anotace a tracking
uvolní. Po návratu stejného ID nesmí rozpracovaný starý výpočet obnovit jeho anotace.
`camera_status()["vision"]` obsahuje počty zpracovaných/přeskočených vstupů,
poslední dobu výpočtu a stáří jeho vstupu pro každou kameru.
Čtečka kamery má také jediný slot pro poslední načtený snímek. Nevzniká rostoucí fronta ani dohánění
historických snímků. Náhled se během embeddingu nemusí čekáním zastavit.
Při ukončení se dokončí případný právě běžící výpočet a teprve pak se
uloží poslední časy, aby do JSON nezapisovala dvě vlákna současně.

`vision/tracking.py` přiřazuje detekované obdélníky podle jejich překryvu (IoU).
Dočasný track má vlastní `track_id`; do JSON se neukládá. Neznámý track
sbírá kvalitní důkazy, teprve poté se naváže na trvalý `person_id`:

- Dvě jasné shody s týmž existujícím profilem vytvoří vazbu.
- První návštěvník prázdné galerie se založí po třech kvalitních konzistentních
  pozorováních / 0,6 s, další po pěti / 2 s, s čitelným pohledem zepředu nebo shora. Zakrytí,
  nevhodná expozice a hraniční podobnost se známou osobou založení odkládají.
- Souvislá známá hlava nebo postava drží ID bez dalších embeddingů a nových
  vzorků. Výpadek těla sám nezruší souvislou hlavu; tělo drží identitu bez tváře.
- Při nejasném prostorovém překryvu se vazby raději zahodí. Po ztrátě
  detekce delší než 1,5 s od posledního skutečného pozorování track zanikne;
  při návratu se identita řeší znovu proti existujícím profilům. Krátký vnitřní
  výpadek do 1 s může zachovat vazbu, pokud návrat splní pohybové kontroly.
  Zmizení po pohybu ven přes okraj či nejasné překřížení ji zruší ihned.
  Bez pozorování se potvrzený objekt nevykresluje. Tělo samo nového člověka nerozpozná.

Jde o jednoduchý prostorový tracker, ne ověřené sledování při křížení lidí,
rychlém pohybu nebo úplném zakrytí tváře. Pokud někdo jiný obsadí stejnou
pozici mezi dvěma detekcemi, záměna je stále možná. Staré duplicitní profily
se automaticky neslučují; mohou způsobit stav `nejista shoda`.

Nastavení je soustředěné v `edge/config/settings.py`:

| Nastavení | Výchozí hodnota | Význam |
|---|---:|---|
| `process_interval` | 0 s | Bez umělé pauzy; kladná hodnota omezuje interval začátků zpracování jedné kamery |
| `recognition_interval` | 0,2 s | Nejmenší rozestup rozpoznávání neznámého tracku |
| `quality_interval` | 0,4 s | Hodnocení kandidáta u známého tracku |
| `detection_width` | 960 px | Největší šířka pro MTCNN, bez zvětšování malých vstupů |
| `sample_interval` | 0,5 s | Nejmenší rozestup zápisů fotek jednoho profilu |
| `identity_observations` / `match_observations` | 3 / 2 | Založení první osoby v prázdné galerii / potvrzení známé identity |
| `new_person_observations` / `new_person_min_duration` | 5 / 2 s | Založení další osoby v neprázdné galerii |
| `reacquisition_grace` | 6 s | Odklad nové blízké osoby po krátké ztrátě známé stopy; nepotvrzuje identitu |
| `identity_quality` | 0,65 | Přísnější kvalita pro ustavení identity |
| `enrollment_quality` | 0,80 | Ještě přísnější kvalita pro novou osobu |
| `identity_min_duration` | 0,6 s | Nejmenší rozestup důkazů první osoby v prázdné galerii |
| `max_samples` / `samples_per_view` | 20 / 5 | Nejvýše vzorků celkem / na hlavní pohled |
| `new_person_distance` | 0,65 | Rozmezí nad 0,30 a pod 0,65 zůstává nejisté, bez nového profilu |
| `track_timeout` / `track_iou` / `track_margin` | 1,5 s / 0,20 / 0,10 | Ztráta detekce, překryv a nejasné přiřazení |
| `track_recovery_window` | 1 s | Rezerva krátkého vnitřního výpadku; návrat musí splnit pohybové kontroly |
| `metrics_interval` | 5 s | Interval jednoduchého měření do terminálu |

Detekce používá zmenšený obraz. Souřadnice i landmarky se převedou zpět
a výřez, hodnocení jeho kvality i nové uložené PNG používají původní rozlišení.
RTSP rozlišení ani kvalita kamery se nemění.

Terminál hlásí FPS oznámené kamerou, skutečnou četnost náhledu a zpracování,
počet embeddingů/matchingů za sekundu, průměrný čas embeddingu a detekce
a počet přeskočených čekajících snímků. Limit počtu snímků není slib FPS.
Čas embeddingu zahrnuje i tvorbu vybraných vzorků známých osob.

Při společné krátké kontrole 2026-11-18 dodávala webkamera ve 720p přibližně
10 snímků/s a RTSP přibližně 14,2 snímku/s. Po načtení modelů probíhalo dohromady
7,8–7,9 zpracování/s, s rovným počtem 41 dokončených vstupů z každé kamery.
Jde o běh bez GUI a bez výpočtu embeddingů v dané scéně. Plánování bylo samostatně
ověřené i se 16 simulovanými zdroji; není to důkaz výkonu 16 skutečných kamer.
Modely se stále počítají postupně v jednom sdíleném workeru. Při přetížení klesá
četnost zpracování každé kamery, počet čekajících snímků ale neroste s časem.

Kontrolované měření bez kamery 2026-10-19: u 100 zpracovaných syntetických
pozorování stejné nezměněné tváře původní cesta volala embedding/matching
100×/100×; nová 3×/4× (včetně kontroly galerie před založením), s jedním
profilem. Skutečný MTCNN po zahřátí na černém obrazu: průměr dvou detekcí
2560×1440 byl 730 ms, při šířce 960 px 127 ms. Jde o mikrotest bez lidí,
nikoli měření FPS, latence nebo přesnosti na živé kameře.

### Co se ukládá a co uvidíš

- Nový track po konzistentní sérii bez shody: při q≥0,80 první osoba 3 záběry /
  nejméně 0,6 s a další nová 5 / 2 s; při q od 0,70 se vyžaduje 5 / 1 s,
  respektive 7 / 3 s. Nutná je také expozice, viditelnost a opěrný pohled.
  `Tn -> person-XXXX: created`, nový adresář
  a záznam v `edge/storage/profiles.json`. Existující ID/adresáře se nepřepisují;
  pokud už je `person-0001` rezervovaný adresář, první nové ID bude vyšší.
- Stejná osoba v navázaném tracku používá stejné ID i při změně úhlu. Aktualizuje
  `last_seen`; každý snímek se neukládá. Neviditelná/nekvalitní tvář nevytvoří profil.
- Chybějící pohled zleva, zepředu, zprava nebo shora má přednost. Odlišný užitečný
  vzorek může přidat `sample_added`. Lepší kandidát může vyvolat
  `sample_replaced` i po zaplnění 20 míst. Zápisy vzorků dělí alespoň 0,5 s;
  pro zlepšení již obsazeného pohledu/doplňku je potřeba rozdíl skóre alespoň
  0,05. Nový chybějící pohled může nahradit doplněk i s nižším skóre,
  pokud prošel základní kvalitou. Podobné výřezy omezuje
  dHash, hrubý pohled určuje poloha nosu vůči očím, nejde o měřený úhel hlavy.
- Po návratu osoby i po restartu se embedding porovná s načtenými vzorky;
  dvě jasné shody vypíší `Tn -> person-XXXX: bound`. Menší cosine distance znamená větší
  podobnost, nikoli pravděpodobnost identity. Nejistá shoda mezi dvěma profily
  se přeskočí a v náhledu zobrazí `nejista shoda`.

Výchozí limit je 20 vzorků, nejvýše pět pro hlavní zleva (`left`), zepředu (`front`),
zprava (`right`) a shora (`above`). Jeden pro každý směr je hlavní, další odlišné
vzorky jsou doplňky (`extra`).
V JSON má každý vzorek atribut `role`. Doplňky neobsadí místa rezervovaná
pro dosud nezachycené hlavní pohledy. Není nutné zaplnit všech 20 míst.
Chybějící pohled lze uložit až poté, co se osoba
příslušným směrem otočí a vznikne použitelný výřez. Fotky se negenerují ani
nezrcadlí. Levá/pravá označuje orientační směr tváře v obrazu podle landmarků,
nikoli anatomickou stranu s ověřeným úhlem. Úplný boční profil nemusí MTCNN rozpoznat.
Před embeddingem a kontrolou zakrytí se tvář zarovná podle očí, nosu a úst.
Expozice se kontroluje kolem těchto částí; světlé čelo/pozadí samo nerozhoduje.
Model Facenet512/base a staré vektory zůstávají. Nové vzorky mají značku
`embedding_preprocessing` a relativní landmarky. Podrobná diagnostika a rozbor
GitHub projektů jsou v [rozboru pohledu shora](docs/FACE_RECOGNITION_REVIEW.md).
Složka pak vypadá například takto (skutečné názvy mají celé náhodné UUID):

```text
edge/profiles/person-0002/
  face_left_a1b2...jpg
  face_front_c3d4...jpg
  face_right_e5f6...jpg
  face_front_1234...jpg   # volitelný doplněk
  face_left_5678...jpg    # volitelný doplněk
```

`representative_image` ukazuje na nejlepší z těchto souborů; další
`representative.jpg` se nekopíruje. Při úspěšné náhradě se slabší soubor odstraní.
JSON zachovává existující profily a obsahuje přibližně následující data
(embedding je zde pro přehlednost zkrácený, ve skutečnosti má 512 čísel):

```json
{
  "profiles": [
    {
      "person_id": "person-0002",
      "first_seen": "2026-10-19T18:00:00+00:00",
      "last_seen": "2026-10-19T18:00:10+00:00",
      "embedding_model": "Facenet512",
      "embedding_normalization": "base",
      "representative_image": "profiles/person-0002/face_front_a1b2.jpg",
      "face_samples": [
        {
          "path": "profiles/person-0002/face_front_a1b2.jpg",
          "role": "front",
          "captured_at": "2026-10-19T18:00:03+00:00",
          "quality": {
            "score": 0.91,
            "usable": true,
            "width": 180,
            "height": 200,
            "sharpness": 380.0,
            "confidence": 0.99,
            "view": "front",
            "fingerprint": "0123456789abcdef"
          },
          "embedding": [0.12, -0.03, 0.08]
        }
      ]
    }
  ]
}
```

Nový vzorek přidá položku; náhrada změní cestu, kvalitu a embedding příslušného
vzorku a případně reprezentativní obrázek. `first_seen` zůstává stejné,
`last_seen` se posouvá v UTC. Jde o čas pozorování, nikoli důkaz délky pobytu.
JSON se při změně vzorků zapisuje přes dočasný soubor a atomickou náhradu;
samotné časy se ukládají po 5 s a při řádném ukončení. Při pádu procesu
může zůstat nereferencovaný obrázek, ale starý vzorek se nemaže před uložením JSON.
Spouštěj jen jednu instanci nad stejným úložištěm.

Prázdný/chybějící JSON a chybějící datové složky jsou podporované. Neplatný
JSON nebo jiný model zastaví start bez přepsání souboru. Chybějící obrázek
vyvolá upozornění, embedding zůstává použitelný pro matching. Další vhodný
vzorek stejného pohledu může chybějící fotku obnovit i s nižším skóre;
reprezentativní obrázek se pak vybere z dostupných fotek.
Starším vzorkům bez `role` se role odvodí z uložené kvality;
samotné načtení žádné staré fotografie nemaže. Starší profil s pěti stejnými
pohledy postupně uvolní doplňková místa pro chybějící strany při jejich zachycení.
Biometrické snímky, celý adresář profilů i lokální JSON jsou ignorované Gitem.

Konstanty v `edge/config/settings.py` řídí intervaly, výběr vzorků a matching. Cosine práh 0,30
odpovídá výchozí hodnotě instalovaného DeepFace pro Facenet512. Kvalita
v `vision/quality.py` hodnotí velikost, ostrost, jas a detekční skóre.
Prahy ani hrubé rozlišení pohledů zatím nejsou kalibrované na této kameře;
chybná shoda i vytvoření duplicitní identity po ztrátě tracku jsou možné.
`VisionPipeline` přijímá snímek a časy a nezná přenosový protokol ani značku kamery.
RTSP i USB používají tento společný postup; MP4 adaptér zatím není implementovaný.
Souběžná práce se stejným JSON více procesy
zůstává nepodporovaná.

### Ověření EDGE

Aktuální testy odezvy, optického toku, přepínačů za běhu a běhu bez GUI jsou
v `tests/test_edge_runtime.py`. Spuštění z kořene projektu:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Starší testy byly při úklidu 2026-11-10 přesunuté do
`TRASH/edge-cleanup-2026-11-10/edge/tests/`. Před přesunem prošlo všech 51 testů.
Návod k jejich obnovení je v `TRASH/edge-cleanup-2026-11-10/README.md`.
Jejich staré náhrady workeru v testech GUI vyžadují doplnění `preview_snapshot()`;
aktuální chování GUI i běh bez okna ověřuje nová sada v `tests/`.
Kontrola syntaxe aktivního kódu:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -m compileall -q edge/main.py edge/cameras edge/config edge/vision
```

Po obnovení testů do původní složky:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -m unittest discover -s edge/tests -v
```

Po odpojení ovladače značky 2026-11-10 prošlo 51 automatických testů
se syntetickými daty: kvalita, matching,
restart, hlavní pohledy a dva doplňky, starší profily, omezení/náhrada vzorků,
konfigurace v `config/.env`, chyby persistence a simulovaný RTSP/runtime,
pořadí spuštění a úklid při chybách či Ctrl+C,
uložení metadat NumPy detektoru do JSON a bezpečná diagnostika chyb,
navázání tracku, změny úhlů, návrat, nekonzistentní důkazy, omezení výpočtů,
nejasné překryvy, nejnovější čekající snímek, původní rozlišení uložené fotky
a import obou vstupů aplikace bez otevření kamery. Samostatné kontroly ověřují
také interval pracovního vlákna a možnost obsloužit náhled/Q během blokující inference.
Prošly i skutečné importy, načtení MTCNN/Facenet512, detekce na prázdném
snímku a výpočet embeddingu syntetického výřezu. Živý stream s osobami,
přesnost rozpoznávání, zobrazené snímky a výkon tohoto nového běhu nebyly fyzicky
ověřené. Dřívější chyba zápisu NumPy metadat byla reprodukovaná a opravená bez kamery.

Výpisy oneDNN a upozornění na budoucí změny DeepFace/TensorFlow samy běh
neukončují. Při neočekávané chybě aplikace nyní vypíše například
`EDGE chyba pri matchingu a ukladani profilu: TypeError (vision/profiles.py:...).`
Text výjimky se nevypisuje, protože může obsahovat přístupové údaje.

### Ruční kontrola živé identity

Spusť `edge/main.py` výše uvedeným příkazem. Poznamenej si výchozí počet
profilů v JSON; existující data nemaž. Sleduj `Tn person-XXXX` v náhledu
a události `created`, `bound`, `sample_added`, `sample_replaced` v terminálu.

1. **A — změny úhlu:** oprávněný účastník zůstává v záběru. Podrž postupně
   čelní pohled, mírně vlevo, mírně vpravo a znovu čelně přibližně po 4–5 s.
   Po potvrzení identity očekávej stejné `Tn` a stejné `person-XXXX`, nejvýše
   jeden nový profil a postupné doplňování/zlepšení 3–5 fotek.
2. **B — návrat:** odejdi ze záběru alespoň na 3 s a vrať se nejprve čelně.
   Očekávej nový track, chvíli čekání a následné `bound` ke stávajícímu profilu,
   pokud vznikne jasná shoda. Nový profil nesmí vzniknout z jediného snímku.
3. **C — jiná osoba:** po odchodu první osoby vstoupí druhý oprávněný účastník.
   Po třech konzistentních důkazech bez přijatelné shody očekávej další profil.
   Při nejasné shodě má aplikace počkat místo okamžitého založení.

Sleduj i metriky; pro skutečné posouzení zpoždění porovnej pohyb ruky před
kamerou s náhledem na PC. Prahy, intervaly a zachycení bočních pohledů vyžadují
fyzickou kalibraci. Překřížení lidí a detekční výpadky testuj zvlášť.

Pro vývoj ve Windows připravíš prostředí z kořene projektu takto
(pokud `edge/.venv` už existuje, první příkaz vynech):

```powershell
py -3.12 -m venv --prompt vision-edge edge/.venv
.\edge\.venv\Scripts\python.exe -m pip install -r edge/requirements.txt
```

Na Linuxu použij samostatné prostředí vytvořené na daném zařízení:

```bash
python3 -m venv --prompt vision-edge edge/.venv
edge/.venv/bin/python -m pip install -r edge/requirements.txt
```

Aktuální aplikace ukládá lokální stav do `edge/storage` a fotografie do
`edge/profiles`. Jejich obsah je ignorovaný Gitem s výjimkou `.gitkeep`.
Prázdná nepoužívaná složka `edge/output` byla přesunutá do archivu v `TRASH`.
`edge/targets` obsahuje reference vybrané tlačítkem `Pridat cil (foto)`;
celé postavy a historie jsou v `edge/storage/body-samples` a místní SQLite.
MP4 zdroj z `edge/recordings` zatím není implementovaný.

`edge/requirements.txt` obsahuje DeepFace, TensorFlow, tf-keras a RetinaFace.
Na Windows s Pythonem 3.12 prošly importy a jednoduchý výpočet TensorFlow.
Model Facenet512 se načetl z existující cache `edge/.venv/.deepface/weights`
a inference na syntetickém výřezu prošla. Rozpoznávání skutečných osob
a kompatibilita na cílovém Linux zařízení zatím nejsou ověřené.
`DEEPFACE_HOME` se při startu aplikace nastaví na aktuální virtualenv,
pokud již není nastavený v prostředí. Na novém zařízení může první načtení
modelu vyžadovat stažení vah z internetu.

DeepFace může při výpisu zpráv v českém terminálu CP1250 selhat na
`UnicodeEncodeError`. Použij UTF-8 pro konkrétní spuštění:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -c "from deepface import DeepFace; print('DeepFace OK')"
```

Stejný přepínač `-X utf8` dej před cestu ke svému Python skriptu.
Alternativně nastav `$env:PYTHONUTF8 = "1"` v daném terminálu před spuštěním.
Starší RTSP náhled je archivovaný v
`TRASH/edge-cleanup-2026-11-10/edge/demo/demo_v000/visionDemo_V000.py.disabled`;
aktuální profile pipeline spouštěj přes `edge/main.py`.

Po přesunu projektu je potřeba obnovit virtuální prostředí; jejich aktivace
nebo spouštěče mohou obsahovat původní absolutní cestu. V IDE znovu vyber
`edge/.venv/Scripts/python.exe` z aktuálního umístění projektu.

PostgreSQL zatím není v Compose přidaný, protože backend dosud databázi
nepoužívá.

## Rozlišení lokálních Python prostředí

Složky zůstávají `backend/.venv` a `edge/.venv`; po aktivaci se v terminálu
zobrazí `(vision-backend)` nebo `(vision-edge)`. Existující prostředí mají
nastavené tyto názvy v aktivační konfiguraci. Virtuální prostředí se necommitují.
Při novém vytvoření použij `--prompt vision-backend` nebo `--prompt vision-edge`.

Z kořene projektu v PowerShellu aktivuj požadované prostředí:

```powershell
.\backend\.venv\Scripts\Activate.ps1
# Před přepnutím ukonči předchozí prostředí:
deactivate
.\edge\.venv\Scripts\Activate.ps1
```

V již otevřeném terminálu prostředí deaktivuj a znovu aktivuj, aby se nový
název projevil. Interpreter ověříš příkazem `python -c "import sys; print(sys.executable)"`.
Pro instalaci používej `python -m pip`, nebo ještě jednoznačněji přímo cestu:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\edge\.venv\Scripts\python.exe -m pip install -r edge/requirements.txt
```

Tyto dva příkazy míří do správného prostředí bez ohledu na aktivaci terminálu.
Při spouštění přes IDE vyber odpovídající interpreter z příslušné `.venv`.

## Ověření a omezení

```powershell
docker compose -f backend/compose.yaml config --quiet
docker compose -f frontend/compose.yaml config --quiet
docker compose -f backend/compose.yaml up --build -d
docker compose -f frontend/compose.yaml up --build -d
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:5173/api/health
```

Oba health požadavky mají vrátit `status: ok`. Pokud sestavení selže na
instalaci balíčku, zkontroluj konkrétní chybu a jeho připnutou verzi v příslušném
requirements souboru; současné verze nebyly při dockerizaci měněné.

Build i spuštění obou kontejnerů byly ověřené na Docker Desktop s WSL 2,
včetně HTTP kontroly backendu, frontendu a proxy `/api/health`. Frontend běží přes vývojový Vite server
a backend přes reload režim; před veřejným nasazením bude potřeba produkční
konfigurace.

Použitá dokumentace: [Vite server, proxy a polling](https://vite.dev/config/server-options).
