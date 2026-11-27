# Stav projektu

Poslední aktualizace architektonického kontextu: 2026-09-28.
Implementační stav vychází z dosavadních kontrol; aktualizace roadmapy
neznamená nové ověření běhu aplikací.

Tento dokument rozlišuje implementovaný stav a plán.
Budoucí funkce nejsou automatickým zadáním k implementaci.

## Cíl
Školní a portfolio projekt přibližně na 90–100 hodin:
distribuovaný systém zpracování videa s centrálním webovým rozhraním.
Preferována je jednoduchost a postupný vývoj.
Jeden centrální backend a web sdružují více nezávislých EDGE zařízení,
z nichž každé může obsluhovat více kamer. Pokročilá analytika nesmí
zdržovat dokončení fungujícího jádra v dostupném časovém rozpočtu.

## Aktuální architektonická rozhodnutí
- Komerční použitelnost 2026-11-17: na výslovné zadání uživatele se cílová
  možnost bezplatně používat převzaté komponenty a prodávat výsledný software
  stává trvalým pravidlem v `AGENTS.md`. Přesné licence knihoven, modelů/vah,
  zděděné podmínky a distribuční povinnosti jsou oddělené otázky.
  Aktuální kontrolu a otevřené položky shrnuje `docs/COMMERCIAL_USE.md`.
  Následná detekce postavy/ramen přidává dva konkrétní modely OpenCV Zoo pod
  Apache-2.0, bez nové Python knihovny; původ, hashe a oznámení jsou v
  `edge/models/README.md`. Licence konkrétních
  FaceNet512 vah zatím není kompletně doložená; projekt nelze vydávat za plně
  licenčně prověřený distribuční celek. V místním EDGE prostředí zůstává nepoužívané
  `pytapo`/GPL `python-kasa`, které nejsou v aktivních requirements ani importech.
  LGPL/MPL komponenty mají vlastní distribuční povinnosti, nikoli automatický
  zákaz komerce. Proběhla kontrola metadat závislostí, přiložených licencí a
  primárních upstream zdrojů. Původní licenční změna upravila pouze pravidla/dokumentaci:
  bez změny modelu, odinstalace balíčků, spuštění testů či restartu aplikace.
- Backend: Python, FastAPI, SQLAlchemy, Alembic a PostgreSQL.
- Frontend: React a Vite; Tailwind případně později.
- Backend, frontend a PostgreSQL mají používat Docker při vývoji
  i následně na VPS. Nginx se plánuje později.
- EDGE má běžet nativně, s vlastními Python závislostmi a virtualenv.
- Cílový edge systém je Linux / Debian / Raspberry Pi OS;
  automatické spouštění přes systemd přijde později.
- Docker není primární runtime pro EDGE. Případné Docker testování EDGE
  vyžaduje výslovné zadání.
- Upřesnění 2026-11-13: pro další výběr vision komponent požaduje uživatel
  bezplatné open-source řešení vhodné i pro budoucí komerční použití. Licence
  knihovny a konkrétních vah se posuzují samostatně. Kandidátem je YuNet (MIT)
  a SFace z OpenCV Zoo (Apache 2.0), s již zapojenou kontrolou zakrytí
  FaceExtraction/OFIQ (MIT). Jde o směr výběru, nikoli provedenou migraci:
  rozpoznávání zatím zůstává Facenet512. Při tomto upřesnění se na výslovné
  přání uživatele nepřidávaly ani nespouštěly testy.
- Důvodem nativního běhu je přímý přístup ke kamerám, síti,
  NetworkManageru, monitorování zařízení a systémovým operacím.
- Lokální EDGE intervaly pozorování, neodeslané události a metadata postav
  používají SQLite; obličejová galerie zůstává v dosavadním JSON a PNG.
- Přesná databázová schémata, model rozpoznávání a synchronizační
  protokol zatím nejsou uzavřené.
- EDGE zajišťuje vstupy, detekci, tracking, výběr vzorků, embeddingy,
  lokální matching, cache, neodeslané události a stav zařízení/kamer.
- Backend sjednocuje globální profily a pozorování, spravuje konfiguraci,
  cíle a příkazy a později počítá analytiku napříč kamerami a zařízeními.
- Cíle se spravují centrálně a synchronizují na příslušná EDGE zařízení;
  jejich běžné porovnávání probíhá lokálně.
- Kamera je samostatný koncept s vlastní identitou, přiřazeným EDGE,
  typem a zdrojem. Wi-Fi a Ethernet RTSP sdílejí vision implementaci.
- Název kamery a označení lokace mají být editovatelné z webu.
  Pro začátek postačí lokace jako atribut kamery, bez samostatné tabulky Location.
- Budoucí pozorování mohou obsahovat person_id, camera_id, edge_id,
  seen_from/seen_to, reprezentativní vzorek a metadata rozpoznání.
  Jde o koncept, nikoli schválené databázové schéma či požadavek rozšířit payload.

## Implementováno
### Backend
- Existuje základní aplikace backend/app/main.py.
- Endpoint GET / vrací úvodní zprávu.
- Endpoint GET /health vrací {"status": "ok"}.
- Swagger /docs podle předchozího ověření uživatele funguje.
- requirements.txt obsahuje FastAPI a související backend závislosti.
- Databázové připojení, modely, migrace a autentizace centrálních webových
  uživatelů nejsou implementované.
- Základ coding API 2026-11-18 je připravený ve zdrojích, bez spuštění:
  `/coding/tasks` poskytuje vytvoření, seznam/stav, atomické převzetí agentem,
  neměnný výsledek s hashem a schválení/odmítnutí vlastníkem. Oddělené Bearer
  tokeny a allowlist projektů, limit POST 1 MiB a kapacita 100 úkolů; bez
  konfigurace je API vypnuté (503). Úložiště je pouze paměť jednoho procesu,
  restart/reload ztratí úkoly. Schválení nic neaplikuje a nedovoluje obecné
  příkazy. Vykonávací Codex agent ani odesílání AI dotazů připojené nejsou. Compose
  pouze předává tři nové proměnné, bez nové služby/sítě/volume/závislosti.
  Podrobný kontrakt a meze: `docs/CODING_TASKS_API.md`. Autentizace, HTTP
  chování, OpenAPI, souběh a restart nebyly v tomto kroku za běhu ověřené.
- Doplnění 2026-11-18, stále bez spouštění: `/coding/usage` přijímá pouze od
  autentizovaného agenta úplný čerstvý `account/rateLimits/read`, vrací normalizovaná
  okna a nejnižší zůstatek. Nové vytvoření/převzetí úkolu a získání kamerového
  kontraktu blokuje při ≤ 20 %, zákazu poskytovatele i neznámém/zastaralém stavu.
  Cache nejvýše 60 sekund; sám čas resetu nic neodblokuje. Čtení, doručení výsledku
  a schvalování zůstávají možné. Nejde o tvrdý limit tokenů nastavený u OpenAI
  ani o řízení již běžící inference. Podrobné meze: `docs/CODING_TASKS_API.md`.
  `coding_agent/read_usage.py` je jednorázový standard-library čtenář privátního
  app-server stdio pro vývojové PC; nic neinstaluje, nespouští AI úkoly, čerpání
  resetů ani shell. Po čtení ukončí vlastní proces. Zatím nebyl spuštěný/propojený
  za běhu a není součástí EDGE ani kontejneru backendu. Živý read prostřednictvím
  dostupného nástroje Codexu ověřil 5hodinové a týdenní limity účtu, nikoli denní
  tokenový příděl. Tyto proměnlivé hodnoty nejsou zapsané jako výchozí konfigurace.
  `backend/app/camera_analysis.py` připravuje prompt a JSON schema nejvýše tří
  referencí; neověřené rozměry jsou null. Odesílání obrazu, měření výšky a
  automatická detekce/spuštění kalibrace nové kamery nejsou implementované.
  Soubory tohoto doplnění: `backend/app/codex_usage.py`, `camera_analysis.py`,
  `coding_tasks.py`, `main.py`; `coding_agent/read_usage.py` a jeho `README.md`;
  `frontend/src/CodexUsage.jsx`, `CodexUsage.css`, `App.jsx`; dokumenty
  `docs/CODING_TASKS_API.md`, `docs/HEIGHT_CALIBRATION.md` a tento stav.
  Kontrola pouze statickým čtením a `git diff --check`; backend, čtenář,
  frontend, testy, build ani kamera nebyly spuštěné. Nebyla ověřena správa
  procesu, HTTP/GUI chování ani napojení konkrétní instalace app-serveru.
- Upřesnění 2026-11-18: požadavek je maximální **spotřeba projektu 20 % celkového
  denního přídělu účtu**, nikoli jen 20% rezerva zůstatku. `codex_usage.py`
  a frontend nyní oba významy výslovně oddělují. API vrací denní podíl 20 %,
  ale dostupnost rozpočtu `unavailable` a zbývající podíl `null`: poskytovatel
  nedodal skutečnou denní kapacitu a není implementované trvalé účtování spotřeby
  projektu ani rezervace celkové maximální ceny požadavku. Proto nová volání
  nepovolí ani při zdravých limitech účtu (`daily_budget_unavailable`, 503).
  Toto není dokončené vynucování měřitelné 20% denní spotřeby. Původní nízký
  zůstatek ≤ 20 % zůstává pouze dodatečnou pojistkou. Není zavedený smyšlený
  denní tokenový příděl ani přepočet 5hodinového/týdenního okna na den.
  Opravené soubory: `backend/app/codex_usage.py`, `frontend/src/CodexUsage.jsx`,
  `coding_agent/README.md`, `docs/CODING_TASKS_API.md`, `docs/HEIGHT_CALIBRATION.md`
  a tento dokument. Pouze statická kontrola, bez spuštění aplikací či testů.

### Frontend
- Existuje React/Vite projekt s package-lock.json.
- UI je zatím výchozí demo s přidaným panelem limitů Codexu, nikoli projektový
  dashboard. `CodexUsage.jsx/.css` zobrazuje vrácená okna, procenta, rezervu a
  blokování; při zastarání číselný zůstatek schová. Každých 15 sekund čte pouze
  backendovou cache přes existující `/api` proxy. Ručně vložený token vlastníka
  je pouze v paměti stránky, bez ukládání či frontendové env proměnné. Není to
  hotové veřejné přihlašování. Vzhled, HTTP propojení a frontend lint/build nebyly
  spuštěné ani ověřené podle platného zadání bez spouštění.
- Vite má vývojovou proxy /api na backend; prefix /api se odstraní.
- Docker konfigurace zapíná polling pro sledování změn souborů.

### EDGE
- Oprava regrese detekce, držení rámečku a potvrzování 2026-11-27:
  ověřování skutečnými modely odhalilo, že asynchronní výpočet spotřeboval
  dvousekundové okno hlasů a opakovaná správná shoda zůstávala na 1/2.
  Galerie i cíle nyní počítají okno podle času pořízení posledního přijatého
  vzorku. Další pokus se plánuje od tohoto času, nikoli až od dokončení
  předchozího výpočtu. Limit stáří výsledku 2 s, generace tracků, prahy
  podobnosti 0,30/0,65, kvalita i potřebné počty shod zůstávají zachované.
  První příprava rozpoznávacího kontextu zahrnuje i vyhodnocení kvality
  (načtení očí/segmentace); teprve poté fond převezme obnovený aktuální výřez.
  Nativní oblasti detekce využívají také nepotvrzené hlavy a čerstvé hlavy
  z asynchronní pózy. Jsou to pouze dotazy detektoru, nepředávají identitu.
  Prodleva mezi celkovými průchody nyní zahrnuje dobu jejich výpočtu, aby
  pomalý celkový průchod nespustil automaticky další na úkor lokálních ROI.
  Potvrzený cíl přežije krátkou bezpečnou mezeru stejně jako sledovaná osoba;
  překřížení, odchod přes okraj, dlouhý výpadek či změna reference jej uvolní.
  Při prázdné detekci LiveWorker může krátce ponechat již potvrzené popisky
  bezpečně držených tracků. Zachová přesný původní snímek i jeho čas;
  GUI pokračuje optickým tokem, stáří se neobnovuje a interval pozorování
  se tím neprodlužuje. Nejde o přidání nové identity ani fiktivní detekci.
  Ověření: skutečný MTCNN na 73 vzorcích místního přibližně 12s MP4,
  následně přehrání MP4 do skutečného LiveWorkeru původní/upravenou cestou.
  Záznam obsahuje boční, malé, rozmazané a odcházející tváře; řada snímků
  nesplňuje identifikační kvalitu. Bez ručně označené pravdy nejde o měření
  přesnosti ani potvrzení uživatelem popsaného desetinásobného zhoršení.
  Kontrolované přehrání uloženého portrétu v pohybu a s postupným zmenšením,
  se skutečnými MTCNN/FaceNet/OFIQ/očima, zapnutými postavami a izolovanými
  daty: původní cesta během 12 s nepotvrdila osobu/cíl; výsledná oprava
  potvrdila obojí za 3,47 s. Rámeček i potvrzení pak vydržely bez výpadku
  do 11,93 s, poslední detekovaný box měl 53×73 px. Samostatný stejný běh
  s prázdnou galerií založil novou osobu za 4,33 s a udržel ji do konce.
  Časy jsou po přípravě sdílených modelů; přehrávaný portrét není nový
  nezávislý záběr ani důkaz přesnosti na živé kameře nebo vzdálenosti 7 m.
  Prošlo 16 cílených kontrol asynchronního potvrzování/optického toku a
  7 izolovaných kontrol zakrytí. Regrese jsou doplněné do existujícího
  `tests/test_edge_runtime.py`; nový testovací soubor nevznikl.
  Původní úplný běh 48 starších testů měl 3 selhání a 21 chyb, například
  zastaralé fixture s `frame=None`, původní RTSPSource/rozhraním workeru
  a předpoklady expozice; celá historická sada není ověřena jako procházející.
  Uživatelská galerie se neměnila, používaly se jen izolované kopie.
  Pomocná data a vlastní výpočetní procesy byly po ověření uklizeny;
  uživatelská aplikace se nerestartovala. Změny načte příští spuštění EDGE.
- Prioritní struktura, cíle z fotografií a úplný reset v okně 2026-11-27:
  `vision/secondary.py` odděluje postavy/pózu a PNG celých postav od detekce
  tváří a fondu embeddingů. Jedno dodatečné vlákno vzniká až při práci;
  nejvýše jeden čekající a jeden hotový tělesný výsledek na pipeline,
  vybrané snímky mají nejvýše 64 slotů / 64 MiB čekajících výřezů.
  Detekce tváří zveřejní boxy a zadá rozpoznávání před sekundární prací.
  Rozpoznávací fond střídá kamery a uvnitř kamery vybírá podle termínu:
  5 s pro ověření známé osoby/cíle a 10 s pro novou osobu. Fronta hlásí
  `late_count`; překročení cíle nepotvrdí identitu. Uživatelský cíl je
  známá 1–5 s, nová 3–10 s po přípravě modelů; nejde o změřenou garanci.
  Šestisekundová rezerva návratu se nově nevztahuje na souseda stále
  viditelné, souvisle známé osoby; pro skutečně ztracenou známou stopu
  zůstává ochrana proti duplicitnímu založení zachovaná.
  Zápis obličejové galerie zůstává atomický se samotným galerijním rozhodnutím.
  Opožděná póza uchovává skutečný zdrojový snímek, UTC/monotonic čas a
  kotvy známých hlav ze stejného snímku. ID lze navázat jen při zachované
  generaci téže hlavy, stejném person_id a jednoznačné současné návaznosti.
  Starší body nepřepíší aktuální čas pozorování ani jeho dobu do budoucna.
  Pro odhad pohledu celé postavy lze použít oči/ústa ze stejného snímku pózy;
  novější obličej se nepoužívá jako údaj o orientaci staré fotografie.
  Celotělový výběr zůstává heuristický. Portrét tváře/ramen se připojí jen
  při skutečně současném kontextu; na opožděnou pózu embedding nečeká.
  `vision/targets.py` obsahuje TargetStore a oddělené hlasování TargetMatcher.
  Tlačítko `Pridat cil (foto)` otevře samostatný lokální Tk dialog, který lze
  při ukončení aplikace zavřít jako vlastní pomocný proces. Import a výpočet
  reference probíhají mimo GUI. Nejvýše 20 MB/16 Mpix, oprava EXIF orientace,
  právě jedna použitelná, nezakrytá a dobře exponovaná tvář. Reference sama
  není pozorování ani automaticky založený návštěvník. PNG výřezu a lokální
  embedding jsou v ignorované `edge/targets/targets.json` a `target-*.png`.
  Stejný jednoznačný cíl se nepřidává podruhé; nejistě podobná reference se
  odmítne. Model/normalizace a embeddingy se kontrolují při načítání.
  Známé sledované osoby se při novém cíli znovu biometricky zkontrolují.
  Cíl vyžaduje opakované jasné shody (2, při slabší kvalitě 3) v okně 2 s
  s podporou alespoň 75 %. Nejasný cíl je oranžový a nezaloží další profil.
  Potvrzený cíl má popisek `CIL`, banner s kamerou a lokální outbox událost
  `target.found`. Název je popisek z názvu zvoleného souboru. Síťový příjem
  backendu a odesílání notifikací nejsou přidané.
  Tlačítko `Odstranit vse` / `Potvrdit smazani` spouští reset na pozadí:
  dokončí a ukončí starý worker, embeddingy i sekundární práci, vyčistí
  galerie/tracky/reference, fotky osob/postav/cílů, SQLite pozorování a outbox.
  Modely, konfigurace, identita EDGE, původní vybraná fotografie a diagnostické
  logy zůstávají. Poté nový worker začne od nuly se zachovanými přepínači.
  Při chybě nevydá úspěch a rozpoznávání zůstane pozastavené do opakování;
  příjem a náhled kamer pokračují. Cesty se ověřují, odkazy/junctiony se odmítají.
  Kontrolovaný běh s deseti tvářemi ověřil 7 průchodů při zablokované póze
  a dalších 6 při zablokovaném zápisu, správný zdrojový snímek, časování a
  odmítnutí změněné generace hlavy. Cílené kontroly ověřily prioritu termínů,
  deduplikaci a nejistotu cíle, dvě shody u již známé osoby, outbox, import
  s jedním obličejem, reset včetně referencí, částečné selhání/retry, ovládání
  potvrzení/zrušení a ukončení otevřeného pomocného dialogu. Použité modely,
  kamery a nativní GUI byly při těchto kontrolách nahrazené; nejde o nové
  měření reálných časů či přesnosti hledání podle uživatelovy fotografie.
  Společná kontrola deseti tváří s náhradními modely našla známý cíl za
  0,70 s a uložila devět dalších středně kvalitních osob za 3,47 s;
  galerie se po opětovném načtení ověřila a cílový alert vznikl jen jednou.
  Ověřeno také nezablokování statusu při kódování reference, zahození importu
  po souběžném resetu a limit paměti vzorků. UI se zkontrolovalo na uložených
  vykresleních při šířce 640 px; nešlo o klikání do skutečného uživatelského okna.
  Syntaxe prošla, žádné nové testovací soubory ani testovací sada nevznikly.
  Aktuální uživatelská galerie se během této implementace nemazala a aplikace
  se nerestartovala. Změny se použijí po příštím spuštění EDGE.
