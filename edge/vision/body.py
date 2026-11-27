"""Postava a ramena přes dva modely MediaPipe z OpenCV Zoo, Apache-2.0.

Zpracování tensorů vychází z mp_persondet.py a mp_pose.py projektu OpenCV Zoo.
Úpravy: generované SSD kotvy, přímé affine ROI, pouze potřebné 2D výstupy,
omezený počet osob a výchozí CPU bez setPreferableTarget pro OpenCV 5.
Původ, hashe a licence: edge/models/README.md a PERSON_POSE_LICENSE.txt.
Tělesné body nikdy samy nepotvrzují identitu člověka.
"""

from dataclasses import dataclass
import hashlib

import cv2
import numpy as np


MODEL_FILES = {
    "person_detection_mediapipe_2023mar.onnx": {
        "folder": "person_detection_mediapipe", "size": 11990159,
        "sha256": "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f"},
    "pose_estimation_mediapipe_2023mar.onnx": {
        "folder": "pose_estimation_mediapipe", "size": 5557238,
        "sha256": "9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f"},
}


@dataclass
class PersonObservation:
    box: tuple
    face_box: tuple | None
    points: dict
    confidence: float


def shoulder_geometry(points, box):
    """Promítnutá šířka v pixelech a poměr k boxu, nikoli tělesné měření v cm."""
    if not all(name in points for name in ("left_shoulder", "right_shoulder")):
        return {}
    shoulders = np.asarray([points["left_shoulder"], points["right_shoulder"]], dtype=float)
    span = float(np.linalg.norm(shoulders[0] - shoulders[1]))
    if not np.isfinite(shoulders).all() or box[2] <= 0 or span < 1:
        return {}
    return {"shoulder_span_px": round(span, 1), "shoulder_width_ratio": span / box[2]}


def _clip_box(corners, shape):
    height, width = shape[:2]
    left, top = np.maximum(np.floor(corners[0]), 0).astype(int)
    right, bottom = np.minimum(np.ceil(corners[1]), [width, height]).astype(int)
    return (int(left), int(top), int(right - left), int(bottom - top)) if right > left and bottom > top else None


