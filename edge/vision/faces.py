# DETEKCE OBLIČEJŮ A VÝPOČET EMBEDDINGŮ.
# Detekce odpovídá „kde je obličej“. Embedding je vektor čísel pro porovnávání tváří.
# Modul dostává snímky, takže sám nepotřebuje znát RTSP ani výrobce kamery.

"""Společné zpracování libovolného BGR snímku, nezávislé na zdroji obrazu."""

from dataclasses import dataclass
from threading import Lock

import cv2
import numpy as np

from .quality import evaluate_face, feature_exposure, face_geometry
from .eyes import EyeRefiner
from .occlusion import OcclusionEvaluator
from .alignment import ALIGNMENT_VERSION, align_face
from .body import BodyProcessor
from .tracking import intersection_over_union


_MODEL_LOAD_LOCK = Lock()  # DeepFace má společnou cache; první vytvoření nesmí závodit.
_EMBEDDING_WARM_LOCK = Lock()
_WARMED_EMBEDDINGS = set()


# Datový balíček hotového kandidáta: výřez, rámeček, kvalita a embedding.
@dataclass
class FaceCandidate:
    crop: np.ndarray  # Kopie pixelů obličeje, BGR, [výška, šířka, 3].
    box: tuple  # (x, y, šířka, výška) v původním snímku.
    quality: dict  # score/usable/view/fingerprint a další metadata z quality.py.
    embedding: list  # Seznam 512 Python floatů pro Facenet512; ukládá se do JSON.
    context_crop: np.ndarray | None = None
    context_meta: dict | None = None


# Detekce před výpočtem embeddingu; quality může být zatím None.
# crop je pole pixelů, box je (x, y, šířka, výška), keypoints jsou například oči a nos.
@dataclass
class FaceObservation:
    crop: np.ndarray  # Výřez původního obrazu, nikoli zmenšený vstup detektoru.
    box: tuple  # (x, y, šířka, výška) v původních pixelech.
    confidence: float  # Výstup detektoru MTCNN; není jistotou identity.
    keypoints: dict  # Jméno bodu (např. nose) → (x, y) v původním snímku.
    quality: dict | None = None  # Cache hodnocení; None = ještě nespočítáno.
    aligned_crop: np.ndarray | None = None
    context_crop: np.ndarray | None = None
    context_meta: dict | None = None
    camera_id: str | None = None
    body_track_id: int | None = None  # Jen dočasná geometrická návaznost v rámci kamery.


