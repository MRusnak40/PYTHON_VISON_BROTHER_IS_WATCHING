# Modely EDGE

## Korekce očí — MediaPipe FaceMesh V2

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_eye_model.py
```

Používáme jen nezměněný `face_landmarks_detector.tflite` z oficiálního
[Google balíku float16/1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task),
lokálně pojmenovaný `face_mesh_v2.tflite`. Nenahráváme přibalený detektor,
blendshape síť ani geometrii. [Oficiální model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Face%20Mesh%20V2.pdf)
uvádí Apache-2.0 pro FaceMesh V2, autory Geng Yan a Ivan Grishchenko (Google)
a trénování s reálnými mobilními snímky a augmentacemi. Jde o podmínky tohoto
modelu, nikoli o obecné schválení libovolných Google či MediaPipe vah.
Neprováděli jsme nezávislý audit původních neveřejných trénovacích dat.

| Artefakt | Bajtů | SHA-256 |
| --- | ---: | --- |
| Stažený `face_landmarker.task` | 3758596 | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| `face_mesh_v2.tflite` | 2553590 | `c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5` |

Instalační skript ověřuje oba hashe; runtime modelu také kontroluje velikost,
hash a přítomnost platné přiložené licence. Váhy jsou ignorované Gitem.
Při distribuci zachovat `FACE_MESH_LICENSE.txt` a `FACE_MESH_NOTICE.txt`.
Náš adaptér v `vision/eyes.py` připravuje ROI podle aktuálních MTCNN očí,
RGB float32 /255 a výstup 478 bodů používá jen pro korekci středů očí.
Face-presence logit prochází sigmoidou podle oficiálního MediaPipe grafu.
Základní body a modelové body se při věrohodné geometrii zprůměrují; nejde
o identifikaci z duhovky ani měření pohledu. Tento vlastní adaptér nenahrazuje
celou MediaPipe pipeline. Síť běží přes již používaný TensorFlow 2.21.0,
`tf.lite.Interpreter(num_threads=1)`. API je v této verzi funkční, ale upstream
jej označuje jako deprecated; budoucí aktualizace TensorFlow potřebuje znovu
ověřit kompatibilitu nebo migraci na LiteRT. Nyní se nové SDK neinstaluje.

## Postava a ramena — OpenCV Zoo / MediaPipe

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_body_models.py
```

Skript stahuje pouze dva ONNX soubory a přiloženou licenci; žádný cizí instalační
kód. Váhy jsou ignorované Gitem. Ověřuje pevnou velikost a SHA-256; runtime
kontroluje obojí znovu a vyžaduje přítomnost `PERSON_POSE_LICENSE.txt`.

| Soubor | Bajtů | SHA-256 |
| --- | ---: | --- |
| `person_detection_mediapipe_2023mar.onnx` | 11990159 | `47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f` |
| `pose_estimation_mediapipe_2023mar.onnx` | 5557238 | `9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f` |

Původ: oficiální adresáře
[person detection](https://github.com/opencv/opencv_zoo/tree/main/models/person_detection_mediapipe)
a [pose estimation](https://github.com/opencv/opencv_zoo/tree/main/models/pose_estimation_mediapipe).
Jejich README výslovně pokrývají všechny soubory v příslušném adresáři licencí
Apache-2.0, tedy i uvedené váhy. Licence umožňuje komerční použití za svých
podmínek; při distribuci zachovat licenci a oznámení.

Předzpracování/dekódování v `vision/body.py` vychází z
[mp_persondet.py](https://github.com/opencv/opencv_zoo/blob/main/models/person_detection_mediapipe/mp_persondet.py)
a [mp_pose.py](https://github.com/opencv/opencv_zoo/blob/main/models/pose_estimation_mediapipe/mp_pose.py),
OpenCV Zoo, Apache-2.0. Změny: generování kotev, přímá afinní transformace ROI,
2D body bez segmentační masky a 3D světa, opravený vstup xywh pro NMS, omezený
počet postav. Licenční text je v [PERSON_POSE_LICENSE.txt](PERSON_POSE_LICENSE.txt).
Model poskytuje nos a ramena; bod krku aplikace pouze odhaduje. Postava není
samostatný biometrický identifikátor. Při chybě modelů zůstává obličejová pipeline
funkční a stav chyby se uvádí v přehledu kamer. Linux a Raspberry Pi vyžadují
vlastní ověření výkonu a kompatibility.

## Kontrola zakrytí

`face_occlusion_segmentation_ort.onnx` je samostatný FaceExtraction model
distribuovaný v oficiálním balíku [OFIQ](https://github.com/BSI-OFIQ/OFIQ-Project).
Váhy se neukládají do Gitu. Instalační skript stáhne pouze příslušnou položku
a licenci z [oficiálního ISO archivu](https://standards.iso.org/iso-iec/29794/-5/ed-2/en/OFIQ-MODELS.zip),
ověří CRC a pevný SHA-256. Nespouští žádný cizí instalační kód.

Z kořene projektu ve Windows:

```powershell
.\edge\.venv\Scripts\python.exe -X utf8 scripts/download_occlusion_model.py
```

Na Linuxu použij `edge/.venv/bin/python scripts/download_occlusion_model.py`.
Chybějící nebo neplatný model zastaví rozpoznávání; kontrola se potichu neobchází.

- Velikost: 57 307 779 bajtů.
- SHA-256: `e847464bd8c0c596e8921c18d303fc6bf0ddb4a127ba4d1213c19701ed8790d0`.
- Model načítá existující OpenCV DNN na CPU; žádná nová Python závislost.
- Původ: [FaceExtraction](https://github.com/face3d0725/FaceExtraction).
- Licence modelu dodaná distributorem: [OCCLUSION_MODEL_LICENSE.md](OCCLUSION_MODEL_LICENSE.md).
- Původní copyright a MIT licence: [FACEEXTRACTION_LICENSE.txt](FACEEXTRACTION_LICENSE.txt).

Předzpracování a znaménko masky vychází z OFIQ
`OFIQlib/modules/segmentations/src/FaceOcclusionSegmentation.cpp`.
Naše aplikace používá výřezy MTCNN a vlastní poměr viditelnosti v okolí pěti bodů.
Není to plná implementace ani kalibrace metrik ISO/IEC 29794-5.
Maska z modelu neurčuje identitu, pravděpodobnost shody, živost ani skutečnou hloubku.
Výkon a prahy je nutné ověřit na konkrétní kameře a zařízení.