- Opakovaný reset galerie 2026-11-27 na zadání uživatele po živém pokusu:
  odstraněna jedna složka osoby se třemi profilovými soubory a JSON nastaven
  na `{"profiles": []}`. Ověřeno načtení prázdné galerie; EDGE při resetu
  neběžel a žádné nesouvisející procesy se neukončovaly. SQLite historie,
  případné snímky postav a diagnostické logy zůstaly zachované; reset se
  týkal aktivní obličejové galerie a jejích vzorků.
- První potvrzení s cílem do 15 sekund 2026-11-27:
  Rozpoznávací kontext nejprve načte a jedním neukládaným nulovým vstupem
  připraví sdílený Facenet512 (`FaceProcessor.prepare_recognition()`).
  Během přípravy pipeline v omezeném slotu obnovuje výřez stejné generace
  stopy, nejvýše jednou za `recognition_interval`. Po přípravě fond převezme
  aktuální výřez; dlouhý start tedy nemusí zahodit první použitelný snímek
  kvůli překročení 2s stáří. Odpojení, změna generace a přepínačů stále
  úlohu zneplatní. Stav fondu obsahuje `warming_count` a fázi přípravy.
  Hranice pro novou osobu je nyní q≥0,70 při plném ověření viditelnosti,
  zarovnání a expozice. Série obsahující q<0,80 vyžaduje v prázdné galerii
  nejméně pět konzistentních embeddingů za nejméně 1 s; v neprázdné sedm
  za nejméně 3 s. Silné série q≥0,80 zachovávají 3/0,6 s a 5/2 s.
  Pouze mírně slabší použitelný mezisnímek sérii nevynuluje, ani se do ní
  nezapočítá; mezera mezi přijatými důkazy smí být nejvýše 2 s. Výpadek,
  jiný embedding, nepoužitelná tvář nebo špatná expozice důkazy dále ruší.
  Frontal/above kotva, práh shody 0,30 a oddělení nové osoby 0,65 se nemění.
  U nepotvrzené stopy starší 15 s náhled zobrazí délku a skutečný důvod
  čekání (příprava modelu, fronta, kvalita, počet důkazů); čas sám nevytvoří ID.
  Čtení aktuálních uživatelských dat ukázalo použitelný USB vzorek q=0,778,
  který byl pod dosavadní hranicí 0,80 pro založení nové osoby.
  Izolovaný běh se skutečnými modely a tímto uloženým výřezem potvrdil
  první nový profil za 9,22 s od prvního předání snímku, včetně 7,03 s
  přípravy FaceNetu; použil pět embeddingů a uložená kvalita byla 0,778.
  Póza byla vypnutá, rozpoznávací i TensorFlow rozpočet jeden, zdroj byl
  opakovaný již vyříznutý obličej s uloženými body. Měření neobsahuje
  detekci MTCNN v celém obrazu, živou kameru ani přechody mezi lidmi.
  Nejde o záruku 15 s v každé scéně. Cílené kontroly navíc ověřily přísnější
  série, omezení mezery, odmítnutí jiné identity/expozice/chybějící kotvy,
  čerstvý výřez po pomalé přípravě a zobrazení důvodu po 15 s.
  Dočasná izolovaná galerie byla po ověření odstraněna a vlastní vlákna
  i měřicí proces skončily (exit 0). Uživatelské kamery/profily ani běžící
  EDGE se nezastavovaly, nemazaly a nerestartovaly. Živý běh už mezitím
  znovu obsahoval person-0001; aktuální změny vyžadují další spuštění EDGE.
- Reset místních osob 2026-11-27 na výslovné zadání uživatele:
  galerie `edge/storage/profiles.json` byla nastavena na platný prázdný tvar
  `{"profiles": []}` a `edge/profiles/` tehdy neobsahovalo vzorky osob. Před resetem
  bylo ověřeno, že EDGE neběží; nalezené Python procesy patřily jazykovým
  serverům a Packet Tracer MCP a nebyly ukončovány. Databáze
  `observations.sqlite3` ani adresář `storage/body-samples/` v tomto
  checkoutu v době resetu neexistovaly. Modely a konfigurace se nemění,
  aplikace nebyla spuštěna. Staré diagnostické logy zůstaly zachované:
  automatická kontrola zamítla širší mazání historie/logů nad rámec resetu
  osob. Galerie po novém spuštění začne bez dřívějších identit.
- Asynchronní rozpoznávání více tváří a vzdálenější tracking 2026-11-27:
  `vision/recognition.py` přidává společný omezený fond pro plné hodnocení
  výřezů, kontrolu zakrytí a embeddingy. `EDGE_RECOGNITION_WORKERS` dovoluje
  1–4 vlákna, výchozí nejvýše dvě; kontexty vznikají až při skutečné práci.
  Detekce/tracking kamery pokračují během rozpoznávání, GUI dále přijímá
  nejnovější obraz. Galerie i tracky se mění výhradně v pipeline kamery,
  nikoli ve vláknech embeddingů. První použitelný výřez nečeká na 0,4s okno;
  další pokusy výběrové okno zachovávají. Prahy kvality a potřebné opakované
  shody pro identitu/založení osoby se nemění.
  Fronta má výchozí celkový limit 64 úloh (`EDGE_RECOGNITION_QUEUE_SIZE`,
  rozsah 4–256), nejvýše 16 na kameru a jednu na konkrétní generaci stopy.
  Přednost mají dosud neobsloužené tváře, kamery se při odběru střídají.
  Při plné frontě se zachová tracking a pokus se odloží. Staré výřezy se
  zahazují, stáří výsledku při použití smí být nejvýše 2 s. Výpadek/nejisté
  přiřazení, odpojení a změna přepínačů zneplatní původní úlohu. Chyba
  výřezu ValueError/cv2.error se předá jen příslušné kameře, ostatní
  pokračují; ostatní neočekávané chyby fondu se ohlásí jako fatální.
  Stav workeru obsahuje počty čekajících, běžících, hotových a zahozených
  úloh. Stav očí se nyní součtuje z kontextů rozpoznávání. Fond při close
  dokončí právě běžící výpočty a ukončí všechna vlastní vlákna.
  Celkový obraz se kontroluje na nové tváře v intervalu
  `EDGE_FACE_SCAN_INTERVAL` (výchozí 0,25 s); bez aktuálních regionů nebo
  při jejich neúspěchu se může sken provést dříve. Mezitím se rotačně
  zkoušejí nejvýše čtyři hlavy známých lidí ve výřezech původního obrazu.
  Pouze tyto regiony používají MTCNN min_face_size=12 místo 20; dostupnost
  parametru byla ověřena ve zdroji místního MTCNN. První biometrické
  potvrzení stále vyžaduje původní velikost/kvalitu (nejméně 80 px).
  Pohybová brána může použít blízkou skutečnou polohu, když rychlostní
  predikci zkreslí nepravidelné FPS/změna měřítka; limit náhlého skoku
  a blokace nejasného křížení zůstávají. Známé ID se při souvislé detekci
  hlavy/těla drží i bez dalšího čitelného obličejového embeddingu.
  Postavy mají limit `EDGE_BODY_MAX_PEOPLE=16` (nastavitelný 1–64).
  Drahou pózu počítá rotační `EDGE_BODY_POSE_BUDGET=2` (1–16), ostatní
  postavy mají aktuální detekční box bez předstíraných bodů pózy. Tím počet
  úplných póz na průchod neroste automaticky s počtem nalezených lidí.
  Kontrolovaný běh s nahrazenými modely ověřil deset tváří, sedm dalších
  průchodů pipeline během zablokovaných embeddingů, nejvýše dva souběžné
  embeddingy a obsluhu všech deseti tváří. Další kontrola potvrdila deset
  různých ID ze dvou shod v umělé galerii. Při geometrické kontrole deset
  uzamčených stop přežilo postupné zmenšení 96→12 px s nepravidelnými
  rozestupy. Skok hlavy a nejasné křížení ID nepřenesly. Kontrola ověřila
  nativní ROI/souřadnice, rotaci dvou póz mezi deseti lidmi, limit fronty,
  zrušenou generaci, oddělení vadného výřezu a ukončení vlastních vláken.
  Nejde o měření výkonu neuronových modelů ani prokázání vzdálenosti
  7 metrů. Skutečná kamera,
  optika, rozlišení, osvětlení a počet pixelů hlavy zatím ověřeny nejsou.
  Žádná nová závislost/model ani testovací soubory nevznikly, testovací
  sada/ostrá aplikace se nespouštěly a uživatelský EDGE se nerestartoval.
- Doba na místě, zakrytí, zdraví obrazu a celé postavy 2026-11-27:
  `vision/observations.py` zapisuje intervaly již identifikovaných osob podle
  kamery a volitelné `location` z `EDGE_CAMERAS` do
  `edge/storage/observations.sqlite3`. `edge_id` je trvalé místní UUID,
  případně explicitní `EDGE_ID`; kopie zařízení potřebuje vlastní identitu.
  `seen_from/seen_to` jsou UTC časy, `observed_seconds` doba mezi návaznými
  detekcemi a `estimated_gap_seconds` zvlášť evidovaný krátký výpadek,
  přičtený až při návratu osoby. Nejde o prokázaný pobyt v místnosti.
  Počítání začíná potvrzením identity, nikoli zpětným přiřazením neznámých lidí.
  Plánované pauzy detektoru postavy samy nevytvářejí odhad zakrytí.
  Náhled zobrazuje oba časy. Intervaly se průběžně ukládají nejvýše po 2 s
  a ihned při uzavření; tvrdý pád může ztratit poslední neuloženou část.
  Restart uzavře neukončené intervaly na posledním uloženém pozorování.
  Viditelné překrytí posledního boxu umožňuje již potvrzenému tracku čekat
  až `EDGE_OCCLUSION_GRACE` (výchozí 3 s). Návrat musí projít dosavadní
  jednoznačnou pohybovou/geometrickou branou. Nejasné křížení, odchod přes
  okraj a delší výpadek vazbu ruší; zakrytý člověk má pouze oranžový popisek
  odhadované polohy. Není implementována plnohodnotná vizuální re-identifikace.
  Přerušení zpracovaných vstupů nad `track_timeout` uzavře pozorování/resetuje
  tracky; přetížení inference se neoznačuje za poruchu kamery.
  `CameraManager` dál hlídá chybějící aktuální snímky a nově každých 0,5 s
  porovnává přesný hash zmenšeného obrazu. Beze změny po
  `EDGE_CAMERA_FREEZE_SECONDS` (výchozí 5 s) hlásí `frozen`, pozastaví vision
  dané kamery a uzavře intervaly se zpětným odečtem od poslední změny obrazu.
  Odlišný obraz ji opět zpřístupní, bez převzetí staré identity. Je to podezření:
  zcela statická scéna může vyvolat planý poplach a pohybující se časové razítko
  či šum mohou naopak zamrznutí skrýt. Jiné kamery pokračují.
  Trvalý SQLite outbox obsahuje `observation.updated`, `camera.health` a
  `body_sample.updated`. `EdgeApplication.pending_events()`,
  `recent_observations()` a `body_samples()` zpřístupňují místní data;
  `ObservationStore.acknowledge()` maže jen potvrzenou verzi události.
  Neexistuje nový síťový adaptér, backendový příjem ani odesílání oznámení.
  `body_samples.py` vybírá ostré celé postavy s viditelnými rameny, kyčlemi,
  kotníky, chodidly a rezervou kolem hlavy. U překrytí se vzorek neukládá.
  Pro interval/osobu/kameru drží nejvýše tři nejlepší PNG: odhad `front`,
  `side`, `unknown`; orientace vychází z geometrie trupu a aktuálních bodů
  obličeje, nikoli z ověřené orientace těla. Chybějící/zakryté body mohou
  zabránit uložení i skutečně úplné postavy. PNG jsou v
  `edge/storage/body-samples/`, metadata v SQLite; úložiště ignoruje Git.
  Barvy jsou hrubé HSV podíly uvnitř trupu, včetně červené, hnědé, modré,
  bílé a dalších. Osvětlení/pozadí mohou výsledek zkreslit; barvy nemění ID.
  Bunda/mikina/pruhy/potisk zůstávají na přání uživatele při vyšší náročnosti
  odložené (`garment/pattern=null`); žádná nová knihovna ani váhy nepřibyly.
  Izolovaná kontrola bez kamer/modelů/aktivní galerie ověřila intervaly,
  oddělení odhadů, zpětný odečet při freeze, obnovu, outbox/ACK, trvalé UUID,
  restart, omezené nahrazování PNG, propojení pipeline a krátké zakrytí.
  Umělé obrazy ověřily výběr front/side, odmítnutí chybějícího chodidla
  a modrou barvu. Syntaxe dotčených modulů prošla. Nové testovací soubory
  nevznikly, testovací sada neběžela a dočasná data byla odstraněna.
  Živé zakrývání/křížení, skutečné úhly a barvy oblečení, dlouhodobý provoz,
  výkon a skutečné zamrznutí RTSP/USB nebyly ověřeny; běžící EDGE se
  nerestartoval. Změny se načtou při příštím spuštění.
- Dynamický rozpočet pro online kamery 2026-11-27: `EDGE_VISION_WORKERS`
  je strop, nikoli počet předem spuštěných kontextů. Aktivní souběh je
  `min(strop, počet online kamer)`: jedna kamera používá jeden kontext, dvě
  dva (pokud to strop dovolí), bez online kamer nepřebírá práci žádné vlákno.
  Další vlákna/kontexty se vytvářejí až při připojení kamer. Při odpojení
  doběhnou rozpracované snímky a přebytečná vlákna čekají; kontexty zůstávají
  v cache pro rychlý návrat. CPU se nevyhrazuje offline kamerám. TensorFlow
  dál používá jeden společný nastavený pool, jeho vlákna se nedělí napevno
  mezi kamery ani se za běhu nepřenastavují. Stav rozlišuje `worker_limit`,
  aktuální `worker_count`, `busy_count` a aktivní/cachované kontexty.
  Rozpočet očí nyní závisí na aktivním souběhu, nikoli na stropu; při jedné
  kameře má její interpreter celý nastavený rozpočet. Během dobíhání se
  počítá i rozpracovaná práce odpojených kamer.
  `EDGE_PROCESS_INTERVAL` má nově výchozí 0: žádná umělá pauza po dokončení
  snímku. Kladná explicitní hodnota zůstává limitem jednotlivé kamery.
  Lokální .env tyto limity nenastavoval, použije tedy nové výchozí chování
  po restartu. Intervaly potvrzování identity, detekce postavy a prahy se
  nemění; výběr nejlepšího záběru má i v režimu 0 krátkou rezervu pro
  dokončení okna, aby nulová pauza nezahazovala vhodný předchozí snímek.
  Kontrolovaný běh s limitem čtyř workerů ověřil přechody 1→2→20→1→0→2:
  aktivní souběh 1/2/4/1/0/2, modelové kontexty vznikly až podle potřeby
  (nejvýše čtyři), po návratu se znovu využily. Nezjištěn souběh na jedné
  kameře ani sdílení měnitelného kontextu současně dvěma výpočty; při jedné
  kameře se obnovil základní interval očí 0,25 s. Všechna vlastní vlákna se
  po close ukončila. Jde o ověření plánování, nikoli měření živých FPS nebo
  záruku 100% využití CPU. Maximální rychlost závisí také na vnitřním
  paralelismu modelů, dekódování a skutečné frekvenci zdrojů.
