"""Místní intervaly pozorování a trvalá neodeslaná fronta pro budoucí backend.

SQLite je pouze EDGE úložiště. Tento modul nic neposílá po síti.
"""

import json
import sqlite3
from hashlib import sha256
import cv2
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


class ObservationStore:
    def __init__(self, settings):
        self.lock = RLock()
        self.settings = settings
        self.root = Path(settings.data_dir).resolve()
        path = self.root / "storage" / "observations.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS observations
                (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL, status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox
                (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS body_samples
                (slot TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS observations_status ON observations(status);
            CREATE INDEX IF NOT EXISTS observations_updated ON observations(updated_at);
            CREATE INDEX IF NOT EXISTS outbox_updated ON outbox(updated_at);
        """)
        row = self.db.execute("SELECT value FROM metadata WHERE key='edge_id'").fetchone()
        self.edge_id = settings.edge_id or (row[0] if row else str(uuid4()))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES ('edge_id', ?)", (self.edge_id,))
            # Restart nikdy neprodlouží pozorování přes dobu, kdy EDGE neběžel.
            for (raw,) in self.db.execute("SELECT payload FROM observations WHERE status='active'").fetchall():
                payload = json.loads(raw)
                if payload["status"] == "active":
                    payload.update(status="closed", end_reason="process_interrupted")
                    self._save(payload)
        self.active = {}
        self.paused = set()
        self.accepted_after = {}
        self.cameras = {c.id: c for c in settings.cameras}

    def _event(self, event_id, event_type, payload, now):
        envelope = {"schema_version": 1, "event_id": event_id, "edge_id": self.edge_id,
                    "type": event_type, "recorded_at": now, "payload": payload}
        self.db.execute("INSERT OR REPLACE INTO outbox VALUES (?, ?, ?)",
                        (event_id, json.dumps(envelope, ensure_ascii=False, allow_nan=False), now))

    def _save(self, payload):
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT OR REPLACE INTO observations VALUES (?, ?, ?, ?)",
                        (payload["observation_id"], json.dumps(payload, ensure_ascii=False, allow_nan=False), now, payload["status"]))
        # Stejné ID je idempotentní aktualizace intervalu, nikoli nová návštěva.
        self._event(payload["observation_id"], "observation.updated", payload, now)

    def record(self, owner, camera_id, now, timestamp, visible, held, missing=None, seen_times=None):
        """visible: person_id → stabilní token stopy; held: person_id → max. mezera.

        Čas roste jen mezi skutečnými detekcemi. Odhad mezery se přičte až při návratu.
        """
        with self.lock, self.db:
            missing = set(held) - set(visible) if missing is None else missing
            seen_times = {} if seen_times is None else seen_times
            if camera_id in self.paused or timestamp < self.accepted_after.get(camera_id, timestamp):
                return {}
            current = {key: value for key, value in self.active.items() if key[0] == owner}
            for key, state in list(current.items()):
                person_id = key[1]
                sample_time = seen_times.get(person_id, (now, timestamp))[1] if person_id in visible else timestamp
                gap = max(0, sample_time - state["last"])
                if (gap < 0 or gap > held.get(person_id, self.settings.track_recovery_window)
                        or (person_id not in visible and person_id not in held)):
                    self._end(key, "track_lost")
            for person_id, token in visible.items():
                captured_at, seen_at = seen_times.get(person_id, (now, timestamp))
                if seen_at < self.accepted_after.get(camera_id, seen_at):
                    continue
                key = owner, person_id
                state = self.active.get(key)
                if state is not None and seen_at <= state["last"]:
                    continue
                if state is None:
                    config = self.cameras.get(camera_id)
                    payload = {"observation_id": str(uuid4()), "edge_id": self.edge_id,
                               "camera_id": camera_id, "camera_name": config.name if config else camera_id,
                               "location": config.location if config else None, "person_id": person_id,
                               "seen_from": captured_at.isoformat(), "seen_to": captured_at.isoformat(),
                               "observed_seconds": 0.0, "estimated_gap_seconds": 0.0,
                               "status": "active", "end_reason": None,
                               "meaning": "camera_observation_not_verified_room_stay"}
                    state = self.active[key] = {"payload": payload, "last": seen_at,
                                                "saved": seen_at, "missing": False, "token": token,
                                                "last_utc": captured_at, "segments": []}
                    self._save(payload)
                else:
                    gap = max(0, seen_at - state["last"])
                    field = ("estimated_gap_seconds" if state["missing"] or state["token"] != token
                             else "observed_seconds")
                    state["payload"][field] += gap
                    segments = state["segments"]
                    if segments and segments[-1][2] == field:
                        start, _, kind, duration = segments[-1]
                        segments[-1] = (start, captured_at, kind, duration + gap)
                    else:
                        segments.append((state["last_utc"], captured_at, field, gap))
                    # Stačí historie pro zpětné odečtení detekčního okna zamrznutí.
                    while len(segments) > 1 and (captured_at - segments[0][1]).total_seconds() > self.settings.camera_freeze_seconds + 5:
                        segments.pop(0)
                    state["payload"]["seen_to"] = captured_at.isoformat()
                    state.update(last=seen_at, missing=False, token=token, last_utc=captured_at)
                    if seen_at - state["saved"] >= 2:
                        self._save(state["payload"])
                        state["saved"] = seen_at
            for (current_owner, person_id), state in self.active.items():
                if current_owner == owner and person_id in missing and person_id not in visible:
                    state["missing"] = True
            return {key[1]: dict(state["payload"]) for key, state in self.active.items() if key[0] == owner}

    def _end(self, key, reason, cutoff=None):
        state = self.active.pop(key)
        payload = state["payload"]
        if cutoff is not None and payload["seen_to"] > cutoff.isoformat():
            for start, end, field, duration in state["segments"]:
                if end > cutoff:
                    total = (end - start).total_seconds()
                    fraction = min(1, max(0, (end - max(start, cutoff)).total_seconds() / total)) if total > 0 else 1
                    payload[field] = max(0, payload[field] - duration * fraction)
            payload["seen_to"] = max(payload["seen_from"], cutoff.isoformat())
        payload.update(status="closed", end_reason=reason)
        self._save(payload)

    def end_owner(self, owner, reason):
        with self.lock, self.db:
            for key in [key for key in self.active if key[0] == owner]:
                self._end(key, reason)

    def camera_health(self, camera_id, status, message, cutoff=None, timestamp=None):
        with self.lock, self.db:
            if status == "online":
                self.paused.discard(camera_id)
                # Dobíhající výpočet snímku před výpadkem nesmí otevřít nový interval.
                if timestamp is not None:
                    self.accepted_after[camera_id] = timestamp
            else:
                self.paused.add(camera_id)
                for key in [key for key, state in self.active.items()
                            if state["payload"]["camera_id"] == camera_id]:
                    self._end(key, "camera_" + status, cutoff)
            now = datetime.now(timezone.utc).isoformat()
            self._event(str(uuid4()), "camera.health", {"camera_id": camera_id,
                        "status": status, "message": message,
                        "suspected_since": cutoff.isoformat() if cutoff else None}, now)

    def pending_events(self, limit=100):
        with self.lock:
            rows = self.db.execute("SELECT payload FROM outbox ORDER BY updated_at, id LIMIT ?",
                                   (max(1, min(int(limit), 1000)),)).fetchall()
            return [json.loads(row[0]) for row in rows]

    def target_found(self, payload, now):
        with self.lock, self.db:
            if payload["camera_id"] not in self.paused:
                self._event(str(uuid4()), "target.found", payload, now.isoformat())

    def save_body(self, camera_id, person_id, crop, metadata, now, timestamp=None):
        """Nejvýše jeden nejlepší snímek každého pohledu v intervalu pozorování."""
        slot = json.dumps([self.edge_id, camera_id, person_id, metadata.get("observation_id"), metadata["view"]])
        with self.lock:
            if camera_id in self.paused or (timestamp is not None
                    and timestamp < self.accepted_after.get(camera_id, timestamp)):
                return
            row = self.db.execute("SELECT payload FROM body_samples WHERE slot=?", (slot,)).fetchone()
            previous = json.loads(row[0]) if row else None
            if previous and (now - datetime.fromisoformat(previous["captured_at"])).total_seconds() < 2:
                return
            if previous and metadata["selection_score"] <= previous["selection_score"] * 1.15:
                return
            directory = self.root / "storage" / "body-samples"
            directory.mkdir(parents=True, exist_ok=True)
            file = directory / (uuid4().hex + ".png")
            payload = {**metadata, "person_id": person_id, "camera_id": camera_id,
                       "edge_id": self.edge_id, "captured_at": now.isoformat(),
                       "file": file.relative_to(self.root).as_posix(),
                       "identity_source": "face_confirmed_track"}
            encoded, image = cv2.imencode(".png", crop, [cv2.IMWRITE_PNG_COMPRESSION, 3])
            if not encoded:
                raise OSError("Snimek postavy nelze zakodovat.")
            try:
                file.write_bytes(image.tobytes())
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO body_samples VALUES (?, ?)",
                                    (slot, json.dumps(payload, ensure_ascii=False, allow_nan=False)))
                    # Slot má stabilní event ID, neodeslaný vzorek lze nahradit lepším.
                    self._event(sha256(slot.encode()).hexdigest(), "body_sample.updated", payload,
                                datetime.now(timezone.utc).isoformat())
            except Exception:
                file.unlink(missing_ok=True)
                raise
            if previous:
                old = (self.root / previous["file"]).resolve()
                if old.parent != directory.resolve():
                    raise ValueError("Neplatna cesta ulozene postavy.")
                old.unlink(missing_ok=True)

    def body_samples(self, limit=100):
        with self.lock:
            return [json.loads(row[0]) for row in self.db.execute(
                "SELECT payload FROM body_samples ORDER BY rowid DESC LIMIT ?", (max(1, min(int(limit), 1000)),))]

    def acknowledge(self, events):
        """Budoucí adaptér volá až po potvrzení backendu; nesmaže novější verzi intervalu."""
        with self.lock, self.db:
            for event in events:
                self.db.execute("DELETE FROM outbox WHERE id=? AND updated_at=?",
                                (event["event_id"], event["recorded_at"]))

    def recent(self, limit=100):
        with self.lock:
            rows = self.db.execute("SELECT payload FROM observations ORDER BY updated_at DESC LIMIT ?",
                                   (max(1, min(int(limit), 1000)),)).fetchall()
            return [json.loads(row[0]) for row in rows]

    def close(self):
        with self.lock, self.db:
            for key in list(self.active):
                self._end(key, "edge_stopped")
        self.db.close()
