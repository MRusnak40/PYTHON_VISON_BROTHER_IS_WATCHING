# Jak číst a převzít EDGE kód

Tento průvodce popisuje aplikační kód v `edge/` po úpravách 17. 11. 2026.
Čti nejdřív `edge/main.py`, potom `vision/live.py` a `vision/pipeline.py`.
Detaily modelů, trackingu a ukládání si otevři až podle konkrétního volání.
Historické pokusy a testy jsou po úklidu archivované v
`TRASH/edge-cleanup-2026-11-10/edge/`; hlavní aplikace je nevolá.

## 1. Co přesně spouštíš

Z kořene projektu v PowerShellu:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 .\edge\main.py
```

Totéž pro balíčkové spuštění:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -m edge.main
```

VS Code F5 / Ctrl+F5 používá konfiguraci `EDGE: aplikace` a stejný `edge/main.py`.
Příkaz spustí skutečnou aplikaci včetně kontroly RTSP a lokálních webkamer.

Python načte importy a definice. Teprve blok `if __name__ == "__main__"`
zavolá `main()`. Ta vytvoří `EdgeApplication()` a zavolá její `run()`.
`SystemExit` předá výsledný kód systému: `0` znamená běžné ukončení, `1` chybu.

**`main.py` nespouští ostatní `.py` soubory jako nové skripty.** Importem získá
jejich třídy/funkce a následně je volá. Program má jeden proces, hlavní vlákno,
omezený fond výpočetních vláken (výchozí nejvýše dvě) a jedno čtecí vlákno
na zdroj (včetně ověřovaných USB indexů). Knihovny modelů mají omezená
interní vlákna: OpenCV 1 na operaci, TensorFlow společný CPU pool nejvýše 4
ve výchozím nastavení. `EDGE_VISION_WORKERS` / `EDGE_INFERENCE_THREADS`
umožňují přizpůsobení zařízení; více vláken nemusí znamenat vyšší výkon.
Limit workerů je strop. Za běhu se aktivuje jen `min(limit, počet online kamer)`:
jedna kamera má jeden kontext, dvě dva do nastaveného stropu. Nové kontexty
vznikají podle potřeby; po odpojení doběhne snímek a nadbytečná vlákna čekají.
Jejich kontexty se cachují pro rychlý návrat, nejsou pro ně rezervovaná CPU jádra.
Společný TensorFlow pool může využívat i jediná kamera; nedělí se předem
na pevné části pro všechny možné zdroje. Žádný souběh nepřebírá dva snímky
téže kamery najednou, protože tracking musí zůstat časově uspořádaný.
Backend ani frontend se tímto příkazem nespouštějí.

## 2. Přesné pořadí od zapnutí po první snímek

```text
edge/main.py: if __name__ == "__main__"
└─ main()
   └─ EdgeApplication().run()
      ├─ _prepare_vision()
      │  ├─ config/settings.py: load_settings()         → Settings
      │  ├─ vision/profiles.py: ProfileStore(settings) → načtené lokální profily
      │  ├─ vision/faces.py: FaceProcessor(settings)   → připravené rozhraní modelů
      │  ├─ vision/pipeline.py: VisionPipeline(...)    → postup + FaceTracker
      │  └─ vision/live.py: LiveWorker(...)            → připravený, ještě neběží
      ├─ _open_camera()
      │  ├─ cameras/manager.py: CameraManager          → stav a připojování kamer
      │  └─ RTSPSource / USBSource.start()             → připojení i příjem na pozadí
      │     └─ source._receive()                       → SMYČKA B pro každý zdroj
      ├─ _open_preview()
      │  ├─ cameras/preview.py: CameraPreview          → pouze pokud je náhled zapnutý
      │  └─ worker.start()                            → omezený výpočetní fond
      │     └─ LiveWorker._run()                      → SMYČKA C na pozadí
      └─ _preview_loop()                              → SMYČKA A v hlavním vlákně
```

`load_settings()` načte `edge/config/.env`; již nastavené prostředí má přednost.
Ověří volitelnou adresu `CAMERA_RTSP_URL` a seznam `EDGE_CAMERAS`, nastaví cestu cache vah a vrátí
`Settings`. Samotné načtení konfigurace nevytváří síťové spojení.
`ProfileStore` ověří JSON před připojením kamery; poškozená data odmítne přepsat.
`FaceProcessor` načte MTCNN až při první detekci, model zakrytí při první kontrole
vhodného výřezu a Facenet512 až při prvním embeddingu, ve výpočetním vlákně.
První použití proto může být pomalé a může
vyžadovat stažení vah. Chyba modelu se nyní předává z workeru za běhu.
Při vypnutém rozpoznávání se Facenet512 vůbec nenačítá. Již načtené modely
zůstávají v paměti do ukončení procesu, aby přepínání neopakovalo jejich načítání.

Pro jinou RTSP kameru změň pouze `CAMERA_RTSP_URL` a aplikaci znovu spusť.
Cesta streamu závisí na kameře. Proměnná prostředí má přednost před `.env`.
RTSP musí být povolené, dosažitelné a jeho kodek podporovaný místním OpenCV/FFmpeg.
Přístup k videu a nastavení kamery spravuj ručně v jejím rozhraní;
aplikace neposílá příkazy výrobce. USBSource používá stejný příjem a stejnou
vision pipeline; MP4 zdroj zatím implementovaný není.

## 3. Souběžné smyčky: kdo komu předává obraz

Aktuální rozdělení od 27. 11.: příjem a GUI, prioritní detekce tváří,
`RecognitionPool` pro embeddingy a `SecondaryWorker` pro postavy/pózu
a vybrané PNG postav. Náročná póza ani zápis celé postavy se nepočítají
v průchodu detektoru obličejů. V jedné kameře má ověření známé osoby/cíle
termín 5 s a nová osoba 10 s, kamery se dále střídají. Jsou to cíle pro
pořadí fronty po přípravě modelů, nikoli záruka fyzické rychlosti nebo pokyn
potvrdit nejasnou tvář. Opožděná póza má vlastní zdrojový snímek, čas
a generace známých hlav; bez stejné souvislé hlavy nepřevezme ID.

```mermaid
flowchart LR
    Camera[RTSP nebo USB kamera] --> Reader["B: source._receive pro kazdy zdroj"]
    Reader --> Slot["Nejnovější přijatý snímek"]
    Slot --> Main["A: EdgeApplication._preview_loop"]
    Main --> Pending["Jeden cekajici vstup na kameru"]
    Pending --> Worker["C: LiveWorker._run"]
    Worker --> Pipeline["VisionPipeline.process"]
    Pipeline --> Crops["Omezene vyrezy podle stopy a generace"]
    Crops --> Recognition["RecognitionPool: kvalita, zakryti a embeddingy"]
    Recognition --> Prepared["Hotove podklady bez zmeny galerie"]
    Prepared --> Pipeline
    Pipeline --> Secondary["SecondaryWorker: postavy, poza, PNG"]
    Secondary --> BodyResult["Zdrojovy snimek, cas a kotvy hlav"]
    BodyResult --> Pipeline
    Pipeline --> Store["ProfileStore: JSON a vybrané PNG"]
    Pipeline --> Result["Popisky a události"]
    Result --> Worker
    Worker --> Snapshot["preview_snapshot: polohy a zdrojový snímek"]
    Snapshot --> Main
    Main --> Preview["PreviewTracker: optický tok, náhled a klávesnice"]
```

Rozpoznávání cíle je samostatná politika `TargetMatcher` v `targets.py`:
pracuje s týmž FaceNet embeddingem jako galerie, drží vlastní hlasy a
generaci reference. `TargetStore` ukládá jen explicitně vybrané reference.

### Ovládání resetu a cíle v okně

- `Pridat cil (foto)`: vyber fotografii s jedinou čitelnou tváří. Import na
  pozadí opraví orientaci EXIF a prověří rozměry, kvalitu, zakrytí a embedding.
  Načítání fotky nevytvoří návštěvu; živé shody vyžadují 2 jasná pozorování,
  při slabší kvalitě 3. Oranžová znamená další ověřování. Potvrzení zobrazí
  `CIL: <nazev souboru>`, banner s kamerou a připraví `target.found` v outboxu.
  Žádný přenos fotografie nebo oznámení do sítě se tím nezavádí.
- `Odstranit vse` → `Potvrdit smazani`: smaže profily a fotografie osob,
  reference cílů, snímky postav, pozorování a neodeslané události. Příjem
  kamer pokračuje. Reset počká na staré výpočty/zápisy, vyčistí jejich paměť
  a vytvoří nový worker. Původní vybraná fotka, modely, konfigurace, EDGE ID
  a diagnostické logy zůstávají. Chyba ponechá rozpoznávání pozastavené
  a dovolí mazání zopakovat. `Zrusit` nic nemaže.

