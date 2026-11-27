# Výběr modelů pro 8GB EDGE

Rešerše 2026-11-18. Návrh, nikoli instalace, změna embeddingů nebo schválení
distribučního balíku. Přesnost, FPS ani spotřeba na cílovém Dellu se neměřily.

## Doporučený výběr a důvod

**Teď zachovat Facenet512, stávající kontrolu kvality/zakrytí a současnou
MediaPipe pózu přes OpenCV.** Nejprve ověřit připravené změny trackingu.
Další model sám neopraví nevhodný stream, rozmazání nebo ztrátu geometrické stopy.

**Pro příští schválené technické porovnání preferuji YuNet + SFace přes OpenCV
DNN.** Je to malý detektor a mobilní recognizer bez potřeby dalšího těžkého
Python frameworku. Výhoda proti nynějšímu stacku je předpoklad, ne změřené
zrychlení. YuNet dává pět bodů a SFace používá zarovnanou tvář. Konkrétní
artefakty k posouzení: `face_detection_yunet_2023mar.onnx` (případně nový
dynamický export `2026may` pro odpovídající OpenCV 5 engine) a
`face_recognition_sface_2021dec.onnx`. [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet),
[SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface).

**Komerční schválení této kombinace zatím neuzavírám.** Modelové adresáře
výslovně licencují soubory MIT a Apache-2.0, ale úplná provenience konkrétního
SFace checkpointu není doložená. V aktuální [upstream diskusi](https://github.com/opencv/opencv_zoo/issues/318)
maintainer odkazuje na Apache licenci; konkrétní tréninková data zůstávají
nevyjasněná. To není důkaz zákazu, ale podle pravidel tohoto projektu ani
dokončená kontrola původu. U YuNet je doložené trénování na WIDER FACE;
originální stránku podmínek datasetu se v této rešerši nepodařilo načíst.
MIT k vahám nelze zaměnit za oprávnění znovu distribuovat trénovací fotografie.
[Tréninkový projekt YuNet](https://github.com/ShiqiYu/libfacedetection.train).

## Srovnání

CPU/RAM níže jsou kvalitativní inženýrské odhady pro jeden sdílený model,
nikoli benchmark. Čas závisí na CPU, vstupu, počtu tváří a inference backendu.
Velikost souboru vah není velikost celé běžící aplikace.

| Varianta | Knihovna / konkrétní váhy a data | CPU/RAM a Debian/Python | Přínos a závěr |
| --- | --- | --- | --- |
| Současný MTCNN + Facenet512 | DeepFace a MTCNN MIT; aktivní H5 a původ checkpointu mají otevřenou položku v `COMMERCIAL_USE.md` | Relativně těžší CPU a RAM kvůli TensorFlow; místní Python 3.12 je historicky ověřený, cílový Debian nikoli | Zachová identitní galerii. Nyní nemigrovat naslepo; řešit nejdřív tracking a kvalitu |
| YuNet + SFace z OpenCV Zoo | Modelové adresáře MIT / Apache-2.0. YuNet: WIDER FACE. SFace: přesný dataset neuzavřený | Nízké očekávané nároky detektoru, lehčí mobilní recognizer; nativní OpenCV/ONNX cesta vhodná pro Linux x86-64. Přesné sestavení 5.x je nutné ověřit | Preferovaný technický kandidát pro 8 GB, právně podmíněný prověřením původu; bez nové instalace nyní |
| ArcFace / běžné balíky InsightFace | Kód MIT, zveřejněné modely a jejich trénovací data podle autora pouze pro nekomerční výzkum | ONNX CPU inference je možná; lehký a velký backbone mají různé nároky. Větší ResNet zvýší RAM a CPU | ArcFace je metoda učení, ne jedna univerzálně licencovaná sada vah. Běžné `buffalo`/SCRFD balíky nepřebírat jako bezplatně komerční |
| AuraFace v1, samostatný `glintr100.onnx` | Model card vydavatele: Apache-2.0, deklarované komerční trénovací zdroje; jejich přesný seznam není veřejný | ResNet100, samotný soubor přibližně 261 MB; výrazně těžší kandidát na CPU. ONNX pro Debian možný, zde neověřený | Zajímavá alternativní větev s výslovným komerčním záměrem autora, ale ne první volba pro úsporný EDGE. Zvlášť prověřit artefakt a data |
| Současná MediaPipe postava + póza přes OpenCV Zoo | Dva konkrétní modely `2023mar`, Apache-2.0 v obou adresářích; původ a hashe již v `edge/models/README.md`. Úplný audit původních trénovacích dat tím není tvrzen | Řídká detekce, CPU podle počtu postav. Existující OpenCV/NumPy, žádná další knihovna; cílový Debian potřebuje ověřit | Zachovat pro ramena, prostorovou návaznost a výběr portrétů. Nejde o samostatnou identitu |
| Ultralytics YOLO Pose | AGPL-3.0 nebo placená Enterprise varianta podle zvoleného použití; licence kódu neřeší každou cizí váhu/dataset | Malé pose varianty mohou být úsporné; PyTorch přidává větší runtime, ONNX export je možný | Kvůli pravidlu nepropojovat silný copyleft a neplatit komerční licenci nyní nevybírat. Nejde o tvrzení, že GPL/AGPL zakazují prodej |
| OSNet / Torchreid | Kód MIT. Autor výslovně označuje zveřejněné předtrénované modely za výzkumné kvůli podmínkám dat; zoo uvádí Market1501/Duke/CUHK03/MSMT17 | Menší varianty jsou architektonicky úsporné; přímý PyTorch stack přidá RAM. Budoucí vlastní ONNX export závisí na licenci vah | Zajímavý Person Re-ID princip, zveřejněné research váhy nyní nevybírat pro komerční produkt |
| Samostatný periokulární/iris recognizer | V této rešerši nebyl vybraný konkrétní checkpoint s doloženým komerčním původem a daty | Další crop, model a kalibrace; malá oblast očí na kamerách 3–4 m může mít málo pixelů. Debian/export se posuzuje podle konkrétního modelu | Nyní nepřidávat. Landmark oka či Face Mesh není samostatný důkaz identity a běžný face embedding nelze prohlásit za model očí |

Primární zdroje pro problematické/alternativní větve:

- [InsightFace – licence kódu, vah a dat](https://github.com/deepinsight/insightface#license).
- [AuraFace – model card vydavatele](https://huggingface.co/fal/AuraFace-v1)
  a [obsah balíku](https://huggingface.co/fal/AuraFace-v1/tree/main). Celý balík
  obsahuje také SCRFD a další modely s jinou/neuzavřenou proveniencí. Nepřebírat
  automaticky celý balík podle jedné licence recognizeru; vzorový download
  v model card není licenční audit jednotlivých přibalených souborů.
- [Ultralytics – podmínky AGPL/Enterprise](https://www.ultralytics.com/license).
- [OSNet – licence kódu](https://github.com/KaiyangZhou/deep-person-reid/blob/master/LICENSE),
  [zoo a trénovací datasety](https://github.com/KaiyangZhou/deep-person-reid/blob/master/docs/MODEL_ZOO.md)
  a [vyjádření autora k research vahám](https://github.com/KaiyangZhou/deep-person-reid/issues/520).
- [Konkrétní současná póza](https://github.com/opencv/opencv_zoo/tree/main/models/pose_estimation_mediapipe)
  a [detektor postavy](https://github.com/opencv/opencv_zoo/tree/main/models/person_detection_mediapipe).

## Inference backend a paměť

Nejdřív využít existující OpenCV DNN; další backend instalovat až při skutečném
porovnání konkrétního modelu. [ONNX Runtime 1.32.0](https://pypi.org/project/onnxruntime/)
uvádí MIT a poskytuje Python 3.12 Linux x86-64 wheel pro glibc 2.28+.
To je kompatibilní formát pro odpovídající Debian, nikoli ověřená instalace
na cílovém stroji. Je to runtime bez vlastního rozpoznávacího modelu/datasetu;
jeho MIT nelicencuje načtené váhy. [Oficiální instalační a provider dokumentace](https://onnxruntime.ai/docs/install/).
CPU provider nepotřebuje GPU; případný Intel/OpenVINO provider je další
možnost k měření, ne automatická optimalizace. CUDA bez ověřené podporované
NVIDIA GPU neplánovat. INT8 může změnit vzdálenosti a vyžaduje ověření kvality.

Pro lehký ONNX stack rezervovat řádově stovky MB nad samotné váhy, pro
TensorFlow/PyTorch počítat i s jednotkami GB celého procesu podle inicializace
a modelů. Jde o plánovací rezervu, ne naměřený rozsah nebo pevnou spotřebu.
Konkrétní peak RSS zatím neznáme. Jeden dekódovaný BGR obraz 1920×1080 zabírá
asi 5,9 MiB, 1280×720 asi 2,6 MiB; k tomu přistupují dekodéry a dočasné buffery.
Na kameru existuje jen omezený počet posledních obrazů, nikoli neomezená fronta.
Nevytvářet kopii TensorFlow/modelů pro každou kameru. Náhled dál oddělovat od
inference; časné fyzické ověření dělat na malé sestavě, ne slibovat 16 kamer.

## Co už existující knihovny poskytují

MTCNN už poskytuje polohu obou očí, nosu a koutků úst; aplikace je používá pro
zarovnání. Kontrola zakrytí už pracuje s oblastmi očí/nosu/úst. To nenahrazuje
samostatný periokulární recognizer a nezakládá oprávnění obejít gate při zakrytí.
Současný [OpenCV Zoo pose model](https://github.com/opencv/opencv_zoo/tree/main/models/pose_estimation_mediapipe)
obsahuje 33 tělesných bodů i masku postavy. Náš adaptér z něj zatím vyzvedává
nos, ramena a odhad krku. Rozšíření o kotníky/masku je možné budoucí využití
existujících výstupů, nikoli automaticky schválená implementace měření výšky.

## Dell 5510 a ověření hardwaru

Zadání uvádí i7, 8 GB RAM, SSD a Debian. Přesný CPU, GPU, typ připojení kamer,
verze Debianu a architektura zatím nejsou doložené. V režimu bez spouštění se
neprováděly hardwarové sondy ani vzdálené příkazy. Z názvu modelové řady nelze
zvolit CUDA, OpenVINO GPU nebo tvrdit konkrétní generační instrukce CPU.
Po povolení ověření bude potřeba zaznamenat model CPU, jádra, AVX/AVX2,
GPU/ovladač, dostupnou RAM, glibc a Python; až potom stanovit thread budget.
Windows virtualenv se na Debian nepřenáší; bude potřeba místní prostředí.

## Pravidla kombinace znaků a migrace

Obličej potvrzuje identitu. Ramena, póza, oblečení a později výška mohou omezit
prostorové kandidáty nebo vyžádat nové ověření, nikoli přebít spolehlivou tvář.
Nesčítat libovolné cosine skóre a centimetrový rozdíl do „pravděpodobnosti“.
Pro oči zakryté/nekvalitní tváře zachovat konzervativní odmítnutí, nikoli obcházet
současný gate. Propojení těla je dočasná geometrická pomůcka, ne globální Re-ID.

Případná změna recognizeru vyžaduje oddělený encoder/version, novou galerii či
řízené přepočtení z kvalitních originálů a kalibraci prahů. Stejné rozměry
embeddingů neznamenají stejný prostor. Facenet512 se SFace/AuraFace nemíchat.
Při případném převzetí bude nutné připnout konkrétní commit, SHA-256 artefaktu,
licenci a distribuční oznámení, nikoli jen jméno souboru v průběžně měněném repozitáři.
Výše uvedený výběr rozpoznávacího modelu se nemigroval ani netrénoval.

## Provedené doplnění očí 2026-11-26

Na následné výslovné zadání je přidaný model FaceMesh V2 pro jemnou korekci
očí. Licence konkrétních vah, hash a zdroj jsou v `edge/models/README.md`;
nejde o náhradu FaceNetu ani samostatnou identifikaci podle očí. Využívá
stávající TensorFlow Lite a jedno CPU vlákno, jedna instance pro všechny kamery.
Neinstaluje celý MediaPipe SDK, další OpenCV variantu ani nový runtime.

Pro dokumentovaný Dell i7/8 GB/Debian je vhodné začít s výchozím společným
limitem nejvýše čtyř korekcí za sekundu. Pokud hlavní inference nestíhá,
`EDGE_EYE_INTERVAL=0.5` omezí oči na nejvýše dva pokusy/s, `EDGE_EYES_ENABLED=0`
ponechá původní MTCNN body. Nezmenšovat bez měření rozlišení zdroje kvůli
několika ms korekce: mohly by se ztratit skutečné detaily tváře.

Místní Windows/AMD64 měření na 20 zahřátých korekcích dalo medián 5,02 ms,
p95 5,45 ms; nejde o výkon cílového Dellu. Kontrolní proces s FaceNetem měl
working set kolem 644,5 MiB, ale bez MTCNN/pózy/kamer/GUI. Z toho nelze
odvodit paměťovou kapacitu celé instalace ani počet podporovaných kamer.
Přesný CPU, dostupná RAM pod zátěží, Debian a celková latence zůstávají k ověření.
