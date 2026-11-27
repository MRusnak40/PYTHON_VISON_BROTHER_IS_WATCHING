"""Výběr úplné postavy a hrubé barvy trupu; bez nových modelů a odhadu identity."""

import cv2
import numpy as np
from .quality import estimate_view


def full_body_sample(frame, person, face_view="unknown"):
    points = person.points
    if face_view == "unknown":
        face_view = estimate_view(points)
    required = ("left_shoulder", "right_shoulder", "left_hip", "right_hip",
                "left_ankle", "right_ankle", "left_foot", "right_foot")
    if not all(name in points for name in required) or person.face_box is None:
        return None
    xy = np.asarray(list(points.values()), dtype=float)
    fx, fy, fw, fh = person.face_box
    xy = np.vstack((xy, [[fx, fy], [fx + fw, fy + fh]]))
    if not np.isfinite(xy).all():
        return None
    left, top = xy.min(axis=0)
    right, bottom = xy.max(axis=0)
    width, height = right - left, bottom - top
    # Okrajový/oříznutý záběr se nevydává za celou postavu.
    margin = max(4, height * 0.04)
    if (height < 180 or width < 35 or left < margin or top < margin
            or right + margin >= frame.shape[1] or bottom + margin >= frame.shape[0]):
        return None
    x1, y1, x2, y2 = map(int, (left - margin, top - margin, right + margin, bottom + margin))
    crop = frame[y1:y2, x1:x2]
    shoulders = np.asarray([points["left_shoulder"], points["right_shoulder"]])
    hips = np.asarray([points["left_hip"], points["right_hip"]])
    torso_height = float(np.linalg.norm(shoulders.mean(axis=0) - hips.mean(axis=0)))
    ratio = float(np.linalg.norm(shoulders[0] - shoulders[1])) / max(1, torso_height)
    view = "unknown"
    if face_view == "front" and ratio >= 0.65:
        view = "front"
    elif face_view in ("left", "right") and ratio < 0.65:
        view = "side"
    small = cv2.resize(crop, (max(1, round(crop.shape[1] * min(1, 512 / height))),
                              max(1, round(crop.shape[0] * min(1, 512 / height)))))
    sharpness = float(cv2.Laplacian(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    if sharpness < 12:
        return None
    metadata = {"view": view, "view_is_estimate": True, "full_body": True,
                "full_body_basis": "visible_shoulders_hips_ankles_feet_and_head_margin",
                "box": [x1, y1, x2 - x1, y2 - y1], "pixel_height": int(height),
                "sharpness": round(sharpness, 2), "clothing": torso_colors(frame, points),
                "selection_score": float(height * min(sharpness, 300) ** 0.5)}
    return crop, metadata


def torso_colors(frame, points):
    """Podíly hrubých HSV barev uvnitř trupu; osvětlení může odhad zkreslit."""
    polygon = np.asarray([points[name] for name in
                          ("left_shoulder", "right_shoulder", "right_hip", "left_hip")], dtype=float)
    polygon = polygon.mean(axis=0) + 0.7 * (polygon - polygon.mean(axis=0))
    left, top = np.floor(polygon.min(axis=0)).astype(int)
    right, bottom = np.ceil(polygon.max(axis=0)).astype(int)
    if right - left < 8 or bottom - top < 8:
        return {"method": "torso_hsv_estimate", "colors": [], "garment": None, "pattern": None}
    roi = frame[top:bottom + 1, left:right + 1]
    scale = min(1, 96 / max(roi.shape[:2]))
    image = cv2.resize(roi, (max(1, round(roi.shape[1] * scale)), max(1, round(roi.shape[0] * scale))))
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(mask, np.round((polygon - [left, top]) * scale).astype(np.int32), 255)
    pixels = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[mask != 0]
    if not len(pixels):
        return {"method": "torso_hsv_estimate", "colors": [], "garment": None, "pattern": None}
    h, s, v = pixels.T
    labels = np.full(len(pixels), "unknown", dtype="<U8")
    labels[(h < 10) | (h >= 170)] = "red"
    labels[(h >= 10) & (h < 25)] = "orange"
    labels[(h >= 25) & (h < 35)] = "yellow"
    labels[(h >= 35) & (h < 85)] = "green"
    labels[(h >= 85) & (h < 100)] = "cyan"
    labels[(h >= 100) & (h < 135)] = "blue"
    labels[(h >= 135) & (h < 170)] = "purple"
    labels[(h >= 5) & (h < 30) & (v < 160) & (s >= 50)] = "brown"
    labels[s < 45] = "gray"
    labels[(s < 45) & (v > 195)] = "white"
    labels[v < 45] = "black"
    names, counts = np.unique(labels, return_counts=True)
    colors = sorted(({"name": str(name), "pixel_fraction": round(int(count) / len(labels), 3)}
                     for name, count in zip(names, counts) if count / len(labels) >= 0.08),
                    key=lambda item: item["pixel_fraction"], reverse=True)[:3]
    return {"method": "torso_hsv_estimate", "colors": colors, "garment": None, "pattern": None}