Reference jsou v `edge/targets/targets.json` a `target-*.png`; obsah složky
ignoruje Git. Výběrový dialog používá Tkinter dostupný v místním Pythonu;
na Linuxu musí být Tk součástí instalace Pythonu/OS. Každý pomocný proces
a vlastní vlákno se při zavření aplikace ukončí. Reset není nový vzdálený
API příkaz; nadále se zvenčí přijímá pouze definovaný `set_vision`.

### A — hlavní vlákno: `EdgeApplication._preview_loop()`

Jeden průchod smyčky:

1. `CameraManager.poll()` bez čekání převezme nové snímky, aktualizuje dostupnost
   a naplánuje nové připojení po chybě. Ostatní zdroje pokračují.
   `worker.set_cameras(...)` sjednotí seznam online kamer a odstraní staré výsledky
   odpojených zdrojů. Každý návrat dostane novou generaci pro ochranu anotací.
2. `worker.submit(frame, datum_UTC, timestamp, camera_id=...)` předá každý nový obraz
   výpočtu. Datum a timestamp pocházejí z příjmu, nikoli až z vykreslení.
3. `worker.preview_snapshot(camera_id)` převezme snapshot a referenci na jeho zdrojový snímek.
   Polohy jsou dostupné hned po detekci, text identity se může doplnit později.
4. `_show_preview()` vytvoří menší obraz. `PreviewTracker` přesune rámečky pomocí
   optického toku ze zdrojového snímku do živého obrazu a dále mezi snímky.
   Robustní podobnostní transformace upraví i měřítko rámečku při přiblížení.
   Originál nechá beze změny, protože ho může zároveň používat worker.
   `CameraPreview.show()` vykreslí jednu společnou mřížku a stavové dlaždice.
5. `_handle_input()` obslouží okno. Q / Esc / zavření okna vrací `True` a ukončí
   smyčku. Ostatní klávesy smyčka ignoruje.
6. V intervalu vypíše změřenou četnost náhledu a opakuje celý postup.

Při `EDGE_PREVIEW_ENABLED=0` se body 4 a 5 vynechají a nevolá se žádné GUI.
`PreviewTracker` používá nejvýše 20 bodů na obličej v obraze širokém nejvýše 480 px.
Ověřuje pohyb tam i zpět; při ztrátě bodů nebo výsledku starším než 1 s rámeček
skryje. Nepotvrzuje osobu, neprodlužuje její skutečný track a neukládá pozorování.
Při krátké prázdné detekci může LiveWorker ponechat dříve potvrzené popisky
bezpečně držených tracků. Zdrojový snímek i jeho čas zůstávají původní, takže
optický tok může pokračovat a časový limit se neposouvá. Nejasné přiřazení,
odchod a vypršení rezervy tuto možnost ruší.
Interní popisek má `(box, text, state)`, kde `unknown` znamená červenou,
`tentative` oranžové blikání a `confirmed` zelenou. Stav se přenáší s boxem;
renderer řeší blikání 2 Hz podle monotonic času, bez další inference. Staré
dvojice se v GUI přijímají jako neznámé. Webový adaptér zachovává dvojice
v `faces` a přidává seznam `face_states` ve stejném pořadí.
Obraz použitý workerem se nemění. Algoritmus vychází z
[optického toku v OpenCV](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html).

### B — čtecí vlákno: `RTSPSource._receive()`

Opakovaně volá `capture.read()`. OpenCV/FFmpeg dekóduje stream do BGR snímků.
Čtečka uloží nový obraz do `self.frame` a probudí čekající `source.read()`.
Pokud předchozí obraz ještě nebyl převzatý, přepíše ho novějším. Neprovádí detekci,
matching ani zápis profilů. Kamera neposílá Python volání; čtečka přijímá její stream.

### C — výpočetní fond: `LiveWorker._run()`

`_take_pending()` vybere první čekající kameru, které už skončila vlastní pauza.
Na jednu kameru čeká nejvýše jeden vstup; její přepis nemění pořadí ostatních.
Vrátí nejnovější
vstup s kamerou, generací připojení a verzí přepínačů a uvolní slot dané kamery.
Přednost má nejdéle neobsloužená připravená kamera; rozpracovaná kamera se přeskočí.
Každá má vlastní pipeline/tracker a nejvýše jeden současný výpočet. Každé
výpočetní vlákno vlastní svůj FaceProcessor pro MTCNN a modely postav.
Samostatný `RecognitionPool` má nejvýše `EDGE_RECOGNITION_WORKERS`
kontextů pro kvalitu, oči, zakrytí a embeddingy, vytvářených podle potřeby.
Kontexty nevznikají pro každou kameru nebo tvář. DeepFace
zachovává společnou cache read-only vah Facenet512; první konstrukce modelů
je zamčená. Potom worker:

1. Převezme požadované přepínače a případnou změnu aplikuje mezi snímky.
2. Zavolá `pipeline.process(frame, observed_at, timestamp)` mimo zámek.
   Pipeline publikuje polohy a zadá výřezy do rozpoznávacího fondu. Hotové
   výsledky převezme při dalším průchodu kamery, ověří stáří/generaci a doplní ID.
3. Vypíše události; občas `_report_metrics()` vypíše naměřené časy a počty.
4. Naplánuje další výpočet téže kamery na čas začátku + `process_interval`.
   Jiné kamery mohou pokračovat bez této pauzy. Pokud žádná není připravená,
   čeká do nejbližšího termínu, nového vstupu či změny seznamu kamer.

Worker mezi snímky uvolní pipeline odpojených kamer. Jejich statistiky přičte
k souhrnu, aby kumulativní čítače neklesly. Dokončovaný výpočet smí zapsat platné
pozorování z minulého snímku, jeho staré anotace se ale po odpojení/nové generaci
nepublikují. `status()` vrací počet čekajících slotů, počty zpracovaných a
přepsaných vstupů, obsazenost fondu, stav jednotlivých modelových kontextů a
čas výpočtu/detekce/embeddingu i stáří vstupu/výsledku pro každou kameru.
Metriky po jednotlivých kamerách vypisují i skutečnou četnost dokončených snímků.

