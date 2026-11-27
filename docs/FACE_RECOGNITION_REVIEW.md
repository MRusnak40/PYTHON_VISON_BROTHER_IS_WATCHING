# Rozpoznávání pohledu shora — kontrola 2026-11-17

Rešerše se týká detekce, předzpracování a výběru vzorků. Nepřebírali jsme celý
systém ani nestahovali nové rozpoznávací modely. Automatické zakládání návštěvníků
zůstává zachované. Níže jsou postupy ověřené v primárních zdrojích, nikoli příslib
stejné přesnosti našeho EDGE.

| Projekt / primární zdroj | Relevantní postup a závěr pro EDGE |
| --- | --- |
| [UniFace — BaseRecognizer](https://github.com/yakhyo/uniface/blob/main/uniface/recognition/base.py) | Před embeddingem zarovnává tvář pomocí landmarků. Samotný seznam bodů není identita. |
| [InsightFace — face_align.py](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/utils/face_align.py) | Pět bodů a podobnostní transformace sjednocují natočení, posun a měřítko; neobnovují skrytou stranu tváře. |
| [DeepFace — detection.py](https://github.com/serengil/deepface/blob/master/deepface/modules/detection.py) | Zarovnání je součást detekce. Při `detector_backend="skip"` je nutné dodat již předzpracovaný výřez; pouhé `align=True` vlastní detekci nenahradí. |
| [CompreFace — pluginy](https://github.com/exadel-inc/CompreFace/blob/master/docs/Face-services-and-plugins.md) | Odděluje embedding, pět landmarků a odhad pitch/yaw/roll. Geometrie pomáhá popsat pohled, není samostatným důkazem identity. |
| [Frigate — face recognition](https://docs.frigate.video/configuration/face_recognition/) | Zarovnání před rozpoznáním, potvrzení z více snímků a postupné doplňování kvalitních, různorodých pohledů. Doporučuje čitelný frontální základ a až potom rozšiřovat úhly; kvalita a rozmanitost mají přednost před velkým počtem podobných fotek. |
| [Viseron — face_recognition](https://github.com/roflcoopter/viseron/blob/dev/viseron/domains/face_recognition/__init__.py) | Odděluje rozpoznávací backend od práce s kamerou a ukládání vybraných známých/neznámých obličejů. |
| [facenet-pytorch — MTCNN](https://github.com/timesler/facenet-pytorch/blob/master/models/mtcnn.py) | Rozlišuje detekci malého obličeje od velikosti vstupu embeddingového modelu; zvětšení malého výřezu nevytvoří chybějící detaily. |
| [AdaFace](https://github.com/mk-minchul/AdaFace) | Rozpoznávací model trénuje s ohledem na kvalitu. Pro inference vyžaduje zarovnané vstupy. Nejde o pravidlo pro ruční měření čela nebo obočí. |
| [MagFace](https://github.com/IrvingMeng/MagFace) | U svého modelu používá velikost vektoru také jako ukazatel kvality. Toto pravidlo nelze bez ověření převzít pro náš Facenet512. |
| [QMagFace](https://github.com/pterhoer/QMagFace) | Přizpůsobuje porovnání kvalitě konkrétního modelu, řeší variabilitu úhlů a světla. Repo uvádí CC BY-NC 4.0; jeho kód do tohoto projektu nepřebíráme. |

Licence konkrétních vah je samostatná otázka. Například
[přehled licencí UniFace](https://github.com/yakhyo/uniface/blob/main/docs/license-attribution.md)
výslovně odděluje licenci knihovny a vah a uvádí nekomerční omezení některých
modelů InsightFace. Rešerše není úplný právní audit modelů a trénovacích dat.

## Skutečná příčina v této aplikaci

Na snímku z fyzické webkamery v 1280×720 byla detekovaná tvář přibližně
154×210 px. Původní kontrola expozice středu celého výřezu ji odmítla, přestože
okolí očí, nosu a úst mělo zachované informace. Při kontrole jednotlivých oblastí
byl podíl světlých pixelů nejvýše přibližně 13 %, tedy pod stejným limitem 20 %.
Po zarovnání prošla také kontrola viditelnosti; nejhorší oblast měla 0,932.

Na tomto konkrétním snímku nový postup vrátil použitelnou kvalitu přibližně 0,66,
pohled `above` a jednoznačnou galerijní shodu se vzdáleností přibližně 0,240
při zachovaném prahu 0,30 a odstupu konkurenta 0,05. Jde o kontrolu jednoho
skutečného snímku, nikoli měření celkové přesnosti či pravděpodobnosti identity.

Následně skutečný worker fyzické webkamery potvrdil existující `person-0003`
a uložil nový původní výřez s `view="above"`, `role="above"` a značkou zarovnání.
Existence JPEG i metadata v místním JSON byly zkontrolované. Rozdílné staré
duplicitní profily se automaticky neslučovaly.

## Provedená změna

- Před embeddingem i maskou viditelnosti se používá vlastní 2D zarovnání podle
  očí, nosu a koutků úst, bez protažení tváře a bez doplňování neviditelných částí.
- Expozice se kontroluje u těchto částí; světlé čelo/pozadí samo tvář nevyřadí.
  Prahy velikosti, ostrosti, matchingu a kontroly zakrytí nebyly snížené.
- `above` má vyhrazenou roli ve vybraných původních JPEG výřezech. Je to
  heuristika poměrů pěti bodů, nikoli kalibrované měření polohy kamery či úhlu.
- Zachovává se Facenet512/base a staré uložené vektory. Nové vzorky nesou
  `embedding_preprocessing="five_point_similarity_v1"` a relativní landmarky.
  Reprezentace pocházejí ze stejného modelu; staré vzorky nebyly hromadně přepočtené.
- Nový návštěvník dál vyžaduje pět konzistentních kvalitních pozorování během
  alespoň dvou sekund. Čitelný pohled shora je nově přípustný vedle frontálního.
  Vzorek známé osoby se smí přidat jen při shodě s jejími existujícími embeddingy.

Těžké zakrytí, extrémní náklon, rozmazání a zcela přepálené detaily zůstávají
omezením. Rozšířená sada lidí/úhlů ani Raspberry Pi nebyly vyhodnocené.

## Navazující změna: pohyb, 20 snímků a ramena

Výše uvedených pět JPEG / dvě sekundy je historický stav před touto změnou.
Nově se uchovává nejvýše 20 bezztrátových PNG vzorků, pět na hlavní pohled;
při současně viditelných ramenou také původní portrét. Původní pixely se archivují
odděleně od JPEG náhledu 480 px / nejvýše 5 snímků za sekundu / kvalita 45.
Zdrojový stream musí sám obsahovat potřebné detaily. Lepší expozice, kratší
expoziční čas a dostatečně velká tvář mají přednost před softwarovým doostřením.

[Frigate](https://docs.frigate.video/configuration/face_recognition/) doporučuje
kvalitní rozmanitou galerii, zarovnání a opakované pokusy. Jeho postup není
licencí ke všem uvedeným modelům ani zárukou přesnosti na této sestavě.
[AdaFace](https://github.com/mk-minchul/AdaFace) řeší proměnlivou kvalitu učením
reprezentace; nepřevzali jsme jeho váhy a nemícháme jiné embeddingy do galerie.
Prakticky se nyní vybírá nejlepší reálný snímek konzistentní série. Pro rychlejší
pokus o založení stačí tři kvalitní pozorování za nejméně 0,6 s, stále kvalita
0,80 a stejné přísné identitní prahy. Je to kompromis s menším množstvím důkazů,
nikoli příslib rozpoznání každého procházejícího člověka. Limit 20 se může naplnit
až při více návštěvách/úhlech. Změny úst a světla podporují rozmanitost,
nejsou samostatným důkazem identity ani měřením vnitřního psychického stavu.

Pro postavu byly vybrané konkrétní modely
[OpenCV Zoo person detection](https://github.com/opencv/opencv_zoo/tree/main/models/person_detection_mediapipe)
a [pose estimation](https://github.com/opencv/opencv_zoo/tree/main/models/pose_estimation_mediapipe).
Oba adresáře výslovně udělují Apache-2.0 všem souborům včetně vah.
Používají existující OpenCV DNN, přidávají přibližně 18 MB modelů.
Póza poskytne nos a ramena; krk je popsaný odhad mezi hlavou a středem ramen.
Prostorová návaznost těla uchová pouze dočasnou stopu již potvrzené tváře.
Nejde o model reidentifikace těla a ramena ani barva vlasů nepotvrzují osobu.
Samostatná segmentace vlasů / klasifikace výrazů se nezavádí; hlavní identifikátor
je stávající embedding celé zarovnané tváře. Přidání pravidel pro šířku čela či
obočí samo nezaručí vyšší přesnost a vyžadovalo by samostatnou kalibraci.

### Proč se nepoužívá generativní oprava tváře přes API

[GFPGAN](https://github.com/TencentARC/GFPGAN#european_castle-model-zoo) výslovně
upozorňuje, že některé varianty mohou změnit identitu. Vymyšlené detaily oka či
obočí by mohly změnit embedding. [CodeFormer](https://github.com/sczhou/CodeFormer/blob/master/LICENSE)
navíc omezuje běžné oprávnění na nekomerční použití. Ani jedno se neintegruje.
Žádné fotografie se touto změnou neposílají mimo zařízení a externí API není
pro běh potřeba. Obnovu detailů ani syntézu pohledů nelze vydávat za originální
kamerový důkaz. Rozmazaný záběr se nyní odmítá a čeká se na kvalitnější skutečný.

### Orientační pracnost dalšího dotažení

Jde o inženýrský odhad, nikoli změřený výkon nebo harmonogram:

| Rozsah | Odhad soustředěné práce |
| --- | --- |
| Galerie/PNG/oddělený JPEG adaptér | 0,5–1 den oproti jednoduchému ukládání |
| Postava, póza, vazba na tvář a portrét | 1–3 dny navíc včetně ladění modelů |
| Spolehlivé průchody na konkrétních kamerách | 2–5 dnů navíc na záznamy, kalibraci a vyhodnocení chyb |
| Samostatné rozpoznávání bez viditelné tváře podle těla | Další samostatná fáze; zde neimplementováno |

Celý robustní průchodový režim s tělesnou stopou je zhruba 2–3× složitější než
jednoduchá frontální face-only ukázka. Výpočetní zpomalení se musí změřit zvlášť;
nelze z této pracnosti odvodit FPS. Aktuální implementace připravuje tyto části,
nepředstavuje validaci pro libovolné osvětlení, úhel, skupinu lidí či Raspberry Pi.

## Mizení detekce při pohybu — 2026-11-26

Aktuálně pročtené primární zdroje z uloženého seznamu:

| Projekt a konkrétní zdroj | Relevantní postup a jeho hranice |
| --- | --- |
| [Frigate: Norfair tracker](https://github.com/blakeblackshear/frigate/blob/dev/frigate/track/norfair_tracker.py) | Kalmanova predikce, přiřazování podle relativního posunu a změny velikosti, zachování chybějících tracků. Toto je prostorový tracking, nikoli potvrzení biometrické identity. |
| [Viseron: object detector](https://github.com/roflcoopter/viseron/blob/dev/viseron/domains/object_detector/__init__.py) | Výsledek je spojený se zdrojovým snímkem a jeho časem; příliš staré vstupy se zahazují. Nejde o záruku rozpoznání pohybující se tváře. |
| [DeepFace: streaming](https://github.com/serengil/deepface/blob/master/deepface/modules/streaming.py) | Rozpoznání spouští po sérii snímků a používá zmrazení náhledu. Tento demonstrační režim nenahrazuje průběžný tracking pro více kamer. |

V našem kódu se opravily konkrétní chyby: stará oblast postavy už neomezuje
hledání tváře v novém snímku; při čerstvé celkové detekci se přeskočí regiony,
v nichž už tvář byla nalezená. Prázdný region vyvolá celkovou kontrolu i tehdy,
když se v jiném regionu podařilo tvář najít. Jedna nejasnost nesmaže historii
tracku. Krátký rychlý posun bez překryvu může navázat dočasný track podle
omezeného posunu a podobné velikosti, ale vyžaduje znovu potvrdit obličej.
Náhled používá robustní podobnostní transformaci bodů místo pouhého posunu;
měřítko boxu proto reaguje na přiblížení. Nedostatečný nebo nekonzistentní tok
se dál odmítá, aby se rámeček nekreslil podle náhodného pozadí.

Jde o vlastní úpravy stávajícího OpenCV/NumPy kódu; nepřevzal se tracker,
kód ani model z uvedených projektů a nepřidala se závislost. Parametry
prostorové návaznosti jsou heuristiky, nikoli kalibrovaná přesnost.

Jednorázová kontrola ověřila návaznost neprolínajících se boxů, zablokování
nejasného křížení bez smazání historie a celkový scan při staré tělesné oblasti.
Na skutečných uložených výřezech 003/007 vložených do kontrolované scény
zůstal při posunu a zvětšení o 20 % rámeček zachovaný; chyba středu byla
přibližně 0,52/0,28 px. To je ověření řízené transformace, nikoli měření
přesnosti kamery při chůzi. Nové testovací soubory ani testovací sada nevznikly.
Živá kamera, skutečný průchod více lidí a dopad na FPS nebyly tímto ověřené.

## Světlo, nejistá identita a proměnlivá kvalita — hlubší rešerše 2026-11-26

### Závěr pro tuto sestavu

Nejlepší další postup je kombinace lepšího vstupního světla, rozdělení pravidel
pro pokus rozpoznat známého člověka a pro učení/založení profilu, a časově
omezeného skládání důkazů v jednoznačném tracku. Změna modelu není první krok.
Níže je doporučení podložené zdroji a čtením aktuálního kódu, nikoli provedená
implementace nebo změřené zlepšení kamery. Rešerše neinstalovala komponenty,
nestahovala váhy, nespouštěla kamery ani testovací sadu a neměnila galerii.

### Co skutečně ukazuje dodaný snímek a kód

- Na USB je červený popisek `nizka kvalita (0.55)`, na RTSP potvrzený profil.
  Jasné pozadí a tmavší, barevně odlišná tvář jsou viditelné. Vliv automatické
  expozice a monitoru je pravděpodobný, ale konkrétní čas závěrky, zesílení,
  vyvážení bílé ani podíl rozmazání ze screenshotu nezměříme.
- `vision/quality.py:evaluate_face()` počítá skóre jako 35 % velikosti,
  50 % rozptylu Laplaciánu a 15 % skóre detektoru. Není to jas ani
  pravděpodobnost identity. `pipeline.py:_resolve()` před embeddingem vyžaduje
  `identity_quality=0.65`; při 0,55 se galerie vůbec neporovnává. Změna
  `match_distance` proto tuto konkrétní větev nevyřeší.
- Ilustrace podle skutečné formule, nikoli měření screenshotu: tvář s kratší
  stranou 150 px, ostrostí 130 a detekčním skóre 0,99 dostane 0,5454.
  Samostatnou bránu ostrosti 60 splní, ale do identifikace se nedostane.
- Jas a podíl velmi tmavých/přepálených pixelů se kontrolují ještě zvlášť;
  `feature_exposure()` posuzuje okolí očí, nosu a úst. Současný jediný popisek
  neukazuje příspěvky skóre ani potřebnou nápravu. Samotné zesvětlení výstupu
  není ověřená oprava: v neklipovaném obrazu násobení intenzity faktorem a
  násobí rozptyl Laplaciánu faktorem a², aniž by vznikly nové detaily.
- Každý odmítnutý snímek v `_resolve()` volá `_clear_pending()` a zruší i
  rozpracované potvrzení známé osoby. Střídání dobrého a horšího snímku proto
  může zabránit dvěma požadovaným shodám, přestože prostorový track pokračuje.
- Čtecí kontrola uložených dat: 003 má 20 vzorků, z toho 14 USB s mediánem
  šířky 155 px; 007 má 15 RTSP vzorků s mediánem šířky 329 px. Skóre uložených
  vzorků jsou výběrově vyšší, protože odmítnuté snímky se neukládají. Tato
  galerie tedy nedokazuje, jaké parametry měl právě odmítnutý USB snímek.
- Uživatelem označená duplicita 003/007 stále existuje. Může způsobit
  nejednoznačný rozdíl mezi dvěma kandidáty při jiných záběrech; konkrétní
  popisek 0,55 ale vzniká ještě před tímto rozhodnutím.

### GitHub: co je přenositelné a co vyžaduje samostatné ověření

Rozsah čtení byl různý: u Frigate, DeepFace a UniFace konkrétní zdrojové
funkce; u ostatních především oficiální README, modelové pokyny a publikace.
Nejde o audit celých čtrnácti repozitářů ani jejich benchmark na našem PC.

| Projekt / přesný zdroj | Zjištěný postup | Důsledek pro EDGE |
| --- | --- | --- |
| [Frigate: běžící rozpoznávání](https://github.com/blakeblackshear/frigate/blob/dev/frigate/data_processing/real_time/face.py) | Vede historii výsledků pro sledovaný objekt, ukládá skóre a plochu tváře a používá vážené rozhodnutí. | Z jednoho horšího snímku nemusí vzniknout nová identita ani ztráta všech předchozích důkazů. Převzít princip omezené historie, nikoli jejich skóre nebo jeho prahy. |
| [Frigate: recognizer.py](https://github.com/blakeblackshear/frigate/blob/dev/frigate/data_processing/common/face/recognizer.py) | Zarovnání pěti body, postih rozmazání, robustní reprezentant galerie s odmítnutím odlehlých embeddingů. | Kvalitu použít i jako váhu. Jejich meze Laplaciánu nekopírovat: obraz a měřítko výpočtu se liší. Jeden odlehlý vzorek nemá sám rozhodovat identitu. |
| [Double Take](https://github.com/jakowenko/double-take/blob/master/README.md#frigate) | Opakuje pokusy nad aktuálními snímky do úspěchu nebo vyčerpání limitu; dovoluje nastavení pokusů a velikosti pro jednotlivé kamery. | Omezené opakování a diagnostika po kamerách jsou užitečné. Není nutné přidávat jejich Docker, MQTT ani externí rozpoznávací služby. |
| [CompreFace](https://github.com/exadel-inc/CompreFace/blob/master/docs/Face-services-and-plugins.md) | Rozlišuje detekci tváře, rozpoznání, ověření a doplňky pro landmarky/pózu. | Oddělit selhání detekce, kvality a identity. Póza ani detekční skóre nejsou důkaz totožnosti a další služba sama světlo neopraví. |
| [DeepFace: preprocessing.py](https://github.com/serengil/deepface/blob/master/deepface/modules/preprocessing.py) | Má různé normalizace vstupu: base, Facenet, Facenet2018, ArcFace a další. | `base` v našem kódu nedělá samostatné vyrovnání osvětlení. Přepnutí normalizace mění vstup modelu; galerie se stejným modelem a jiným předzpracováním není automaticky kompatibilní. |
| [facenet-pytorch: mtcnn.py](https://github.com/timesler/facenet-pytorch/blob/master/models/mtcnn.py) | Odděluje výřez/detekci od standardizace vstupu; obsahuje pevnou standardizaci a prewhitening. | Normalizaci volit pro konkrétní váhy, nepřenášet recept mezi různými konverzemi FaceNetu. Zvětšení výřezu není zvýšení skutečného rozlišení tváře. |
| [UniFace: BaseRecognizer](https://github.com/yakhyo/uniface/blob/main/uniface/recognition/base.py) | Konfigurace velikosti, střední hodnoty, směrodatné odchylky a pořadí RGB/BGR patří ke konkrétnímu recognizeru. | Při porovnávání modelů zachovat jejich vstupní kontrakt; obecné „normalizuj obraz“ nestačí. |
| [AdaFace](https://github.com/mk-minchul/AdaFace) | Učí reprezentaci se zohledněním kvality, vyhodnocuje i degradované tváře. U vlastních vah výslovně uvádí BGR vstup. | Rozumný kandidát pro samostatné porovnání odolnosti. Není to filtr před naším stávajícím Facenet512; změnil by se embeddingový prostor. |
| [CVLFace](https://github.com/mk-minchul/CVLface) | Novější oficiální výzkumný toolkit autorů AdaFace, zahrnuje AdaFace a zarovnání pomocí KP-RPE. | Případnou další evaluaci plánovat i zde, neomezit se na starý instalační návod AdaFace. Trénovací infrastrukturu nyní nepřebírat. |
| [CAFace](https://github.com/mk-minchul/caface) | Učí agregaci sady různě kvalitních tváří z videa; uvolněná varianta používá AdaFace a WebFace4M. | Důkaz, že práce s více snímky je samostatný problém. Pro naše jádro nejprve jednodušší omezené hlasování; netvrdit, že obyčejné průměrování je ekvivalent CAFace. |
| [MagFace](https://github.com/IrvingMeng/MagFace) | U svého trénovaného modelu využívá velikost embeddingu jako informaci o kvalitě. | Toto pravidlo není zdůvodněné pro naše Facenet512 embeddingy; nelze jen přidat práh na jejich normu. |
| [CR-FIQA](https://github.com/fdbtrs/CR-FIQA) | Odhaduje užitečnost snímku pro rozpoznávání pomocí naučené klasifikovatelnosti; má vlastní váhy a požadavky na zarovnání. | Lepší koncept než jediný ruční ukazatel ostrosti, ale přidává model a další licenční/provozní kontrolu. Není to nutný první zásah. |
| [OFIQ](https://github.com/BSI-OFIQ/OFIQ-Project) | Samostatná knihovna pro více aspektů kvality, referenční implementace ISO/IEC 29794-5. | Náš zapojený FaceExtraction řeší lokální kontrolu zakrytí. Neznamená to, že naše ruční skóre 0–1 je plné nebo kalibrované OFIQ. |
| [FaceBrightness](https://github.com/HaiyuWu/FaceBrightness) | Zkoumá jas a množství informace ve tváři, obsahuje brightness-information metric. | Měřit tvář, nikoli průměr celého pokoje. Nejde o hotový filtr, který by rekonstruoval přepálenou nebo chybějící informaci. |
| [InsightFace: licence a modely](https://github.com/deepinsight/insightface#license) | Silný ekosystém rozpoznávání, ale kód a distribuované předtrénované modely mají odlišné podmínky. | Běžné modelové balíky nelze automaticky převzít jako schválenou bezplatnou komerční náhradu. Samotný populární název ArcFace neřeší původ vah. |

Frigate [doporučuje](https://docs.frigate.video/configuration/face_recognition/)
čitelný frontální základ galerie a postupné přidávání odlišného světla a úhlů;
podexponované, přepálené a neostré fotografie odmítá. Důležitá výhrada:
„training“ v uživatelských diskusích nelze automaticky chápat jako nové
trénování neuronové sítě. V prohlédnutém `recognizer.py` se z dostupných
embeddingů staví reprezentant osoby. U našeho programu jsou váhy rovněž
pevné. Přidání podobných fotek tedy přímo nepřeučuje FaceNet; problémem je
pokrytí podmínek, vliv chybných vzorků a konkrétní způsob porovnávání galerie.

### Reddit: skutečné zkušenosti a jejich omezení

Diskuse jsou výpovědi jednotlivých uživatelů, ne kontrolované benchmarky.
Technická doporučení výše stojí na původním kódu a dokumentaci, nikoli jen
na počtu souhlasných komentářů. Absolutní data níže pocházejí z indexovaných
výsledků; relativní stáří zobrazené Redditem se mezi načteními lišilo.

| Diskuse | Co uživatelé uvedli | Jak s tím naložit |
| --- | --- | --- |
| [Production Quality Facial Recognition? — leden 2025](https://www.reddit.com/r/homeassistant/comments/1hwo3s4/) | Jeden uživatel popisuje jako hlavní překážku konzistentní expozici tváře, přestože má funkční rozpoznávací software. | Shoda se současným podezřením na vstupní podmínky, nikoli důkaz chyby nebo dostatečnosti našeho modelu. |
| [Best resolution for face recognition — leden 2026](https://www.reddit.com/r/frigate_nvr/comments/1qo914w/best_resolution_for_face_recognition/) | Různé sestavy fungují s různým rozlišením; část lidí používá EXT stream, jiní 1080/1440p. | Neexistuje doložený univerzální příkaz „nastav 720p“. Rozhoduje velikost tváře v konkrétním obrazu a skutečný výkon sestavy. |
| [Struggling to create a mid stream — duben 2026](https://www.reddit.com/r/frigate_nvr/comments/1sfnf62/struggling_to_create_a_mid_stream_to_improve/) | Uživatel s pohybujícími se lidmi uvádí přínos krátké závěrky a vhodného umístění; ve vlákně se zkoušejí kvalitnější streamy. | Jeho 1/2000 s není doporučení pro tento tmavý pokoj. Zmínka o úspěchu neobsahuje společnou metodiku ani chyby na různých osobách. |
| [Question and suggestion face and object training — prosinec 2025](https://www.reddit.com/r/frigate_nvr/comments/1prlv2d/question_and_suggestion_face_and_object_training/) | Přispěvatel uvádí dlouhodobý provoz asi se 40 fotkami a zdůrazňuje rozmanitost před velkými dávkami stejných snímků. | Osobní výsledek není zaručená přesnost. Jeho vysvětlení přeučení sítě nelze bez kontroly kódu přenést na naši neměnnou embeddingovou síť. |

### Co udělat se světlem v tomto pokoji

1. První levný pokus: měkké stálé světlo přibližně z prostoru za webkamerou
   směrem na tvář, ne do objektivu. Silné světlo za hlavou nebo velkou světlou
   část pozadí omezit změnou směru kamery či sezení. Samotný monitor nemusí
   poskytovat stabilní intenzitu a barvu. To je doporučení podle scény, nikoli
   změřený výsledek na uživatelově světle.
2. Expozici ladit při pohybu. Delší expozice přidá světlo, ale také pohybové
   rozmazání; větší zesílení přidá šum. Vyzkoušet podporované nastavení ovladače
   USB a ověřit skutečnou frekvenci snímků. Konkrétní ovládací rozsah Lorgar
   ani manuální závěrka Tapo nebyly při této rešerši ověřené. Tyto kompromisy
   dokumentuje [Axis](https://help.axis.com/en-us/axis-q1647).
3. WDR/BLC může pomoci s protisvětlem pouze tam, kde jej zařízení nabízí.
   Víceexpoziční WDR může přidat pohybové či blikající artefakty; zapnutí proto
   porovnat na skutečném průchodu, nepovažovat za univerzální opravu.
   [Technický rozbor WDR od Axis](https://whitepapers.axis.com/en-us/wide-dynamic-range).
4. Při pruzích či kolísání pod umělým světlem ověřit frekvenci. Pro českou
   síť začít 50 Hz, pokud je tato volba dostupná. [TP-Link pro Tapo](https://www.tp-link.com/us/support/faq/4748/)
   uvádí cestu kamera → nastavení → pokročilé nastavení → Powerline Frequency.
   Článek zahrnuje C220, konkrétní nabídka ale závisí na hardwaru a firmwaru.
   Toto není automatická oprava nerovnoměrného světla ani rozmazání.

### Softwarové varianty v doporučeném pořadí

1. **Přesná diagnostika odmítnutí po kamerách.** Rozlišit malé rozměry,
   rozmazání, podexpozici/přepal okolí bodů, neověřené body, zakrytí, slabou
   shodu a dva podobné kandidáty. U ručního skóre zobrazit rozhodující složku,
   nikoli jen číslo. Z dodaného snímku ještě nelze správně vybrat nový práh.
2. **Oddělit identifikaci od učení.** Zachovat přísnou bránu pro nový profil
   a nové galerijní vzorky. Pro pokus porovnat známou osobu kalibrovat vlastní
   pravidlo užitečnosti; některé nižší skóre může být použitelné, ale až po
   ověření na různých lidech. Neodstraňovat kontroly zakrytí a expozice ani
   nezvyšovat automaticky přípustnou embeddingovou vzdálenost.
3. **Omezená historie shod.** V nepřerušeném jednoznačném tracku zkusit
   krátké okno kvalitních pokusů místo resetu kvůli každému horšímu snímku.
   Stále vyžadovat více shod stejného ID, jasný odstup od konkurenta a limit
   stáří. Geometrická nejasnost, výpadek nebo návaznost jen přes tělo nadále
   vyžadují nové ověření. Neudržovat zelené „potvrzeno“ neomezeně ze staré fotky.
4. **Rozmanitá galerie se správnými štítky.** Základní frontální vzorky z obou
   kamer a několika běžných světelných podmínek, bez plošného ukládání všech
   snímků. Před měřením nejednoznačnosti vyřešit uživatelem označenou duplicitu
   003/007 se zálohou. Rešerše ji nesloučila.
5. **CLAHE/gamma jen jako samostatně vyhodnocená varianta.** [OpenCV](https://github.com/opencv/opencv/blob/4.x/doc/py_tutorials/py_histograms/py_histogram_equalization/py_histogram_equalization.markdown)
   popisuje lokální vyrovnání kontrastu a omezení zesílení šumu. Lepší vzhled
   pro člověka ale nedokazuje menší chybu identifikace. Nehodnotit ostrost po
   umělém doostření; původní pixely zachovat a neposílat změněné embeddingy
   do původní galerie bez verzování a kalibrace. Gamma nedoplní přepálené detaily.
6. **Jiný model až po odděleném srovnání.** AdaFace/CVLFace má relevantní
   výzkumný směr pro nízkou kvalitu; CR-FIQA/OFIQ pro její hodnocení. Nestačí
   výměna jména modelu: nové prostředí embeddingů, zdrojové podmínky vah,
   přepočet galerie a vlastní chybovost musí být známé. Jejich publikované
   benchmarky nejsou očekávaná přesnost na Tapo/Lorgar.

U změny světla i kódu má smysl porovnat stejný čitelně označený průchod v
několika podmínkách: zda se vůbec našla tvář, kolik pokusů zastavila kvalita,
čas do správného potvrzení, záměny různých lidí a počet falešných nových profilů.
Samotný podíl zelených rámečků nebo počet FPS nestačí. Tyto záznamy a měření
se v této dokumentační rešerši neprováděly.

Licenční závěr: nové materiály jsou jen rešeršní odkazy. MIT licence kódu
[AdaFace](https://github.com/mk-minchul/AdaFace/blob/master/LICENSE) či
[CVLFace](https://github.com/mk-minchul/CVLface/blob/master/LICENSE) nedokládá
automaticky všechny jejich váhy a původ dat. [OFIQ LICENSE.md](https://github.com/BSI-OFIQ/OFIQ-Project/blob/main/LICENSE.md)
odděluje modelové soubory a závislosti od licence vlastního kódu. Konkrétní
váhy těchto kandidátů nebyly schválené jako komerční součást projektu.

## Provedené navazující změny — 2026-11-26

Na následující výslovné zadání uživatele se doporučení částečně implementovala:
vážená historie 2 s / nejvýše 10 pokusů, oddělené prahy pokusu o rozpoznání,
učení a nové osoby, zachování různých skupin světla v galerii, přesnější
diagnostika a povinné obnovení staré identity. Podrobné chování a meze jsou
v `EDGE_CODE_GUIDE.md` a `PROJECT_STATE.md`; historický text rešerše výše
popisuje stav před touto implementací.

Offline rozbor konkrétního ztmaveného výřezu zjistil v okolí oka 26,4 %
tmavých pixelů při stále značném kontrastu 105 (p90–p10). Původní expozice jej
odmítala. Pro rozpoznání se nyní rozlišuje mírná lokální ztráta expozice se
zachovaným kontrastem od převážně zničené oblasti; původní přísná podmínka
učení zůstává. Další bránu, viditelnost obličeje, tento snímek původně nesplnil
se skóre 0,6529. Jediná omezeně zesvětlená kopie pro opakovanou kontrolu masky
(1,375×) dosáhla 0,9008. Přijaté opakování vyžaduje alespoň 0,85, splnění
kontrol expozice a nižší váhu ve více snímcích; nesmí učit ani zakládat profil.
Jde o vlastní změnu aplikace, nikoli původní OFIQ předzpracování nebo nově
kalibrovanou ISO metriku. Identitní model nadále dostává původní obraz;
vzdálenost tohoto ztmaveného embeddingu ke stávající galerii byla 0,0397.

Na dvou uložených reálných výřezech se simulované zakrytí očí/úst a zcela
černé/bílé snímky stále odmítly. Tyto kontrolované zásahy nedokládají přesnost
na skutečných maskách, protisvětle nebo různých lidech. Nebyly změněné váhy,
normalizace identity ani předzpracování uložených embeddingů, nestahovaly se
komponenty. Pokus o CLAHE/gamma pro samotné identitní embeddingy ani migrace
na jiný model nebyly součástí této změny.

## Výběr záběrů a doporučení pro čistší rozpoznávání — 26. 11. 2026

Na přímé zadání je doplněný vlastní výběr jednoho nejlepšího skutečného záběru
z krátké série před výpočtem embeddingu. Inspirací pro oddělení levného výběru
od drahé reprezentace je primární práce
[Kharchevnikova a Savchenko, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC7959602/).
Práce používá také naučené hodnocení kvality a průměrný descriptor; naše
implementace používá stávající heuristiku a vážená jednotlivá rozhodnutí.
Výsledky publikace nelze přenést na naše kamery. Nebyl převzat kód ani model.

Výchozí výběrové okno je 0,4 s, nejvýše jeden uložený obraz na track a jeden
embedding na uzavření okna. Úplné brány musí splnit aktuální i případný vybraný
starší obličej. Série nespojuje fotografie ani embeddingy do jednoho umělého
obrazu či vektoru. Výpadek, nejasnost a změna návaznosti ruší uložený obraz.
Skóre nyní obsahuje příspěvky velikosti, detailů a detekce. Původní prahy a
výpočet skóre zůstávají; samotná nízká hodnota Laplaciánu už v textu netvrdí
pohybové rozmazání. Podrobnosti a parametry jsou v `EDGE_CODE_GUIDE.md`.

Doporučené pořadí dalšího ladění:

1. **Začít výchozím oknem 0,4 s.** Na cílovém zařízení sledovat dobu do
   správného potvrzení, počet embeddingů, záměny osob a falešné nové profily.
   Pokud čekání zdržuje krátké průchody, srovnat stejný průchod s hodnotou 0.
   Méně embeddingů je očekávání z omezení volání, nikoli naměřený přínos ve FPS.
2. **Rozhodovat podle původního výřezu tváře.** Ostrý screenshot celého okna
   není měření detailů malého výřezu. Sledovat `width/height`, `sharpness`,
   `contrast`, `face_brightness`, `score_components` a konkrétní důvod odmítnutí.
   Bez těchto dat nesnižovat globální prahy ostrosti ani vzdálenosti identity.
3. **Řídit světlo u zdroje.** Použít doporučení výrobců kamer z rešerše výše:
   rovnoměrné světlo směrem na tvář, omezit protisvětlo, případnou expozici/WDR
   nastavit a srovnat na konkrétní kameře. Zničené detaily nelze zaručeně vrátit.
4. **Generativní opravu obličeje a nový model hodnotit odděleně.** Vizuálně
   ostřejší tvář sama nedokládá lepší identifikaci. Nezavádět bez oddělené
   kontroly různých osob, původu vah, licence a kompatibility staré galerie.

Kontroly tohoto kroku jsou omezené a offline. Nejde o změřenou chybovost
rozpoznávání v reálném pohybu nebo výkon na Dellu. Existující duplicitní
profily se fyzicky neslučovaly a uživatelská galerie se nepřepisovala.

### Upřesnění: rozhodování za běhu a stejné osoby v galerii

Uživatel potvrdil, že 003, 007 a 011 jsou tentýž člověk. Jejich původně
oddělené vzorky mohly soutěžit jako dva různí nejlepší kandidáti a vyvolat
nejistotu i na dobrém záběru. V předchozím kroku bylo dočasně zavedeno ruční
seskupení při matchingu bez změny souborů galerie. Následující upřesnění
čistého startu níže tuto část odstranilo; pevné vazby na ID už neexistují.

Další opravená větev po ztrátě známé shody dříve dovolovala odložit založení
jen o `track_timeout` a pak ze stejného prostorového tracku sbírat novou osobu.
Nyní známá historie tváře nebo stále sledovaného těla založení blokuje až do
zániku takové stopy. Tělo může pomoct zachovat návaznost a zabránit duplicitě,
ale zelené potvrzení se stále opírá o opakovanou obličejovou shodu. Vazba těla
se aktualizuje i při zpracování bez GUI. Poměr šířky ramen k boxu je pouze
slabá geometrická pomůcka, nemá právo rozhodovat identitu.

Neplést měnící se `T...` (dočasný track tváře) či `P...` (track postavy)
s novým trvalým `person-...`. Čtecí kontrola našla deset trvalých profilů,
jejich datum založení bylo starší než 26. 11. 2026. To nevylučuje uživatelem
hlášené potíže za běhu; samotný růst T/P čísel ale neprokazuje nový profil.

### Nové založení od prázdné galerie bez pevných ID

Uživatel galerie maže a požaduje, aby se jeden člověk nerozdělil do více
profilů při novém běhu. Ruční vazba starých ID proto není řešení a byla
odstraněna z runtime i místního `.env`. Automatické zakládání zůstává povolené.

Rozbor 40 dochovaných embeddingů potvrzené jedné osoby zjistil vzdálenost
od jediného nejstaršího vzorku až 0,644. Stejná osoba tedy mohla překonat
dřívější práh 0,50 pro novou osobu, ačkoli při bohatší galerii měly její
další vzorky minimální vzdálenosti k profilu 003 většinou pod 0,30.
To je konkrétní důvod oddělit rozhodnutí „nepotvrdil jsem shodu“ od
rozhodnutí „mám dost důkazů pro nového člověka“.

Ochranný práh nové osoby je nyní 0,65, přijetí shody nadále 0,30 a odstup
soupeřů 0,05. První profil v prázdné galerii vyžaduje tři pozorování / 0,6 s;
další profil pět / 2 s. Po krátké ztrátě známé stopy drží místní tracker
nejvýše 32 nedávných boxů a časů po dobu 6 s, aby nová blízká stopa hned
nezakládala další osobu. Podobnost těla či poloha neslouží k přijetí identity.

Omezená kontrola přehrála všech 40 uložených vektorů od prázdné paměťové
galerie, s novým trackem pro každý pohled a bez učení dalších vzorků.
Simulovaná kvalita byla 0,95, krok času 0,5 s. Se starým prahem 0,50 vznikly
dva profily, s novým 0,65 jeden. Kontrola odlišných syntetických vektorů
zachovala automatické založení druhé osoby po pěti důkazech / 2 s.
To není kalibrace na různých lidech ani živé měření na kamerách; hranice je
heuristika vycházející z omezených pozitivních dat. Vyšší práh může zdržet
založení skutečně jiného člověka, nulové duplicity při všech podmínkách
nelze garantovat. Fotografie a stávající galerie nebyly při kontrole měněné.

Pro čistý reset musí být EDGE ukončený a reset se musí týkat nejen fotografií,
ale i `edge/storage/profiles.json`. Běžící proces drží původní galerii v paměti.

### Držení známé identity do přerušení sledování

Další výslovný požadavek mění živé rozhodování: po obličejovém potvrzení se
ID drží po dobu souvislého jednoznačného tracku. Lze je navázat na sledovanou
postavu a zachovat při otočení zády i po zániku obličejového tracku. Embedding
se během držení nepřepočítává a další vzorky do galerie se nepřidávají.
Neznámá záda identitu nezískají; jde jen o pokračování již potvrzeného člověka.
Při ztrátě či nejasném přiřazení postavy se vazba ruší, návrat vyžaduje novou
obličejovou shodu. Pro případy bez tělesného modelu lze držet jen souvislou tvář.

Offline simulace udržela ID přes 5 s detekované postavy bez tváře a ramen,
aniž přibyly embeddingy; návrat po skutečné ztrátě vyžadoval dvě nové shody.
Nejde o důkaz, že aktuální model spolehlivě detekuje osoby zády nebo že
geometrický tracker nezamění lidi při reálném překřížení. Ztráta detekce také
není jistý fyzický odchod ze záběru. Živá detekce zad a chybovost zatím
změřené nejsou. Prahy modelů ani galerie se touto změnou neuvolňovaly.

### Navazující zpřesnění: hlava/tělo a pohybová návaznost

Na další zadání se zpevnil společný tracker. Veškerá přiřazení, včetně vazby
přes tělesné ID, musí projít kontrolou posunu, času a měřítka. Hlava slouží
jako vlastní pohybová kotva, pokud je dostupná; samotný překryv velkých
tělesných boxů nemůže skrýt nepřípustný skok hlavy. Plynule sledovaná známá
hlava nezmění totožnost kvůli výpadku tělesného modelu ani kvůli jinému
překrývajícímu se známému tělu. Známé ID je v rámci kamery nejvýše na jedné
tělesné stopě; úvodní galerijní shoda ho nesmí převzít jiné přítomné postavě.
Změny samotného tělesného track-ID navíc už nemažou hlasy ani časovač výběru
plynule sledované hlavy. Při vynucené změně tohoto ID každých 0,5 s se hlava
s výchozím výběrem 0,4 s přesto potvrdila a držela ID se dvěma embeddingy.

Krátké vnitřní vynechání detektoru má rezervu jedné sekundy, bez vykreslení
potvrzeného objektu na původním místě nebo prodlužování `last_seen`. Navázání
po návratu musí být pohybově přípustné a jednoznačné. Překřížení nebo zmizení
po zřetelném pohybu ven přes okraj rezervu ruší. To nahrazuje předchozí
pravidlo zrušit vazbu už při prvním libovolném výpadku. Bez pozorování nelze
s jistotou rozlišit fyzický odchod od dočasného výpadku; nejde o metrický
model pohybu ani záruku bezchybného sledování. Kontroly jsou offline simulace,
nikoli měření detekce hlav/zad a reálných překřížení na cílových kamerách.
