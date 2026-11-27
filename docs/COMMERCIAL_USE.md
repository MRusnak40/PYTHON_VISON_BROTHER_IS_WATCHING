# Komerční použití projektu

Kontrola sestavy: 2026-11-17; doplnění rešerše: 2026-11-18. Cílem je možnost komerčního použití a prodeje softwaru
bez placených licencí převzatých komponent. Tato zásada je zapsaná v `AGENTS.md`.
Níže je doložený stav a otevřené položky, nikoli potvrzení hotového distribučního
balíku nebo úplné právní vypořádání všech komponent a trénovacích dat.

## Poslední změny

Rozdělení priorit, hledání cíle z explicitně vybrané fotografie a reset
2026-11-27 nepřidávají vision knihovnu ani váhy. Používají stávající
FaceNet/OFIQ/MTCNN a vlastní Python kód. Import využívá již připnutý Pillow
12.3.0 pro kontrolu rozměrů a orientaci fotografie; místní distribuční
`pillow-12.3.0.dist-info/licenses/LICENSE` potvrzuje MIT-CMU a obsahuje také
oznámení binárních součástí, která je při dodání nutné zachovat.
Dialog využívá Tkinter a systémové Tk 8.6; místní
`Python312/tcl/tk8.6/license.terms` povoluje použití/distribuci při zachování
oznámení. Nevzniká požadavek přibalovat celé vývojové prostředí. Tato kontrola
není schválením nového distribučního balíku ani vyřešením dřívějších otevřených
podmínek konkrétních FaceNet vah. Fotografie uživatel volí jako vlastní data;
aplikace je automaticky nestahuje z cizích služeb.

Asynchronní rozpoznávací fond a rozšíření více osob 2026-11-27 používají
vlastní Python threading a již přítomné modely/knihovny. Menší nativní
regiony používají existující parametr MTCNN; neproběhlo převzetí dalšího
trackovacího/re-identifikačního modelu ani vah. Licenční stav komponent
a dřívější otevřené položky se touto změnou nemění.

Rozšíření 2026-11-27 pro dobu pozorování, krátké zakrytí, hlídání shodných
obrazů a snímky celé postavy používá vlastní kód, standardní Python SQLite,
hashlib/uuid a již přítomné OpenCV/NumPy. Z již zapojeného modelu pózy se
čtou také kyčle, kotníky a chodidla; model ani jeho váhy se nemění.
Barvy trupu jsou vlastní hrubá HSV heuristika. Samostatný model klasifikace
bundy/mikiny/pruhů/potisku nebyl převzat ani schválen; tato náročnější část
je podle zadání odložená. Nevznikla nová závislost nebo licenční povinnost
z převzetí dalšího modelu. Dřívější otevřené licenční položky zůstávají platné.