- Škálování na 20+ kamer 2026-11-27: konfigurace kamer nemá limit podle
  velikosti fondu. Výpočetní fond lze nastavit `EDGE_VISION_WORKERS=1–32`,
  výchozí počet zůstává nejvýše dvě vlákna. Nezakládá se modelový kontext na
  každou kameru. Z připravených vstupů má přednost nejdéle neobsloužená kamera,
  jeden zdroj má nejvýše jeden rozpracovaný a jeden čekající snímek.
  Stav ukazuje i čekání, rozestup obsluh a naměřenou četnost po kamerách.
  `tracking_limited` upozorní, pokud rozestup obsluhy nebo aktuální čekání
  od minulého začátku překročí `track_timeout`; timeouty a prahy identity se
  kvůli přetížení automaticky nezvyšují. Nejde o záruku včasného rozpoznání.
  Chyby snímku `ValueError` / `cv2.error` vymažou jen výsledky a dočasný
  tracking příslušné kamery a zopakují její zpracování za 1–30 s; ostatní
  kamery pokračují. Chyba galerie, zápisu na disk, načtení modelů a ostatní
  neočekávaná selhání zůstávají fatální, aby se neskrýval problém sdíleného stavu.
  Každý RTSP dekodér dostává `EDGE_RTSP_DECODER_THREADS` (výchozí 1, rozsah
  1–16) při otevření FFmpeg. Příjem a vision mají nadále oddělená vlákna.
  Náhled má stránky po nejvýše devíti kamerách, N/P přepíná stránku;
  `EDGE_PREVIEW_MAX_CAMERAS` dovoluje 1–25. Optický tok se počítá jen pro
  viditelnou stránku a skryté kamery u workeru nedrží originály anotací.
  Bez GUI/optického toku se tyto originály neukládají vůbec. Poslední
  vstup každé kamery v manageru a přepisované vstupy pro inference zůstávají
  v původním rozlišení; paměť dekódovaných obrazů proto stále roste s počtem
  zdrojů. `EDGE_PREVIEW_FPS` odděluje kreslení (výchozí nejvýše 15 sn/s) od
  předávání snímků a inference. USB auto-inventář dovoluje limit až 64 indexů;
  skutečná kapacita sběrnic tím není garantovaná. Bez nových závislostí/služeb.
  Kontrolovaný běh plánovače s 32 simulovanými kamerami a čtyřmi kontexty
  obsloužil všech 31 zdravých vstupů, pomalý vstup i jeden opakovaně vadný:
  nejvýše 32 čekajících snímků, žádný souběh na stejném trackingu/modelovém
  kontextu ani záměna kamery výsledku. Kontrola návratu kamery odmítla starou
  generaci; originály obličeje/pózy byly držené pouze pro devět viditelných
  kamer a po skrytí se uvolnily. Všechna čtyři vlastní vlákna po close skončila.
  Parser přijal 32 konfigurací a limit fondu 32. Kreslení bez skutečného okna
  prošlo stránkami 9/9/9/5 bez ztráty či zdvojení kamery. Skutečný FFmpeg
  otevřel krátké lokální MJPEG video s limitem jednoho dekodérového vlákna
  a dodal obraz; příjem se zavřel a ověřená dočasná data odstranila.
  Headless diagnostika ověřila nepřítomnost originálů anotací, JSON metriky
  a upozornění na nedostatečnou kadenci. Samostatně bylo ověřené, že chyba
  galerie zůstává fatální a neskončí jen opakováním jedné kamery.
  Simulace neměří propustnost neuronových modelů ani 32 RTSP streamů.
  Dvacet fyzických kamer, síťová propustnost, dlouhodobý provoz a výkon
  cílového zařízení zatím ověřené nejsou. Do aktivní galerie se nezasahovalo
  a uživatelský běžící EDGE se nerestartoval. Syntaxe a diff dotčených souborů
  prošly; nové testovací soubory ani testovací sady se nepřidávaly/nespouštěly.
- Souběh rozpoznávání kamer 2026-11-27: `LiveWorker` používá omezený fond
  nejvýše dvou výpočetních vláken ve výchozím nastavení (jedno na CPU s méně
  než čtyřmi logickými jádry). `EDGE_VISION_WORKERS` nově dovoluje 1–32; počet
  modelových kontextů neroste s počtem kamer. Každé vlákno vlastní MTCNN,
  OpenCV DNN a TFLite interpreter; načtení MTCNN/DeepFace je synchronizované.
  Facenet512 dál používá společnou cache vah DeepFace a read-only inference.
  Kamera má samostatný tracking, jediný přepisovaný čekající snímek a nejvýše
  jeden rozpracovaný výpočet. Callbacky mají kontext vlastního vlákna;
  odpojení/nová generace a příkaz set_vision zneplatní staré publikace.
  Pipeline se uvolní až po dokončení jejího rozpracovaného výpočtu.
  `ProfileStore` chrání RLock; galerijní rozhodnutí po embeddingu a případné
  uložení jsou jedna transakce, takže dvě kamery nesmějí současně přidělit
  stejné nové ID nebo ztratit cizí zápis. Samotné modely nepočítají pod tímto
  zámkem. Prahy identity, potřebná série a držení známé osoby se nemění.
  `EDGE_INFERENCE_THREADS` omezuje společný CPU pool TensorFlow (výchozí
  polovina logických CPU, nejvýše 4; inter-op 1); OpenCV má jedno vlákno na
  operaci. Rozpočet očí se dělí mezi kontexty. `camera_status()["vision"]`
  ukazuje obsazenost fondu, stav modelových kontextů a pro každou kameru
  délku výpočtu/detekce/embeddingu i stáří vstupu/výsledku. Pravidelné metriky
  vypisují také skutečnou četnost zpracování jednotlivých kamer.
  CPU, paměť a disk zůstávají sdílené; nejde o garanci stejného FPS ani
  izolaci výkonu. Na slabším zařízení je vhodné porovnat režimy 1 a 2;
  více souběhu vyžaduje další paměť na měnitelné modelové kontexty.
  Cílené měření bez otevření kamer použilo dva uložené portréty 661×871 a
  207×260 px: po zahřátí trvala dvojice modelových průchodů sériově
  896/899/916 ms, souběžně 653/669/654 ms (tři opakování, stejný CPU budget).
  Jde o přibližně 27% pokles společné doby pro tyto vstupy, nikoli garantovaný
  nárůst živých FPS. První načtení modelů trvalo přibližně deset sekund.
  Doplňující souběžný embedding přesně stejného zarovnaného vstupu dal shodné
  vektory (cosine distance 0); samostatné DNN instance byly ověřené. Celý
  worker pak sedm sekund zpracovával dva uložené vstupy s kopií galerie v
  dočasné ověřené složce storage: dokončeno 18 a 23 snímků, oba zdroje potvrdily
  person-0001 a galerie zůstala u jediné osoby. Nebyl otevřený nový kamerový
  stream ani zapisováno do aktivní galerie. Po close nebylo živé žádné ze
  dvou vlastních workerových vláken, dočasná data se odstranila a pomocný
  proces skončil. Prošla syntaxe změněných Python modulů a kontrola diffu
  dotčených souborů; testovací soubory se nevytvářely a testovací sady neběžely.
  Dlouhodobý živý souběh USB/RTSP, odpojování za výpočtu a výkon cílového
  Debian/Raspberry zařízení tímto ověřené nejsou. Uživatelská aplikace se
  nezastavovala ani nerestartovala; změna se načte při jejím dalším spuštění.
- Jediný rámeček hlavy a čtecí diagnostika RTSP 2026-11-27: na zadání je
  lokální náhled zjednodušený na obličej/hlavu s názvem `person-...`.
  Tělesný box, body/spojnice ramen, rozpětí ramen, T/P čísla a dlouhé diagnostické
  texty se v obraze nekreslí. Neurčená tvář má `person`, nepotvrzené ID otazník;
  původní červená/oranžová/zelená logika zůstává. Vnitřní tracking postavy,
  geometrie ramen, diagnostické výsledky pipeline a ukládání se tím nemění.
  Při výpadku obličejového detektoru lze použít aktuální `head_box` známé
  sledované postavy; prostorový překryv nebo stejné potvrzené ID zabrání druhému boxu.
  GUI optický tok posouvá i tuto hlavovou oblast, nikdy samotnou identitu.
  Problém síťové kamery uživatel upřesnil jako nepoznanou tvář, nikoli potvrzené
  zpoždění celého videa. Proto se neměnily RTSP/FFmpeg parametry ani rozlišení.
  Jednorázový živý čtecí běh převzal jeden RTSP snímek 2560×1440, zavřel
  vlastní spojení a následně vyhodnotil jednu tvář. `usable=True`, kvalita
  0,9993, viditelnost 1,0, oči konzistentní; expozice úst bránila učení,
  nikoli pokusu o rozpoznání. Galerie vrátila 003 se vzdáleností 0,182735
  a 007 se vzdáleností 0,1898: odstup přibližně 0,007 < 0,05 znamená nejistotu
  mezi starými duplicitami. Nejde o pravděpodobnosti. Stále existovalo deset
  profilů v JSONu, při načtení bylo hlášeno 39 chybějících fotografií.
  Dva zbývající procesy Pythonu byly ověřené jako pomocníci VS Code, nikoli
  EDGE. Jejich stáří neprokazuje dobu spuštění kamerové aplikace. Před
  dokončením dříve požadovaného čistého resetu vznikla ignorovaná záloha v
  `edge/storage/profile-backups/20261127-103925-before-clean-start/`.
  Po potvrzeném ukončení EDGE uživatelem byl reset dokončen: původní JSON
  i všechny zbývající fotografie jsou v záloze, aktivní galerie má 0 profilů
  a složka fotografií je prázdná kromě původního `.gitkeep`. Načtení prázdné
  galerie bylo ověřené; došlo k přesunu v rámci ověřených cest projektu,
  ne k nevratnému mazání. Diagnostický RTSP příjem i celý vlastní pomocný proces
  skončily; uživatelské procesy se neukončovaly a aplikace se znovu nespouštěla.
  Prošla syntaxe tří dotčených modulů a kontrola diffu, nikoli testovací sada
  nebo ověření nového GUI na živém okně. Po resetu je potřeba nové živé ověření
  obou kamer; jedno správné vyhodnocení snímku nedokládá chybovost za pohybu.
- Hlava/tělo jako jeden pohybově navazující člověk 2026-11-26: na navazující
  zadání je společná pohybová brána před všemi přiřazeními včetně IoU,
  predikce a vazby přes `body_track_id`. Hlídá posun středu vůči poslední
  i predikované poloze, uplynulý čas a změnu měřítka. Samotný společný tělesný
  identifikátor už neumožní přenos ID na vzdálený obličej. Jsou-li dostupné
  hlavové oblasti, slouží jako kotva: skóre je 60 % překryv hlav a 40 % těla.
  Hlava má vlastní vyhlazenou rychlost, takže změna rozsahu tělesného boxu
  při otočení nemusí rozbít track. Bez hlavy se použije geometrie celého těla.
  Jde o 2D normalizovanou heuristiku, nikoli kalibrovanou fyzikální rychlost.
  Souvisle sledovaná známá hlava drží ID i při ztrátě tělesného modelu nebo
  při změně jeho track-ID. Jiná překrývající se známá postava jí ID nepřepíše.
  Samotná změna body-track-ID také nemaže úvodní hlasy ani časovač výběru
  souvislé hlavy; nestabilní tělesný model tak neblokuje první rozpoznání.
  Opačně známé tělo drží ID bez tváře. Při převodu na nový tělesný track se
  stejná identita odpojí od předchozí tělesné stopy; nesmí patřit dvěma
  tělesným trackům stejné kamery. Úvodní galerijní shoda nesmí převzít ID jiné
  stále přítomné známé postavy mimo její vlastní navázanou tvář.
  Krátký vnitřní výpadek detektoru má rezervu `track_recovery_window=1.0` s
  od poslední skutečné detekce. ID zůstane pouze v paměti; bez pozorování se
  nevykreslí potvrzená postava, nepočítají embeddingy a neprodlužuje last_seen.
  Návrat ve stejné pohybově přípustné a jednoznačné stopě může vazbu obnovit.
  Při nejasném přiřazení se rezerva nepoužije. Zmizení po zřetelném pohybu
  ven přes okraj rovněž vazbu zruší ihned. Po delším výpadku se ID znovu
  ověřuje obličejem. Zánik detekce ani okrajová heuristika nedokazují fyzický
  odchod; okamžitý návrat za nerozlišitelných podmínek nelze spolehlivě rozlišit.
  Předchozí pravidlo zrušit vazbu při prvním libovolném výpadku je tímto
  zpřesněné. Stav a rezerva zůstávají oddělené pro jednotlivé kamery.
  Cílené offline kontroly ověřily plynulý pohyb, zpracování po 0,8 s, krátký
  vnitřní výpadek a jeho expiraci, odmítnutí velkého skoku i přes stejné tělo,
  stabilní hlavu při změně tělesného boxu, nejasné překřížení a odchod přes
  okraj. Simulace celé pipeline ověřila držení hlavy během výpadku těla,
  připojení nové tělesné stopy bez změny ID/embeddingů, držení tělem bez tváře,
  obnovení krátkého výpadku bez nové osoby, konec vazby po dlouhém zmizení,
  zákaz převzít ID jiné přítomné postavy i oddělení kamer a vypnutí vision.
  S výchozím výběrovým oknem 0,4 s a vynucenou změnou body-track-ID každých
  0,5 s se stejná hlava potvrdila a držela ID s pouhými dvěma embeddingy.
  Syntaxe dotčených modulů byla ověřená. Bez kamer, modelových inferencí,
  testovací sady a nových testovacích souborů; galerie se neměnila. Živé
  fungování, přesnost při překřížení, detekce zad a výkon cílového zařízení
  tímto ověřené nejsou. Velmi rychlý pohyb, nízké FPS nebo pohyb kamery mohou
  konzervativní pohybovou bránu přerušit; nelze garantovat nulové záměny.
- Držení identity po dobu souvislého záběru 2026-11-26: na výslovné zadání
  jednou potvrzený obličejový track drží `identity_locked`, dokud se jeho
  jednoznačná návaznost nepřeruší. Je-li obličej spojený s jedinou postavou,
  stejnou vazbu převezme tělesný track. Otočení zády / výpadek tváře / zánik
  obličejového tracku pak sám o sobě identitu postavy neruší. Nová tvář uvnitř
  stále souvisle sledované známé postavy převezme dosavadní ID bez embeddingu.
  Nikdy nerozpoznaná postava žádné ID z tvaru těla, ramen či polohy nedostane.
  Vazba se ukončí při prvním vyhodnoceném výpadku dané tělesné detekce,
  nejasném přiřazení/překřížení, změně tělesné návaznosti, zastarání stavu či
  vypnutí vision/rozpoznávání. Samotný krátký jednoznačný pohybový fallback
  ji zachová. Návrat po přerušení vyžaduje nové opakované obličejové shody;
  návrat zády sám ID neobnoví. Ztráta detekce není důkaz fyzického odchodu.
  Při vypnutém/nedostupném tělesném modelu funguje držení jen po dobu souvisle
  detekované tváře; udržení osoby zády závisí na reálné detekci/tracking postavy.
  Staré periodické přepočítávání po 2 s se na přidrženou identitu nevztahuje.
  Po dobu držení se nepouští hodnocení/embedding/matching této tváře, neukládají
  se nové obličejové vzorky a nezakládá další profil. Aktualizuje se čas skutečně
  pozorovaného tracku. Časy `identity_confirmed_at` se uměle neposouvají.
  Metadata `face_verified` / `face_confirmed` oddělují právě provedenou shodu
  od `identity_held` a `identity_source=tracking`. Jde o pokračování již známé
  identity, nikoli rozpoznání nového člověka podle zad. Stav je lokální pro kameru.
  Náhled zobrazuje zelený box a ID celé přidržené postavy i bez ramenových
  bodů; popisek uvádí sledování. GUI optický tok může box posunout, ale nemění
  skutečný track ani identitu. Zastaralé anotace se nadále skryjí.
  Cílené offline simulace ověřily přes 5 s bez tváře/ramen při nepřerušené
  detekci těla, návrat tváře bez dalšího embeddingu, zrušení vazby po zmizení
  těla, odmítnutí obnovy při návratu zády, dvě nové shody při návratu obličeje,
  samostatné držení tváře bez těla, jednoznačný posun bez IoU, nejasné
  překřížení, expiraci GUI a vypnutí rozpoznávání. Při prvním držení zůstaly
  dva úvodní embeddingy beze změny; to nedokládá skutečné FPS. Syntaxe
  dotčených modulů byla ověřená. Vykreslení do obrazové paměti potvrdilo zelený
  box známé postavy i bez bodů a jeho absenci u neznámé postavy. Kamera,
  modely, skutečné zády otočené osoby
  ani GUI okno se nespouštěly; žádná testovací sada či nové testovací soubory.
  Galerie ani modelové váhy se neměnily, aplikace uživatele nebyla restartovaná.
  Přesnost identity při pohybu, překřížení a detekce zad vyžadují živé ověření.
