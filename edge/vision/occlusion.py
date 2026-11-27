"""Kontrola viditelných částí tváře pomocí modelu FaceExtraction z OFIQ.

Model segmentuje viditelnou tvář. Nejde o rozpoznávání identity ani měření hloubky.
Zde používáme výřezy MTCNN a vlastní kontrolu okolí pěti bodů, nikoli plnou
implementaci ISO metrik OFIQ. Prah vyžaduje ověření na konkrétní kameře.
Původ modelu a licence: edge/models/README.md.
"""

from pathlib import Path

import cv2
import numpy as np


class OcclusionModelError(RuntimeError):
    """Model chybí nebo jeho výstup není použitelný; rozpoznávání se nesmí obejít."""


class OcclusionEvaluator:
    def __init__(self, model_path, minimum_visibility=0.70):
        self.model_path = Path(model_path)
        self.minimum_visibility = minimum_visibility
        self.net = None  # Model se načte pouze jednou, až při prvním vhodném výřezu.

    def _visible_mask(self, crop):
        if self.net is None:
            if not self.model_path.is_file():
                raise OcclusionModelError(
                    "Chybi model zakryti. Spust Pythonem EDGE scripts/download_occlusion_model.py."
                )
            self.net = cv2.dnn.readNetFromONNX(str(self.model_path))
            self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
            # Výchozí cíl OpenCV je CPU; OpenCV 5 nový graph engine nepřijímá setPreferableTarget.
        # OFIQ FaceExtraction: 224x224 RGB, NCHW, rozsah 0..1; výstup jsou logity.
        blob = cv2.dnn.blobFromImage(crop, 1 / 255.0, (224, 224), swapRB=True)
        self.net.setInput(blob)
        output = np.asarray(self.net.forward(), dtype=np.float32)
        if output.shape != (1, 1, 224, 224) or not np.isfinite(output).all():
            raise OcclusionModelError("Model zakryti vratil neplatny vystup; identita se neurcuje.")
        return output[0, 0] >= 0  # Stejný práh segmentace jako u modelu v OFIQ.

    def evaluate(self, crop, keypoints, box):
        """Vrátí viditelnost okolí očí/nosu/úst. Nenalezené body nejsou důkaz zakrytí."""
        names = ("left_eye", "right_eye", "nose", "mouth_left", "mouth_right")
        unknown = {"occlusion_checked": False, "occluded": None,
                   "face_visibility": None, "rejection_reason": "neuplny oblicej"}
        if not all(name in keypoints for name in names):
            return unknown
        height, width = crop.shape[:2]
        points = np.asarray([keypoints[name] for name in names], dtype=float)
        points -= np.asarray(box[:2], dtype=float)
        if (not np.isfinite(points).all() or np.any(points < 0)
                or np.any(points[:, 0] >= width) or np.any(points[:, 1] >= height)):
            return unknown
        points *= [224 / width, 224 / height]
        eye_span = float(np.linalg.norm(points[0] - points[1]))
        if eye_span < 12:
            return unknown
        visible = self._visible_mask(crop)
        radius = max(4, min(16, round(eye_span * 0.12)))
        fractions = []
        for x, y in points:
            left, top = max(0, round(x) - radius), max(0, round(y) - radius)
            right, bottom = min(224, round(x) + radius + 1), min(224, round(y) + radius + 1)
            fractions.append(float(visible[top:bottom, left:right].mean()))
        visibility = min(fractions)
        occluded = bool(visibility < self.minimum_visibility)
        return {"occlusion_checked": True, "occluded": occluded,
                "face_visibility": round(visibility, 4),
                "visible_regions": {name: round(value, 4) for name, value in zip(names, fractions)},
                "rejection_reason": "zakryty / neviditelny oblicej" if occluded else None}