class BodyProcessor:
    def __init__(self, settings):
        self.settings = settings
        self.detector = self.pose = None
        self.error = None
        self.pose_cursor = 0
        # Stejné pořadí 2254 kotev jako u původního modelu, bez tisíců konstant.
        self.anchors = np.asarray([( (x + 0.5) / grid, (y + 0.5) / grid)
                                   for grid, repeats in ((28, 2), (14, 2), (7, 6))
                                   for y in range(grid) for x in range(grid)
                                   for _ in range(repeats)], dtype=np.float32)

    def status(self):
        return {"enabled": self.settings.body_enabled,
                "ready": self.detector is not None and self.pose is not None and self.error is None,
                "error": self.error}

    def _load(self):
        if self.detector is not None:
            return
        for file in (self.settings.person_model, self.settings.pose_model):
            expected = MODEL_FILES[file.name]
            if not file.is_file():
                raise ValueError("Chybi modely postavy. Spust scripts/download_body_models.py Pythonem EDGE.")
            with file.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if file.stat().st_size != expected["size"] or digest != expected["sha256"]:
                raise ValueError("Model postavy nema ocekavany hash; spust scripts/download_body_models.py.")
        if not (self.settings.person_model.parent / "PERSON_POSE_LICENSE.txt").is_file():
            raise ValueError("Chybi licencni soubor modelu postavy; spust scripts/download_body_models.py.")
        self.detector = cv2.dnn.readNetFromONNX(str(self.settings.person_model))
        self.pose = cv2.dnn.readNetFromONNX(str(self.settings.pose_model))
        for net in (self.detector, self.pose):
            net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        print("Postava: oba modely nactene, SHA-256 a licence overene.", flush=True)

    def detect(self, frame):
        if not self.settings.body_enabled or self.error:
            return []
        try:
            self._load()
            detections = self._detect_people(frame)
            count = len(detections)
            pose_indices = {(self.pose_cursor + offset) % count
                            for offset in range(min(count, self.settings.body_pose_budget))} if count else set()
            people = [self._estimate_pose(frame, detection, with_pose=index in pose_indices)
                      for index, detection in enumerate(detections)]
            self.pose_cursor = (self.pose_cursor + len(pose_indices)) % count if count else 0
            return [person for person in people if person is not None and person.box is not None]
        except (ValueError, OSError) as error:
            self.error = str(error)
        except Exception:
            self.error = "Model postavy se nepodarilo spustit; oblicejova pipeline pokracuje."
        print("Postava: " + self.error, flush=True)
        return []

    def _detect_people(self, frame):
        height, width = frame.shape[:2]
        ratio = 224 / max(height, width)
        w, h = max(1, int(width * ratio)), max(1, int(height * ratio))
        image = cv2.resize(frame, (w, h)).astype(np.float32) / 127.5 - 1.0
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        left, top = (224 - w) // 2, (224 - h) // 2
        square = np.zeros((224, 224, 3), np.float32)
        square[top:top + h, left:left + w] = image
        self.detector.setInput(square.transpose(2, 0, 1)[None])
        outputs = self.detector.forward(self.detector.getUnconnectedOutLayersNames())
        locations = next(value for value in outputs if value.shape[-1] == 12).reshape(-1, 12)
        logits = next(value for value in outputs if value.shape[-1] == 1).reshape(-1)
        scores = 1 / (1 + np.exp(-np.clip(logits, -50, 50)))
        selected = np.flatnonzero(scores >= 0.6)
        if not len(selected):
            return []
        values, anchors = locations[selected], self.anchors[selected]
        center, size = values[:, :2] / 224 + anchors, values[:, 2:4] / 224
        bias, scale = np.asarray([left, top]) / ratio, max(height, width)
        corners = np.stack((center - size / 2, center + size / 2), axis=1) * scale - bias
        boxes = np.c_[corners[:, 0], corners[:, 1] - corners[:, 0]]
        keep = cv2.dnn.NMSBoxes(boxes.tolist(), scores[selected].tolist(), 0.6, 0.3)
        detections = []
        for index in np.asarray(keep).reshape(-1)[:self.settings.body_max_people]:
            keypoints = (values[index, 4:].reshape(4, 2) / 224 + anchors[index]) * scale - bias
            detections.append((corners[index], keypoints, float(scores[selected[index]])))
        return detections

    def _estimate_pose(self, frame, detection, with_pose=True):
        face_corners, keypoints, score = detection
        center, direction = keypoints[0], keypoints[1] - keypoints[0]
        radius = float(np.linalg.norm(direction))
        if not 8 <= radius <= max(frame.shape[:2]) * 2 or not np.isfinite(keypoints).all():
            return None
        person_box = _clip_box([center - radius, center + radius], frame.shape)
        face_size = face_corners[1] - face_corners[0]
        face_box = _clip_box([face_corners[0] - face_size * 0.3,
                              face_corners[1] + face_size * 0.3], frame.shape)
        if not with_pose:
            return PersonObservation(person_box or face_box, face_box, {}, score)
        angle = np.degrees(np.pi / 2 - np.arctan2(-direction[1], direction[0]))
        transform = cv2.getRotationMatrix2D(tuple(map(float, center)), float(angle), 128 / radius)
        transform[:, 2] += np.asarray([128, 128]) - center
        roi = cv2.warpAffine(frame, transform, (256, 256))
        self.pose.setInput((cv2.cvtColor(roi, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0)[None])
        outputs = self.pose.forward(self.pose.getUnconnectedOutLayersNames())
        confidence = next(value for value in outputs if value.size == 1).item()
        points = {}
        if confidence >= 0.5:
            landmarks = next(value for value in outputs if value.size == 195).reshape(39, 5)
            inverse = cv2.invertAffineTransform(transform)
            xy = landmarks[:, :2] @ inverse[:, :2].T + inverse[:, 2]
            visibility = 1 / (1 + np.exp(-np.clip(landmarks[:, 3:], -50, 50)))
            for name, index in (("nose", 0), ("left_eye", 2), ("right_eye", 5),
                                ("mouth_left", 9), ("mouth_right", 10),
                                ("left_shoulder", 11), ("right_shoulder", 12),
                                ("left_wrist", 15), ("right_wrist", 16),
                                ("left_hip", 23), ("right_hip", 24),
                                ("left_ankle", 27), ("right_ankle", 28),
                                ("left_heel", 29), ("right_heel", 30),
                                ("left_foot", 31), ("right_foot", 32)):
                x, y = xy[index]
                if (np.isfinite(xy[index]).all() and min(visibility[index]) >= 0.5
                        and 0 <= x < frame.shape[1] and 0 <= y < frame.shape[0]):
                    points[name] = [float(x), float(y)]
            if "left_shoulder" in points and "right_shoulder" in points:
                # Model nemá anatomický bod krku. Odhad leží mezi středem ramen a hlavou.
                middle = (np.asarray(points["left_shoulder"]) + points["right_shoulder"]) / 2
                head = np.asarray(points.get("nose", middle))
                points["neck_estimate"] = (middle + 0.2 * (head - middle)).tolist()
        if person_box is None:
            person_box = face_box
        return PersonObservation(person_box, face_box, points, score)