`Condition` chrání sdílené sloty a při čekání uvolňuje zámek. Modely se počítají
mimo zámek, takže hlavní vlákno může dál předávat nové vstupy a kreslit.
Callback má vstup v `threading.local`, proto se nesmí zaměnit kamera, snímek
ani generace dvou současných výpočtů. `ProfileStore.lock` chrání matching a
zápisy; rozhodnutí o identitě po hotovém embeddingu a uložení jsou atomické.
Po odpojení se pipeline uvolňuje až po dokončení jejího rozpracovaného výpočtu.
Při ukončení se čeká na všechna výpočetní vlákna. CPU/paměť/disk zůstávají
společné, takže souběh sám nezaručuje stejné FPS různě náročných záběrů.
Omezení vnitřního paralelismu vychází z [TensorFlow intra-op nastavení](https://www.tensorflow.org/api_docs/python/tf/config/threading/set_intra_op_parallelism_threads).
Samostatné interpretery respektují [pravidla TFLite invoke](https://www.tensorflow.org/api_docs/python/tf/lite/Interpreter#invoke):
stejný interpreter se během výpočtu nesmí současně obsluhovat jiným voláním.
Vadný snímek (`ValueError` / `cv2.error`) zneplatní pouze příslušnou pipeline
a její anotace. Další pokus má prodlevu 1, 2, 4, 8, 16 a nejvýše 30 sekund;
úspěšný výpočet ji vynuluje. Stav obsahuje pouze typ chyby, nikoli její
potenciálně citlivý text. `ProfileDataError` a ostatní chyby sdílených zdrojů
zůstávají fatální: `self.error` se předá hlavnímu vláknu přes snapshot.

### Provoz s 20 a více kamerami

Počet kamer v `EDGE_CAMERAS` není vázaný na počet workerů. Například 32 zdrojů
může používat čtyři výpočetní kontexty; vlastní tracking existuje pro každou
kameru. `EDGE_VISION_WORKERS` má rozsah 1–32, bezpečný výchozí počet zůstává
nejvýše dvě vlákna. Nenastavovat automaticky dvacet modelových kontextů pro
dvacet kamer: další vlákna potřebují CPU i RAM a mohou výkon naopak snížit.

Příjem RTSP má `EDGE_RTSP_DECODER_THREADS=1` na kameru, aby každý dekodér
automaticky nezakládal fond přes všechna CPU jádra. Požadovaný limit 1–16 se
nastavuje při otevření streamu podle [OpenCV CAP_PROP_N_THREADS](https://legacy-docs.opencv.org/4.x/d4/d15/group__videoio__flags__base.html).
Nejde o hardwarovou akceleraci; dvacet vysokých rozlišení stále může přetížit
CPU i síť. Pokud nelze dekódovat v reálném čase, je nutný vhodnější stream
z kamery (rozlišení/FPS), hardware nebo rozdělení zdrojů mezi více EDGE.
OpenCV/FFmpeg může serializovat otevírání spojení; dvacet současně dostupných
streamů ani délka jejich prvního připojení nebyly fyzicky ověřené.

GUI kreslí nejvýše `EDGE_PREVIEW_MAX_CAMERAS=9` kamer na stránce; N/P přepíná
stránky. Pouze tyto kamery mají GUI optický tok a worker uchovává jejich
zdrojové snímky anotací. Skryté kamery se dál zpracovávají. V headless režimu
`EDGE_PREVIEW_ENABLED=0` se tyto kopie/referenční originály nedrží vůbec.
`EDGE_PREVIEW_FPS=15` omezuje pouze obnovování GUI, nikoli rozpoznávání či
příjem. Manager a nejnovější čekající vstupy stále drží nativní snímky,
takže paměť není konstantní vzhledem k počtu kamer.

`vision.cameras[id]` obsahuje `queue_wait_ms`, aktuální `pending_wait_ms`,
`service_interval_ms`, `effective_fps` (poslední interval metrik) a
`tracking_limited`. Poslední příznak znamená, že rozestup obsluhy nebo čekání
od minulého začátku překročilo `track_timeout`; není to prokázaný odchod osoby.
Souhrn a náhled zobrazují počet takových kamer. Timeouty ani práh identity
se automaticky neuvolňují, aby pomalejší provoz nezaměňoval lidi.

Orientační výpočet kapacity: při 200 ms na průchod a čtyřech workerech je
ideální horní mez 20 průchodů/s celkem, tedy přibližně 1 na kameru při dvaceti
zdrojích. Skutečnost bývá nižší kvůli sdílenému CPU/dekodérům a náročnějším
záběrům. To není výkon změřený na tomto zařízení. Pokud interval přesáhne
platnost tracku, samotné navýšení seznamu kamer nezajistí návazné rozpoznávání.
Jeden lokální JSON je stále úložiště jednoho procesu EDGE; tuto změnu nelze
zaměňovat za hotovou centrální synchronizaci či horizontální škálování galerie.

**Není zaručeno zpracování každého kamerového snímku.** Existuje nejvýše jeden
čekající snímek ve čtečce a jeden u workeru pro každou kameru, navíc právě zpracovávaný obraz.
Například během výpočtu snímku 1 přijdou 2 a 3: čekající 2 se přepíše 3.
Po dokončení 1 dostane worker 3, pokud ho mezitím nenahradil ještě novější vstup.
Výchozí interval je 0: další nejnovější snímek se převezme ihned po dokončení
výpočtu. Kladná explicitní hodnota, např. 0,25 s, omezuje četnost začátků
jedné kamery; když výpočet sám trvá déle, další pauza se nepřidává.
Není zaručené FPS ani plné využití všech CPU jader jedním modelem.
`snapshot()` zachovává trojici `(labels, published_at, error)`; `preview_snapshot()`
vrací tuto trojici a zdrojový snímek společně pod jedním zámkem.

## 4. Co se děje s jedním vybraným snímkem

`VisionPipeline.process()` provede tyto kroky:

1. **Detekce** — `FaceProcessor.detect(frame)` zmenší obraz pro MTCNN nejvýše na
   `detection_width`. `_extract_observation()` přepočítá boxy/body do původního
   měřítka a vytvoří výřezy z původních pixelů. Výstupem je seznam `FaceObservation`.
2. **Tracking** — `FaceTracker.update(observations, timestamp)` porovná prostorové
   překryvy boxů. Odstraní prošlé tracky, vyřadí nejasné překryvy a přiřadí detekce.
   Nový track ještě není nový uložený člověk. Polohy se zveřejní už v tomto kroku.
3. **Smyčka D pro viditelné obličeje** — pro každou dvojici `(track, observation)`:
   - Track bez `person_id`: `_select_frame()` připraví výřez pro asynchronní
     kontrolu a embedding. `_collect_recognition()` převezme hotový podklad;
     `_resolve()` pak hledá v galerii. `_confirm_existing()` vyžaduje opakovanou jasnou shodu;
     `_confirm_new()` sbírá konzistentní důkazy před pokusem založit profil.
   - Track s `identity_locked`: souvislé sledování drží ID, přeskočí embeddingy,
     matching i ukládání nových vzorků; aktualizuje pouze čas pozorování.
   - Neuzamčený track s `person_id`: `_improve_known()` v intervalu ověří kvalitu a zakrytí,
     kontroluje čerstvost identity a `store.wants_sample()`. Použije asynchronní
     embedding a novou fotku znovu porovná s celou galerií. Samostatná pipeline
     bez fondu zachovává synchronní pomocné API.
4. **Výsledek** — vytvoří popisky pro náhled, události pro terminál a zavolá `store.flush()`.
   Vrátí jeden `PipelineResult(labels, events)` workeru.

Při `vision_enabled=False` se detektor nevolá. Při `face_recognition_enabled=False`
zůstává detekce/tracking, ale nevolají se embeddingy, matching ani změny profilů
a časů osob. Oba režimy dovolují dokončit periodický zápis dřívějších změn.

Výchozí pravidla pro neznámý track: 2 jasné shody se stejnou existující osobou
(3 při slabší kvalitě nebo expozici),
nebo pro první osobu v prázdné galerii 3 konzistentní silná pozorování
v rozmezí alespoň 0,6 s. Další neznámá osoba vyžaduje 5 silných pozorování / nejméně
2 s. Při kvalitě 0,70–0,80 se místo toho vyžaduje 5/1 s, respektive 7/3 s.
V obou případech je nutný čitelný pohled zepředu nebo shora a dobrá expozice.
Silná série znamená q≥0,80. Pokus identifikovat známou osobu
smí od kvality 0,50 po průchodu ostatními branami; učení galerie vyžaduje alespoň
0,65 a dobrou expozici. Pro známé identity je historie nejvýše 10 pokusů za 2 s,
vážená kvalitou, expozicí a stářím. Vítěz potřebuje alespoň 75 % váhy pokusů;
nejde o pravděpodobnost identity. Nepoužitelný snímek v tomto okně smaže důkazy
nové osoby. Chybějící detekce, nejasné prostorové přiřazení, nejisté navázání
tělem či skutečné zakrytí ruší historii shod. Paměť nové série je omezená na 3 až 7 vektorů
a jeden dosud nejlepší reálný výřez pro založení profilu. Kratší série umožňuje
pokus o založení při průchodu, ale dává méně důkazů než původních 5/2 s;
negarantuje založení během 0,6 s ani přesnost při pohybu.
Další ověření v `observe()` může najít profil,
který mezitím založil jiný track. Prahy jsou heuristiky, přesnost není změřená.

### Výběr nejlepšího skutečného záběru

Živá pipeline od 26. 11. 2026 před embeddingem používá `_select_frame()`.
Od 27. 11. první použitelný pokus ve fondu nečeká na konec výběrového okna;
opakované pokusy vybírají nejlepší záběr původním postupem. Plné ověření
očí/zakrytí a embedding probíhají ve `vision/recognition.py`, mimo detekční
vlákno. Pro jednu stopu čeká nejvýše jedna úloha, celková kapacita je 64
a nejvýše 16 na kameru. Je-li kapacita plná, pozdější průchod zkusí výřez
znovu; ostatní stopy i obraz pokračují. Neobsloužené tváře mají přednost.
Hotový výsledek smí změnit galerii jen při zachované generaci stopy
a stáří nejvýše 2 s. Žádná úloha sama nepotvrdí ID ve vedlejším vlákně.
Při prvním použití `prepare_recognition()` nejprve připraví sdílený FaceNet
včetně prvního neukládaného průchodu. Mezitím se jeden čekající výřez stejné
generace průběžně obnovuje, takže po načtení modelu se ověřuje čerstvá tvář.
To neprodlužuje povolené stáří skutečně použitého embeddingu.
Z levného `evaluate_face()` vybírá podle kvality a hrubé expozice jeden nejlepší
záběr v okně `EDGE_FRAME_SELECTION_WINDOW=0.4` s. V paměti drží nejvýše jedno
pozorování na obličejový track; kontextový výřez se kopíruje, aby nedržel celý
kamerový snímek. Okno končí při nejbližším zpracovaném snímku, nikoli přesným
časovačem. Maximální stáří kandidáta je okno + `min(process_interval, 0.25)` s;
v režimu nulové pauzy nahradí nulu `recognition_interval`, aby zůstala rezerva
pro dokončení výběru nejlepšího záběru.
Při delší prodlevě se kandidát zahodí. Při stejné předběžné kvalitě vyhraje novější snímek.

Ve výpočetním fondu musí aktuální vybraný výřez projít plnou kontrolou očí, zarovnání,
expozice a zakrytí. Případný starší vítěz dostane stejnou kontrolu; když
neprojde nebo jeho konečná váha není vyšší, použije se aktuální tvář.
Při zamítnutí aktuální tváře ji dřívější ostrý záběr nenahradí. Na jedno
uzavření okna připadá nejvýše jeden embedding. Další pořadí kandidáti ani
celé série se neuchovávají; nejde o naučený odhad kvality ani přesný top-K filtr.

Vzorek i hlas nesou původní čas záběru; historie galerie i cíle se prořezává
vůči času posledního přijatého snímku. Doba asynchronní inference nespotřebuje
okno mezi dvěma skutečnými záběry. Limit stáří přijatého výsledku i ochrana
generací zůstávají platné. Další pokus se plánuje od času snímku. Při prvním
načtení kontextu se nejprve připraví i kvalita/oči/zakrytí a až potom se převezme
čerstvě obnovený výřez pro embedding.
Výpadek a nejasné přiřazení tracku, změna tělesné návaznosti
či pohybové přiřazení bez překryvu zahodí uložený obraz. Samotný pohybový
fallback ani samotná změna body-track-ID neresetují časovač souvislé hlavy,
aby změny tělesného modelu neblokovaly první rozpoznání. Zůstávají také hlasy
téže souvislé hlavy. Expirace neuzamčené identity se kontroluje i během čekání. Starší vzorek
jiné kamery už také nesmí posunout `last_seen` profilu zpět.

`0` vypne čekání na sérii; rozsah je 0–0,5 s. Vyšší okno může oddálit identitu,
příliš pomalý příjem navíc nemusí dodat potřebný počet shod v okně 2 s.
Počítadla `frame_selections` a `selected_previous_frames` se vypisují s ostatními
metrikami; první zahrnuje i výběrové pokusy následně odmítnuté kvalitou.
Váhy modelu identity, normalizace i prahy galerie se tímto nemění.

Nativní ROI pro MTCNN zahrnují i nepotvrzené hlavy a čerstvé hlavy z pózy
na pozadí; nečekají na již známé person_id. Geometrie pouze vymezuje místo
hledání, nepotvrzuje totožnost. Rozpočet ROI se dále střídá mezi hlavami.
Pauza mezi celkovými průchody se počítá až po započtení délky detekce,
aby na pomalém CPU nezůstalo hledání trvale jen v režimu celého obrazu.

### Živá identita, čistý start a tělesná návaznost

Od požadavku na držení po dobu souvislého záběru se rozpoznávání dělí na
počáteční potvrzení a pokračování trackingem. `_confirm_existing()` nebo
`_confirm_new()` po skutečných důkazech nastaví `identity_locked`. Tvář
zůstane rozpoznaná, dokud trvá její jednoznačný track. `_body_labels()` může
tuto již potvrzenou identitu navázat na jedinou související postavu.
`_hold_identities()` ji potom drží i při otočení zády a bez detekované tváře;
nový obličejový track ve stále téže sledované postavě převezme její ID.
Neznámé tělo totožnost samo nevytváří. Identita se nesdílí mezi tracky kamer.

Hlava a tělo fungují jako alternativní opora: plynulá známá hlava drží ID
i při výpadku tělesného modelu nebo při změně jeho track-ID, známá postava
naopak drží identitu bez tváře. Překrývající se cizí postava hlavě ID nepřepíše.
Stejné ID nesmí současně patřit dvěma tělesným trackům jedné kamery a nová
galerijní shoda je nesmí převzít jiné stále přítomné postavě.

Krátký vnitřní výpadek má rezervu `track_recovery_window=1.0` s od poslední
skutečné detekce. Bez nálezu zůstává vazba jen v paměti, žádná potvrzená
postava na starém místě ani prodlužování času pozorování. Návrat musí splnit
stejné pohybové a jednoznačné přiřazení. Nejasné překřížení rezervu zruší ihned;
také zmizení po zřetelném pohybu ven přes okraj ukončí vazbu bez čekání.
Delší ztráta vyžaduje nové obličejové shody. Algoritmus nerozlišuje s jistotou
fyzický odchod od výpadku detektoru a nepozná každé okamžité opuštění/návrat.
Při nedostupné detekci těla i hlavy nelze držení po dobu otočení zády slíbit.

Během držení se nepočítá embedding, nepřehodnocuje identita a neukládají další
vzorky tváře. To odpovídá požadavku na rozpoznání znovu až po přerušení stopy;
galerie získá další ověřený vzorek až po příštím skutečném potvrzení. `last_seen`
se aktualizuje z pozorované tváře či nové detekce přidržené postavy, poslední
čas biometrické shody se neposouvá. `face_verified` označuje nově provedenou
shodu v daném zpracování, `identity_held` pokračování známé postavy a
`identity_source` rozlišuje `face` / `tracking`. Starý biometrický výsledek
se tak neprezentuje jako nové rozpoznání zad člověka.

Rozhodování neobsahuje pevné vazby na konkrétní person-ID. Předchozí dočasné
mapování potvrzených duplicit bylo po upřesnění čistého startu odstraněné.
Při resetu ukonči EDGE: lokální JSON se načítá do paměti při startu a běžící
proces může starý stav opět zapsat. Smazání pouze `edge/profiles/` nevynuluje
galerii v `edge/storage/profiles.json`; embeddingy jsou uložené v tomto JSON.

Povolení další osoby je přísnější než založení úplně prvního profilu:
vzdálenost musí být alespoň 0,65 od celé galerie, série má pět konzistentních
kvalitních pozorování po nejméně 2 s a finální galerijní kontrolu. Nejisté
pásmo nad 0,30 a pod 0,65 nesmí založit profil ani potvrdit shodu. Jde
o konzervativní heuristiku; může zdržet také skutečně jiného podobného člověka.

`previous_person_id` na obličejovém tracku znamená dřívější známou tvář nebo
vazbu na stále sledované známé tělo. Při ztrátě biometrické shody se zachová
jen tato historie: nový profil se z takového tracku nezaloží a původní ID se
bez jasných shod neoznačí za potvrzené. Stejně se chrání nový obličejový track
po delším výpadku tváře, pokud má jednoznačnou vazbu na stále stejné známé tělo.
Jiná přesvědčivě rozpoznaná tvář může potvrdit jinou existující osobu.
Ochrana záměrně může zdržet založení nového člověka, který převzal původní
prostorový track; nový nezávislý track bez známé historie se zakládá běžně.

Po expiraci samotného tracku zůstává ještě po dobu 6 s od poslední detekce
omezená paměť `recent_known`: nejvýše 32 ID s boxem, časem a případným
body-track-ID, bez obrazů a embeddingů. Nové blízké stopě odloží sběr nové
osoby do konce této lhůty. Čerstvá odlišná tělesná stopa odklad nepřebírá.
Žádné ID se touto polohovou pomůckou nepotvrzuje; po expiraci je možné nové
osoby opět zakládat. Jde jen o místní stav kamery a při přepnutí vision se maže.

`body.shoulder_geometry()` vrací `shoulder_span_px` a `shoulder_width_ratio`
(rozpětí ramen / šířka tělesného boxu). Tracker používá jen omezenou penalizaci
IoU podle změny tohoto poměru, nejvýše 0,05. Ramena nesmějí vytvořit shodu
bez prostorové návaznosti ani přebít galerijní obličejovou shodu. V náhledu
jsou propojená a rozpětí je označené `~... px`; není to rozměr v centimetrech,
nová identita ani údaj invariantní vůči natočení člověka.

`FaceProcessor.evaluate()` ukládá slovník kvality do pozorování, takže se pro
stejný výřez nepočítá podruhé. `quality.evaluate_face()` posuzuje velikost, ostrost,
jas a confidence, `estimate_view()` hrubý pohled a `image_fingerprint()` dHash.
`score_components` rozepisuje příspěvky `size`, `detail`, `detection` do skóre.
Laplacián je ukazatel detailů závislý i na kontrastu, nikoli spolehlivý důkaz
pohybového rozmazání. Proto odmítnutí uvádí slabé detaily/kontrast.
`alignment.align_face()` sjednotí natočení a měřítko tváře. `feature_exposure()`
kontroluje oříznuté světlé/tmavé hodnoty kolem očí, nosu a úst; při nevyhovující
expozici těchto částí rozpoznávání odloží.
Následuje `OcclusionEvaluator` z `vision/occlusion.py`: model FaceExtraction z OFIQ
segmentuje viditelnou tvář, kontrola hodnotí okolí očí, nosu a úst. Samotná existence
bodů MTCNN není potvrzením viditelnosti. Neúplné body znamenají neověřitelný výřez,
ne automatické tvrzení o zakrytí. Zamítnutý výřez nevytváří embedding ani profil
a nepřepisuje vzorky či `last_seen` známé osoby. Dočasné ID známého tracku může
zůstat zobrazené s poznámkou o neověřeném obličeji; není to nová biometrická shoda.
Embedding vytváří `FaceProcessor.embed()` přes Facenet512, nikoli MTCNN.
Pomocné `FaceProcessor.process()` živá pipeline nevolá; používá jednotlivé kroky odděleně.

### Doplňující korekce očí

Každý výpočetní kontext má vlastní `EyeRefiner` instanci ze `vision/eyes.py`.
Po základní kvalitě může model FaceMesh V2 korigovat polohu očí;
další zarovnání, expozice, zakrytí a matching stále probíhají původní pipeline.
Jemná korekce používá středy koutků, nikoli zornice závislé na směru pohledu.
Současné MTCNN a modelové body zprůměruje pouze při dostatečné přítomnosti
tváře a malé relativní odchylce. Nové body jsou v souřadnicích původního obrazu,
ukládají se s metadaty a nemění FaceNet ani jeho normalizaci.

Model má 2,55 MB, TFLite běží s jedním CPU vláknem na výřezu 256×256.
`EDGE_EYE_INTERVAL` se násobí počtem aktivních workerů pro každý kontext, aby přibližný
celkový rozpočet kontrol nerostl s počtem vláken. Prodleva se na pomalém
CPU zvýší nejméně na čtyřnásobek předchozí doby korekce. Nedostatek detailu,
nízká jistota modelu nebo rozpočet se výslovně zaznamenají a použijí se současné
MTCNN body; žádný cache starých očí. Vysoce jistý model s nesouhlasícími body
vyžádá lepší snímek. Stav a průměrná doba jsou v `camera_status()["eyes"]`.
Údaj není souhrnná zátěž celého EDGE ani garance FPS.

### Pohyb a opětovné ověření identity

`FaceTracker` vedle posledního boxu zkouší omezenou predikci jeho pohybu.
Predikce používá vyhlazenou rychlost, horizont nejvýše 0,5 s a posun nejvýše
dvou rozměrů boxu v každé ose; nejde o měření rychlosti člověka. U čerstvého
tracku lze bez překryvu použít omezenou blízkost středů při podobné velikosti;
již uzamčená jednoznačná vazba tím nezískává jiné ID. Nejasné vazby se nepřiřadí,
ale historie tracků zůstává do timeoutu. Při čerstvé
póze se obličej může jednoznačně navázat na dočasné ID tělesné stopy. Shoda
jen přes tělo se použije pouze bez konkurenčních geometrických přiřazení.
Tohle nikdy samo nepotvrdí osobu.

Před **všemi** těmito cestami běží `_motion_similarity()`: kontrola rozměrů,
poměru měřítek 0,5–2 a posunu středu vůči poslední i predikované poloze.
Meze rostou s časem mezi snímky a jsou normalizované rozměrem kotvy.
Pokud mají oba nálezy oblast hlavy, použije se hlava i její vlastní rychlost
a skóre 60 % IoU hlavy / 40 % IoU těla. Jinak slouží celý box. Velký tělesný
překryv či stejné `body_track_id` nesmí obejít nepřípustný skok hlavy.
Jde o vlastní heuristiku pro obrazové souřadnice, bez metrické kalibrace scény.

Po přerušení pohybové návaznosti nebo expiraci rezervy nastaví
track `needs_revalidation`. Náhled je oranžový a popisek výslovně uvádí ověřování.
Kvalitní pozorování potom projde opět galerijním matchingem, se stejnými prahy
a počtem potvrzení jako existující osoba. Do potvrzení se neaktualizují její
vzorky ani čas pozorování. Jiná/žádná shoda zruší původní vazbu. Pravidlo
stáří 2 s se týká neuzamčených vazeb a historie úvodních shod. Aktivní
`identity_locked` namísto periodického přepočítávání drží totožnost souvislým
trackingem, jak popisuje předchozí část. Po přerušení potřebuje nové potvrzení.

Expozice má dvě oddělené brány: `well_exposed` pro učení a `exposure_usable`
pro pokus rozpoznat známou osobu. Druhá dovolí mírně zhoršenou lokální expozici
jen při zachovaném kontrastu, ne převážně přepálenou či černou oblast. Hraniční
kontrola zakrytí ve tmavším obrazu může dostat jeden opakovaný pokus na kopii
zesvětlené nejvýše 1,6×, s přísnější požadovanou viditelností. Takto přijatý
snímek má sníženou váhu a nesmí učit galerii ani založit profil. Embedding stále
používá původní zarovnaný obraz, jeho předzpracování se nemění. Popisky rozlišují
rozmazání, malý detail, kontrast a tmavou/přepálenou oblast oka, nosu či úst.

Track vyprší od posledního skutečného pozorování i tehdy, pokud mezi tím
neproběhla detekce bez nálezu. Nový blízký track vedle chybějící známé osoby
může krátce odložit založení nového profilu; automatické zakládání zůstává.
Geometricky nejasné detekce se kreslí červeně bez identity. Nové heuristiky
nebyly za nynějšího zákazu spouštění změřené na lidech ani kamerách.

## 5. Co a kdy se ukládá

**Doplnění 2026-11-27 — intervaly a celé postavy:**
`vision/observations.py` má samostatnou místní SQLite
`storage/observations.sqlite3`, nezávislou na obličejovém `profiles.json`.
Pipeline předá skutečně viditelná potvrzená ID a dočasně držené tracky;
zapisuje se kamera, volitelná lokace, EDGE, první/poslední UTC pozorování,
`observed_seconds` a odděleně `estimated_gap_seconds`. Krátkou mezeru přičte
až jednoznačný návrat; zmizení není důkazem odchodu z místnosti. Změny se
ukládají po 2 s nebo ihned při uzavření intervalu. Restart nepočítá odstávku.

`body_samples.py` vybírá celé ostré postavy z aktuálního snímku detektoru
pózy. Uloží nejvýše jeden nejlepší PNG pro odhad front/side/unknown
v každém intervalu, s podíly hrubých barev trupu. Pohled i barvy jsou
heuristiky; bunda, mikina a vzory nejsou klasifikované. Identitu potvrdila
tvář, barva ji nepřiděluje. Snímky jsou v `storage/body-samples/`.

Budoucí backendový adaptér získá `EdgeApplication.pending_events(limit)`.
Envelope obsahuje `schema_version=1`, `event_id`, `edge_id`, `type`,
`recorded_at` a `payload`. Typy jsou `observation.updated`, `camera.health`
a `body_sample.updated`. Aktualizace jednoho intervalu nebo slotu snímku
používají stejné event ID a novější `recorded_at`; příjemce musí provést
upsert a uchovat nejnovější verzi. Samotné přečtení nic nepotvrzuje:
teprve po úspěšném přenosu/uložení se předají původní potvrzené envelopy do
`ObservationStore.acknowledge(events)`, které nevymaže novější aktualizaci.
Odkaz `file` je relativní místní cesta, nikoli veřejná URL; přenos souboru,
autentizace a backendový příjem zatím nejsou implementované. Neodeslané
události a historie zůstávají na disku do budoucí synchronizace/správy dat.
`recent_observations()` vrací poslední uložené intervaly (aktivní mohou
zaostávat do 2 s), `body_samples()` metadata nejnovějších vzorků.

`CameraManager` odlišuje nepřicházející snímky od podezření `frozen` na
stejné pixely. Při obojím pozastaví zpracování dané kamery a připraví
událost. Shodný obraz není jistý důkaz poruchy: statická scéna může vyvolat
planý poplach, šum nebo časové razítko zamrznutí naopak skrýt.

### Postava a portrét

`FaceProcessor.body` vlastní dva ověřené OpenCV Zoo modely pro jedno výpočetní
vlákno; každé vlákno má samostatné DNN se svými vstupy.
`VisionPipeline` udržuje vlastní `person_tracker` a pózu pro každou kameru.
Body se počítají nejdříve, pak MTCNN hledá tvář v odvozených oblastech; pravidelná
celková kontrola a fallback pokrývají i chybu detekce postavy. Všechny souřadnice
se vracejí do původního rozlišení. Portrét se vyřízne jen z téhož snímku, ve kterém
byla odhadnutá ramena, aby se nepoužila stará póza na jiný okamžik.
Anotace obsahují dvě ramena a výslovně označený odhad krku. `stopa` znamená pouze
geometrickou návaznost již potvrzené osoby, nikoli novou identifikaci podle těla.
Body se předávají přes `LiveWorker.body_snapshot(id)`, bez změny původního
třípoložkového `WorkerSnapshot`. GUI používá `body_preview_snapshot(id)` také
s původním snímkem pózy. `PreviewTracker.update_points()` posouvá mezi
detekcemi pouze kreslené body; při ztrátě textury či stáří je skryje.
Od zjednodušení náhledu 27. 11. se vykresluje pouze obličej/hlava a krátký
název `person-...`, nikoli tělesný obdélník, ramena či diagnostická T/P čísla.
`_head_annotations()` upřednostní skutečný obličejový box; hlava z metadat
známé postavy ho doplní jen při chybějícím obličeji, bez prostorové duplicity
a bez druhého boxu pro stejné potvrzené person-ID.
Neurčená tvář má název `person`, nepotvrzené ID `person-... ?`; barvy stavu
zůstávají. Úplné diagnostické texty a dočasná track-ID zůstávají v pipeline,
nemění se ani tracking nebo geometrie ramen na pozadí. Posun ramen v GUI
může posunout kreslený `head_box`; fyzický rozměr neměří.
Anotace bez zdrojového snímku či po `preview_max_age` zmizí i při držené
identitě. Opakovaně zobrazený stejný snímek nepočítá tok znovu.
Chyba tělesného modelu je ve stavu kamer/GUI;
nevypíná původní obličejovou pipeline. Modely má připravit instalační skript.

### Úsporný náhled pro web

`CameraManager.preview_frame(id)` vytváří JPEG jen na vyžádání a cachuje jej
nejméně 1 / `EDGE_WEB_PREVIEW_FPS` sekundy. `EdgeApplication.camera_preview(id)`
připojí anotace a časy; staré anotace skryje. Data jsou bytes a metadata, nejsou
JSON serializovatelným HTTP tělem. Budoucí adaptér vrátí obraz jako `image/jpeg`
a metadata samostatně. Volání patří do stejného řídicího vlákna jako `poll()`;
autentizovaný síťový server/frontend ještě není implementovaný. Výchozí je
480 px / 5 snímků za sekundu / JPEG 45. Tento resize nikdy nemění originální
kamerové pole, vstup modelu nebo ukládané PNG. OpenCV GUI má vlastní obnovování.
Lokální GUI cílí na 30 sn/s, s odečtením času vykreslení od intervalu. Log uvádí
i počet skutečně nových snímků pro každou kameru a nejdelší mezeru GUI;
30 překreslení stejného obrazu neznamená 30 nových snímků kamery. USB po
nastavení MJPG/rozlišení žádá 30 sn/s, ovladač ale může hodnotu odmítnout.

### Lokální archiv

`ProfileStore` drží paměťový dokument `{"profiles": [...]}` a mapu `indexes`.
Jeden proces je vlastníkem úložiště; workerová vlákna zapisují pod společným
`RLock`, po jejich ukončení zapisuje main. Drahé embeddingy probíhají mimo
galerijní zámek; finální recheck série a případné založení profilu jsou společná transakce.

```text
observe() nebo update_person()
└─ _save_observation()
   ├─ _prepare_profile()         → nový profil nebo pracovní kopie známého
   ├─ _replacement()             → slot pro přidání/náhradu, nebo None
   │  └─ _extra_replacement()    → výběr doplňku, pokud nerozhodl hlavní pohled
   ├─ připravit vzorek, role a representative_image
   ├─ _commit_profile()
   │  └─ _write_sample()         → nový PNG tváře + případný portrét, potom JSON
   │     └─ _write()             → dočasný JSON, pak nahrazení původního souboru
   └─ _remove_replaced_sample()  → starou tvář/portrét odstranit až po úspěšném zápisu
```

`slot = None` znamená, že identitu můžeme znát, ale nechceme další fotografii.
Uchovávají se čtyři hlavní pohledy (front/left/right/above) a až 16 doplňků,
celkem nejvýše 20 vzorků, nejvýše pět pro každý hlavní pohled. Opakované podobné
fotky se odmítají pomocí dHash a popisu změn natočení, viditelné geometrie úst
a jasu. Výraz se neoznačuje za emoci. Interval uložení je nejméně 0,5 s;
20 je horní limit, nikoli počet vynucený při jednom průchodu.
Nové PNG jsou původní dekódované pixely výřezu, bez zvětšování, retuše a rámečků.
Při současném ověřeném záběru ramen se ukládá i `context_path` a relativní body
portrétu; obě fotografie tvoří jeden vzorek. Staré JPEG jsou stále čitelné.
Při selhání zápisu se obě nové fotografie uklidí a původní zůstanou zachované.
`touch()` mění pouze `last_seen` a příznak `dirty`; `flush()` ukládá změněné časy
nejvýše po stanoveném intervalu. Vybraný nový vzorek se ukládá hned.

`match()` porovnává nový embedding se všemi vzorky osob. Pro každou osobu vezme
nejmenší cosine distance a seřadí osoby od nejlepší. Shoda musí projít prahem
a mít dostatečný odstup od druhé osoby. Cosine distance není procento jistoty.
Do 0,30 včetně může jít o shodu; nad 0,30 a pod 0,65 se výsledek odloží jako
nejistý. Od 0,65 se může začít sbírat série pro novou osobu. Vzdálenost se vrací
i při odmítnuté shodě; pouze prázdná galerie vrací `None`. Prahy jsou neověřené
heuristiky a musí se kalibrovat na vlastních scénách. Stejná délka vektorů
neumožňuje porovnávat různé modely; zde zůstává původní Facenet512 / base.

## 6. Složitější proměnné a jejich tvary

| Proměnná / typ | Přesný význam |
| --- | --- |
| `self` | Aktuální instance třídy; `self.source` je stav této aplikace. |
| `settings` | `Settings`, společné neměnné nastavení; položky mají komentáře v `config/settings.py`. |
| `frame`, `crop`, `display` | NumPy pole `[výška, šířka, 3]` v BGR. Celý vstup / výřez obličeje / samostatný náhled. |
| `box`, `(x, y, w, h)` | Levý horní roh a šířka/výška v původních pixelech, nikoli dvojice rohů. |
| `x1`, `y1`, `x2`, `y2` | Rohy oříznuté hranicemi obrazu; dolní/pravá hranice se do Python řezu nezahrnuje. |
| `scale_x`, `scale_y` | Násobky přepočtu souřadnic; u detektoru zpět na originál, u náhledu do menšího obrazu. |
| `observation` | `FaceObservation`: výřez, box, confidence, body tváře a případně již spočtená kvalita. |
| `candidate` | `FaceCandidate`: výřez, box, kvalita a hotový embedding. |
| `keypoints` | Mapa jména bodu → `(x, y)`, např. `nose`, `left_eye`, `right_eye`. |
| `quality` | Základní kvalita a `well_exposed`; po kontrole modelu také `occlusion_checked`, `occluded`, `face_visibility`, `rejection_reason`. |
| `score`, `usable` v kvalitě | Heuristické skóre 0–1 a bool splnění všech podmínek kvality. |
| `view` | `left/front/right/above/unknown`; hrubý odhad, nikoli měřený úhel hlavy. |
| `fingerprint` | 64bitový dHash jako 16 hex znaků. Porovnává vzhled fotografií. |
| `embedding`, `vector` | Číselný popis tváře; pro Facenet512 má 512 hodnot. `vector` bývá NumPy podoba pro výpočet/validaci. |
| `now`, `observed_at` v pipeline/store | Skutečný `datetime` v UTC pro časy v JSON. |
| `timestamp`, `published_at` | `monotonic()` sekundy pro intervaly / čas vstupu posledního hotového výsledku. Nejsou kalendářní datum. |
| `now` v trackeru | Monotonic sekundy, na rozdíl od `now` v úložišti; význam je uvedený u metod. |
| `track_id`, `person_id` | Dočasné číslo sledování v tomto běhu / trvalé místní ID profilu `person-0001`. |
| `tracks` | Mapa `track_id → Track`, pouze v paměti. Ztráta tracku neprokazuje odchod člověka. |
| `evidence`, `match_person`, `match_votes`, `match_history` | Embeddingy nové osoby / kandidát známého ID / počet jeho shod / omezené pokusy s časem, ID a váhou, bez fotografií. |
| `next_recognition`, `next_quality` | Nejbližší povolený monotonic čas dalšího výpočtu příslušného kroku. |
| `missed_since`, `last_seen` v Track | Začátek skutečně chybějící detekce / čas poslední přiřazené detekce. |
| `head_box`, `head_velocity` v Track | Oblast hlavy a její vlastní vyhlazený pohyb; při změně rozsahu těla zůstává samostatnou kotvou. |
| `scores`, `possible` v trackeru | Mapa `(track_id, index detekce) → skóre`; pohybově přípustný překryv hlavy/těla, následně jednoznačné pohybové a tělesné návaznosti. |
| `ambiguous_tracks`, `blocked_observations` | ID nejasných tracků / indexy detekcí, které se při nejasnosti nesmějí přiřadit. |
| `assigned`, `assigned_tracks`, `assigned_observations` | Přiřazení indexu na track / použitá ID / použité indexy detekcí. |
| `scores` ve store | Seřazené dvojice `(nejlepší distance osoby, index profilu)`; význam se liší od trackeru. |
| `index`, `indexes` ve store | Pozice osoby v seznamu / mapa `person_id → index`. |
| `distance`, `ambiguous` v matchingu | Cosine distance nejlepší přijaté shody / nedostatečný odstup druhé osoby. |
| `samples`, `primary`, `extras` | Vzorky profilu / mapa hlavního pohledu na index vzorku / indexy doplňků. |
| `near_duplicates`, `duplicate_extras` | Indexy podobných fotek stejného pohledu / jejich část patřící mezi doplňky. |
| `slot`, `previous`, `entry` ve store | Index přidání/náhrady / cesta nahrazované fotky / nový slovník vzorku. |
| `relative`, `file`, `directory` | Relativní cesta v JSON / ověřená absolutní cesta fotografie / složka osoby. |
| `profile`, `updated`, `self.data` | Pracovní profil / kopie budoucího celého dokumentu / přijatý dokument v paměti. |
| `dirty`, `last_flush` | Neuložená změna časů / UTC datum posledního zápisu. |
| `pending` ve workeru | Slovník `camera_id` → jediná čekající trojice `(frame, observed_at, timestamp)`. |
| `next_process` | Slovník nejbližších povolených začátků výpočtu pro jednotlivé kamery. |
| `camera_epochs` | Generace online zdrojů; starý výsledek nesmí přejít do nového připojení. |
| `condition`, `thread` | Zámek s čekáním/probouzením / objekt vlastního vlákna. |
| `labels`, `events` | Popisky `[(box, text, state)]` / události změn identity a vzorků. |
| `stats`, `previous`, `delta` v metrikách | Kumulativní čítače / jejich minulá kopie / přírůstky za interval. |
| `dropped` | Celkový počet přepsaných čekajících snímků workeru; nezahrnuje přepisy v RTSP čtečce. |
| `stage`, `exit_code` | Fáze pro hlášení chyby / konečný stav běhu 0 nebo 1. |

`PipelineResult`, `WorkerSnapshot` a `MatchResult` jsou `NamedTuple`: jeden logický
výsledek s pojmenovanými položkami. Zachovávají původní rozbalení i indexování.
Například `result.labels` je stejný obsah jako první položka dvojice z pipeline.
Metody provádějící příkaz běžně vracejí `None`. Více předčasných `return` větví
znamená různé možné výsledky jednoho volání, nikoli několik současných výstupů.
Jednoduché výpočty zůstávají funkcemi; nepotřebují třídu bez vlastního stavu.

## 7. Ukončení a místa, kde začít při úpravách

`run()` má `finally: _shutdown()`, tedy úklid i po chybě nebo Ctrl+C:

1. `_close_source()` zastaví příjem RTSP.
2. `_close_worker()` zahodí čekající vstup a počká na právě běžící výpočet.
3. `_flush_store()` vynutí zápis změněných časů, až když je worker přestal měnit.
4. Zavřou se okna OpenCV. Kamera se fyzicky nevypíná.

Násilné ukončení procesu nebo výpadek napájení tento úklid nezaručuje.
Automatický reconnect streamu není implementovaný.

| Chci změnit / pochopit | Začnu zde |
| --- | --- |
| Pořadí startu, náhled, klávesnici, ukončení | `edge/main.py`, třída `EdgeApplication` |
| Adresu kamery a číselné prahy | Lokální `edge/config/.env` a `config/settings.py` |
| Příjem a odpojení videa | `cameras/source.py`, `RTSPSource` |
| Předávání snímků, pauzy a metriky | `vision/live.py`, `LiveWorker` |
| Pořadí zpracování a potvrzení identity | `vision/pipeline.py`, `VisionPipeline` |
| MTCNN, výřezy a Facenet512 | `vision/faces.py`, `FaceProcessor` |
| Kvalitu fotky, odhad pohledu a dHash | `vision/quality.py` |
| Model viditelných částí tváře a odmítnutí zakrytého výřezu | `vision/occlusion.py`, `OcclusionEvaluator` |
| Track ID, IoU a prostorové přiřazení | `vision/tracking.py`, `FaceTracker` |
| Pohyb rámečku mezi detekcemi pouze pro náhled | `vision/tracking.py`, `PreviewTracker` |
| Vstup příkazů budoucího backend klienta | `EdgeApplication.apply_command()` → `LiveWorker.apply_command()` |
| Matching, výběr vzorků a bezpečné uložení | `vision/profiles.py`, `ProfileStore` |

Pro krokování nastav breakpoint do `_preview_loop()` za `source.read()`,
do `VisionPipeline.process()` a potom do `_resolve()` / `_improve_known()`.
Debugger ukazuje různé zásobníky pro jednotlivá vlákna; pozastavení ovlivní jejich časování.

## 8. Vstup pro budoucí backend a nastavení zařízení

Budoucí síťový klient získá referenci na běžící `EdgeApplication` a po ověření
zprávy zavolá její `apply_command()`. Připravená operace má tento formát:

```python
app.apply_command({"operation": "set_vision", "face_recognition_enabled": False})
# {"status": "accepted", "vision_enabled": True, "face_recognition_enabled": False}

app.apply_command({"operation": "set_vision", "vision_enabled": False})
app.apply_command({"operation": "set_vision", "vision_enabled": True,
                   "face_recognition_enabled": True})
```

`app` zde znamená tutéž instanci, jejíž `run()` běží. Před přípravou workeru
příkaz vyvolá `RuntimeError`. Hodnoty přepínačů musí být skutečné bool; neznámá
operace, další klíče, text `"false"` nebo číslo `0` vyvolají `ValueError` beze změny.
V JSON se použijí `true` / `false`. Není tu shell ani dynamické spouštění kódu.

`accepted` potvrzuje přijetí požadovaného stavu, ne ukončení rozpracované inference.
Ta může dokončit aktuální změny profilu; nové nastavení se použije před dalším
snímkem. Příkazy se slučují do posledního požadovaného stavu. Starý výsledek
se po změně nesmí znovu objevit v náhledu. Přepnutí ruší dočasné vazby identit,
aby po zapnutí nevycházely z polohy člověka před vypnutím. Uložené profily zůstávají.

Je připravený pouze vstup uvnitř EDGE procesu. Síťový přenos, autentizace,
persistence příkazů, zařízení/kamery a backend API se tímto neimplementují.
Přepínače nejsou příkazy k vypnutí fyzické kamery; RTSP se dál přijímá.

Počáteční nastavení se načítá z prostředí / `edge/config/.env`:

| Proměnná | Výchozí | Účel |
| --- | --- | --- |
| `EDGE_PREVIEW_ENABLED` | `1` | `0` = běh bez OpenCV okna |
| `EDGE_PREVIEW_TRACKING_ENABLED` | `1` | Optický tok pouze pro náhled |
| `EDGE_PREVIEW_MAX_CAMERAS` | `9` | Kamer na stránku GUI (1–25), N/P přepíná stránky |
| `EDGE_PREVIEW_FPS` | `15` | Nejvýše obnovení GUI za sekundu (1–60), neomezuje inference |
| `EDGE_VISION_WORKERS` | podle CPU, max. `2` | Strop fondu (1–32); aktivní souběh se přizpůsobuje počtu online kamer |
| `EDGE_INFERENCE_THREADS` | polovina CPU, max. `4` | Společný intra-op pool TensorFlow (1–32), inter-op má 1 |
| `EDGE_RTSP_DECODER_THREADS` | `1` | Maximální počet FFmpeg dekodérových vláken na kameru (1–16) |
| `EDGE_VISION_ENABLED` | `1` | Detekce a navazující výpočty |
| `EDGE_FACE_RECOGNITION_ENABLED` | `1` | Embeddingy, matching a profily |
| `EDGE_DETECTION_WIDTH` | `960` | Maximální šířka vstupu MTCNN, 160–1920 px |
| `EDGE_PREVIEW_WIDTH` | `960` | Maximální šířka GUI, 160–1920 px |
| `EDGE_WEB_PREVIEW_WIDTH` | `480` | Šířka samostatného JPEG pro budoucí HTTP adaptér |
| `EDGE_WEB_PREVIEW_FPS` | `5` | Maximální četnost tvorby JPEG na kameru, 1–15 |
| `EDGE_WEB_PREVIEW_QUALITY` | `45` | Kvalita webového JPEG, 20–90 |
| `EDGE_BODY_ENABLED` | `1` | Detekce postavy a ramen; vyžaduje oba modely OpenCV Zoo |
| `EDGE_BODY_INTERVAL` | `0.5` | Minimální interval detekce postavy na kameru, 0,1–10 s |
| `EDGE_EYES_ENABLED` | `1` | Doplňující korekce očí pomocí FaceMesh V2; model ze `scripts/download_eye_model.py` |
| `EDGE_EYE_INTERVAL` | `0.25` | Minimální prodleva mezi korekcemi očí společně pro všechny kamery, 0,1–10 s; pomalý výpočet ji prodlouží |
| `EDGE_FRAME_SELECTION_WINDOW` | `0.4` | Okno výběru nejlepšího záběru před embeddingem, 0–0,5 s; 0 vypne čekání |
| `EDGE_PROCESS_INTERVAL` | `0` | 0 = bez umělé pauzy, kladná hodnota omezuje četnost jedné kamery (0–60 s) |
| `EDGE_USB_SCAN_LIMIT` | `4` | Automatické ověření lokálních indexů 0 až limit-1; 0 vypne hledání |
| `EDGE_USB_WIDTH` / `EDGE_USB_HEIGHT` | `1280` / `720` | Požadovaný nativní rozměr fyzické webkamery; ovladač jej nemusí přijmout |
| `EDGE_CAMERAS` | `[]` | JSON konfigurace dalších USB/RTSP kamer, příklady v `.env.example` |

Notebook s 8 GB RAM používá výchozí hodnoty. Pro Raspberry Pi 5 je připravený
nativní běh bez GUI; rozlišení 640 a interval 0.5 s jsou možné hodnoty k měření,
nikoli ověřené optimální nastavení. Menší detekční obraz může zhoršit detekci
vzdálených tváří. Výřezy pro embeddingy a fotografie stále pocházejí z originálu.
Kompatibilita všech pinovaných Python závislostí na ARM64 ani FPS na Pi zatím
nebyly ověřené. Existující virtualenv z Windows se na Linux nekopíruje.

Aktuální regresní testy jsou v `tests/test_edge_runtime.py` mimo runtime složku EDGE:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Testy starého jednokamerového GUI mají náhrady `RTSPSource` a workeru a neověřují
novou mřížku ani CameraManager. Při změně přehledu 2026-11-17 nebyly testy vytvářené
ani spouštěné; aktuální ověření popisuje `PROJECT_STATE.md`.

### Přehled kamer pro budoucí frontend

`cameras/manager.py` spravuje připojení a dostupnost, `cameras/preview.py` pouze
zobrazuje lokální okno. Přehled tak může později převzít frontend bez přepisování
kamerového příjmu. Načítání snímků nevyžaduje žádné OpenCV okno.

`EdgeApplication.camera_status()` vrací JSON kompatibilní strukturu:

```json
{
  "checked_at": "2026-11-17T10:00:00+00:00",
  "supported_connections": ["usb", "rtsp"],
  "configured_count": 1,
  "online_count": 1,
  "discovering": false,
  "cameras": [
    {
      "id": "webcam-front", "name": "Webkamera", "type": "usb",
      "configured": true, "discovered": false,
      "connection": "USB / lokalni index 0",
      "status": "online", "available": true,
      "message": "Prijimam aktualni obraz.",
      "last_frame_at": "2026-11-17T10:00:00+00:00",
      "width": 640, "height": 480
    }
  ]
}
```

`checking` čeká na první snímek, `online` potvrzuje aktuální obraz a `offline`
znamená chybu nebo více než 3 s bez aktuálního obrazu. Konkrétní příčinu
(odpojení, obsazená kamera, oprávnění, síť či účet) samotný OpenCV výsledek nerozliší.
Lokální zdroje se od 17. 11. 2026 ověřují inventářem OS: DirectShow DevicePath
hardwaru ve Windows (`windows_devices.ps1`) a sysfs na Linuxu (`devices.py`).
Virtuální/neověřené zdroje se neotevírají. Inventář se aktualizuje na pozadí po 15 s.
Snapshot navíc uvádí `ignored_virtual_count` a případnou `discovery_error`.
Při chybě ověření se nezačnou bez rozlišení otevírat všechny indexy.
`online` potvrzuje příjem snímků, nikoli jejich vizuální kvalitu.
Opakované připojování ponechá nedostupnou kameru ve stavu `offline` až do příjmu obrazu.
Automaticky nalezené USB zdroje se zobrazí po prvním úspěšném snímku a zůstávají
v přehledu do konce běhu. Pro zobrazení i po restartu bez připojení je přidej do
`EDGE_CAMERAS`. Lokální index není trvalá hardwarová identita.

Snapshot vytváří řídicí vlákno po `poll()`; budoucí síťový adaptér má přebírat tento
hotový snapshot. Kontrakt neobsahuje účet, heslo, úplnou RTSP URL ani obrazová pole.
Přenos náhledů je samostatný budoucí API úkol. Síťový endpoint a jeho autentizace
zatím nejsou implementované; frontend ani backend neimportují aplikační kód EDGE.

## 9. Automatické zakládání návštěvníků a kontrola zakrytí

Aktualizace 27. 11. 2026: plně ověřený, dobře exponovaný záběr s q≥0,70
může založit osobu po delší konzistentní sérii. Pokud série obsahuje q<0,80,
první profil vyžaduje pět přijatých embeddingů za nejméně 1 s a další nová
osoba v neprázdné galerii sedm za nejméně 3 s. Série samých q≥0,80 používá
původní 3/0,6 s a 5/2 s. Použitelný slabší mezisnímek se nezapočítá, ale
nemusí zahodit celou sérii; mezera mezi přijatými důkazy smí být do 2 s.
Nepoužitelná/zakrytá tvář, výpadek tracku, jiný embedding a špatná expozice
nadále důkazy ruší. Matching a mez pro novou osobu se nemění.

Cílem je první potvrzení do 15 s při vhodném záběru. Po překročení této
doby náhled zobrazí skutečný důvod čekání; nejde o časem vynucené potvrzení.
Izolované přehrání uloženého USB výřezu s reálnými modely vytvořilo první
profil za 9,22 s, včetně 7,03 s přípravy modelu, z pěti embeddingů q=0,778.
Jedno rozpoznávací vlákno a jeden TensorFlow thread; bez MTCNN nad celým
obrazem, živé kamery a pózy. To není záruka času při skutečném pohybu/více lidech.

Aktualizace 17. 11. 2026: čitelný pohled shora `above` má vlastní hlavní vzorek
v rámci limitu 20 fotek. Identifikace i výběr vzorku používají zarovnání pěti bodů
z `vision/alignment.py` a expozici kolem očí, nosu a úst. Staré vektory zůstávají,
nové vzorky mají značku předzpracování. Nově stačí tři konzistentní pozorování
za nejméně 0,6 s u silné série q≥0,80; matching 0,30 a odstup 0,05 zůstávají. Opěrný pohled
může být zepředu nebo shora. Podrobná příčina a primární zdroje jsou v
[rozboru pohledu shora](FACE_RECOGNITION_REVIEW.md). Následující starší popis
frontálního pohledu a původní expozice je touto změnou upřesněný.

Automatické zakládání zůstává povolené. Neurčená identita je ale samostatný
výsledek: hraniční podobnost, zakrytí, nevhodné světlo nebo chybějící důkazy
nesmějí automaticky znamenat novou osobu.

Model zakrytí nainstaluj jednou podle [návodu a licence](../edge/models/README.md).
Používá existující OpenCV DNN; neinstaluje celé OFIQ, TensorFlow se tím nemění.
Váhy chybějící nebo vracející neplatný výstup znamenají chybu, ne obejití kontroly.

`face_visibility` je nejnižší poměr pixelů označených modelem jako viditelná tvář
v okolí pěti bodů MTCNN. Výchozí hranice 0,70 není pravděpodobností správné identity.
Používáme vlastní zarovnání pěti bodů MTCNN a vyhodnocení regionů, nikoli plný postup zarovnání
a kalibrované metriky ISO OFIQ. Přesnost pro ruce, roušky, vlasy, výraz a úhly
nebyla na této kameře změřená. Tento modul neměří hloubku a negarantuje rozpoznání
zakrytého člověka. Také neprovádí zarovnání ani migraci starých embeddingů identity.

Nové scénáře v `tests/test_identity_quality.py` ověřují zakládání a odkládání
profilů, přerušení důkazů a práci se syntetickými segmentačními maskami.
Přesnost skutečné neuronové segmentace vyžaduje vlastní záběry oprávněných účastníků.
Už existující duplicity se automaticky neslučují ani nemažou.

Před úklidem 10. 11. 2026 prošlo 51 simulovaných testů bez připojení kamery.
Testy jsou nyní v `TRASH/edge-cleanup-2026-11-10/edge/tests/` s příponou
`.py.disabled`. Návod k obnovení je v README stejného archivu.
Po obnovení do `edge/tests/` je spustíš takto:

```powershell
.\edge\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s edge/tests -q
```

Tyto testy ověřují logiku a simulované chyby. Funkčnost fyzické kamery,
přesnost rozpoznávání a skutečné FPS vyžadují samostatné živé ověření.
