"""Stáhne pouze model zakrytí a jeho licenci z oficiálního archivu OFIQ.

Spuštění: edge/.venv/Scripts/python.exe scripts/download_occlusion_model.py
HTTP Range zabrání stahování celého 422MB balíku ostatních modelů.
"""

import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile


URL = "https://standards.iso.org/iso-iec/29794/-5/ed-2/en/OFIQ-MODELS.zip"
MODEL_ENTRY = "models/face_occlusion_segmentation/face_occlusion_segmentation_ort.onnx"
LICENSE_ENTRY = "models/face_occlusion_segmentation/LICENSE.md"
MODEL_SHA256 = "e847464bd8c0c596e8921c18d303fc6bf0ddb4a127ba4d1213c19701ed8790d0"
DESTINATION = Path(__file__).resolve().parents[1] / "edge" / "models"


class RangeReader(io.RawIOBase):
    """Soubor pro zipfile; čte jen vyžádané rozsahy po ověřeném HTTPS."""

    def __init__(self):
        with urllib.request.urlopen(urllib.request.Request(URL, method="HEAD"), timeout=30) as response:
            self.size = int(response.headers["Content-Length"])
        self.position = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = offset if whence == 0 else self.position + offset if whence == 1 else self.size + offset
        if not 0 <= self.position <= self.size:
            raise ValueError("Neplatny rozsah ZIP archivu.")
        return self.position

    def read(self, length=-1):
        length = min(self.size - self.position, length if length >= 0 else self.size - self.position)
        if not length:
            return b""
        if length > 120_000_000:
            raise ValueError("Neocekavane velky rozsah; cely archiv se nestahuje.")
        end = self.position + length - 1
        request = urllib.request.Request(URL, headers={"Range": f"bytes={self.position}-{end}"})
        with urllib.request.urlopen(request, timeout=60) as response:
            expected = f"bytes {self.position}-{end}/{self.size}"
            if response.status != 206 or response.headers.get("Content-Range") != expected:
                raise OSError("Server neposkytl pozadovany HTTP Range.")
            data = response.read(length)
        if len(data) != length:
            raise OSError("Neuplny prenos modelu.")
        self.position += len(data)
        return data


def main():
    destination = DESTINATION / Path(MODEL_ENTRY).name
    if destination.exists():
        digest = hashlib.sha256(destination.read_bytes()).hexdigest()
        if MODEL_SHA256 and digest != MODEL_SHA256:
            raise ValueError("Existujici model ma jiny SHA-256; ponechavam ho beze zmeny.")
        print(f"Model uz existuje. SHA-256: {digest}")
        return
    print("Stahuji model kontroly zakryti OFIQ (~57 MB) a licenci...", flush=True)
    with zipfile.ZipFile(RangeReader()) as archive:
        info = archive.getinfo(MODEL_ENTRY)
        if info.file_size > 120_000_000:
            raise ValueError("Neocekavana velikost modelu.")
        license_text = archive.read(LICENSE_ENTRY).decode("utf-8").replace("\r", "")
        data = archive.read(MODEL_ENTRY)  # zipfile ověří také CRC přenesených dat.
    digest = hashlib.sha256(data).hexdigest()
    if MODEL_SHA256 and digest != MODEL_SHA256:
        raise ValueError("Stazeny model ma neocekavany SHA-256; neukladam ho.")
    DESTINATION.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".onnx.part")
    temporary.write_bytes(data)
    temporary.replace(destination)
    (DESTINATION / "OCCLUSION_MODEL_LICENSE.md").write_text(license_text, encoding="utf-8")
    print(f"Ulozen model, {len(data)} bajtu. SHA-256: {digest}", flush=True)


if __name__ == "__main__":
    main()
