"""Ověřený FaceMesh V2 z oficiálního Google balíku; bez instalace dalšího SDK."""

import hashlib
from io import BytesIO
from pathlib import Path
import ssl
import sys
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from edge.vision.eyes import BUNDLE_SHA256, BUNDLE_URL, MODEL_SHA256, MODEL_SIZE


def main():
    destination = ROOT / "edge" / "models"
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "face_mesh_v2.tflite"
    if (target.is_file() and target.stat().st_size == MODEL_SIZE
            and hashlib.sha256(target.read_bytes()).hexdigest() == MODEL_SHA256):
        print("FaceMesh V2: hash OK", flush=True)
    else:
        with urlopen(BUNDLE_URL, timeout=60, context=ssl.create_default_context()) as response:
            bundle = response.read(3758597)
        if len(bundle) != 3758596 or hashlib.sha256(bundle).hexdigest() != BUNDLE_SHA256:
            raise ValueError("Oficialni balik FaceMesh nema ocekavanou velikost/SHA-256.")
        with ZipFile(BytesIO(bundle)) as archive:
            model = archive.read("face_landmarks_detector.tflite")
        if len(model) != MODEL_SIZE or hashlib.sha256(model).hexdigest() != MODEL_SHA256:
            raise ValueError("Neocekavany model landmarku v baliku.")
        partial = target.with_suffix(".part")
        try:
            partial.write_bytes(model)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        print("FaceMesh V2: stazeno a overeno", flush=True)
    license_path = destination / "FACE_MESH_LICENSE.txt"
    if not license_path.is_file():
        url = "https://raw.githubusercontent.com/google-ai-edge/mediapipe/master/LICENSE"
        with urlopen(url, timeout=30, context=ssl.create_default_context()) as response:
            license_text = response.read(32768).decode("utf-8")
        if "Apache License" not in license_text or "Version 2.0" not in license_text:
            raise ValueError("Neocekavana licence MediaPipe.")
        license_path.write_text(license_text, encoding="utf-8")
    print("Licence: " + license_path.name, flush=True)


if __name__ == "__main__":
    main()