- Čistý start bez vazeb na stará ID 2026-11-26: uživatel upřesnil, že osoby maže
  a potřebuje zabránit vzniku duplicit už při novém zakládání. Předchozí
  `EDGE_PERSON_ALIASES` byl proto odstraněn z kódu, příkladu konfigurace i
  místního ignorovaného `.env`. Prázdná galerie nemá závislost na existenci
  žádného konkrétního person-ID. Uživatelská galerie se v tomto kroku nemazala
  ani nepřepisovala; čistý reset je potřeba provádět při vypnutém EDGE,
  včetně `edge/storage/profiles.json`, nejen smazáním fotografií.
  Rozbor 40 uložených embeddingů uživatelem potvrzené stejné osoby zjistil
  vzdálenost od jediného nejstaršího dochovaného vzorku až přibližně 0,644.
  Hranice povolení nové osoby je proto konzervativně posunutá z 0,50 na 0,65.
  Přijetí známé identity zůstává 0,30, odstup soupeřů 0,05; širší mezera je
  nejistota a čekání, nikoli volnější přiřazování lidí. První člověk v prázdné
  galerii stále potřebuje tři kvalitní konzistentní pozorování / nejméně 0,6 s;
  další neznámý člověk už pět / nejméně 2 s. Kvalita 0,80, expozice, čitelný
  opěrný pohled a finální opětovné ověření vůči galerii zůstávají povinné.
  Tracker si po zániku známé stopy pamatuje nejvýše 32 nedávných boxů/časů,
  bez snímků či embeddingů, po dobu 6 s od posledního skutečného pozorování.
  Nové blízké stopě dočasně odloží sběr nové osoby; nepřiřazuje jí identitu.
  Čerstvá odlišná tělesná stopa tento odklad nepřebírá. Paměť je lokální pro
  kameru, expiruje a maže se při přepnutí vision/rozpoznávání.
  V řízeném offline přehrání 40 uložených vektorů od prázdné paměťové galerie,
  bez učení dalších vzorků a s nezávislým trackem pro každý pohled, původní
  hranice vytvořila dva profily a nová jeden. Kvalita byla simulovaná na 0,95
  a čas krokován po 0,5 s; nejde o přehrání původního videa ani důkaz přesnosti
  na nových záběrech. Kontrola oddělených syntetických embeddingů zachovala
  automatické založení druhé osoby až po pěti důkazech / 2 s. Ověřen byl
  také prázdný start bez souborů, odklad po expiraci známého tracku, konec
  odkladu, jiná lokace a omezení/expirace paměti. Kamera ani testovací sada
  se nespouštěly a nevznikly nové testovací soubory. Nová hranice je ochranná
  heuristika na omezených pozitivních datech, nikoli kalibrace proti různým
  lidem. Může odložit založení podobného nového návštěvníka; stejný člověk se
  při zásadně odlišném záběru nemusí potvrdit a nulový počet duplicit není
  zaručený. Běžící aplikace uživatele nebyla restartovaná.
- Živé rozhodování a potvrzené duplicity 2026-11-26: podle upřesnění uživatele
  je prioritou aktuální identita a návaznost obličeje na postavu. Tento
  předchozí krok dočasně zavedl ruční vazby známých duplicit 003/007/011;
  následující upřesnění čistého startu výše tuto část odstranilo. Fotografie
  a JSON galerie nebyly těmito kroky měněné ani mazány.
  Track po ztrátě známé shody uchová `previous_person_id` a nesmí automaticky
  založit novou osobu. Totéž platí pro nový obličejový track jednoznačně navázaný
  na stále sledované známé tělo. Nové potvrzení vyžaduje obličejovou shodu;
  ramena ani tělo identitu nepotvrdí. Vazba těla se aktualizuje také bez GUI
  callbacku. Neznámý návštěvník bez takové historie se nadále zakládá automaticky.
  Mírná penalizace geometrické shody podle změny poměru šířky ramen k boxu
  pomáhá tělesnému trackeru; je omezená na 0,05 a sama nevytvoří přiřazení.
  Náhled spojuje ramena a uvádí jejich přibližné rozpětí v pixelech, nikoli cm.
  Jde o projekci závislou na natočení a perspektivě, nikoli tělesnou biometrii.
  Před embeddingem se vybírá jeden skutečný nejlepší kandidát z krátkého okna
  `EDGE_FRAME_SELECTION_WINDOW=0.4` s (rozsah 0–0,5; 0 vypne čekání). Paměť
  drží jeden záběr na track, aktuální i případný starší vybraný výřez musí projít
  plnými branami. Ztráta/nejistota návaznosti uložený obraz zahodí. Časy hlasů
  a vzorků zůstávají původní, historie expiruje vůči času rozhodnutí; expirace
  potvrzení běží i během výběru. `last_seen` se starším vzorkem nevrátí zpět.
  Skóre kvality má rozpad `score_components`, nízké detaily nejsou označené
  za prokázané rozmazání. Přibyly čítače výběrových pokusů a starších vítězů.
  Podrobný princip a doporučení jsou v `EDGE_CODE_GUIDE.md` a
  `FACE_RECOGNITION_REVIEW.md`. Nebyly změněné modely, Python závislosti,
  normalizace ani prahy podobnosti a učení.
  Cílené offline kontroly ověřily nejlepší záběr bez opakování hlasů, původní
  čas, odmítnutí aktuálního zakrytí i při starším ostrém kandidátovi, zahození
  bufferu po výpadku a vypnutí čekání. Simulace potvrdila blokování duplicity
  po ztrátě známé tváře s tělem i bez těla, obnovení původního ID, zachování
  založení neznámého návštěvníka a měřítkově normalizovanou geometrii ramen.
  Čtecí běh reálné galerie potvrdil společné ID 003 pro všech 40 uložených
  vzorků potvrzené skupiny; nejde o měření přesnosti na nových záběrech.
  Načtení galerie také hlásí 26 již chybějících fotografií, jejich embeddingy
  zůstávají použitelné. Proběhla syntaxe změněných modulů; úplná testovací sada
  neběžela a nevznikly nové testovací soubory. Kamera se nepřipojovala,
  aplikace uživatele nebyla restartovaná. Živé chování, FPS, přínos ramen a
  chybovost různých lidí na cílovém zařízení nejsou tímto ověřené. Ochrana
  známé stopy může odložit založení skutečně jiného člověka, dokud nevznikne
  nezávislý track; neznámé duplicity galerie mohou nadále způsobovat nejistotu.
- Oči a výkon cílového zařízení 2026-11-26: na zadání a upřesnění uživatele
  přidaný MediaPipe FaceMesh V2 pro kontrolu a jemnou korekci polohy očí při
  zarovnání. `vision/eyes.py` používá jen nezměněnou 2 553 590 B landmarkovou
  síť z oficiálního balíku float16/1; model card uvádí Apache-2.0. Hash,
  licence a distribuční oznámení jsou v `edge/models/README.md`. Stažení a
  ověření poskytuje `scripts/download_eye_model.py`; binární model je mimo Git.
  Neinstaloval se MediaPipe SDK ani žádná nová Python závislost. Aktuální SDK
  vyžaduje opencv-contrib-python vedle našeho opencv-python; místo této kolize
  se využívá již přítomný TensorFlow 2.21.0 a jeho funkční TFLite interpreter.
  Interpreter je však deprecated; budoucí upgrade runtime potřebuje nové ověření.
  Jedna lazy instance s jedním CPU vláknem se sdílí mezi kamerami. Vstup je
  256×256 RGB /255, normalizace byla navíc přečtená z metadat přesného modelu;
  face-presence logit se převádí sigmoidou. ROI náš adaptér odvozuje od současných
  MTCNN očí a koriguje náklon, ne podle výšky potenciálně příliš vysokého boxu.
  Po důvěryhodné detekci tváře ověří soulad koutků očí s MTCNN a zprůměruje
  jejich středy. Jde o jemnou korekci, nikoli identifikaci duhovky, mrkání či gaze.
  Vysoká jistota modelu spolu s velkým geometrickým nesouladem výřez odmítne;
  nízká jistota, malý detail či vyčerpaný rozpočet ponechají aktuální MTCNN
  body bez tvrzení, že byly zpřesněné. Staré souřadnice se nepřenášejí mezi
  lidmi ani kamerami. Původní expozice, zakrytí a galerijní brány zůstávají.
  Minimální prodleva 0,25 s znamená nejvýše 4 kontroly/s napříč všemi kamerami;
  pomalejší inference ji automaticky prodlouží. Není to limit CPU celé aplikace.
  `EDGE_EYES_ENABLED` / `EDGE_EYE_INTERVAL` dovolují vypnutí či řidší výpočet.
  `camera_status()["eyes"]` přidává počty, připravenost, přeskočení a průměr ms.
  Facenet512, base normalizace i cílová šablona zarovnání zůstávají; použité
  korigované body a jejich zdroj jsou v kvalitativních metadatech vzorku.
  Staré embeddingy se nepřepočítávaly a galerie se neslučovala.
  Na místním Windows/AMD64 CPU s 12 logickými jádry, nikoli cílovém Dellu,
  mělo 20 zahřátých korekcí medián 5,02 ms a p95 5,45 ms. Částečný kontrolní
  proces s TensorFlow, FaceNetem, kontrolou zakrytí a očima měl working set
  asi 644,5 MiB; neměl načtený MTCNN ani pózu a nedekódoval kamery či GUI,
  takže nejde o spotřebu celé aplikace ani její maximum. Dvě reálné uložené
  fotografie po korekci daly vzdálenosti k vlastním profilům 0,0227 / 0,0107
  při prahu 0,30; to není kalibrace rozpoznávání pro různé lidi. Prošly také
  kontroly rozpočtu bez vracení starých bodů, vypnutí a viditelné chyby při
  chybějícím modelu. Pouze omezené offline běhy, bez kamer, zápisu uživatelské
  galerie, testovací sady a nových testovacích souborů. Jejich procesy skončily.
  Přesný CPU/GPU cílového Dell 5510 s i7/8 GB/Debianem není ověřený; jeho FPS,
  chůze lidí, chybovost a celková paměť se musí změřit přímo na něm.
- Skládání shod a proměnlivé světlo 2026-11-26: na explicitní zadání jsou
  implementované vážené pokusy známé identity v okně 2 s, nejvýše 10 záznamů
  na track/kameru. Váha vychází z kvality, horší expozice a stáří; vítěz potřebuje
  75 % součtu vah a dvě jasné shody, při nižší kvalitě/expozici tři. Nejde
  o pravděpodobnost. Chvíli horší snímek nemusí smazat platné shody; nesmí však
  učit galerii ani zakládat osobu. Nejasné galerijní pokusy mají váhu proti
  potvrzení, skutečný výpadek, nejasná geometrie, tělesná návaznost či zakrytí
  historii ruší. Pohyb bez překryvu může historii přenést pouze jako dočasný
  track a pro potvrzení stále potřebuje aktuální jasnou obličejovou shodu.
  Od posledního ověřeného embeddingu po 2 s vyžaduje i spojitý známý track nové
  potvrzení. Nová fotografie se ověřuje vůči celé galerii včetně odstupu kandidátů.
  Práh pokusu o známé rozpoznání je 0,50, učení 0,65, založení 0,80; původní
  limity velikosti, ostrosti, vstupní detekce a silně zničeného obrazu zůstávají.
  Učení a založení kontroluje i samotný ProfileStore, nejen pipeline.
  Expozice nyní odděluje přísnou bránu učení od použitelnosti pro rozpoznání:
  dotčená oblast musí mít zachovaný kontrast a nesmí být převážně ztracená.
  Hraniční maska viditelnosti ve tmavším obrazu může dostat jeden opakovaný
  pokus na kopii zesvětlené do 1,6×, s viditelností alespoň 0,85; původní
  identitní embedding se nemění. Obnovený vzorek má nižší váhu a zákaz učení.
  Popisky uvádějí konkrétní oblast/expozici či nedostatek detailů. Galerie chrání
  nejlepší vzorky podle kamery, pohledu a skupiny světla, stále s limitem 20.
  Bez nové knihovny, modelu, změny embeddingového prostoru, restartu či slučování
  existujících profilů. `EDGE_CODE_GUIDE.md` popisuje nové parametry a přechody.
  Jednorázové cílené kontroly ověřily slabé shody bez učení, přechodně tmavý
  snímek, zánik starých důkazů, rozpory a nejednoznačnost, omezení paměti,
  konec zeleného stavu po expiraci, výpadek detekce, návaznost při posunu,
  ochranu světelných vzorků a zachované automatické založení/reload v dočasném
  úložišti. Černé/bílé vstupy a simulované zakrytí očí/úst obou reálných výřezů
  byly odmítnuté. Při gain 0,65 byl původně odmítnutý výřez 003 po kontrolovaném
  opakování masky přijat pouze k rozpoznání; původní embedding měl vzdálenost
  k uloženému profilu přibližně 0,0397 při prahu 0,30. Obrazové pixely zůstaly
  beze změny. Další kontrolované varianty dvou výřezů (gain 1 / 0,65 / 1,35)
  nevytvářejí důkaz přesnosti pro různé lidi nebo skutečné nové osvětlení.
  Prošla syntaxe a kontrola diffu. Testovací sada neběžela a nové testovací
  soubory nevznikly. Pomocné procesy skončily, jejich běhy nepřipojovaly kameru
  ani nezapisovaly uživatelskou galerii. Živá chůze, reálné zakrytí, čerstvá
  chybovost a dopad na FPS zůstávají neověřené; parametry jsou heuristiky.
- Hlubší rešerše světla a nejisté identity 2026-11-26: rozšířený rozbor
  v `docs/FACE_RECOGNITION_REVIEW.md` porovnává čtrnáct GitHub projektů
  (různá hloubka čtení zdrojů/README/publikací), čtyři relevantní diskuse
  Redditu a dokumentaci OpenCV/Axis/TP-Link. Čtení aktuálního kódu potvrdilo,
  že kvalita 0,55 z dodaného USB screenshotu nedosáhne brány 0,65 a zastaví
  pokus ještě před embeddingem. Skóre není jas ani pravděpodobnost; při
  odmítnutí se navíc mažou rozpracované hlasy. Doporučená další fáze je lepší
  přední světlo, přesná diagnostika, rozdělení pokusu o identifikaci od
  založení/učení a omezená historie v jednoznačném tracku. CLAHE, změna
  normalizace nebo AdaFace jsou až samostatné hodnoticí varianty, nikoli
  nyní provedená úprava. Výzkumné licence vah nejsou tímto schválené.
  Pouze dokumentace a čtecí agregace uložených metadat, bez změn runtime,
  prahů, modelů, kamer, galerie nebo restartu; bez testovací sady a nových
  testovacích souborů. Zdrojový screenshot neurčuje skutečnou expozici ani
  konkrétní příspěvek ostrosti; chybovost a přínos doporučení nejsou změřené.
- Mizení detekce při pohybu 2026-11-26: na uživatelovo upřesnění se porovnaly
  zdrojové postupy Frigate/Norfair, Viseron a DeepFace streaming. Odkazy,
  rozdíly a omezení jsou v `docs/FACE_RECOGNITION_REVIEW.md`. `faces.py` už
  nepoužívá staré tělesné oblasti jako omezení aktuální detekce; celkový scan
  doplňuje i chybějící region vedle úspěšně nalezené jiné tváře. Čerstvý celkový
  scan se neopakuje v již pokrytých regionech. `tracking.py` zachová historii
  nejasných tracků do timeoutu, krátký rychlý pohyb dovolí omezenou geometrickou
  návazností s povinným opětovným ověřením identity. Predikce zůstává omezená
  horizontem 0,5 s, posunem do dvou rozměrů boxu a kontrolou velikosti.
  Optický tok v náhledu používá robustní podobnostní transformaci pro posun
  a změnu měřítka, body bere ze středu oblasti. Bez nových knihoven či modelů.
  Prošla syntaxe, jednorázové kontroly rychlého posunu, nejasného křížení,
  staré oblasti a řízené transformace reálných výřezů 003/007. Při zvětšení
  o 20 % byla chyba středu přibližně 0,52/0,28 px, originály se nezměnily.
  Kamera, GUI a skutečný průchod lidí se nespouštěly; FPS a přesnost v pohybu
  zůstávají neověřené. Nevznikly nové testovací soubory ani neběžela testovací
  sada. Běžící uživatelské procesy ani galerie se neměnily. Změna se použije
  při příštím spuštění EDGE.
- Omezení duplicit při rozdílné kvalitě obrazu 2026-11-26:
  uživatel označil `person-0003` a `person-0007` za stejnou osobu. Čtecí
  diagnostika aktuální galerie ukázala u 003 především USB výřezy kolem
  150 px šířky a u 007 RTSP výřezy přibližně 300–680 px. Profil 007 má
  `first_seen` už 2026-11-10; příčinu jeho původního vzniku nelze z dnešních
  nahrazených vzorků rekonstruovat. Samotné skóre kvality neurčuje identitu.
  Práh potvrzení shody zůstává 0,30; práh povolení nové osoby se mění z 0,40
  na 0,50, aby rozdílné podmínky častěji vedly k čekání, nikoli k novému ID.
  Nadále jde o nekalibrovanou heuristiku, která může zdržet skutečně nového
  návštěvníka. Z patnácti uložených vzorků 007 vůči samotnému profilu 003
  vyšlo čtrnáct jako shoda a jeden se vzdáleností přibližně 0,407 jako nejistý;
  dřívější práh 0,40 by poslední vzorek pustil do sběru důkazů nové osoby.
  Před založením se nově znovu porovnají všechny embeddingy rozpracované série
  s aktuální galerií, nejen fotografie s nejvyšším skóre. Možná shoda sérii
  zruší bez přiřazení identity; chrání i před mezitím doplněnou druhou kamerou.
  Výběr fotografií chrání nejlepší vzorek každého známého zdroje a pohledu,
  včetně embeddingů s chybějící fotkou. Nový zdroj může nahradit nechráněný
  doplněk i s nižším skóre; celkový limit dvaceti vzorků zůstává. Rozdílné
  kamery se nepovažují za duplicitní fotografické podmínky.
  Proběhla kontrola syntaxe a čtecí porovnání uložených embeddingů. Bez nových
  závislostí a testovacích souborů; testovací sada ani kamera se nespouštěly.
  Běžící EDGE byl zjištěný, ale nebyl v tomto kroku restartovaný. Profily,
  fotografie a JSON se neměnily; sloučení dvojice vyžaduje dohodnuté zastavení
  zápisu a zálohu. Účinnost na dalších lidech a záběrech není změřená.
