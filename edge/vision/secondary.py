"""Postavy a ukládání jejich vzorků mimo prioritní detekci a rozpoznávání tváří."""

from threading import Condition, Thread
from time import monotonic
from typing import NamedTuple

from .body import BodyProcessor


class BodyResult(NamedTuple):
    people: list
    frame: object
    observed_at: object
    timestamp: float
    faces: tuple = ()


class SecondaryWorker:
    def __init__(self, settings):
        self.settings = settings
        self.condition = Condition()
        self.processor = None
        self.thread = None
        self.pending, self.results, self.samples, self.owners = {}, {}, {}, {}
        self.stopped, self.error = False, None
        self.busy = None
        self.last_kind = "sample"
        self.processed = self.discarded = 0
        self.sample_bytes = 0
        self.sample_byte_limit = 64 * 1024 * 1024

    def _start(self):
        if self.thread is None:
            self.thread = Thread(target=self._run, name="vision-secondary", daemon=True)
            self.thread.start()
        self.condition.notify_all()

    def submit_body(self, owner, frame, observed_at, timestamp, faces=()):
        with self.condition:
            if self.stopped:
                return
            token = self.owners.setdefault(owner, object())
            self.pending[owner] = token, frame, observed_at, timestamp, faces
            self._start()

    def take_body(self, owner):
        with self.condition:
            return self.results.pop(owner, None)

    def save_sample(self, owner, store, camera_id, person_id, crop, metadata, now, timestamp):
        key = owner, person_id, metadata["observation_id"], metadata["view"]
        with self.condition:
            if self.stopped or (key not in self.samples and len(self.samples) >= 64):
                return
            previous = self.samples.get(key)
            replaced_bytes = previous[4].nbytes if previous is not None else 0
            if self.sample_bytes - replaced_bytes + crop.nbytes > self.sample_byte_limit:
                return
            token = self.owners.setdefault(owner, object())
            self.samples[key] = (token, store, camera_id, person_id, crop.copy(), dict(metadata), now, timestamp)
            self.sample_bytes += crop.nbytes - replaced_bytes
            self._start()

    def cancel(self, owner):
        with self.condition:
            self.owners.pop(owner, None)
            self.pending.pop(owner, None)
            self.results.pop(owner, None)
            for key in [key for key in self.samples if key[0] == owner]:
                self.sample_bytes -= self.samples.pop(key)[4].nbytes

    def _run(self):
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.stopped or self.pending or self.samples)
                    if self.stopped:
                        return
                    sample_job = self.samples and (not self.pending or self.last_kind == "body")
                    if sample_job:
                        key = next(iter(self.samples))
                        job = self.samples.pop(key)
                        self.sample_bytes -= job[4].nbytes
                        owner, token = key[0], job[0]
                        self.last_kind = "sample"
                    else:
                        owner = next(iter(self.pending))
                        job = self.pending.pop(owner)
                        token = job[0]
                        self.last_kind = "body"
                    self.busy = owner
                try:
                    if self.owners.get(owner) is not token:
                        continue
                    if sample_job:
                        _, store, camera, person, crop, metadata, now, timestamp = job
                        store.save_body(camera, person, crop, metadata, now, timestamp)
                    else:
                        _, frame, observed_at, timestamp, faces = job
                        if monotonic() - timestamp > self.settings.track_timeout:
                            self.discarded += 1
                            continue
                        if self.processor is None:
                            self.processor = BodyProcessor(self.settings)
                        result = BodyResult(self.processor.detect(frame), frame, observed_at, timestamp, faces)
                        with self.condition:
                            if self.owners.get(owner) is token:
                                self.results[owner] = result
                                self.processed += 1
                finally:
                    with self.condition:
                        self.busy = None
        except Exception as error:
            # Chybu disku nesmíme skrýt jako chybějící postavu.
            with self.condition:
                self.error, self.stopped = error, True
                self.condition.notify_all()

    def status(self):
        with self.condition:
            state = self.processor.status() if self.processor is not None else {"enabled": self.settings.body_enabled,
                                                                                "ready": False, "error": None}
            return {**state, "pending_count": len(self.pending), "sample_queue_count": len(self.samples),
                    "sample_queue_bytes": self.sample_bytes, "sample_byte_limit": self.sample_byte_limit,
                    "busy": self.busy is not None, "processed": self.processed, "discarded": self.discarded,
                    "worker_error": type(self.error).__name__ if self.error else None}

    def close(self):
        with self.condition:
            self.stopped = True
            self.pending.clear()
            self.samples.clear()
            self.sample_bytes = 0
            self.results.clear()
            self.owners.clear()
            self.condition.notify_all()
        if self.thread is not None:
            self.thread.join()