# Nabízí odděleně detekci, hodnocení kvality a výpočet embeddingu.
class FaceProcessor:
    # ==================== JEDNORÁZOVÉ NAČTENÍ MODELŮ ====================
    # Modely načteme jednou při prvním použití dané funkce.
    def __init__(self, settings):
        self.detector = None  # Vypnutá detekce zatím nepotřebuje MTCNN ani jeho váhy.
        self.deepface = None  # Vypnuté rozpoznávání nenačítá Facenet512.
        self.model_name = settings.model_name  # Název modelu shodný s uloženými profily.
        self.detection_width = settings.detection_width  # Limit šířky vstupu MTCNN v pixelech.
        self.occlusion = OcclusionEvaluator(settings.occlusion_model, settings.occlusion_min_visibility)
        self.body = BodyProcessor(settings)
        self.eyes = EyeRefiner(settings)

    # ==================== DETEKCE A VÝŘEZY ====================

    # Najde obličeje na případně zmenšeném obraze, výřezy vezme z originálu.
    # yield předává jednotlivé nálezy postupně, místo vytváření celého seznamu najednou.
    def detect(self, frame, people=None, context_current=True, full_scan=False, tracking_regions=()):
        """BGR snímek → generátor FaceObservation; zatím bez embeddingů."""
        if self.detector is None:
            with _MODEL_LOAD_LOCK:
                from mtcnn import MTCNN
                self.detector = MTCNN()
        # Stará poloha postavy není aktuální oblast obličeje při pohybu.
        tracked = {tuple(region) for region in tracking_regions}
        regions = list(dict.fromkeys([tuple(region) for region in tracking_regions]
                       + [person.face_box for person in people or []
                          if context_current and person.face_box is not None]))
        observations = []
        if full_scan or not regions:
            observations.extend(self._detect_region(frame, (0, 0, frame.shape[1], frame.shape[0])))
        for region in regions:
            left, top, width, height = region
            if any(left <= face.box[0] + face.box[2] / 2 <= left + width
                   and top <= face.box[1] + face.box[3] / 2 <= top + height for face in observations):
                continue
            regional = self._detect_region(frame, region, min_face_size=12 if region in tracked else 20)
            observations.extend(regional)
        # Pravidelná celková kontrola zachytí i tvář osoby, kterou tělesný model minul.
        if regions and not full_scan and not observations:
            observations.extend(self._detect_region(frame, (0, 0, frame.shape[1], frame.shape[0])))
        accepted = []
        for observation in sorted(observations, key=lambda item: item.confidence, reverse=True):
            if any(intersection_over_union(observation.box, other.box) > 0.4 for other in accepted):
                continue
            accepted.append(observation)
            if context_current:
                self._attach_context(observation, frame, people or [])
            yield observation

    def _detect_region(self, frame, region, min_face_size=20):
        left, top, region_width, region_height = region
        area = frame[top:top + region_height, left:left + region_width]
        if not area.size:
            return []
        # shape vrací rozměry pole; [:2] vybere výšku a šířku bez počtu barevných složek.
        height, width = area.shape[:2]
        small_width = min(width, self.detection_width)
        small_height = max(1, round(height * small_width / width))
        small = cv2.resize(area, (small_width, small_height)) if small_width < width else area
        # OpenCV používá pořadí barev BGR, MTCNN očekává RGB, proto barvy převedeme.
        detections = self.detector.detect_faces(cv2.cvtColor(small, cv2.COLOR_BGR2RGB), min_face_size=min_face_size)
        # detections = seznam slovníků MTCNN: box, confidence, keypoints.
        # Souřadnice z detektoru násobením vrátíme do rozměrů původního snímku.
        scale_x, scale_y = width / small_width, height / small_height
        # Každou detekci převedeme do původního měřítka a vyřízneme samostatně.
        observations = []
        for face in detections:
            observation = self._extract_observation(face, area, scale_x, scale_y)
            if observation is not None:
                x, y, w, h = observation.box
                observation.box = x + left, y + top, w, h
                observation.keypoints = {name: (x + left, y + top)
                                         for name, (x, y) in observation.keypoints.items()}
                observations.append(observation)
        return observations

    @staticmethod
    def _attach_context(observation, frame, people):
        x, y, width, height = observation.box
        cx, cy = x + width / 2, y + height / 2
        matches = [person for person in people if person.face_box is not None
                   and person.face_box[0] <= cx <= person.face_box[0] + person.face_box[2]
                   and person.face_box[1] <= cy <= person.face_box[1] + person.face_box[3]
                   and "left_shoulder" in person.points and "right_shoulder" in person.points]
        if not matches:
            return
        person = min(matches, key=lambda item: item.face_box[2] * item.face_box[3])
        shoulders = np.asarray([person.points["left_shoulder"], person.points["right_shoulder"]])
        span = float(np.linalg.norm(shoulders[0] - shoulders[1]))
        left = max(0, int(min(x, shoulders[:, 0].min()) - span * 0.10))
        right = min(frame.shape[1], int(max(x + width, shoulders[:, 0].max()) + span * 0.10))
        top = max(0, int(y - height * 0.2))
        bottom = min(frame.shape[0], int(max(y + height, shoulders[:, 1].max() + span * 0.35)))
        if right <= left or bottom <= top:
            return
        observation.context_crop = frame[top:bottom, left:right]
        observation.context_meta = {"box": [left, top, right - left, bottom - top],
                                    "points": {name: [point[0] - left, point[1] - top]
                                               for name, point in person.points.items()},
                                    "neck_is_estimate": True}

    def _extract_observation(self, face, frame, scale_x, scale_y):
        """Detekce MTCNN → výřez a metadata v měřítku originálu, nebo None mimo obraz."""
        height, width = frame.shape[:2]  # Hranice originálu v pixelech.
        x, y, w, h = face["box"]  # Levý horní roh a rozměry ve vstupu detektoru.
        x, y, right, bottom = (int(np.floor(x * scale_x)), int(np.floor(y * scale_y)),
                              int(np.ceil((x + w) * scale_x)), int(np.ceil((y + h) * scale_y)))
        x1, y1 = max(0, x), max(0, y)  # Levý horní roh omezený hranicemi snímku.
        x2, y2 = min(width, right), min(height, bottom)  # Pravý dolní roh (nezahrnutý ve výřezu).
        if x2 <= x1 or y2 <= y1:
            return None
        crop = frame[y1:y2, x1:x2].copy()  # Vlastní pixely; indexujeme řádek y, pak sloupec x.
        keypoints = {name: (float(point[0] * scale_x), float(point[1] * scale_y))
                     for name, point in face.get("keypoints", {}).items()}
        # name = jméno bodu, point = (x, y) detektoru; přepočet odpovídá boxu.
        return FaceObservation(crop, (x1, y1, x2 - x1, y2 - y1), float(face["confidence"]), keypoints)

    # ==================== KVALITA A EMBEDDING ====================

    def prepare_recognition(self):
        """Připraví sdílený encoder před převzetím čerstvého výřezu; nic neukládá."""
        if self.deepface is None:
            with _MODEL_LOAD_LOCK:
                from deepface import DeepFace
                DeepFace.build_model(self.model_name)
                self.deepface = DeepFace
        with _EMBEDDING_WARM_LOCK:
            if self.model_name not in _WARMED_EMBEDDINGS:
                self.deepface.represent(
                    img_path=np.zeros((160, 160, 3), dtype=np.uint8), model_name=self.model_name,
                    detector_backend="skip", enforce_detection=False, align=False, normalization="base",
                )
                _WARMED_EMBEDDINGS.add(self.model_name)

    # Kvalitu spočítá při prvním požadavku a uloží ji do pozorování pro další použití.
    def evaluate(self, observation):
        """Vrátí slovník kvality; opakované volání používá cache pozorování."""
        if observation.quality is None:
            quality = evaluate_face(observation.crop, observation.confidence, observation.keypoints)
            if observation.camera_id is not None:
                quality["camera_id"] = observation.camera_id
            if quality["usable"]:
                observation.keypoints, eye_quality = self.eyes.refine(
                    observation.crop, observation.keypoints, observation.box)
                quality.update(eye_quality)
                if eye_quality["eyes_refined"]:
                    quality.update(face_geometry(observation.keypoints))
                if eye_quality.get("eyes_consistent") is False:
                    quality["usable"] = False
                    quality["rejection_reason"] = "nejista poloha oci"
                    observation.quality = quality
                    return quality
                aligned = align_face(observation.crop, observation.keypoints, observation.box)
                if aligned is None:
                    quality["usable"] = False
                    quality["rejection_reason"] = "neoverene body obliceje"
                else:
                    observation.aligned_crop, points = aligned
                    quality["embedding_preprocessing"] = ALIGNMENT_VERSION
                    quality["landmarks"] = {name: [float(point[0] - observation.box[0]),
                                                   float(point[1] - observation.box[1])]
                                             for name, point in observation.keypoints.items()}
                    quality.update(feature_exposure(observation.aligned_crop, points))
                    if not quality["exposure_usable"]:
                        quality["usable"] = False
                        quality["rejection_reason"] = quality["exposure_reason"]
                    else:
                        quality.update(self.occlusion.evaluate(observation.aligned_crop, points, (0, 0, 160, 160)))
                        # Jen hraniční masku ve tmavším obrazu zkusíme ověřit znovu
                        # s omezeným zesvětlením. Identitní embedding stále používá originál.
                        brightness = quality.get("face_brightness", quality.get("brightness", 128.0))
                        if (quality["occluded"] is True and brightness < 100
                                and quality.get("face_visibility", 0) >= 0.50):
                            gain = min(1.6, 110 / max(brightness, 1))
                            if gain > 1.1:
                                visible_crop = np.clip(observation.aligned_crop.astype(np.float32) * gain,
                                                       0, 255).astype(np.uint8)
                                checked = self.occlusion.evaluate(visible_crop, points, (0, 0, 160, 160))
                                if checked["occluded"] is False and checked.get("face_visibility", 0) >= 0.85:
                                    quality.update(checked)
                                    quality["occlusion_input_gain"] = round(gain, 4)
                                    # Obnovená viditelnost smí jen přispět k opakované známé shodě.
                                    quality["well_exposed"] = False
                        quality["usable"] = bool(quality["occlusion_checked"] and quality["occluded"] is False)
            observation.quality = quality
        return observation.quality

    # Převede výřez na vektor; vadný výsledek odmítne vrácením None.
    def embed(self, observation):
        """Jedno pozorování → FaceCandidate s embeddingem, nebo None při vadném vektoru."""
        quality = self.evaluate(observation)
        if not quality["usable"]:
            return None
        self.prepare_recognition()
        # detector_backend="skip": obličej je již vyříznutý, detekci neopakujeme.
        # normalization="base" musí odpovídat nastavení uložených embeddingů.
        result = self.deepface.represent(
            img_path=observation.aligned_crop, model_name=self.model_name,
            detector_backend="skip", enforce_detection=False, align=False, normalization="base",
        )
        # result je seznam odpovědí DeepFace; první odpovídá našemu jedinému výřezu.
        embedding = np.asarray(result[0]["embedding"], dtype=float)  # NumPy vektor pro validaci.
        # NaN, nekonečna nebo nulový vektor by znemožnily smysluplné porovnání.
        if not np.isfinite(embedding).all() or np.linalg.norm(embedding) == 0:
            return None
        return FaceCandidate(observation.crop, observation.box, quality, embedding.tolist(),
                             observation.context_crop.copy() if observation.context_crop is not None else None,
                             observation.context_meta)

    # Souhrnná varianta pro detekci, kontrolu kvality a embeddingy.
    # Živá pipeline používá kroky odděleně, aby nepočítala zbytečné embeddingy.
    def process(self, frame):
        """BGR snímek → generátor použitelných FaceCandidate; synchronní pomocné API."""
        for observation in self.detect(frame):
            if self.evaluate(observation)["usable"]:
                candidate = self.embed(observation)
                if candidate is not None:
                    yield candidate