- Rozšíření 2026-11-18, zatím pouze staticky kontrolované podle zadání bez
  spouštění: detekce neznámé/nepotvrzené tváře je červená, možná galerijní
  shoda nebo opětovné ověřování oranžově bliká, potvrzený track je zelený.
  Blikání 2 Hz počítá renderer; nevyvolává inference. Tělesný obdélník dál
  zůstává skrytý a zobrazují se pouze tři podpůrné body. Nejasné geometrické
  detekce se vykreslí červeně i bez přiděleného tracku. Interní labels mají
  nově `(box, text, state)`; PreviewTracker přenáší stav s pohybující se
  geometrií a stále přijímá staré dvojice. `camera_preview()["faces"]` drží
  původní dvojice, přidané `face_states` obsahuje odpovídající stav každé tváře.
  Tracker porovnává poslední box i krátkou omezenou predikci rychlosti.
  Jednoznačné aktuální přiřazení obličeje k tělesnému tracku může překlenout
  ztrátu překryvu; nikdy samo nepotvrzuje identitu. Po chybějící tváři,
  návaznosti jen přes tělo, změně tělesné stopy nebo nesouhlasícím novém
  vzorku je track označený k opětovnému ověření. Znovu potřebuje současné
  kvalitativní brány a dvě jasné galerijní shody; do té doby se fotografie
  nepřidávají a stav není zelený. Jiný či žádný galerijní kandidát původní
  vazbu zruší. Timeout tracku vychází z posledního skutečného pozorování,
  nikoli až z okamžiku zjištění výpadku. Blízký nový track vedle chybějícího
  známého dostane krátkou blokaci založení profilu, aby výpadek hned nevytvořil
  duplikát. Nové návštěvníky systém dál automaticky zakládá; identitní prahy,
  počty potvrzení a gate zakrytí/kvality se neuvolňovaly.
  Není přidaný model ani knihovna. Bez běhu nelze tvrdit zlepšenou přesnost,
  FPS, odolnost vůči křížení lidí ani správnost GUI. Nic se nespouštělo,
  neinstalovalo a nevytvářely se nové testovací soubory. Následující dřívější
  měření popisují stav před touto poslední změnou.
- Cílový EDGE: uživatel uvádí Dell 5510, i7, 8 GB RAM, 500GB SSD a Debian.
  Přesný CPU/GPU ani verze Debianu nejsou potvrzené a při zákazu spouštění
  se hardwarové sondy neprováděly. Rešerše knihoven/vah/dat a doporučené
  varianty jsou v `docs/MODEL_RECOMMENDATIONS.md`. YuNet/SFace je technický
  kandidát, nikoli dokončená kontrola původu dat; OSNet research váhy,
  běžné InsightFace váhy a Ultralytics AGPL/placená větev se nyní nepřebírají.
  AuraFace je další samostatný kandidát s deklarovaným komerčním záměrem,
  bez převzetí celého balíku. Migrace/trénování/stahování nejsou implementované.
  Návrh kalibrace výšky, uživatelského potvrzení reference, omezené roviny
  a pozdější plné geometrie je v `docs/HEIGHT_CALIBRATION.md`; bez runtime,
  nového schématu databáze a bez tvrzení o ověřených centimetrech.
- Soubory této poslední změny: EDGE `cameras/preview.py`, `vision/pipeline.py`,
  `vision/tracking.py`, `vision/faces.py`, `main.py`; komentáře kontraktu/timeoutu
  také v `vision/live.py` a `config/settings.py`. Backend `app/coding_tasks.py`,
  `app/main.py`, `.env.example`, `compose.yaml`. Dokumentace `README.md`, tento
  stav, `EDGE_CODE_GUIDE.md`, `COMMERCIAL_USE.md` a nové `CODING_TASKS_API.md`,
  `MODEL_RECOMMENDATIONS.md`, `HEIGHT_CALIBRATION.md`. Prošla kontrola diffu
  (`git diff --check`) a ruční sledování volání/stavových přechodů ve zdrojích.
  Neproběhl import, parser syntaxe, test, build, HTTP volání, kamera ani GUI;
  veškeré runtime vlastnosti této změny zůstávají neověřené. Nové procesy
  aplikace ani pomocné běhy modelů nebyly spouštěné.
- Více kamer a návrat plynulejšího USB režimu 2026-11-18:
  výchozí USB nastavení se vrací na 1280×720, se zachovaným požadavkem na
  30 sn/s. Přímé měření téže fyzické Lorgar ukázalo přibližně 10 sn/s ve 720p
  proti 4,3–4,4 sn/s v 1080p. Ovladač přijal nastavení MJPG i 30 sn/s, ale
  skutečný FourCC zůstal YUY2 a skutečný počet snímků se na 30 nezvýšil.
  Samotné hlášení ovladače se proto nevydává za změřené FPS. PNG dál ukládají
  původní pixely, ovšem z nynějšího 720p zdroje; RTSP rozlišení se nemění.
  `EDGE_PROCESS_INTERVAL` se nově vztahuje na jednotlivé kamery, nikoli na
  celý worker. Připravené kamery se spravedlivě střídají, každá má jeden
  přepisovaný slot a vlastní tracking. Modely i ProfileStore dál používá
  tehdy jedno výpočetní vlákno (nahrazené fondem 2026-11-27), bez nových knihoven či služeb. Při přetížení klesne
  četnost zpracování, nevzniká fronta historických snímků.
  Odpojením se uvolní čekající obraz, anotace, tracking a JPEG cache. Generace
  připojení brání publikaci starých anotací po návratu stejného ID; případné
  rozpracované pozorování z doby před odpojením může doběhnout do úložiště.
  Uvolňují se také dočasné zdroje odstraněné z inventáře. GUI sdílí malý šedý
  snímek pro tracking obličeje a ramen. `camera_status()["vision"]` poskytuje
  počty zpracovaných/přepsaných vstupů a poslední dobu výpočtu/stáří vstupu
  pro každou kameru. Souhrnné čítače zachovávají i práci odebraných pipeline.
  Jednorázová simulace 1/2/8/16 kamer s lehkým výpočtem potvrdila 5 zpracování
  na každou kameru za 1,25 s a nejvýše jeden čekající snímek na kameru.
  Prošlo i odpojení, úklid stavu a návrat kamery při rozpracovaném výpočtu.
  Společný skutečný běh bez GUI: USB 1280×720 přibližně 10 sn/s,
  RTSP 2560×1440 přibližně 14,2 sn/s; po načtení modelů dohromady
  7,8–7,9 zpracování/s a 41 dokončených vstupů pro každou z obou kamer.
  V dané scéně nevznikly embeddingy, nejde o měření výkonu s více lidmi ani
  o průkaz kapacity 16 skutečných kamer. Vyšší počet fyzických kamer,
  identifikace při pohybu a nové GUI zobrazení na odemčeném PC zůstávají
  k fyzickému ověření. Nevznikly nové testovací soubory ani se nespouštěla
  testovací sada. Závěrem prošla syntaxe 15 souborů, oba způsoby importu,
  sdílený tracking tří bodů a uvolnění offline obrazu/JPEG cache. Kontrolní
  běhy uvolnily kamery a ukončily vlastní vlákna; následná kontrola procesů
  nepotvrdila žádný zbývající proces Pythonu tohoto projektu. Dočasné
  diagnostické logy byly odstraněné.
- Úklid běhu 2026-11-17: na zadání uživatele se do `AGENTS.md` doplnilo
  ukončování vlastních procesů hned, jak už nejsou potřebné. Běh EDGE spuštěný
  pro kontrolu plynulosti i jeho pomocné procesy byly ukončené; následná
  kontrola procesů potvrdila, že už neběží. Tento dřívější krok ještě
  neověřoval skutečné FPS USB; navazující měření je uvedené výše.
- Plynulost náhledu 2026-11-17: GUI nyní kreslí pouze rámeček obličeje a tři
  body ramen/odhadu krku, bez obdélníku, popisku a spojnic postavy. Interní
  tělesná detekce i původní portréty zůstávají. Body mezi detekcemi posouvá
  optický tok od skutečného snímku pózy; při ztrátě textury či stáří se skryjí.
  Stejný snímek znovu nespouští optický tok a smyčka odečítá čas vykreslování
  od cílového intervalu 30 sn/s. Log nově rozlišuje překreslování okna, skutečné
  nové kamerové snímky a nejdelší prodlevu GUI. Živý běh potvrdil přibližně
  29,5–30 sn/s GUI, kolem 47 ms nejdelší mezery po načtení modelů, ale pouze
  přibližně 4,4 sn/s USB a 12 sn/s RTSP. Plynulost zdrojů tím není vyřešená.
  USB v tomto kroku nově vyžadovalo i 30 sn/s při zachování 1080p; vyhovění
  ovladače tehdy nebylo ověřené. Vizuální kontrolu
  blokovala zamčená obrazovka Windows. Prošla syntaxe šesti změněných souborů,
  posun všech tří bodů na posunutém snímku, vyřazení starých bodů a zachování
  výchozího snímku pózy i původního `body_snapshot()` kontraktu. Opakovaný snímek
  se třemi body: synteticky medián 0,006 ms, nikoli měření celé pipeline.
  Testovací sada se nespouštěla. Dočasné logy této kontroly byly po vyhodnocení odstraněné.
- Dokončení po přerušení 2026-11-17: propojení postavy, ramen, portrétů a PNG
  galerie už bylo uložené. V logu posledního běhu se našla chyba při ukončení:
  po zavření náhledu křížkem `destroyWindow` znovu zavíral neexistující okno.
  `CameraPreview.close()` nyní toleruje pouze tuto chybu OpenCV (`StsNullPtr`);
  ostatní chyby dál předává. Jednorázově prošla syntaxe 16 souborů, kontrola
  hashů/licence a načtení obou tělesných modelů, inference na prázdném snímku
  i opakované uzavření neexistujícího okna. Testovací sada nebyla spuštěná.
  Při této kontrole EDGE už neběžel a nebyl znovu spouštěný; rychlý průchod
  člověka ani aktuální živý obraz touto kontrolou nebyly ověřené.
- Kvalitní archiv a postava 2026-11-17: nové fotografie jsou bezztrátové PNG
  z původních dekódovaných pixelů tváře; při současně viditelných ramenou se
  ukládá i portrét v nativním rozlišení a relativní body. Bez zmenšení, rámečků
  nebo generativního doplňování detailů. Staré JPEG a Facenet512/base vektory
  zůstávají kompatibilní. Limit je 20 vzorků, nejvýše pět pro každý hlavní pohled
  front/left/right/above. Výběr omezuje duplicity a zohledňuje rozdílný jas,
  natočení a geometrii úst; nejde o klasifikaci emocí. Galerie se plní postupně.
- Tato dřívější úprava žádala USB 1920×1080/MJPG; aktuálně se kvůli FPS
  používá výchozí 1280×720. Skutečně dodané rozlišení ukazuje snapshot.
  RTSP rozlišení závisí na nakonfigurovaném streamu kamery. PNG neobnovuje
  ztracené detaily ani pohybové rozmazání.
- Založení návštěvníka vyžaduje tři konzistentní kvalitní pozorování během nejméně
  0,6 s místo pěti/2 s, stále s kvalitou alespoň 0,80 a pohledem front/above.
  Uloží se nejlepší skutečný snímek série. Identitní vzdálenosti ani kontrola
  viditelnosti se neuvolňovaly. Kratší série má méně důkazů; skutečné založení
  při rychlém průchodu a přesnost napříč lidmi zatím nejsou změřené.
- `vision/body.py` používá dva MediaPipe ONNX modely z OpenCV Zoo, Apache-2.0;
  pevné hashe ověřuje runtime i `scripts/download_body_models.py`. Detekce
  postavy předchází hledání tváře v odvozených ROI; pravidelný celkový scan
  a fallback zachovávají možnost nalézt tvář i při chybě tělesného modelu.
  Zpracují se nejvýše čtyři postavy, s minimálním intervalem 0,5 s na kameru.
  Detektor/póza jsou společné modely ve stávajícím workeru, bez nové služby.
  Náhled ukazuje obě viditelná ramena a odhad krku (model nemá bod krku),
  obdélník postavy slouží pouze internímu zpracování.
  Prostorový track může zobrazit dříve potvrzené ID s označením `stopa`, ale
  nikdy sám nepotvrzuje tvář ani neukládá profil bez obličejové shody.
  Samostatná identifikace podle vlasů, oblečení či rozložení ramen není zavedená.
- `CameraManager.preview_frame(id)` a `EdgeApplication.camera_preview(id)`
  připravují oddělený JPEG do 480 px, nejvýše 5 sn/s, kvalita 45. Cache vzniká
  jen na vyžádání; originální obraz a archiv se tím nemění. Výstup obsahuje
  bytes a metadata, obličejové/tělesné anotace a časy. Nejde o HTTP endpoint:
  frontend, autentizace, přenos a centrální ukládání nejsou touto změnou zavedené.
  OpenCV okno zůstává dočasný GUI adaptér, vypnutelný `EDGE_PREVIEW_ENABLED=0`.
- Ověřeno cílenými jednorázovými kontrolami: syntaxe/importy, bezztrátový PNG
  roundtrip tváře i portrétu, 20 vzorků / pět na každý hlavní pohled, nahrazování
  obou fotografií i úklid nových souborů při simulované chybě zápisu JSON.
  Dosavadních deset profilů se načetlo; 27 již chybějících starých fotografií
  zůstává chybějících, embeddingy zachované. JPEG cache na syntetickém snímku
  potvrdila rozměr 480×270 a limit 5 sn/s. Oba skutečné modely byly stažené,
  hashově ověřené a spuštěné v OpenCV 5.0.0. Na veřejné ukázce OpenCV Zoo se
  našla postava, nos a obě ramena; propojená detekční pipeline bez identity
  předala anotace a nezaložila profil ani JSON. Veřejná ukázka se nepoužila
  pro embeddingy/galerii a dočasné soubory byly odstraněné. Nejde o měření
  přesnosti či propustnosti. Nevznikly nové testovací soubory ani testovací sada.
- Živé ověření po restartu: otevřené právě jedno okno EDGE, dvě dostupné kamery
  (RTSP + fyzická Lorgar), jeden virtuální zdroj vynechaný. Log potvrdil načtení
  obou modelů a opakované navázání `person-0003` z obou kamer. Skutečný JSON
  obsahoval nové PNG front/above z webkamery i left z RTSP, s `camera_id`,
  původním rozlišením výřezu a doprovodnými PNG portréty obsahujícími obě ramena
  a odhad krku. Například webkamera uložila tvář 294×217 a portrét 650×541;
  RTSP tvář 286×246 a portrét 734×568 (výška×šířka). Snímek samotného okna
  potvrdil rámeček tváře, postavu a tři podpůrné body; po kontrole byl odstraněný.
  Po tomto dřívějším ověření aplikace zůstala otevřená. Živá zkouška založení nové osoby při krátkém průchodu,
  pokrytí všech úhlů/výrazů a chyba záměn identit nebyly provedené.
  Síťový přenos náhledu a Raspberry Pi zůstávají neověřené.
  Log běhu je v ignorovaném `edge/storage/camera-capture-preview.log`.
  Následující záznamy popisují předchozí kroky;
  jejich původní limity pěti JPEG/2 s už byly nahrazeny.
- Pohled shora a fyzické kamery 2026-11-17: příjem lokálních zdrojů se nově
  opírá o inventář OS. Ve Windows se ověřuje DirectShow `DevicePath` hardwaru,
  v Linuxu vazba v sysfs; virtuální/neověřené zdroje se automaticky neotevírají
  a známé virtuální zdroje se vyřazují i z explicitní USB konfigurace. Inventář
  se obnovuje po 15 s na pozadí, bez blokování RTSP a GUI. Auto název je skutečný
  název zařízení. Windows používá přibalený pouze čtecí PowerShell/COM adaptér,
  bez instalace knihovny či nové služby. Fyzická Lorgar (index 0) a virtuální
  AMD Privacy View (index 1) byly tímto postupem skutečně rozlišené.
- USB nově žádá 1280×720/MJPG; nastavení mění `EDGE_USB_WIDTH`/`EDGE_USB_HEIGHT`.
  Skutečný rozměr dodaný ovladačem se nadále uvádí ve snapshotu. Ve Windows bylo
  1280×720 ověřené. Linux/sysfs filtrování zatím nebylo fyzicky ověřené.
- `vision/alignment.py` zarovnává pět bodů tváře před Facenet512 i kontrolou
  viditelnosti. Expozice se vyhodnocuje kolem očí/nosu/úst, místo odmítnutí kvůli
  světlému středu celého výřezu. Odmítnutí nyní uvádí velikost, ostrost či jinou
  konkrétní příčinu. Nový hlavní pohled `above` může doplnit známý profil a je
  přípustným opěrným pohledem při opakovaném kvalitním zakládání nového návštěvníka.
  Pět vzorků celkem a dosavadní prahy identity zůstávají. Nové vzorky uchovávají
  původní JPEG, relativní landmarky a značku předzpracování; model Facenet512/base
  se nemění, staré embeddingy se nemažou ani nepřeznačují za zarovnané.
  Při doplnění fotky známého tracku se nově znovu ověří podobnost s jeho profilem.
- Rozbor deseti dříve uvedených projektů, odkazy na primární zdroje a konkrétní
  diagnostika jsou v `docs/FACE_RECOGNITION_REVIEW.md`. Nebyly převzaté nové váhy,
  cizí systémy ani ruční porovnávání tvaru čela/obočí jako rozhodující identita.
  Na skutečném snímku shora byla ověřená kvalita ~0,66, role `above`, viditelnost
  nejhorší oblasti 0,932 a jednoznačná galerijní vzdálenost ~0,240 (práh 0,30).
  Následný živý běh připojil RTSP a fyzickou Lorgar, virtuální AMD se neotevřela.
  Worker webkamery potvrdil `person-0003` a zapsal `sample_replaced (above)`;
  skutečný JPEG, JSON role `above` a značka předzpracování byly ověřené.
  Prošla syntaxe, oba importní směry, načtení dosavadních profilů a kontrola diffu.
  Automatické testy se nevytvářely ani nespouštěly. Aplikace zůstala otevřená;
  dočasný diagnostický skript a celkový snímek webkamery se po kontrole odstranily.
  Jde o ověření na uživateli a této sestavě, nikoli měření přesnosti pro více lidí,
  všechny úhly, dlouhodobé zakrytí či výkon na Raspberry Pi. Staré duplicitní
  identity se neslučovaly a chybějící původní JPEG se hromadně neobnovovaly.
  Následující starší záznamy dokumentují stav před touto úpravou.
