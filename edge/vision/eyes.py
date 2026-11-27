"""Lehká korekce očí pomocí MediaPipe FaceMesh V2 a existujícího TensorFlow Lite.

Neurčuje identitu z očí ani směr pohledu. Interpreter patří výpočetnímu vláknu
a neuchovává staré body jako aktuální pozorování. Původ a licence: models/README.md.
"""

import hashlib
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np


MODEL_SIZE = 2553590
MODEL_SHA256 = "c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5"
BUNDLE_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
BUNDLE_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
              "face_landmarker/float16/1/face_landmarker.task")


class EyeModelError(RuntimeError):
    pass


class EyeRefiner:
    def __init__(self, settings):
        self.enabled = settings.eyes_enabled
        self.path = Path(settings.eye_model)
        self.interval = settings.eye_interval
        self.interpreter = None
        self.next_check = 0.0
        self.calls = self.refined = self.skipped = 0
        self.seconds = 0.0

    def _load(self):
        if self.interpreter is not None:
            return
        license_path = self.path.with_name("FACE_MESH_LICENSE.txt")
        if not self.path.is_file() or not license_path.is_file():
            raise EyeModelError("Chybi model oci/licence. Spust scripts/download_eye_model.py Pythonem EDGE.")
        license_text = license_path.read_text(encoding="utf-8-sig")
        if "Apache License" not in license_text or "Version 2.0" not in license_text:
            raise EyeModelError("Neplatna licence modelu oci; obnov FACE_MESH_LICENSE.txt.")
        with self.path.open("rb") as stream:
            valid = (self.path.stat().st_size == MODEL_SIZE
                     and hashlib.file_digest(stream, "sha256").hexdigest() == MODEL_SHA256)
        if not valid:
            raise EyeModelError("Model oci nema ocekavany hash; znovu spust scripts/download_eye_model.py.")
        import tensorflow as tf
        interpreter = tf.lite.Interpreter(model_path=str(self.path), num_threads=1)
        interpreter.allocate_tensors()
        self.input = interpreter.get_input_details()[0]
        outputs = {item["name"]: item for item in interpreter.get_output_details()}
        if (tuple(self.input["shape"]) != (1, 256, 256, 3) or self.input["dtype"] != np.float32
                or "Identity" not in outputs or "Identity_1" not in outputs):
            raise EyeModelError("Neocekavany vstup/vystup modelu oci.")
        self.landmarks_output = outputs["Identity"]["index"]
        self.presence_output = outputs["Identity_1"]["index"]
        self.interpreter = interpreter

    def status(self):
        return {"enabled": self.enabled, "ready": self.interpreter is not None,
                "threads": 1, "calls": self.calls, "refined": self.refined,
                "budget_skips": self.skipped,
                "average_ms": round(self.seconds * 1000 / self.calls, 2) if self.calls else None}

    def refine(self, crop, keypoints, box):
        """Vrátí současné body a metadata; při přeskočení nikdy nevrací staré body."""
        metadata = {"eyes_refined": False}
        if not self.enabled:
            return keypoints, {**metadata, "eye_refinement": "disabled"}
        if not all(name in keypoints for name in ("left_eye", "right_eye")):
            return keypoints, {**metadata, "eye_refinement": "missing_points"}
        original = np.asarray([keypoints["left_eye"], keypoints["right_eye"]], dtype=float)
        original = original[np.argsort(original[:, 0])]
        original -= np.asarray(box[:2])
        span = float(np.linalg.norm(original[1] - original[0]))
        if not np.isfinite(original).all() or span < 24:
            return keypoints, {**metadata, "eye_refinement": "insufficient_detail"}
        now = perf_counter()
        if now < self.next_check:
            self.skipped += 1
            return keypoints, {**metadata, "eye_refinement": "budget"}
        self._load()
        started = perf_counter()
        try:
            height, width = crop.shape[:2]
            dx, dy = original[1] - original[0]
            angle = np.degrees(np.arctan2(dy, dx))
            # ROI odvodíme od očí: vysoký MTCNN box by tvář jinak příliš zmenšil.
            # Jde o náš adaptér ROI, nikoli celou MediaPipe detekční pipeline.
            center = original.mean(axis=0)
            matrix = cv2.getRotationMatrix2D(tuple(center), float(angle), 256 * 0.30 / span)
            matrix[:, 2] += np.asarray([128, 256 * 0.37]) - center
            image = cv2.warpAffine(crop, matrix, (256, 256), flags=cv2.INTER_LINEAR)
            tensor = cv2.cvtColor(image, cv2.COLOR_BGR2RGB).astype(np.float32)[None] / 255.0
            self.interpreter.set_tensor(self.input["index"], tensor)
            self.interpreter.invoke()
            landmarks = self.interpreter.get_tensor(self.landmarks_output).reshape(478, 3)
            logit = float(self.interpreter.get_tensor(self.presence_output).reshape(-1)[0])
            presence = float(1 / (1 + np.exp(-np.clip(logit, -80, 80))))
            if not np.isfinite(landmarks).all() or not np.isfinite(logit):
                raise EyeModelError("Model oci vratil neplatna cisla.")
            metadata.update(eye_model_face_presence=round(presence, 4), eye_refinement="unverified")
            if presence < 0.8:
                return keypoints, metadata
            # Středy koutků jsou stabilnější pro zarovnání než poloha zornice při pohledu stranou.
            eyes = np.asarray([landmarks[[33, 133], :2].mean(axis=0),
                               landmarks[[263, 362], :2].mean(axis=0)])
            inverse = cv2.invertAffineTransform(matrix)
            eyes = eyes @ inverse[:, :2].T + inverse[:, 2]
            eyes = eyes[np.argsort(eyes[:, 0])]
            error = float(np.linalg.norm(eyes - original, axis=1).max() / span)
            valid = (np.all(eyes >= 0) and np.all(eyes[:, 0] < width)
                     and np.all(eyes[:, 1] < height) and error <= 0.35)
            metadata.update(eye_alignment_error=round(error, 4), eyes_consistent=bool(valid))
            if not valid:
                return keypoints, {**metadata, "eye_refinement": "disagreement"}
            eyes = (original + eyes) / 2 + np.asarray(box[:2])
            refined = dict(keypoints)
            refined.update({name: tuple(map(float, point))
                            for name, point in zip(("left_eye", "right_eye"), eyes)})
            self.refined += 1
            return refined, {**metadata, "eyes_refined": True, "eye_refinement": "facemesh_v2_fused_v1"}
        finally:
            elapsed = perf_counter() - started
            self.calls += 1
            self.seconds += elapsed
            # Náročnější zařízení zpracuje oči řidčeji; nejde o pevný limit CPU celé aplikace.
            self.next_check = perf_counter() + max(self.interval, elapsed * 4)
