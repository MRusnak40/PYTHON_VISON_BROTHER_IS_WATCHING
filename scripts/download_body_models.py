"""Stáhne dva Apache-2.0 modely OpenCV Zoo a ověří pevné SHA-256; žádný instalační kód."""

import hashlib
from pathlib import Path
import ssl
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from edge.vision.body import MODEL_FILES


def main():
    destination = ROOT / "edge" / "models"
    destination.mkdir(parents=True, exist_ok=True)
    for name, model in MODEL_FILES.items():
        target = destination / name
        if target.is_file():
            with target.open("rb") as stream:
                if (target.stat().st_size == model["size"]
                        and hashlib.file_digest(stream, "sha256").hexdigest() == model["sha256"]):
                    print(name + ": hash OK", flush=True)
                    continue
        url = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/{model['folder']}/{name}"
        partial = target.with_suffix(".part")
        try:
            digest, size = hashlib.sha256(), 0
            with urlopen(url, timeout=60, context=ssl.create_default_context()) as response, partial.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > model["size"]:
                        raise ValueError("Model prekrocil ocekavanou velikost.")
                    digest.update(chunk)
                    output.write(chunk)
            if size != model["size"] or digest.hexdigest() != model["sha256"]:
                raise ValueError("Model nema ocekavanou velikost nebo SHA-256.")
            partial.replace(target)
            print(name + ": stazeno, hash OK", flush=True)
        finally:
            partial.unlink(missing_ok=True)
    license_url = "https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/pose_estimation_mediapipe/LICENSE"
    with urlopen(license_url, timeout=30, context=ssl.create_default_context()) as response:
        license_text = response.read().decode("utf-8")
    if "Apache License" not in license_text or "Version 2.0" not in license_text:
        raise ValueError("Neocekavany licencni text modelu.")
    (destination / "PERSON_POSE_LICENSE.txt").write_text(license_text, encoding="utf-8")
    print("Licence Apache-2.0 ulozena.", flush=True)


if __name__ == "__main__":
    main()