- Přehled kamer 2026-11-17: `CameraManager` nezávisle otevírá nakonfigurované
  RTSP/USB zdroje a automaticky ověřuje lokální indexy webkamer (výchozí 0–3).
  `online` znamená skutečně přijatý aktuální snímek, nikoli jen otevřený port.
  Stavy `checking`, `online`, `offline` mají bezpečnou zprávu bez účtu/hesla;
  po 3 s bez aktuálního obrazu je kamera nedostupná. Neúspěšné spojení se
  automaticky opakuje, ostatní kamery ani okno na něj nečekají. Nastavené a dříve
  nalezené kamery zůstávají v přehledu i odpojené; neexistující indexy se nezobrazují.
  USB index není trvalá hardwarová identita, závisí na pořadí zařízení v OS.
- Dočasný `cameras/preview.py` zobrazuje jedno okno rozdělené podle počtu kamer,
  včetně způsobu připojení, nastaveného/automaticky nalezeného zdroje a stavu.
  Příjem i stav kamer fungují bez tohoto GUI (`EDGE_PREVIEW_ENABLED=0`).
  `EdgeApplication.camera_status()` / `CameraManager.snapshot()` vrací JSON
  kompatibilní stav bez tajné URL a obrazových polí. Budoucí API adaptér může
  tato data předat backendu; frontend nebude importovat aplikační kód EDGE.
  Síťový endpoint, přenos náhledů a centrální frontend zatím implementované nejsou.
- Původní `CAMERA_RTSP_URL` zůstává podporovaná a může být prázdná pro USB-only běh.
  Volitelný JSON `EDGE_CAMERAS` přidává pojmenované RTSP/USB kamery, včetně
  explicitně nastavené webkamery, která má zůstat viditelná i před prvním připojením.
  `EDGE_USB_SCAN_LIMIT` řídí automatické hledání. Místní `.env` zůstal zachovaný.
  USB i RTSP sdílejí příjem a stejnou vision pipeline. Výpočetní fond
  zpracovává nejnovější vstupy jednotlivých kamer; každá má vlastní pipeline/tracking.
  Měnitelné modelové kontexty patří vláknům, společné úložiště chrání zámek
  (aktualizace souběhu 2026-11-27).
  Nezavádějí se nové závislosti ani služby. MP4 adaptér zůstává neimplementovaný.
  Automatické hledání může zahrnout také virtuální lokální kamery poskytované OS.
- Ověření přehledu 2026-11-17: prošla syntaxe změněných modulů, přímý i balíčkový
  import a JSON serializace snapshotu bez otevírání kamer. Testovací soubory se
  nevytvářely a automatické testy se nespouštěly. Při skutečném spuštění byl
  nejprve ověřen příjem webkamery a nedostupná RTSP kamera bez ukončení náhledu.
  Během dalšího běhu se RTSP stala dostupnou a poskytovala obraz; místní `.env`
  se neměnil. Snímek skutečného okna ověřil mřížku tří zdrojů (RTSP a lokální
  indexy 0 a 1). Index 0 poskytoval použitelný obraz webkamery, index 1 dodával
  barevně poškozený obraz. Windows evidují fyzickou Lorgar Circulus webcam a
  registrovaný virtuální zdroj AMD Privacy View camera; jejich přesné přiřazení
  k indexům nebylo ověřené. `online` potvrzuje příjem snímků, ne kvalitu obrazu.
  Duplicitní kontrolní instance byla ukončená klávesou Q, zůstala jedna aplikace
  s viditelným oknem. Dočasný kontrolní snímek se po prohlédnutí odstranil.
  Přesnost identity, ruční odpojení/znovuzapojení USB během běhu, MP4,
  Linux/Raspberry Pi a síťové API nebyly při této změně ověřované.
- Automatické zakládání návštěvníků a kontrola zakrytí 2026-11-13:
  automatické zakládání zůstává zapnuté podle upřesnění uživatele. Nová osoba
  vyžaduje 5 konzistentních pozorování, alespoň 2 s mezi prvním a posledním,
  alespoň jeden pohled zepředu a kvalitu alespoň 0,80. Existující profil dál
  vyžaduje 2 jasné shody a kvalitu alespoň 0,65. Cosine distance nad 0,30 a pod
  0,40 je nově nejistá: nepotvrdí osobu ani nezaloží další profil. `MatchResult`
  zachovává trojici položek a vrací nejbližší vzdálenost i u odmítnuté shody.
  Špatný výřez a nejistá shoda ruší rozpracované důkazy; paměť série je omezená.
- `vision/occlusion.py` nyní používá lokální segmentační model FaceExtraction
  z oficiálního balíku OFIQ. Model vyhodnocuje viditelnou tvář; vlastní pravidlo
  kontroluje okolí očí, nosu a úst s prahem podílu viditelných pixelů 0,70.
  Neúplné body znamenají neověřitelný výřez. Chybějící/neplatný model kontrolu
  neobchází. Extrémní expozice ve středu výřezu se také odkládá. Odmítnutý výřez
  nepočítá embedding, nezakládá profil a nemění vzorky ani `last_seen` známé osoby.
  Známé dočasné ID může zůstat v náhledu s poznámkou o neověřeném obličeji;
  jde o pokračování tracku, nikoli novou biometrickou shodu. Známé `last_seen`
  se nově mění až po úspěšné kontrole kvality v intervalu `quality_interval`.
- Váhy modelu (57 307 779 bajtů) jsou lokálně v `edge/models/` a ignorované Gitem.
  `scripts/download_occlusion_model.py` stahuje pouze příslušné položky ISO ZIP
  pomocí HTTP Range, ověřuje CRC a pevný SHA-256. Licence OFIQ i původního
  FaceExtraction jsou přiložené v `edge/models/`. Běží přes existující OpenCV
  DNN na CPU, bez nové Python závislosti a bez sestavování celého OFIQ.
  Model a uložené embeddingy identity zůstávají Facenet512 / base; stávající
  profily, JPEG, místní `.env` a archiv nebyly touto změnou přepisované.
- Ověření nové kontroly: 48 aktuálních testů v `tests/` a 24 vybraných regresí
  profilů, kvality, workeru a RTSP z místního archivu prošlo; oba vstupy aplikace
  lze importovat bez otevření kamery. Nové testy nahrazují staré předpoklady
  tří pozorování pro založení a konstrukci `FaceProcessor` přes neúplný `__new__`.
  Skutečný ONNX model se načetl a na prázdném syntetickém obrazu vrátil konečnou
  masku vedoucí k odmítnutí. Na tomto Windows PC 10 kontrol po zahřátí:
  medián 26,0 ms, p95 27,3 ms; jde jen o syntetický mikrotest tohoto modulu.
  Používáme výřezy MTCNN a vlastní regiony, nikoli plný zarovnávací postup
  ani ISO kalibraci OFIQ. Přesnost zakrytí rukou/rouškou a stabilita identity
  při vlasech, výrazu, světle a úhlech, živá kamera a výkon na Raspberry Pi 5
  zůstávají NEOVĚŘENÉ. Hloubka se neměří. Staré duplicity se neslučují; rozpoznávací
  model se neměnil a staré embeddingy nebyly zarovnávané ani migrované.
- Odezva náhledu a vstup řízení 2026-11-13: struktura aplikace a tři aplikační
  vlákna zůstávají. Pipeline zveřejní polohy hned po detekci, před embeddingy
  a ukládáním. `PreviewTracker` v `vision/tracking.py` posouvá pouze GUI rámečky
  optickým tokem (šířka nejvýše 480 px, nejvýše 20 bodů na tvář, kontrola toku
  tam/zpět). Nepotvrzuje identitu ani nemění skutečné tracky; při ztrátě bodů
  nebo stáří výsledku nad 1 s rámečky skryje. Worker uchovává i referenci na
  původní snímek detekce, aby se starý rámeček neposouval z nesprávného obrazu.
  Interval výpočtů se nově počítá mezi začátky; pomalému výpočtu se nepřidává
  dalších 0,25 s čekání. Jediný přepisovaný čekající vstup zůstává.
- `EdgeApplication.apply_command()` předává workeru předem definovanou operaci
  `set_vision` s bool přepínači `vision_enabled` a `face_recognition_enabled`.
  Validace odmítá neznámé operace/klíče i textové či číselné náhrady bool.
  Worker používá poslední požadovaný stav mezi snímky; rozpracovaný snímek může
  dokončit své změny. Starý výsledek po změně nepřepíše vyčištěný náhled.
  Přepnutí ruší dočasné vazby, uložené profily zachovává. Při vypnutém rozpoznávání
  běží pouze detekce/tracking bez embeddingů, matchingu a nových změn profilů.
  Při vypnuté vision se nevolá ani detektor; RTSP zůstává připojené.
  Síťový klient, autentizace a backendové API příkazů zatím nejsou implementované.
- Pro notebook s 8 GB RAM a budoucí Raspberry Pi 5 jsou dostupné přepínače
  prostředí `EDGE_*`: náhled / optický tok, vision / rozpoznávání, šířky detekce
  a náhledu a interval výpočtů. Režim bez náhledu nevolá GUI. MTCNN se načte až
  při první detekci, Facenet512 až při prvním embeddingu; první použití může být
  pomalé. Načtené modely zůstávají v paměti do ukončení procesu. Nepřibyly závislosti,
  Docker ani další služby. Prahy identity, existující profily a místní `.env`
  se touto úpravou neměnily. Kontrakt a nastavení popisuje `docs/EDGE_CODE_GUIDE.md`.
- Ověření této úpravy: 24 aktuálních testů v `tests/test_edge_runtime.py` mimo
  runtime EDGE a 36 regresních testů kvality, profilů, identit, workeru, importů
  a RTSP z místního archivu prošlo. Archiv zůstal beze změn; při načtení testů
  v paměti byla opravena jejich logická cesta, aby importní test našel kořen projektu.
  Prošly skutečný MTCNN na prázdném obrazu a líně načtený Facenet512 s 512 konečnými
  hodnotami embeddingu syntetického výřezu bez ukládání profilu. Mikrotest samotného
  optického toku na tomto Windows PC: vstup 1920×1080, pracovní šířka 480,
  jeden umělý texturovaný obrazec, 100 měřených snímků po zahřátí: medián 1,46 ms,
  p95 2,19 ms, největší chyba vodorovného posunu 0,05 px. Nejde o FPS celé aplikace
  ani přesnost rozpoznávání. Fyzická kamera, živé GUI, skutečné osoby, výkon na
  notebooku s 8 GB RAM a kompatibilita závislostí / výkon na Raspberry Pi 5
  nebyly při této úpravě ověřené. Změna účesu, zakrytí a existující duplicity
  nadále vyžadují samostatné ověření přesnosti identity.
- Úklid adresáře 2026-11-10: do `TRASH/edge-cleanup-2026-11-10/edge/`
  byly přesunuté `tests/`, historické `demo/`, prázdné nepoužívané `output/`
  a `edge/TRASH/`. Po upřesnění zadání zůstává vše používané při spuštění
  `edge/main.py`, včetně cache: čtyři složky `__pycache__/` z kořene EDGE,
  cameras, config a vision byly obnovené na původní místa (9 souborů,
  obsah ověřený SHA-256). Testy ani historická dema se neobnovovaly.
  Archiv nyní obsahuje 14 původních souborů; všech 6 archivovaných Python zdrojů má
  příponu `.py.disabled`, aby se nespouštěly ani nesbíraly jako testy.
  `manifest.json` eviduje původní/cílové cesty, velikosti a SHA-256
  původního přesunu i seznam obnovených cache v sekci `Restoration`;
  README archivu popisuje obnovu. Celý kořenový `TRASH/` zůstává ignorovaný Gitem.
  Aktivní zdroje, requirements, konfigurace včetně místního `.env` a
  `storage/profiles.json` zůstaly obsahově beze změny (13 souborů ověřených hashem).
  `.venv/` včetně modelů a `profiles/` zůstávají pro běh a ukládání dat.
  Před přesunem prošlo 51 automatických testů. Po přesunu prošla kontrola
  syntaxe všech 9 aktivních modulů, obou variant importu bez otevření kamery,
  úplnosti archivu podle hashů a ignorování archivu i citlivých dat Gitem.
  Návody odkazují na archiv;
  starší záznamy níže popisují původní umístění. Kamera ani GUI se při úklidu
  nespouštěly; úklid nemění vision pipeline ani závislosti.
- Odpojení ovladače značky 2026-11-10: hlavní aplikace nyní používá pouze
  obecný RTSP zdroj. Importy ovládání, inicializace/úklid ovladače, příkazy
  soukromí a klávesové otáčení jsou z aplikačního kódu odstraněné.
  `Settings`, načítání konfigurace a `.env.example` už nemají přepínač
  ovladače ani parametry otáčení; `pytapo` je odstraněné z requirements.
  Místní `CAMERA_RTSP_URL` v `edge/config/.env` byla zachovaná bajt po bajtu;
  odstraněné bylo jen nastavení ovladače a související komentáře.
  Soubory `cameras/control.py`, `cameras/tapo.py`, `tests/test_privacy.py`
  a `demo/test_rtsp_camera.py` jsou přesunuté do `TRASH/tapo-2026-11-10/`.
  Archiv obsahuje i původní verze upravených souborů a návod k obnově.
  Python soubory archivu mají příponu `.py.disabled`, aby se nespouštěly
  ani nesbíraly jako testy. Celé `TRASH/` je ignorované Gitem.
  Obecné scénáře startu, chyb a úklidu zůstávají v `tests/test_application.py`;
  ostatní runtime testy jsou upravené pro samotné RTSP. Prošlo 51 testů
  i s výslovně zablokovaným importem původní knihovny ovladače.
  Syntaxe aktivních zdrojů a testů, kontrola chybějících odkazů na ovladač,
  úplnost archivu a vyloučení `TRASH/` i `.env` z Gitu byly ověřené.
  Pro jinou RTSP kameru stačí změnit URL a restartovat aplikaci, pokud je
  její stream dostupný a kodek podporovaný místním OpenCV/FFmpeg.
  Povolení streamu, soukromí a polohu kamery nyní spravuje uživatel ručně.
  USB/MP4 adaptéry se nepřidávaly; kompatibilita všech kamer není ověřená.
  Fyzická kamera, živé GUI a přesnost rozpoznávání při této změně nebyly ověřované.

#### Historie EDGE

Následující záznamy zachovávají dřívější stav a výsledky kontrol. Popisy
ovládání původní kamery níže již neodpovídají aktuálnímu aplikačnímu kódu.

- Zpřehlednění kódu 2026-11-10: `main.py` nyní obsahuje `EdgeApplication`.
  Veřejný vstup `main()` i přímé a balíčkové spuštění zůstávají zachované.
  Příprava modelů, připojení kamery, GUI smyčka, vykreslení, vstup a úklid
  mají samostatné metody. Při neočekávané chybě otevření RTSP se nově hlásí
  přímo fáze spojení místo předchozí fáze přípravy ovládání.
  V `VisionPipeline` je oddělené potvrzování existující/nové osoby a zlepšování
  známého profilu; `LiveWorker` odděluje čekání na vstup od výpočtů a metrik.
  Tracker má dílčí metody pro zánik, nejasnosti, přiřazování a chybějící detekce.
  Úložiště odděluje validaci profilu/vzorku, výběr doplňku, přípravu profilu
  a zápis JPEG/JSON; kvalita má samostatný odhad pohledu a dHash.
  `PipelineResult`, `WorkerSnapshot` a `MatchResult` pojmenovávají položky
  návratových hodnot při zachování původního rozbalování a indexování.
  V 11 aplikačních Python modulech jsou rozšířené české komentáře proměnných,
  vstupů/výstupů a viditelné oddíly; důležité smyčky jsou označené A–D.
  `docs/EDGE_CODE_GUIDE.md` popisuje přesné pořadí startu, tři aplikační vlákna,
  předávání snímků, rozhodování o identitě, ukládání, úklid a složitější proměnné.
  Bez nových závislostí a bez změn prahů, schématu JSON nebo historických dem.
  Ověření: 62 testů prošlo (původních 59 a 3 nové pro náhled a fázi chyby RTSP);
  existující test navíc ověřuje dokončení inference před závěrečným flush.
  Syntaxe aplikačních modulů a testů i kontrola whitespace prošly.
  Fyzická kamera, ovládání Tapo, skutečné GUI, přesnost rozpoznávání a živé FPS
  při této úpravě nebyly ověřované; aplikace nebyla připojena ke skutečné kameře.
