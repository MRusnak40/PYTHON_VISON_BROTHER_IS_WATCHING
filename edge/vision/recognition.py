"""Omezené rozpoznávání výřezů na pozadí; tracky a galerie se mění pouze v pipeline."""

from dataclasses import replace
from threading import Condition, Thread
from time import monotonic, perf_counter
from typing import NamedTuple

import cv2

from .quality import recognition_weight


class PreparedFace(NamedTuple):
    observation: object
    captured_at: object
    seen_at: float
    candidate: object
    embedding_seconds: float
    embedding_calls: int
    selected_previous: bool
    error: Exception | None = None


class RecognitionPool:
    def __init__(self, settings, processor_factory):
        self.settings = settings
        self.processor_factory = processor_factory
        self.condition = Condition()
        self.pending, self.tickets, self.results = {}, {}, {}
        self.latest = {}
        self.deadlines = {}
        self.running = set()
        self.warming = set()
        self.last_served = {}
        self.threads = []
        self.processors = {}
        self.stopped, self.error = False, None
        self.completed = self.discarded = 0

    def submit(self, key, current, best=None, deadline=None):
        with self.condition:
            if self.error is not None:
                raise self.error
            if self.stopped or key in self.tickets:
                return False
            if (len(self.tickets) >= self.settings.recognition_queue_size
                    or sum(item[0] == key[0] for item in self.tickets) >= 16):
                return False
            token = object()
            self.tickets[key] = token
            self.pending[key] = token, current, best
            self.latest[key] = current, best
            self.deadlines[key] = current[2] + 10 if deadline is None else deadline
            while len(self.threads) < min(self.settings.recognition_workers, len(self.tickets)):
                index = len(self.threads)
                thread = Thread(target=self._run, args=(index,), name=f"face-recognition-{index + 1}", daemon=True)
                self.threads.append(thread)
                thread.start()
            self.condition.notify_all()
            return True

    def has(self, key):
        with self.condition:
            return key in self.tickets

    def refresh(self, key, observation, captured_at, timestamp):
        """Během přípravy modelu drží jediný čerstvý výřez stejné generace stopy."""
        with self.condition:
            if key not in self.tickets or key in self.results:
                return
            previous = self.latest[key][0]
            if timestamp - previous[2] < self.settings.recognition_interval:
                return
            current = replace(observation, keypoints=dict(observation.keypoints),
                              context_crop=observation.context_crop.copy() if observation.context_crop is not None else None)
            self.latest[key] = (current, captured_at, timestamp), None

    def stage(self, key):
        with self.condition:
            if self.tickets.get(key) in self.warming:
                return "pripravuji model rozpoznavani"
            return "cekam na vypocet" if key in self.pending else "rozpoznavam oblicej"

    def take_result(self, key):
        with self.condition:
            result = self.results.pop(key, None)
            if result is not None:
                self.tickets.pop(key, None)
                self.latest.pop(key, None)
                self.deadlines.pop(key, None)
            return result

    def cancel(self, owner, valid_keys=()):
        valid_keys = set(valid_keys)
        with self.condition:
            for key in [key for key in self.tickets if key[0] == owner and key not in valid_keys]:
                self.tickets.pop(key, None)
                self.pending.pop(key, None)
                self.results.pop(key, None)
                self.latest.pop(key, None)
                self.deadlines.pop(key, None)
            if not valid_keys:
                self.last_served.pop(owner, None)
            self.condition.notify_all()

    def _run(self, index):
        processor = None
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.stopped or self.pending)
                    if self.stopped:
                        return
                    # Střídání kamer; uvnitř kamery dřívější termín ověření/nové osoby.
                    key = min(self.pending, key=lambda item: (self.last_served.get(item[0], 0), self.deadlines[item]))
                    token, current, best = self.pending.pop(key)
                    self.last_served[key[0]] = monotonic()
                    self.running.add(token)
                result = None
                try:
                    if processor is None:
                        with self.condition:
                            self.warming.add(token)
                        try:
                            processor = self.processor_factory()
                            prepare = getattr(processor, "prepare_recognition", None)
                            if prepare is not None:
                                prepare()
                            with self.condition:
                                warm_current = self.latest.get(key, (current, best))[0][0]
                            # První oči/segmentace také načítají modely. Výřez pro
                            # vlastní embedding převezmeme až po celé této přípravě.
                            processor.evaluate(warm_current)
                            with self.condition:
                                self.processors[index] = processor
                        finally:
                            with self.condition:
                                self.warming.discard(token)
                    with self.condition:
                        if self.tickets.get(key) is not token:
                            continue
                        current, best = self.latest.get(key, (current, best))
                    if 0 <= monotonic() - current[2] <= self.settings.recognition_max_age:
                        processor.eyes.interval = self.settings.eye_interval * max(1, len(self.threads))
                        observation, captured_at, seen_at = current
                        quality = processor.evaluate(observation)
                        previous_selected = False
                        if quality["usable"] and best is not None and best[2] != seen_at:
                            previous, previous_at, previous_time, _ = best
                            checked = processor.evaluate(previous)
                            if checked["usable"] and recognition_weight(checked) > recognition_weight(quality):
                                observation, captured_at, seen_at = previous, previous_at, previous_time
                                quality, previous_selected = checked, True
                        candidate, seconds, calls = None, 0.0, 0
                        if quality["usable"] and quality["score"] >= self.settings.recognition_quality:
                            started = perf_counter()
                            candidate = processor.embed(observation)
                            seconds, calls = perf_counter() - started, 1
                        result = PreparedFace(observation, captured_at, seen_at, candidate,
                                              seconds, calls, previous_selected)
                except (ValueError, cv2.error) as error:
                    result = PreparedFace(current[0], current[1], current[2], None, 0, 0, False, error)
                finally:
                    with self.condition:
                        self.running.discard(token)
                        if self.tickets.get(key) is token:
                            if result is not None:
                                self.results[key] = result
                                self.completed += 1
                            else:
                                self.tickets.pop(key, None)
                                self.latest.pop(key, None)
                                self.deadlines.pop(key, None)
                                self.discarded += 1
                        else:
                            self.discarded += 1
                        self.condition.notify_all()
        except Exception as error:
            with self.condition:
                self.error = error
                self.stopped = True
                self.condition.notify_all()

    def status(self):
        with self.condition:
            return {"worker_limit": self.settings.recognition_workers, "worker_count": len(self.threads),
                    "pending_count": len(self.pending), "busy_count": len(self.running),
                    "ready_count": len(self.results), "queue_limit": self.settings.recognition_queue_size,
                    "warming_count": len(self.warming),
                    "late_count": sum(monotonic() > deadline for deadline in self.deadlines.values()),
                    "completed": self.completed, "discarded": self.discarded,
                    "error": type(self.error).__name__ if self.error is not None else None}

    def eye_status(self):
        with self.condition:
            contexts = [processor.eyes.status() for processor in self.processors.values()]
        calls = sum(value["calls"] for value in contexts)
        return {"enabled": self.settings.eyes_enabled,
                "ready": any(value["ready"] for value in contexts), "threads": 1,
                "calls": calls, "refined": sum(value["refined"] for value in contexts),
                "budget_skips": sum(value["budget_skips"] for value in contexts),
                "average_ms": round(sum((value["average_ms"] or 0) * value["calls"]
                                        for value in contexts) / calls, 2) if calls else None,
                "context_count": len(contexts)}

    def close(self):
        with self.condition:
            self.stopped = True
            self.pending.clear()
            self.tickets.clear()
            self.results.clear()
            self.latest.clear()
            self.deadlines.clear()
            self.condition.notify_all()
        for thread in self.threads:
            thread.join()
        with self.condition:
            self.processors.clear()
