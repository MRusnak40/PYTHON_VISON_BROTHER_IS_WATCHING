"""Zarovnání pěti bodů tváře do stejné polohy, měřítka a natočení.

Jde o 2D podobnostní transformaci, nikoli rekonstrukci neviditelných částí tváře.
Model identity se nemění; metadata zaznamenávají změněné předzpracování.
"""

import cv2
import numpy as np


ALIGNMENT_VERSION = "five_point_similarity_v1"
LANDMARK_NAMES = ("left_eye", "right_eye", "nose", "mouth_left", "mouth_right")


def align_face(crop, keypoints, box):
    """Vrátí zarovnaný BGR obraz a jeho body, nebo None při neověřené geometrii."""
    if not all(name in keypoints for name in LANDMARK_NAMES):
        return None
    height, width = crop.shape[:2]
    source = np.asarray([keypoints[name] for name in LANDMARK_NAMES], dtype=np.float64)
    source -= np.asarray(box[:2])
    if (source.shape != (5, 2) or not np.isfinite(source).all() or np.any(source < 0)
            or np.any(source[:, 0] >= width) or np.any(source[:, 1] >= height)):
        return None
    # Šablona je popsaná v souřadnicích obrazu, nezávisle na pojmenování očí detektoru.
    source[:2] = source[:2][np.argsort(source[:2, 0])]
    source[3:] = source[3:][np.argsort(source[3:, 0])]
    if np.linalg.norm(source[1] - source[0]) < 8:
        return None
    size = 160
    target = np.asarray([[0.32, 0.37], [0.68, 0.37], [0.50, 0.57],
                         [0.36, 0.76], [0.64, 0.76]]) * size
    source_center, target_center = source.mean(axis=0), target.mean(axis=0)
    centered = source - source_center
    variance = np.square(centered).sum() / len(source)
    if variance <= 0:
        return None
    # Nejmenší čtverce: společné měřítko a rotace, bez protažení obličeje či zrcadlení.
    left, singular, right = np.linalg.svd((target - target_center).T @ centered / len(source))
    signs = np.asarray([1.0, 1.0 if np.linalg.det(left @ right) > 0 else -1.0])
    rotation = left @ np.diag(signs) @ right
    scale = float(np.dot(singular, signs) / variance)
    matrix = np.column_stack((scale * rotation, target_center - scale * rotation @ source_center))
    transformed = source @ matrix[:, :2].T + matrix[:, 2]
    error = np.linalg.norm(transformed - target, axis=1).mean() / np.linalg.norm(target[1] - target[0])
    if not np.isfinite(matrix).all() or scale <= 0 or error > 0.5:
        return None
    image = cv2.warpAffine(crop, matrix, (size, size), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT)
    points = {name: tuple(map(float, point)) for name, point in zip(LANDMARK_NAMES, transformed)}
    return image, points