- Změna živého lifecycle 2026-10-19: `vision/pipeline.py` nyní používá
  dočasný prostorový IoU tracker z `vision/tracking.py`. Neznámý track
  čeká na 2 jasné shody se stejným profilem nebo 3 kvalitní konzistentní
  embeddingy bez shody před založením. Naváže se `track_id → person_id`;
  další úhly stejného tracku aktualizují přímo tento profil bez hledání
  galerie a bez možnosti založit další osobu. Nekvalitní/nekonzistentní
  důkazy a nejasné shody založení odkládají. Práh cosine distance zůstává
  0,30; více vzorků každého profilu se dále účastní matchingu.
  Track zaniká po 1,5 s od první chybějící detekce; nejasný prostorový
  překryv ruší vazby. Tracker ID se nepersistuje. Stávající duplicity se
  automaticky neslučují. Křížení/zakrytí a záměna při obsazení stejného
  místa jinou osobou zůstávají omezením jednoduchého trackeru.
  Detekce má pauzu 0,25 s, embedding neznámého tracku nejméně 0,4 s,
  kvalita známého tracku 0,75 s; diskový rozestup fotek zůstává 2 s.
  Známý track tvoří embedding pouze po úspěšném předvýběru vzorku.
  MTCNN používá nejvýše šířku 960 px, ale výřezy a JPEG zůstávají z originálu.
  `vision/live.py` odděluje inference od GUI; má jen jeden přepisovaný
  čekající snímek, stejně jako RTSP čtečka. Žádná rostoucí fronta.
  Při ukončení se čeká na právě běžící výpočet před posledním zápisem JSON.
  Terminál měří hlášené FPS kamery, náhled/zpracování za sekundu, počet
  embeddingů a matchingů, časy výpočtů a přeskočené čekající snímky.
  `main.py` nyní používá obecné volitelné ovládání `cameras/control.py`;
  pytapo se načte pouze při výslovném `CAMERA_TAPO_PRIVACY=1`. Obecný výchozí
  stav i šablona mají 0, místní Tapo nastavení zůstalo 1. Adaptér zachovává
  soukromí a WASD, bez změn historického dema. Samotná pipeline přijímá
  libovolné BGR snímky a nezávisí na výrobci ani zdroji. USB/MP4 adaptéry
  se zatím nepřidávaly. Profily zůstávají omezené na hlavní 3 + nejvýše 2
  doplňkové vzorky. Při chybějících JPEG se zachovají použitelné embeddingy
  a identita; fotky se mohou obnovovat při dalším pozorování.
  Prošlo 59 testů, syntaxe, import bez pytapo a skutečný MTCNN/Facenet512
  s uložením syntetického výřezu do dočasného profilu. V kontrolovaném
  testu 100 nezměněných pozorování klesly embeddingy 100→3 a matchingy 100→4.
  MTCNN na černém obrazu (2 běhy po zahřátí): 2560×1440 průměr 730 ms,
  šířka 960 px 127 ms. Nejde o živé FPS ani přesnost. Nová pipeline,
  tracking napříč úhly a latence s fyzickou kamerou dosud NEOVĚŘENÉ.
- Diagnostika uživatelského běhu 2026-10-19: log potvrzuje načtení modelů,
  vypnutí soukromí, start hlavní smyčky a opětovné zapnutí soukromí po chybě.
  Původní obecná hláška neobsahovala skutečnou výjimku, takže samotný log
  neurčuje její přesné místo. Následně se bez kamery podařilo reprodukovat
  chybu prvního zápisu profilu: MTCNN vrací confidence jako NumPy float32/64,
  výpočet kvality jej propagoval do metadat a JSON selhal na TypeError
  (float32 nebo NumPy bool). `vision/quality.py` nyní převádí confidence na
  Python float před výpočtem; `vision/faces.py` převádí souřadnice na int.
  `main.py` při neočekávané chybě nově vypisuje fázi, typ výjimky a poslední
  aplikační soubor/řádek, bez textu výjimky nebo tajemství.
  Prošlo 40 automatických testů a syntaxe. Navíc prošel skutečný Facenet512
  embedding syntetického výřezu → JSON → opětovné načtení profilu s oběma
  typy confidence z formatteru instalovaného MTCNN (detekce byla simulovaná).
  Opravený běh na fyzické kameře zatím nebyl znovu ověřený.
- Doplnění 2026-10-19: `edge/main.py` nyní po načtení modelů automaticky
  vypne soukromí Tapo před RTSP a ověří `off`; při řádném ukončení, Ctrl+C
  nebo ošetřené chybě jej zapne a ověří `on`. Řídí to `cameras/tapo.py`
  přes stávající pytapo a účet z lokálního RTSP URL. Zapnutí soukromí má
  při úklidu přednost před uzavřením RTSP a zápisem posledních časů.
  Selhání autentizace neposílá příkazy; po zahájeném pokusu vypnout soukromí
  se obnovení zkusí i při následné chybě RTSP nebo nepotvrzeném vypnutí.
  Nepotvrzené zapnutí vypíše varování a vrátí chybový kód. Násilné ukončení
  procesu/výpadek napájení úklid neprovede. `CAMERA_TAPO_PRIVACY=1` v
  `config/.env` je výchozí nastavení, `0` ponechá pouze obecné RTSP.
  Prošlo 38 automatických testů, syntaxe a import pytapo/aplikace.
  Přepínání soukromí z tohoto nového main nebylo fyzicky ověřené.
- Upřesnění 2026-10-19: vstupem celé aplikace zůstává `edge/main.py`;
  VS Code F5 / Ctrl+F5 nyní používá `EDGE: aplikace` s tímto souborem.
  Další implementace patří do aplikačních modulů, `edge/demo/` slouží pouze
  jako historický pokus. Konfigurace včetně místního `.env` a sanitizované
  `.env.example` je sjednocená v `edge/config/`. Existující místní kamerové
  údaje byly zachované v ignorovaném `edge/config/.env`.
  Výběr nyní chrání tři hlavní pohledy `left`, `front`, `right` a dovoluje
  nejvýše dva odlišné doplňky. Vzorky mají v JSON atribut `role` a jméno
  souboru zahrnuje zachycený pohled. Tři hlavní fotky stačí; dva doplňky
  nejsou povinné a neblokují doplnění dosud chybějících stran.
  Chybějící pohled má přednost před doplňkem i s nižším skóre, pokud je
  použitelný. Zlepšování obsazeného pohledu nadále vyžaduje rozdíl ≥ 0,05.
  Starším vzorkům se role odvodí bez smazání při načtení. Složky nových osob
  dál vznikají automaticky při prvním uložení vzorku. Pohledy jsou pouze
  heuristika landmarků ve směru obrazu; chybějící strana se nevyrábí,
  úplný boční profil nemusí detektor zachytit. Fyzicky neověřeno.
  Prošlo 23 automatických kontrol včetně tří hlavních pohledů, rezervace
  míst, dvou doplňků, starších profilů a načítání konfigurace. Syntaxe prošla.
- Dne 2026-10-19 byla implementována skutečná aplikace `edge/main.py`:
  RTSP → MTCNN → hodnocení výřezu → Facenet512 → lokální matching → JSON/profily.
  Při kontrole byly připravené aplikační moduly a `storage/profiles.json`
  prázdné; existující video demo obsahovalo pouze MTCNN a ukládání výřezů,
  nikoli matching, tracking nebo kvalitu. Nové jádro navazuje na tento postup.
  `cameras/source.py` přebírá OpenCV/FFmpeg RTSP postup a timeouty z náhledu;
  jedno čtecí vlákno drží jen nejnovější snímek během výpočtu vision.
  Tapo/PTZ demo zůstalo beze změny. Aplikace neovládá pohyb kamery;
  automatické soukromí bylo následně doplněno, viz aktuální záznam výše.
  Konfigurace URL: proměnná `CAMERA_RTSP_URL` nebo ignorovaný `edge/config/.env`.
  JSON používá relativní cesty, UTC first_seen/last_seen, model a embeddingy
  jednotlivých vzorků. Chybějící/prázdný JSON znamená prázdné úložiště;
  neplatný JSON aplikaci zastaví bez přepsání dat. Existující adresáře ID
  jsou rezervované. Lokální store je určený pro jeden proces aplikace.
  Výběr uchovává nejvýše 5 vzorků; podobné výřezy omezuje dHash a orientační
  poloha nosu vůči očím. Další zápis vzorku nejdříve po 2 s, náhrada při
  zlepšení skóre alespoň o 0,05. Reprezentativní obrázek odkazuje na nejlepší
  uložený vzorek, nevzniká další kopie. Při jediném vhodném pohledu může zůstat
  jen 1 vzorek; minimum 2 se nevynucuje duplicitami. last_seen se průběžně
  ukládá nejvýše po 5 s a při řádném ukončení. Vzorky se ukládají okamžitě.
  Matching používá cosine distance ≤ 0,30 (výchozí práh instalovaného
  DeepFace pro Facenet512); při odstupu dvou nejlepších profilů < 0,05
  pozorování přeskočí. Tracking ani evidence návštěv zatím nevznikly.
  Prahy kvality/matchingu jsou heuristiky, přesnost ani výkon nejsou změřené;
  chybné sloučení i rozdělení identity zůstává možné. Odpojení streamu
  ukončí běh se srozumitelnou chybou; automatický reconnect není implementovaný.
  Ověřeno: syntaxe, importy, skutečné načtení MTCNN/Facenet512, prázdný snímek
  a 512prvkový embedding syntetického výřezu, 18 automatických kontrol
  kvality, persistence, náhrad, restartu, chyb zápisu a simulovaného runtime.
  Fyzická RTSP pipeline, náhled GUI a rozpoznávání skutečných osob při této
  implementaci NEBYLY ověřené. Bez nových závislostí. Návod a schéma v README.
- Dne 2026-10-19 bylo na žádost uživatele v existujícím lokálním
  `edge/demo/test_rtsp_camera.py` nahrazeno automatické otáčení při
  ukončení ručním ovládáním W/A/S/D během náhledu. W/S ovládá nahoru/dolů,
  A/D doleva/doprava po 10°; fungují i velká písmena. Aktivní musí být
  okno OpenCV. Pohybové požadavky mají minimální rozestup 0,3 s;
  chyba pohybu sama neukončí náhled. Zůstává vypnutí soukromí při startu
  a zapnutí s ověřením při Q, Esc, zavření okna nebo chybě.
  Prošly syntaxe, importy a 19 simulovaných kontrol hlavní smyčky
  (směry, omezení opakování, chyby, úklid a opakované běhy bez pohybu
  při ukončení). Fyzický pohyb a klávesnice ve skutečném okně nebyly
  při této úpravě ověřené. Bez nových závislostí a aplikačních souborů.
  Níže je zachovaná diagnostika před nahrazením automatického pohybu.
- Kontrola 2026-10-19 kvůli opakovanému otáčení v
  `edge/demo/test_rtsp_camera.py`: v EDGE prostředí prošly importy OpenCV
  a pytapo, připojení ovládání Tapo i načtení RTSP snímku 2560 × 1440.
  `getCruise()` vrátil stav `idle`; soukromý režim byl hlášený jako `on`.
  Kontrola neposílala pohybové příkazy ani neměnila soukromý režim.
  Skript při každém ukončení posílá `moveMotor(-180, 0)` a při spuštění
  nevrací směr zpět. Referenční integrace autora pytapo používá tuto
  metodu pro relativní posun; opakovaný pohyb doleva proto pravděpodobně
  dosáhne mechanického dorazu (výrobce pro C220 uvádí rozsah 340°).
  Dosažení dorazu nebylo fyzicky ověřené; opakované otáčení zůstává
  neopravené. Testovací skript ani závislosti se při kontrole neměnily.
- Dne 2026-10-14 byl na výslovnou žádost zjednodušen
  `edge/demo/test_rtsp_camera.py`: adresu uživatel zadává přímo do `RTSP_URL`
  nahoře v souboru. Proměnná prostředí ani `.env` se v tomto testu nečtou.
  Soubor s adresou a přihlašovacími údaji je lokální, ignorovaný Gitem
  a není sledovaný. Zachovaný náhled, Q, timeouty a úklid zdrojů.
  Syntaxe, importy a kontrola nevyplněné adresy prošly; simulované ukončení Q
  a chyby otevření, čtení i OpenCV ověřily úklid a nevypisování tajemství.
  Dne 2026-10-14 uživatel potvrdil funkční živý RTSP náhled z fyzické
  Tapo C220 připojené přes hotspot vývojového PC. Tím je uživatelem
  ověřená konektivita a příjem obrazu. Níže je historie původní verze testu.
- Dne 2026-10-13 vznikl samostatný test fáze 1
  `edge/demo/test_rtsp_camera.py`: ručně nastavené `CAMERA_RTSP_URL`
  pouze z prostředí, OpenCV/FFmpeg náhled, hlášené rozlišení/FPS,
  ukončení Q a uvolnění zdrojů při chybě či ukončení. Otevření i čtení
  mají timeout 10 s. Kód nenastavuje síťové adaptéry ani směrování.
  Závislosti se neměnily; složka demo zůstává ignorovaná Gitem.
  Prošla kontrola syntaxe/importů v `edge/.venv` (OpenCV 5.0.0, FFmpeg
  dostupný), skutečné spuštění větve bez URL a sedm simulovaných kontrol:
  selhání otevření/čtení, prázdný snímek, q/Q, chyba OpenCV a Ctrl+C.
  U simulací bylo ověřeno uvolnění zdrojů a nevypisování URL aplikací.
  Při přípravě nebylo v prostředí `CAMERA_RTSP_URL`, fyzické ověření
  tehdy čekalo na potvrzení uživatele (potvrzeno 2026-10-14 výše). Nejde o implementaci
  plné podpory kamer ani navazující vision pipeline.
- Dne 2026-10-13 byly na výslovnou žádost opravené překlepy v uživatelově
  `edge/demo/demo_v001/main.py`: převod BGR na RGB, název `face_folder`,
  volání `cv2.imwrite` a název `detected_faces`. Uvolnění videa je chráněné
  pro případ chyby před jeho otevřením. Skript má hledat obličeje přes MTCNN
  a skončit po uložení výřezů prvního snímku s detekcemi; nemá ještě výběr
  kvality, odhad natočení, identifikaci ani zápis profilů. Syntaxe ověřená;
  celý běh s detektorem a ukládáním nebyl při této opravě spuštěný.
- Opakovaná kontrola 2026-10-08: žádné chybějící balíčky, odlišné verze ani
  chybějící soubory proti `edge/requirements.txt` a instalačním RECORD.
  Zkontrolováno 21 922 hashů; odlišnosti se týkají konzolových spouštěčů
  a sdílených doprovodných README/requirements/package_info, ne vlastních
  souborů knihoven. ZIP integrita a interpreterové cesty spouštěčů prošly.
  `pip check`, importy OpenCV, NumPy, TensorFlow, tf-keras, h5py, DeepFace,
  RetinaFace, MTCNN a dotenv i výpočet TensorFlow prošly; bez reinstalace.
  Váhy Facenet512 se nyní úspěšně stáhly přes PowerShell s ověřováním HTTPS
  do `edge/.venv/.deepface/weights/facenet512_weights.h5` (94 955 648 bajtů).
  Prošlo otevření HDF5, načtení modelu a inference syntetického obrázku
  (512 konečných hodnot). Rozpoznávání skutečných osob tím není ověřené.
  Při použití této cache je nutné před importem DeepFace nastavit
  `DEEPFACE_HOME` na cestu `edge/.venv` (v EDGE Pythonu `sys.prefix`).
  Nastavení bylo jen v kontrolním procesu; uživatelovy skripty se neměnily.
  Níže je zachovaný předchozí neúspěšný pokus o stažení.
- Kontrola společného `edge/.venv` dne 2026-10-08: všechny verze balíčků
  odpovídají `edge/requirements.txt`, `pip check` prošel, importy OpenCV,
  TensorFlow, tf-keras a DeepFace i jednoduchý výpočet TensorFlow prošly.
  Balíčky nebylo potřeba přeinstalovat. Chybějí váhy Facenet512; pokus stáhnout
  je do `edge/.venv/.deepface/weights` selhal na ověření HTTPS certifikátu.
  Následné stažení přes PowerShell mimo sandbox nebylo uživatelem povolené.
  Model proto zatím nebyl načtený ani otestovaný. `DEEPFACE_HOME` bylo při
  kontrole nastavené jen pro daný proces; trvalé umístění cache se neměnilo.
- Dne 2026-10-08 byla na zadání uživatele odstraněna automaticky vytvořená
  implementace demo_v001 včetně testů, návodu a cache modelů. Uživatel chce
  Python psát sám a dostávat vysvětlení a kód pouze v chatu po malých krocích.
  `edge/demo/demo_v001` obsahuje prázdný `visionDemo_V001.py`,
  `profiles.json` s prázdným seznamem profilů, prázdné zástupné soubory
  `video.mp4` a `target.jpg` a složku `faces/`. Média musí uživatel nahradit.
  Plán: více osob ve videu, 2–5 vhodných výřezů na profil, relativní cesty
  k výřezům v jednom JSON a volitelné hledání cíle. Zatím neimplementováno.
  Všechny demo vstupy a výstupy zůstávají v demo_v001; ostatní EDGE složky
  jsou pro finální projekt. Konfigurace spuštění `EDGE: demo v001` zůstává.
- Existují složky cameras, config, demo, output, storage, tests a vision.
- Existuje requirements.txt a lokální virtuální prostředí.
- Spustitelná lokální vision aplikace nyní existuje; viz záznam 2026-10-19 výše.
- requirements.txt obsahuje OpenCV, DeepFace 0.0.101, TensorFlow 2.21.0,
  tf-keras 2.21.0 a retina-face 0.0.18.
- Projekt je přesunutý do `C:\Users\matya\Desktop\PYTHON_VISION_DETECTOR`.
  Aktivační skripty, konfigurace a konzolové spouštěče obou virtualenv byly
  obnovené pro novou cestu. Neúplná instalace TensorFlow byla doplněná.
- Import DeepFace, OpenCV, TensorFlow a tf-keras prošel s `-X utf8`.
  Jednoduchý výpočet TensorFlow prošel; skutečné rozpoznávání a modelové
  váhy zatím nejsou ověřené.
