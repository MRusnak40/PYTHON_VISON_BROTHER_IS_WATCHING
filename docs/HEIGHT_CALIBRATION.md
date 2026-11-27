# Návrh kalibrace výšky – měření zatím bez implementace

Datum 2026-11-18. Jeden snímek místnosti a rozměr náhodného předmětu nestačí
automaticky k určení výšky člověka kdekoli v místnosti. AI může navrhnout
referenci; metrickou platnost určuje geometrie, potvrzené rozměry a ověření.

## Nejmenší realizovatelná první verze

Začít **omezenou měřicí rovinou**, například označeným místem u svislé zdi,
nikoli slibem měření celé místnosti z jedné fotografie.

1. Na výslovné zadání z 2026-11-18 má budoucí integrace při nalezení nové
   kamery automaticky ověřit několik čerstvých snímků a vybrat jeden ostrý
   kalibrační snímek, přednostně bez lidí. Při nefunkčním či rozmazaném obrazu
   nic neposílat. Jednou pro konkrétní kameru a verzi jejího pohledu, ne každý
   snímek či každé připojení; nezneplatňovat potvrzenou kalibraci výpadkem sítě.
2. Jednorázová externí AI navrhne identifikaci předmětu a jeho viditelné rohy.
   Automatické odeslání je tímto zadáním požadované, jeho propojení však ještě
   není implementované. Před dotazem musí budoucí agent ověřit limity Codexu
   a denní rozpočet projektu maximálně 20 % celkového denního přídělu účtu.
   Dodatečně se hlídá i malý zůstatek účtu. Při nedostatku nebo neznámém stavu snímek
   neodeslat; omezení nesmí zastavit lokální náhled/tracking.
3. Vyhledávání použije oficiální produktovou stránku, například IKEA, a vrátí
   výrobkové číslo, variantu, odkaz a konkrétní rozměry. Název podobné skříně
   není potvrzení rozměrů; rozlišovat rozměr výrobku, obalu a viditelné části.
4. Uživatel potvrdí správný výrobek a variantu, ideálně zkontroluje rozměr
   metrem, a ručně opraví čtyři rohy známého obdélníku. Předmět musí poskytnout
   referenci ve stejné svislé rovině jako budoucí body hlavy a chodidel.
5. OpenCV spočítá transformaci této roviny do souřadnic v centimetrech.
   Homografie vyžaduje nejméně čtyři odpovídající body v obecné poloze;
   čtyři body na přímce nejsou kalibrace. Předem musí být dostatečně odstraněné
   zkreslení objektivu, případně musí být jeho vliv ověřeně malý v dané zóně.
6. Označí se povolená měřicí zóna a kalibrace se fyzicky ověří nezávislou
   známou délkou či stojícím oprávněným účastníkem. Bez tohoto ověření se
   výsledek uvádí jako nekalibrovaný odhad, nikoli ověřené centimetry.

Při následném měření musí být člověk vzpřímený a viditelný od skutečného
vršku hlavy až po podlahový kontakt chodidel, v téže kalibrované rovině.
Homografie pak převede oba body do roviny a jejich svislý rozdíl může dát
výšku. Obuv, vlasy, sklon hlavy a postoj vytvářejí další chybu. Nos, odhad
krku ani ramena nejsou vršek hlavy; ze současných tří tělesných bodů se
celková výška měřit nedá.

V praxi musí být měřicí rovina/zóna určena fyzickým uspořádáním, nestačí jen
nakreslený polygon v obrazu: různé hloubky se mohou promítat do stejného místa.
Bez ověřeného prostorového omezení první verze měření odmítne. Lepší referencí
než automaticky poznaná IKEA skříň je ručně změřená stupnice nebo kalibrační
obdélník přímo v měřicí rovině; AI identifikace pak není nutná.