Rozšíření 2026-11-18 nepřidává knihovnu ani nové váhy: barvy a tracking používají
existující OpenCV/NumPy, základ coding API stávající FastAPI/Pydantic a Python
standardní knihovnu. Porovnání dalších modelů je v [doporučení modelů](MODEL_RECOMMENDATIONS.md).
Technicky preferovaný YuNet/SFace zůstává návrhem; u SFace trvá otevřená otázka
původu trénovacích dat konkrétního checkpointu vedle jeho Apache-2.0 licence.
[Upstream diskuse](https://github.com/opencv/opencv_zoo/issues/318).

OSNet/Torchreid má MIT kód, ale autor u zveřejněných předtrénovaných modelů
výslovně uvádí research použití kvůli omezením dat. Tyto váhy nejsou schválená
bezplatná komerční součást. [Vyjádření autora](https://github.com/KaiyangZhou/deep-person-reid/issues/520).
Ultralytics YOLO Pose v AGPL/Enterprise režimu se pro tento vlastní uzavřený
projekt nepřebírá bez dalšího zadání; AGPL sama prodej nezakazuje.
[Podmínky distributora](https://www.ultralytics.com/license).

Samostatný AuraFace v1 recognizer má Apache-2.0 a vydavatel uvádí komerční
trénovací zdroje, jejich úplný seznam ale nezveřejňuje. Je to alternativní
kandidát k prověření, ne schválení celého distribuovaného balíku dalších modelů.
[Model card](https://huggingface.co/fal/AuraFace-v1). Nic se nestahovalo,
neinstalovalo ani nepřidávalo do runtime; licence vlastního projektu se nemění.

Úpravy přehledu kamer, fyzického inventáře, zarovnání pěti bodů, expozice a pohledu
shora používají vlastní implementaci a již existující Python/NumPy/OpenCV.
Nepřidaly Python/npm závislost ani kód QMagFace,
InsightFace či UniFace. Následně výslovně zadaná detekce postavy/ramen přidává
dva modely MediaPipe z OpenCV Zoo pod Apache-2.0. Licence konkrétních adresářů
pokrývá všechny jejich soubory, tedy i váhy. Jejich pevné hashe, zdroje,
převzaté postupy a označení změn jsou v `edge/models/README.md` a `vision/body.py`;
stahovací skript ukládá úplnou licenci. Nevzniká nová Python/npm závislost.
Čtení dalších postupů a odkazy v rešerši nepřenášejí
licenci těchto repozitářů na vlastní projekt.

## Zkontrolované součásti

| Součást a aktuální verze | Doložené podmínky / stav |
| --- | --- |
| DeepFace 0.0.101 | Kód MIT, potvrzené místními metadaty a [licencí autora](https://github.com/serengil/deepface/blob/master/LICENSE). [README](https://github.com/serengil/deepface#licence) výslovně požaduje samostatnou kontrolu použitých modelů. |
| Facenet512, `facenet512_weights.h5` | Aktivní rozpoznávací váhy. DeepFace pro FaceNet 128d/512d odkazuje na [MIT licenci Davida Sandberga](https://github.com/davidsandberg/facenet/blob/master/LICENSE.md). [Distributor vah](https://github.com/serengil/deepface_models) současně uvádí dědění podmínek původních modelů. Přesná vazba místního H5 na výchozí checkpoint a související podmínky původu/trénovacích dat není v projektu doložená; položka zůstává k dořešení před komerčním dodáním. Nebyl zjištěn výslovný NC zákaz specificky pro tento místní soubor; nejde ale o plné schválení vah. |
| MTCNN 1.0.0 | Balíček MIT; jeho [setup.py](https://github.com/ipazc/mtcnn/blob/master/setup.py) zahrnuje tři váhy `.lz4`. Autor [uvádí původ vah](https://github.com/ipazc/mtcnn#citation); původní [MTCNN repo](https://github.com/kpzhang93/MTCNN_face_detection_alignment/blob/master/LICENSE) má také MIT. Zachovat oznámení obou autorů; neoznačovat tuto kontrolu za úplný audit trénovacích dat. |
| FaceExtraction / OFIQ ONNX | Licence konkrétního modelu dodaná distributorem i původní MIT text jsou v `edge/models/OCCLUSION_MODEL_LICENSE.md` a `FACEEXTRACTION_LICENSE.txt`. Soubor je ověřovaný hashí v instalačním skriptu. Pro tento model je doložené MIT oprávnění včetně prodeje při zachování oznámení. Netýká se automaticky ostatních OFIQ modelů. |
| MediaPipe person detection / pose estimation, OpenCV Zoo 2023mar | Oba konkrétní ONNX soubory i převzaté tensorové postupy: [person](https://github.com/opencv/opencv_zoo/tree/main/models/person_detection_mediapipe) a [pose](https://github.com/opencv/opencv_zoo/tree/main/models/pose_estimation_mediapipe) výslovně uvádějí Apache-2.0 pro všechny soubory daného adresáře. Zachovat `PERSON_POSE_LICENSE.txt`, zdroje a označení změn v `edge/models/README.md` a `vision/body.py`. Hashe ověřuje instalace i runtime. Nejde o nové schválení dosavadních vah identity FaceNet. |
| MediaPipe FaceMesh V2, komponenta float16/1 (2026-11-26) | [Oficiální model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Face%20Mesh%20V2.pdf) uvádí Apache-2.0 pro tento model. Extrahujeme pouze nezměněné landmarkové váhy, nikoli celý `.task` balík; hashe a původ v `edge/models/README.md`. Přiložené `FACE_MESH_LICENSE.txt` a `FACE_MESH_NOTICE.txt` je třeba zachovat při distribuci. Card popisuje původ dat a augmentace; nezávislý audit původních neveřejných dat neproběhl. Další MediaPipe SDK ani nové Python závislosti se nepřebírají. |
| opencv-python 5.0.0.93 | Obal MIT, OpenCV Apache-2.0. Místní metadata a [upstream](https://github.com/opencv/opencv-python#licensing) upozorňují na FFmpeg LGPL-2.1 a další přibalené komponenty; Linux GUI wheel obsahuje i Qt LGPL-3.0. Při distribuci zachovat odpovídající licence a splnit podmínky konkrétního wheelu. |
| TensorFlow 2.21.0, Keras / tf-keras | Zkontrolovaná místní metadata uvádějí permisivní licence (TensorFlow Apache-2.0). Nejde o oprávnění ke všem volitelně stahovaným modelům. |
| `lightdsa` 0.0.3, `lightecc` 0.0.7, `lightphe` 0.0.25, `retina-face` 0.0.18 | Metadata bez vyplněné licence byla doplněna kontrolou skutečných přibalených `LICENSE`: MIT. Samotné prázdné pole metadat není licenční zákaz. |
| `namex` 0.1.0, `python-dateutil` 2.9.0.post0 | Přibalené licence: Apache-2.0, respektive texty Apache-2.0 a BSD. Zachovat příslušná oznámení. |
| Backend `psycopg` a `psycopg-binary` 3.3.6 | Místní metadata: LGPL-3.0-only. Není to zákaz komerčního použití; konkrétní distribuce musí respektovat LGPL a licence přibalených knihoven. |
| `certifi` 2026.7.22 | MPL-2.0. Zachovat licenci a vyhodnotit případné úpravy/distribuci příslušných souborů. |
| Frontend `package-lock.json` | Nalezené deklarace: MIT, ISC, BSD-2/3-Clause, Apache-2.0, BlueOak-1.0.0, MPL-2.0 a CC-BY-4.0. `caniuse-lite` je CC-BY-4.0 a `minimatch` BlueOak-1.0.0; jejich deklarace neznamenají zákaz prodeje. Oznámení pro skutečně dodávaný frontendový build zatím nebyla sestavena. |

Kontrola prošla metadata 85 balíčků EDGE, 28 balíčků backendu a deklarace
licencí v npm locku. U výše vyjmenovaných nejasných metadat se četly přiložené
licence. Nejde o kontrolu každého vendorizovaného souboru, Docker/OS image nebo
budoucího distribučního artefaktu.

## Pozůstatek ve vývojovém prostředí

V EDGE `.venv` zůstává `pytapo` 3.4.26 a jeho závislost `python-kasa` 0.11.0.1
s [GPL-3.0-or-later](https://github.com/python-kasa/python-kasa/blob/master/LICENSE).
Nejsou v aktivním `edge/requirements.txt` a v aktivních aplikačních zdrojích se
neimportují. Samotná přítomnost ve vývojovém prostředí není důkaz, že by celý
vlastní projekt podléhal GPL. GPL také dovoluje prodej; řeší podmínky použití
a distribuce. Celé toto vývojové prostředí proto není připravený distribuční balík.
Při přípravě vydání použít čisté prostředí z aktivních požadavků, nikoli kopii `.venv`.
V této dokumentační úpravě se balíčky neodinstalovávaly a archiv se neměnil.

## Identifikace aktivních vah FaceNet512

- Místní soubor: `edge/.venv/.deepface/weights/facenet512_weights.h5`.
- Velikost: 94 955 648 bajtů.
- SHA-256: `3f76b5117a9ca574d536af8199e6720089eb4ad3dc7e93534496d88265de864f`.
- Zdroj uvedený v nainstalovaném `deepface/models/facial_recognition/Facenet.py`:
  [release asset](https://github.com/serengil/deepface_models/releases/download/v1.0/facenet512_weights.h5).
- [README původního FaceNetu](https://github.com/davidsandberg/facenet#pre-trained-models)
  uvádí různé checkpointy a různé datové sady; bez další evidence nelze tvrdit,
  který z nich přesně odpovídá místní konverzi. Hash identifikuje místní soubor,
  není dokladem vyřešených práv ani porovnáním s nově staženým release assetem.

## Co dořešit před komerčním dodáním

1. Uzavřít původ a podmínky konkrétních vah FaceNet512. Pokud nebude doložené
   vyhovující oprávnění, vybrat ověřenou alternativu; změna embeddingového modelu
   vyžaduje řízené přepočtení/obnovu vzorků a nové ověření prahů, nikoli přepnutí názvu.
2. Připravit konkrétní čistou distribuční sestavu a její úplný seznam komponent,
   licencí a oznámení včetně přibalených FFmpeg/libpq/ostatních binárních částí.
3. U aktualizace balíčku či modelu znovu ověřit podmínky přesné verze a zaznamenat
   změnu. Zjištění se nesmí automaticky vztahovat na jiný model stejné knihovny.

QMagFace (NC) a nekomerční váhy některých modelů InsightFace zůstávají pouze
rešeršními odkazy, ne schválenými runtime komponentami. Vlastnímu projektu se
touto kontrolou nepřiděluje žádná open-source licence.

## Rešeršní doplnění 2026-11-26 — světlo a kvalita

Prostudované AdaFace/CVLFace, CAFace, MagFace, CR-FIQA, FaceBrightness a OFIQ
jsou nadále pouze odkazy v `FACE_RECOGNITION_REVIEW.md`, nikoli nové dodávané
komponenty. [AdaFace LICENSE](https://github.com/mk-minchul/AdaFace/blob/master/LICENSE)
a [CVLFace LICENSE](https://github.com/mk-minchul/CVLface/blob/master/LICENSE)
uvádějí MIT pro kód. Konkrétní checkpointy a podmínky jejich trénovacích dat
nebyly touto rešerší schválené pro komerční distribuci. [Licence OFIQ](https://github.com/BSI-OFIQ/OFIQ-Project/blob/main/LICENSE.md)
výslovně odkazuje na samostatné podmínky modelových souborů a závislostí;
licence vlastního kódu není schválením kompletního modelového balíku.
[InsightFace README](https://github.com/deepinsight/insightface#license) stále
rozlišuje MIT kód a nekomerční výzkumné podmínky jím distribuovaných modelů.
Nic se nestahovalo ani nepřevzalo, stávající distribuční otevřené položky trvají.