- Dne 2026-10-01 byl do `edge/demo/demo_v000/visionDemo_V000.py` přidaný
  minimální RTSP test: URL z `CAMERA_RTSP_URL`, náhled OpenCV, hlášené
  rozlišení/FPS a ukončení klávesou Q. Bez vision pipeline a nových závislostí.
  Nativní diagnostika OpenCV/FFmpeg je vypnutá kvůli údajům v URL.
  Demo zůstává lokální a ignorované Gitem. Fyzické připojení Tapo C220
  zatím není ověřené; při přípravě nebyla proměnná s URL dostupná.
  V `edge/.venv` prošla kontrola syntaxe, import skriptu s OpenCV 5.0.0
  a kontrola srozumitelné chyby při chybějící proměnné.
  Pro spuštění tlačítkem v IDE demo načítá také lokální `.env` vedle skriptu
  pomocí již dostupného python-dotenv; proměnná prostředí má přednost.
  Cesta k `.env` nezávisí na pracovní složce. Přihlašovací údaje jsou mimo
  Python kód a `.env` je ignorovaný Gitem. Načtení konfigurace a importy
  byly ověřené bez připojení ke kameře.
- VS Code má výchozí interpreter `edge/.venv` a Windows spouštěcí konfiguraci
  `EDGE: kamera` s explicitním EDGE Pythonem pro F5 / Ctrl+F5. Již uložený
  výběr interpreteru ani aktivace v otevřeném terminálu se tím nemění.
- DeepFace při výpisu Unicode zprávy do CP1250 selhával; README popisuje
  spuštění s UTF-8 bez změny globálního nastavení Windows.

## Aktuální Docker konfigurace
- Backend a frontend mají každý vlastní compose.yaml, Dockerfile a .dockerignore.
- Kořenový Compose byl nahrazen dvěma nezávislými projekty vision-backend
  a vision-frontend. Každý se spouští přes `docker compose up` ve své složce.
- Frontend při lokálním vývoji na Docker Desktop předává API požadavky přes
  host.docker.internal:8000 na publikovaný port backendu. Pro VPS bude síť
  nastavena zvlášť. UI lze spustit samostatně, API vyžaduje běžící backend.
- Backend: port localhost:8000, reload, připojený backend/app a healthcheck.
- Frontend: port localhost:5173, Vite dev server a připojené zdrojové soubory.
- PostgreSQL v Compose zatím není.
- Docker podpora EDGE byla na výslovné zadání odstraněna: Dockerfile,
  .dockerignore, služba v Compose i deklarace jejího volume.
- README popisuje nativní Python prostředí EDGE na Windows a Linuxu.
- Současná konfigurace je vývojová, nikoli produkční.

## Dosavadní ověření
- Po restartu byl skutečně ověřen Docker Engine 29.8.1 (Linux/amd64).
  Oba projekty úspěšně prošly `docker compose up --build -d --wait`.
  Backend `/health` vrátil status ok, frontend `/` HTTP 200 a frontendová
  proxy `/api/health` status ok. Opraven problém s HTTPS certifikáty při
  stahování závislostí: Dockerfile podporují volitelný build secret local_ca.
  Místní ignorované compose.override.yaml předávají veřejné kořenové
  certifikáty Windows z .docker/local-ca.pem; HTTPS ověřování zůstalo zapnuté.
  Certifikáty jsou připojené jen při instalaci pip/npm, nekopírují se do image.
  Po testu oba `docker compose down` odstranily kontejnery a sítě.
  Docker Desktop byl ukončený, jeho procesy nebyly nalezené a služba
  com.docker.service byla Stopped. Neběžela žádná WSL distribuce ani
  posluchač na portech 8000/5173. Image a build cache zůstaly na disku.
  Starší záznamy níže popisují průběh instalace a již vyřešené blokace.
- Docker runtime: Docker Desktop se úspěšně nainstaloval, Docker CLI je
  verze 29.8.1. Obě konfigurace prošly skutečným `docker compose config --quiet`.
  Engine zatím vracel HTTP 500; build ani kontejnery se nespustily.
  WSL 2.7.13 bylo následně úspěšně doinstalované jako správce.
  Virtual Machine Platform byla povolená přes DISM s výsledkem 3010
  (úspěch, nutný restart Windows). VirtualizationFirmwareEnabled=True.
  Po restartu je nutné spustit Docker Desktop, ověřit engine a dokončit
  `docker compose up --build -d` v backend/ a frontend/, včetně HTTP testů.
  Restart počítače nebyl automaticky provedený. Starší kontroly níže
  zachycují stav před instalací Dockeru a WSL.
- Kontrola Docker souborů 2026-09-30: Dockerfile, .dockerignore, Compose,
  build kontexty, COPY zdroje a bind-mount cesty byly staticky zkontrolované;
  nebyla nalezena chyba vyžadující změnu konfigurace. Node 22 splňuje
  deklarované požadavky Vite a pluginu React; npm lock neobsahuje file odkazy.
  Pip dry-run s Linux manylinux x86-64 / CPython 3.12 wheel tagy úspěšně
  vyřešil všechny připnuté backendové závislosti. Nejde o běh na Linuxu
  ani o Docker build; platformní podmínky se při této kontrole mohou lišit.
  Docker CLI není na PATH, Docker Desktop není v kontrolovaných běžných
  instalačních umístěních a WSL hlásí, že není nainstalovaný.
  `docker compose config`, build ani běh kontejnerů proto nebylo možné ověřit.
- Rozšířená kontrola přesunu 2026-09-30 odhalila ještě starou cestu ve dvou
  `pip3.12.exe`; oba spouštěče byly obnovené a jejich běh ověřený.
  Aktivace EDGE i backendu v PowerShellu vybírá správný Python a příkazy.
  V kontrolovaných souborech projektu a závislostí (s výjimkou Git internals,
  Python bytecode, médií a velkých binárních souborů) nebyly nalezené další
  odkazy na původní umístění. V projektu nejsou symlinky ani junctions.
  Git fsck nehlásí poškození; hlásí pouze nenavázané tree objekty.
  `npm ls --depth=0` prošlo. Lokální frontend a jeho proxy `/api/health`
  byly ověřené přes HTTP se spuštěným backendem; testovací procesy ukončené.
  YAML Compose a existence lokálních build/bind-mount cest byly ověřené.
  Projekt nemá `.vscode` ani `.idea`; výběr interpreteru uložený mimo projekt
  v IDE a již otevřené uživatelské terminály nebyly ověřené.
  Bez kopie před přesunem nelze porovnat úplnost ignorovaných dat a médií.
- Po přesunu a opravě 2026-09-30 prošel `pip check` pro EDGE i backend,
  importy DeepFace / OpenCV / TensorFlow / tf-keras a součet tensoru.
  Frontend prošel `npm run lint` a `npm run build`.
  Spouštěče pip.exe obou prostředí a backendový uvicorn.exe prošly kontrolou
  verze. Backend byl dočasně spuštěný na localhostu: HTTP `/`, `/health`,
  `/docs` a `/openapi.json` prošly; testovací server byl ukončený.
  Docker není dostupný v terminálu; kontejnery nebyly spuštěné.
  Níže uvedená první kontrola zachycuje stav před opravou.
- Dne 2026-09-30 prošel v `edge/.venv` import OpenCV (5.0.0) a `pip check`.
  Úspěch `pip check` nepotvrzuje úplnost TensorFlow: pip jej neeviduje,
  přestože jeho neúplná složka existuje. DeepFace není dostupný ani pro import.
  Windows mají `LongPathsEnabled=0`; souvislost s dřívějším selháním instalace
  je možná, ale bez původního chybového výpisu nepotvrzená.
  Soubor `edge/demo/demo_v000/visionDemo_V000.py` je prázdný.
  Při této kontrole nebyly balíčky ani nastavení Windows měněné.
- Dne 2026-09-28 byly zkontrolovány lokální Python 3.12.3 virtualenv:
  backend má 27 balíčků dle requirements, EDGE 63; verze odpovídají příslušným
  requirements.txt, navíc je pouze pip. Obě prostředí prošla `pip check`.
- Import FastAPI v backendu a OpenCV v EDGE prošel. DeepFace a TensorFlow
  nejsou nainstalované; úplná vision funkčnost tím nebyla ověřena.
- Lokální prostředí jsou izolovaná (`include-system-site-packages = false`).
  Jejich prompt je `vision-backend` a `vision-edge`; cesty `.venv` zůstaly stejné.
  Aktivace v PowerShellu a výběr správného pip byly ověřeny.
- Syntaxe obou samostatných compose.yaml byla ověřena YAML parserem.
- Lint frontendu prošel.
- Docker při přípravě nebyl dostupný v terminálu.
- Při kontrole 2026-09-28 nebyl příkaz Docker dostupný ani Docker Desktop
  ve standardním umístění. Konfigurace pro samostatné spuštění frontendu
  již existuje; README popisuje `docker compose up` v jednotlivých složkách
  a vysvětlení image, kontejneru, připojených souborů, sítě a proměnných.
- Původně neověřený Docker build, Compose a běh kontejnerů byly následně
  ověřené; aktuální výsledky jsou na začátku této sekce.
- Dostupnost a kompatibilita připnutých Python balíčků pro Linux
  nebyly ověřené.
- Git je inicializovaný; při kontrole před prvním commitem index neobsahoval soubory.
- Kořenový .gitignore pokrývá virtualenv, Python a frontend cache/build výstupy,
  tajemství, lokální databáze, logy a EDGE média včetně velkých přípon.
- Datové složky edge/recordings, targets, demo, output a storage ignorují obsah
  s výjimkou .gitkeep. Také skripty v edge/demo jsou nyní ignorované dle zadání.
- Výjimka pro .env.example zůstává pro šablony bez skutečných tajemství.
- Sdílená .vscode konfigurace se v kořenovém .gitignore plošně neignoruje;
  při kontrole nebyla nalezena. Existující frontend/.gitignore zůstal zachovaný.

## Repozitáře k prostudování a inspiraci pro komerční software

Zapsáno 2026-11-15 na zadání uživatele. Chceme prostudovat následující
repozitáře a hledat v nich postupy použitelné pro náš vlastní komerční software
pro zpracování kamerového obrazu, tracking a rozpoznávání osob s automatickým
zakládáním nových návštěvníků. Jde o seznam pro budoucí rešerši a inspiraci;
zápis neznamená provedenou analýzu, výběr knihovny ani zadání k implementaci.

1. [UniFace — yakhyo/uniface](https://github.com/yakhyo/uniface)
2. [InsightFace — deepinsight/insightface](https://github.com/deepinsight/insightface)
3. [CompreFace — exadel-inc/CompreFace](https://github.com/exadel-inc/CompreFace)
4. [Frigate — blakeblackshear/frigate](https://github.com/blakeblackshear/frigate)
5. [Viseron — roflcoopter/viseron](https://github.com/roflcoopter/viseron)
6. [DeepFace — serengil/deepface](https://github.com/serengil/deepface)
7. [facenet-pytorch — timesler/facenet-pytorch](https://github.com/timesler/facenet-pytorch)
8. [AdaFace — mk-minchul/AdaFace](https://github.com/mk-minchul/AdaFace)
9. [MagFace — IrvingMeng/MagFace](https://github.com/IrvingMeng/MagFace)
10. [QMagFace — pterhoer/QMagFace](https://github.com/pterhoer/QMagFace)

Při pozdějším prostudování se zaměřit na:
- stabilitu identity při změně světla, výrazu, účesu a úhlu; zarovnání obličeje,
  kontrolu zakrytí a kvality a zabránění duplicitním profilům;
- tracking, výběr užitečných vzorků a rozhodování mezi známou, nejistou a novou osobou;
- zpracování více kamer, úsporný webový náhled a uchování kvalitních původních výřezů;
- nároky na CPU/RAM, použitelnost na notebooku s 8 GB RAM a Raspberry Pi 5,
  údržbu projektu a možnosti začlenění do stávajících hranic EDGE/backend/frontend.

Požadavkem zůstává bezplatné open-source řešení použitelné i komerčně.
Před převzetím konkrétní části samostatně ověřit licenci kódu, předtrénovaných
modelů/vah a dalších přebíraných součástí; veřejný GitHub repozitář sám o sobě
nepotvrzuje možnost bezplatného komerčního využití. Nepřebírat celé systémy
ani neměnit současnou architekturu bez konkrétního navazujícího zadání.
Při tomto zápisu nebyly repozitáře analyzované, aplikace měněné ani testy spuštěné.

## Nejbližší funkční milník
Fyzicky ověřit implementovanou lokální RTSP pipeline v `edge/main.py`:
- vznik profilu, opakované rozpoznání i po restartu,
- postupné zlepšování vzorků a jejich počet v JSON i na disku,
- vhodnost prahů kvality/matchingu a odezvu na skutečné kameře.

Jednoduchý IoU tracking je implementovaný, fyzické ověření jeho omezení zůstává
součástí milníku. MP4 adaptér čeká na další zadání. Lokální hledání cíle
z fotografie je zapojené v náhledu od 2026-11-27; přesnost na skutečné
fotografii a centrální správa cílů/notifikací zůstávají k ověření/doplnění.
USB příjem a přehled kamer byly doplněné 2026-11-17.

## Priority a pozdější rozsah

### P0 — funkční jádro, postupně po nejbližším milníku
- MP4, USB a RTSP vstupy se společnou pipeline; detekce, tracking,
  výběr vzorků, embeddingy, rozpoznávání a anonymní profily.
- Centrální osoby, vzorky, návštěvy, cíle a upozornění.
- Backend s PostgreSQL, React dashboard a správa kamer a EDGE zařízení.
- Registrace edge zařízení, heartbeat, kamery a fronta povolených příkazů.
- Lokální matching, offline fronta a inkrementální synchronizace.
- Globálně jedinečné identity a případná centrální kontrola nových osob.
- Živé USB/RTSP vstupy a úsporný webový náhled.
- LAN a hotspot režim; ruční RTSP konfigurace je pro MVP přijatelná.
- CAMERA_STOP pro MVP zastavuje čtení streamu, nevypíná fyzickou kameru.
- Historický skutečný čas lze určit jen při známém začátku záznamu.

### Budoucí / volitelná analytika — dosud neimplementováno

P1 (až po funkčním jádru):
- Časové osy osob napříč kamerami a EDGE, první/poslední pozorování,
  počet návštěv, často pozorované lokace a součet pozorovaného času.
- Rozšířená metadata kamery a návrh lokace podle scény.
- Centrální analytika společných výskytů a globální síť všech profilů,
  nikoli pouze ruční porovnání jedné dvojice.

P2:
- Vizualizace grafu, historie vzhledu a oblečení, přibližná kalibrovaná výška
  a pokročilejší analytika napříč kamerami.

Experimenty pouze při výrazné časové rezervě:
- Odhad hmotnosti (nízká spolehlivost, bez důležité navazující logiky),
  klasifikace viditelného výrazu a pokročilá analýza vzhledu těla.

### Návrh lokace kamery podle scény
- U nové kamery nebo nepotvrzené lokace může EDGE vybrat několik stabilních
  snímků, pokud možno bez lidí. Budoucí externí vision API může navrhnout
  např. chodbu či kuchyňku; backend uloží návrh a uživatel jej potvrdí/přejmenuje.
- Koncept location_source rozlišuje ai_suggested a user_confirmed.
  Poskytovatel API ani konkrétní model nejsou vybrané.
- Nevolat API pro každou osobu ani při každém reconnectu. Události využívají
  existující metadata kamery. Případná detekce změny scény nebo ruční akce
  „kamera přesunuta“ je budoucí možnost s dosud neurčenou metodou.

### Globální síť společných výskytů
- Osoba je uzel; spojení vyjadřuje naměřený společný výskyt. Backend může
  počítat počty společných pozorování/návštěv, časové překryvy, různé dny,
  kamery a lokace, první/poslední společný výskyt, aktuálnost, průměrnou délku
  překryvu a četnost relativně k individuálním návštěvám.
- Association/Co-occurrence Score má mít zdokumentovanou formuli; zatím není
  navržená. Hodnota 84/100 není 84% pravděpodobnost, že se lidé znají.
- Výsledky neprokazují přátelství, rodinný, partnerský, pracovní ani kriminální
  vztah. Délka pozorování neprokazuje pobyt mimo záběr ani přesnou trasu.

### Vzorky, vzhled a podmínky měření
- Preferovat přibližně 2–5 užitečných vzorků obličeje při průchodu,
  případně vybrané snímky těla; neuchovávat každý snímek ani neomezenou historii.
- Oblečení je proměnlivé metadata události, filtr či pomůcka krátkodobého
  trackingu. Vzhled těla může podpořit re-identifikaci, nikoli automaticky
  přebít spolehlivou identitu obličeje.
- Výška vyžaduje kalibraci scény/kamery a referenční geometrii;
  samotná výška postavy v pixelech nestačí. Hmotnost z RGB není přesné měření.
- Klasifikace viditelného výrazu (např. úsměv) není psychologické posouzení
  ani určení emocí, nebezpečnosti, lhaní, úmyslu či duševní poruchy.
- Očekávaná vzdálenost osob od kamery je přibližně 3–4 metry.
  Kvalitu je nutné ověřit na skutečné kameře, objektivu, rozlišení,
  umístění, osvětlení a úhlech; žádná přesnost zatím není změřená.

Konkrétní tabulky, endpointy, AI integrace a analytické algoritmy vzniknou
teprve na explicitní zadání. Pro každou funkci nejdřív zkontrolovat existující
kód a tento dokument, vysvětlit minimální změnu a nepřidávat nesouvisející funkce.