Vychází z [OpenCV homografie pro rovinnou scénu](https://docs.opencv.org/4.x/d9/dab/tutorial_homography.html).
Výše uvedená omezená zóna je vlastní návrh použití, ne tvrzení o hotové funkci.

## Pro měření v různých hloubkách místnosti

Podlahová homografie sama neurčuje výšku svislého člověka. Pro rozšíření je
potřeba znát vnitřní parametry kamery `K`, zkreslení a její polohu/orientaci
v metrické scéně. Nejjednodušší důvěryhodný postup je jednorázová kalibrace
objektivu s deskou z více pohledů a potom umístění známé desky do podlahové
roviny. Pózu desky/kamery lze řešit přes `solvePnP` při známých 3D rozměrech
a korespondencích v obrazu. [OpenCV PnP](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html).

Paprsek pro chodidlo se protne s ověřenou podlahou. Paprsek k vršku hlavy se
porovná se světovou svislicí nad bodem chodidla. Výška může vyjít z této
geometrie, ale při neprotnutí, odklonu, zakrytí nebo velké reprojekční chybě
se výsledek odmítne. Schody, nerovná podlaha, sezení a silný předklon nejsou
stejný model scény. Jedna AI domněnka o velikosti nábytku tyto údaje nenahradí.

Ani 3D „world landmarks“ z monocular pose modelu nejsou sama o sobě ověřená
metrická kalibrace této kamery a konkrétní osoby. Nepřevádět je bez validace
na údaj, že člověk skutečně měří konkrétní počet centimetrů.

## Co později uložit ke kameře

Návrh metadat, bez nové databázové tabulky v tomto kroku:

- Stabilní ID kamery, verze kalibrace, čas, autor potvrzení a stav
  `proposed` / `confirmed` / `validated` / `invalidated`.
- Originální rozlišení, ořez, natočení, zoom/objektiv a identifikace streamu.
- Odkaz/ID referenčního výrobku, varianta, rozměry v cm, zdroj rozměrů a
  informace, které údaje uživatel skutečně potvrdil nebo přeměřil.
- Rohy reference, rovina/zóna a transformace; pro plnou verzi také `K`,
  distortion a extrinsics. K tomu validační chyby a naměřené omezení přesnosti.
- Ověření má být oddělené od skóre AI identifikace předmětu.

Přesun kamery, změna zoomu, ořezu nebo orientace kalibraci zneplatní; samotná
změna rozlišení dovoluje přepočet jen při zachovaném výřezu/zorném poli.
AI návrh nesmí přepsat potvrzené údaje bez souhlasu. Po ověření se výsledek
spravuje centrálně u kamery, EDGE dostane malou lokální cache konfigurace.

## Zátěž a výsledek

### Připravený úsporný kontrakt

`backend/app/camera_analysis.py` obsahuje krátký prompt a JSON schema;
autentizovaný `/coding/camera-analysis-contract` je vrátí jen při povolené
spotřebě. Vrací se například pouze:

```json
{"image":"ok","refs":[{"name":"dveře","xyxy":[100,120,350,960],"h_cm":null,"w_cm":null}]}
```

Nejvýše tři reference; `xyxy` je ohraničení v souřadnicích 0–1000, nikoli
metrická kalibrace či přesné čtyři rohy pro homografii. Rozměry jsou `null`,
dokud nepřijde důvěryhodný rozměr reference v samostatných vstupních metadatech.
Model nesmí z podobnosti výrobku nebo „běžné výšky dveří“ vyrobit ověřený
rozměr. První levné kolo nepoužívá vyhledávání ani nástroje; ověření konkrétního
výrobku a uživatelské potvrzení zůstávají zvláštním krokem. `image` rozlišuje
`ok`, `blurred`, `dark`, `empty`; při nekvalitním snímku má být `refs:[]`.
Konečný backendový příjem musí kromě schématu ověřit pořadí souřadnic,
souhlas vrácených rozměrů s ověřeným vstupem a prázdné reference při vadném
obrazu. Samotné JSON schema tyto vzájemné podmínky nevyjadřuje.

Kontrakt určuje nejvýše 1200 bajtů výsledku, nulové automatické AI retry a
jeden souběžný požadavek; toto jsou požadavky pro dosud neimplementovaný
odesílač/příjemce, nikoli nyní ověřené limity modelu. App-server nepodporuje
tvrdé omezení `max_output_tokens` na turn. Žádný snímek se tímto kontraktem
sám neodesílá. Podmínky a nedostupné podklady pro 20% denní rozpočet jsou
v `docs/CODING_TASKS_API.md`. Dokud není ověřitelný příděl a účtování projektu,
backend nové požadavky nepovolí ani po doplnění procent zbývajících na účtu.
Nehodnotí se identita lidí ani jejich výška z fotografie místnosti. Pohyb
osob řeší lokální tracking a výběr kvalitních vzorků, ne opakované cloudové
dotazy z každého snímku. Geometrické měření výšky stále není implementované.

Vyhledání výrobku a externí AI proběhnou jednorázově mimo EDGE. Za běhu
se počítá jen geometrie a výběr vhodného pozorování, nikoli nové hledání
v katalogu při každém snímku. Pro zjištění hlavy/chodidel se později využije
řídká póza či maska vhodného modelu; žádný nový model se zde nezavádí.

Budoucí výstup by měl uvádět odhad, ověřený interval chyby a důvod odmítnutí.
Konkrétní přesnost v cm nyní neznáme. Záměrně nepřidáváme kódem generované
„±2 cm“ ani zdánlivě jisté číslo, když geometrie nebo viditelnost nestačí.
