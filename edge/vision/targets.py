"""Místní cíle z fotografií. Referenční fotografie sama není návštěvou osoby."""

import json
import re
from pathlib import Path
from threading import RLock
from uuid import uuid4
from time import monotonic

import cv2
import numpy as np

from .profiles import cosine_distance
from .reset import _checked_tree


class TargetStore:
    def __init__(self, settings):
        self.settings = settings
        self.root = Path(settings.data_dir).resolve()
        self.directory = self.root / "targets"
        self.path = self.directory / "targets.json"
        self.lock = RLock()
        self.revision = 0
        self.last_found = None
        self.entries = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if (data.get("model") != settings.model_name or data.get("normalization") != "base"
                    or not isinstance(data.get("targets"), list)):
                raise ValueError("Soubor cilu ma neplatne schema/model.")
            ids = set()
            for entry in data["targets"]:
                vector = np.asarray(entry["embedding"], dtype=float)
                if (not re.fullmatch(r"target-[a-f0-9]{32}", entry["target_id"])
                        or entry["target_id"] in ids or not isinstance(entry["name"], str)
                        or entry.get("image") != entry["target_id"] + ".png"
                        or vector.shape != (settings.embedding_size,)
                        or not np.isfinite(vector).all() or np.linalg.norm(vector) == 0):
                    raise ValueError("Soubor cilu obsahuje neplatny cil.")
                ids.add(entry["target_id"])
            self.entries = data["targets"]

    def _write(self, entries):
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.directory / (".targets-" + uuid4().hex + ".tmp")
        try:
            temporary.write_text(json.dumps({"model": self.settings.model_name, "normalization": "base",
                                             "targets": entries}, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def match(self, embedding):
        with self.lock:
            ranked = sorted((cosine_distance(embedding, entry["embedding"]), index)
                            for index, entry in enumerate(self.entries))
            if not ranked:
                return None, None, False
            distance, index = ranked[0]
            uncertain = (distance > self.settings.match_distance
                         or (len(ranked) > 1 and ranked[1][0] - distance < self.settings.match_margin))
            if distance >= self.settings.new_person_distance:
                return None, distance, False
            return dict(self.entries[index]), distance, uncertain

    def add(self, candidate, name):
        quality = candidate.quality
        vector = np.asarray(candidate.embedding, dtype=float)
        if (not quality["usable"] or quality["score"] < self.settings.identity_quality
                or not quality.get("well_exposed", False)
                or vector.shape != (self.settings.embedding_size,)
                or not np.isfinite(vector).all() or np.linalg.norm(vector) == 0):
            raise ValueError("Fotografie nema dostatecne citelny a nezakryty oblicej.")
        with self.lock:
            existing, _, uncertain = self.match(candidate.embedding)
            if existing is not None:
                if uncertain:
                    raise ValueError("Podobny cil uz existuje. Pouzij jasnejsi fotografii.")
                return existing, False
            if len(self.entries) >= 32:
                raise ValueError("Lze ulozit nejvyse 32 cilu.")
            revision = self.revision
        _checked_tree(self.root, self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        target_id = "target-" + uuid4().hex
        entry = {"target_id": target_id, "name": re.sub(r"[\x00-\x1f]", "", name).strip()[:60] or target_id,
                 "embedding": candidate.embedding, "quality": quality, "image": target_id + ".png"}
        file = self.directory / entry["image"]
        temporary = self.directory / ("." + target_id + ".png.tmp")
        # Velká fotografie nesmí při kódování blokovat status GUI ani matching cíle.
        success, image = cv2.imencode(".png", candidate.crop)
        if not success:
            raise OSError("Fotografii cile nelze ulozit.")
        try:
            temporary.write_bytes(image.tobytes())
            with self.lock:
                if self.revision != revision:
                    raise ValueError("Seznam cilu se mezitim zmenil. Opakuj import.")
                try:
                    temporary.replace(file)
                    self._write(self.entries + [entry])
                except Exception:
                    file.unlink(missing_ok=True)
                    raise
                self.entries.append(entry)
                self.revision += 1
                return dict(entry), True
        finally:
            temporary.unlink(missing_ok=True)

    def report(self, result, camera_id, now):
        with self.lock:
            self.last_found = {"name": result["name"], "target_id": result["target_id"],
                               "camera_id": camera_id, "seen_at": now.isoformat(), "updated": monotonic()}

    def status(self):
        with self.lock:
            found = dict(self.last_found) if self.last_found and monotonic() - self.last_found["updated"] < 3 else None
            return {"count": len(self.entries), "revision": self.revision, "last_found": found}

    def clear(self):
        _checked_tree(self.root, self.directory)
        with self.lock:
            files = [file for file in self.directory.glob("target-*.png")
                     if re.fullmatch(r"target-[a-f0-9]{32}\.png", file.name)]
            self._write([])
            self.entries.clear()
            self.last_found = None
            self.revision += 1
        for file in files:
            file.unlink(missing_ok=True)


class TargetMatcher:
    """Hlasování cíle nad jednou generací stopy; volá pouze vlákno její pipeline."""

    def __init__(self, store, settings):
        self.store, self.settings = store, settings

    def sync(self, track):
        generation = (self.store.revision if self.store is not None else -1, track.recognition_version)
        if track.target_generation != generation:
            held = (track.target_generation is not None and track.target_generation[0] == generation[0]
                    and track.target_result is not None and track.target_result["state"] == "confirmed"
                    and not track.needs_revalidation)
            track.target_generation = generation
            if not held:
                track.target_result = None
            track.target_history.clear()
            track.next_target_check = 0.0

    def due(self, track, timestamp):
        return (self.store is not None and bool(self.store.entries) and timestamp >= track.next_target_check
                and (not track.target_result or track.target_result["state"] != "confirmed"))

    def check(self, track, candidate, camera_id, now, timestamp, seen_at):
        if self.store is None:
            return None
        with self.store.lock:
            if not self.store.entries:
                return None
            self.sync(track)
            track.next_target_check = timestamp + 0.6
            if candidate is None:
                track.target_history.clear()
                track.target_result = None
                return None
            target, distance, ambiguous = self.store.match(candidate.embedding)
            votes = track.target_history
            votes[:] = [(time, identity) for time, identity in votes if 0 <= seen_at - time <= self.settings.match_window]
            votes.append((seen_at, target["target_id"] if target is not None and not ambiguous else None))
            votes[:] = votes[-self.settings.match_history_size:]
            if target is None:
                track.target_result = None
                return None
            required = self.settings.match_observations + (candidate.quality["score"] < self.settings.identity_quality
                                                           or not candidate.quality.get("well_exposed", True))
            count = sum(identity == target["target_id"] for _, identity in votes)
            confirmed = not ambiguous and count >= required and count / len(votes) >= self.settings.match_consensus
            old = track.target_result
            track.target_result = {"target_id": target["target_id"], "name": target["name"],
                                   "distance": distance, "state": "confirmed" if confirmed else "tentative"}
            if confirmed and (not old or old["state"] != "confirmed" or old["target_id"] != target["target_id"]):
                return {"status": "target_found", "target_id": target["target_id"], "target_name": target["name"],
                        "camera_id": camera_id, "track_id": track.track_id, "distance": distance,
                        "captured_at": now.isoformat(), "identity_source": "face"}
            return None


def import_target(path, processor, targets):
    """Import mimo hlavní GUI vlákno; žádný přenos fotografie do sítě."""
    from PIL import Image, ImageOps  # Pillow je v requirements; rozměry kontrolujeme před dekódováním.
    path = Path(path)
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Fotografie smi mit nejvyse 20 MB.")
    with Image.open(path) as header:
        if header.width * header.height > 16_000_000:
            raise ValueError("Fotografie smi mit nejvyse 16 milionu pixelu.")
        image = cv2.cvtColor(np.asarray(ImageOps.exif_transpose(header).convert("RGB")), cv2.COLOR_RGB2BGR)
    faces = list(processor.detect(image, full_scan=True))
    if len(faces) != 1:
        raise ValueError("Fotografie musi obsahovat prave jeden citelny oblicej.")
    candidate = processor.embed(faces[0])
    if candidate is None:
        raise ValueError("Oblicej neni dostatecne citelny nebo je zakryty.")
    return targets.add(candidate, path.stem)
