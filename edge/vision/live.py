# ZPRACOVÁNÍ OBRAZU NA POZADÍ.
# Vlákno je souběžná větev programu: zde počítá modely, main.py zatím obsluhuje okno.
# Na kameru čeká pouze jeden snímek; novější jej přepíše, aby nerostla fronta.

"""Omezený souběh kamer, jediný čekající snímek a vlastní tracking pro každý zdroj."""

from threading import Condition, Thread, local
from time import monotonic, perf_counter
from typing import NamedTuple

import cv2

from .profiles import ProfileDataError
from .recognition import RecognitionPool
from .secondary import SecondaryWorker


class WorkerSnapshot(NamedTuple):
    """Jeden snímek stavu výpočtu; zachovává původní rozbalení trojice."""

    labels: list  # [(box, text, state)] pro vykreslení; staré dvojice GUI také přijímá.
    published_at: float  # Monotonic čas zpracovaného vstupu; 0 před prvním výsledkem.
    error: Exception | None  # Zachycené selhání workeru, nebo None.


class ProcessingInput(NamedTuple):
    camera_id: str
    epoch: int | None
    frame: object
    timestamp: float
    version: int


# Obaluje pipeline vláknem a bezpečným předáváním snímků i výsledků.
class LiveWorker:
    # ==================== SDÍLENÝ STAV A VEŘEJNÉ METODY ====================
    # Připraví sdílený stav; vlákno zatím nespustí.
    def __init__(self, pipeline, settings, pipeline_factory=None, processor_factory=None):
        self.pipeline = pipeline  # VisionPipeline: vlastní výpočty a změny profilů.
        self.initial_processor = pipeline.processor
        self.settings = settings  # Settings: interval začátků výpočtů a výpisy metrik.
        # Zámek chrání společné proměnné před současnou úpravou z různých vláken.
        self.condition = Condition()
        self.pending = {}  # camera_id → nejnovější vstup; pořadí zaručuje střídání kamer.
        self.pending_since = {}
        self.last_started = {}
        self.next_process = {}  # Samostatný nejbližší začátek pro každou kameru.
        self.active_cameras = None  # None zachovává samostatné použití workeru bez manageru.
        self.camera_epochs = {}
        self.epoch_counter = 0
        self.pipelines = {"default": pipeline}
        self.pipeline_epochs = {"default": None}
        self.retired_stats = dict.fromkeys(pipeline.stats, 0)
        self.camera_stats = {}
        self.pipeline_factory = pipeline_factory
        self.processor_factory = processor_factory
        self.recognizer = RecognitionPool(settings, processor_factory) if processor_factory is not None else None
        self.pipeline.recognizer = self.recognizer
        self.secondary = SecondaryWorker(settings) if processor_factory is not None else None
        self.pipeline.secondary = self.secondary
        # Bez továrny na samostatné modelové kontexty zůstává bezpečný sériový režim.
        self.worker_limit = settings.vision_workers if processor_factory is not None else 1
        self.worker_count = 1
        self.busy = set()
        self.failed_cameras = set()
        self.preview_cameras = None  # None zachovává původní samostatné použití bez GUI adaptéru.
        self.job = local()  # Callback vždy publikuje pouze vstup vlastního vlákna.
        self.processors = {}
        self.results = {}  # camera_id → (snapshot, původní snímek).
        self.body_results = {}
        self.labels = []  # Poslední dokončené obdélníky/popisky.
        self.published_at = 0.0  # Monotonic čas snímku, ke kterému patří labels.
        self.error = None  # Výjimka k předání hlavnímu vláknu.
        self.stopped = False  # Žádost o ukončení, chráněná condition.
        self.started = False
        self.thread = None  # Objekt Thread; vznikne až při start().
        self.threads = []
        self.dropped = 0  # Celkový počet přepsaných čekajících vstupů.
        self.result_frame = None  # Reference na vstup rámečků; žádná další kopie obrazu.
        self.controls = {"vision_enabled": settings.vision_enabled,
                         "face_recognition_enabled": settings.face_recognition_enabled}
        self.control_version = 0
        self.last_report = monotonic()
        self.previous_stats = dict(pipeline.stats)
        self.previous_processed = {}
        self.pipeline.publish_labels = self._publish_detections
        self.pipeline.publish_bodies = self._publish_bodies

    # Spustí metodu _run na pozadí.
    def start(self):
        """Spustí _run() na pozadí; vrací None."""
        with self.condition:
            if self.started or self.stopped:
                raise RuntimeError("Vision worker uz byl spusten nebo zastaven.")
            self.started = True
            self._resize_workers()

    def _resize_workers(self):
        """Volat pod condition: vytváří kontexty až pro skutečně online kamery."""
        camera_count = (len(self.active_cameras) if self.active_cameras is not None
                        else max(1, len(self.camera_stats)))
        self.worker_count = min(self.worker_limit, camera_count)
        if self.started:
            while len(self.threads) < self.worker_count:
                index = len(self.threads)
                thread = Thread(target=self._run, args=(index,),
                                name=f"vision-worker-{index + 1}", daemon=True)
                self.threads.append(thread)
                self.thread = self.threads[0]
                thread.start()
        self.condition.notify_all()

    # Předá snímek z hlavní smyčky bez čekání na dokončení výpočtu.
    def submit(self, frame, observed_at, timestamp, camera_id="default"):
        """BGR pixely + datum UTC + monotonic čas → předání práce, návrat None."""
        # frame se nekopíruje; volající do originálu nesmí kreslit.
        with self.condition:
            if self.stopped or (self.active_cameras is not None and camera_id not in self.active_cameras):
                return
            new_camera = camera_id not in self.camera_stats
            stats = self.camera_stats.setdefault(camera_id, {"processed": 0, "dropped": 0,
                                                            "processing_ms": 0.0, "input_age_ms": 0.0,
                                                            "effective_fps": None, "error": None,
                                                            "service_interval_ms": None})
            # Pokud výpočet nestíhá, přeskočíme starší čekající snímek a zvýšíme čítač.
            if camera_id in self.pending:
                self.dropped += 1
                stats["dropped"] += 1
            else:
                self.pending_since[camera_id] = monotonic()
            self.pending[camera_id] = (frame, observed_at, timestamp)
            if new_camera and self.active_cameras is None:
                self._resize_workers()
            self.condition.notify_all()

    def set_cameras(self, camera_ids):
        """Udržuje pouze online kamery; nový příchod stejného ID dostane novou generaci."""
        camera_ids = set(camera_ids)
        with self.condition:
            if self.stopped or camera_ids == self.active_cameras:
                return
            known = self.camera_epochs.keys() | self.pending.keys() | self.results.keys() | self.camera_stats.keys()
            for camera_id in known - camera_ids:
                self.camera_epochs.pop(camera_id, None)
                self.pending.pop(camera_id, None)
                self.pending_since.pop(camera_id, None)
                self.last_started.pop(camera_id, None)
                self.next_process.pop(camera_id, None)
                self.failed_cameras.discard(camera_id)
                self.results.pop(camera_id, None)
                self.body_results.pop(camera_id, None)
                self.camera_stats.pop(camera_id, None)
                self.previous_processed.pop(camera_id, None)
            for camera_id in camera_ids - self.camera_epochs.keys():
                self.epoch_counter += 1
                self.camera_epochs[camera_id] = self.epoch_counter
            self.active_cameras = camera_ids
            self._resize_workers()

    def set_preview_cameras(self, camera_ids):
        """Originály anotací uchovává jen viditelná stránka; inference dál obsluhuje všechny."""
        camera_ids = set(camera_ids)
        with self.condition:
            if camera_ids == self.preview_cameras:
                return
            self.preview_cameras = camera_ids
            for camera_id, (snapshot, frame) in list(self.results.items()):
                if camera_id not in camera_ids:
                    self.results[camera_id] = snapshot, None
            for camera_id, (annotations, timestamp, frame) in list(self.body_results.items()):
                if camera_id not in camera_ids:
                    self.body_results[camera_id] = annotations, timestamp, None
            self.result_frame = None

    def _preview_frame(self, camera_id, frame):
        # Modely mají vlastní originál; zde jde pouze o referenci pro GUI optický tok.
        return (frame if self.settings.preview_enabled and self.settings.preview_tracking_enabled
                and (self.preview_cameras is None or camera_id in self.preview_cameras) else None)

    def status(self):
        """Lehký stav plánování bez obrazových polí a bez konfigurace zdrojů."""
        with self.condition:
            now = monotonic()
            cameras = {key: {**value, "busy": key in self.busy,
                              "tracking_limited": self._tracking_limited(key, value, now),
                              "pending_wait_ms": round((now - self.pending_since[key]) * 1000, 1)
                              if key in self.pending_since else 0.0,
                              "retry_in_seconds": round(max(0, self.next_process.get(key, 0) - now), 2)
                              if value.get("error") else 0.0,
                              "result_age_ms": round((now - self.results[key][0].published_at) * 1000, 1)
                              if key in self.results else None}
                       for key, value in self.camera_stats.items()}
            return {"pending_count": len(self.pending), "stopped": self.stopped,
                    "worker_count": self.worker_count, "busy_count": len(self.busy),
                    "worker_limit": self.worker_limit,
                    "shared_inference_threads": self.settings.inference_threads,
                    "camera_count": len(self.camera_stats),
                    "recognition": self.recognizer.status() if self.recognizer is not None else {"mode": "synchronous"},
                    "secondary": self.secondary.status() if self.secondary is not None else {"mode": "synchronous"},
                    "tracking_limited_count": sum(value["tracking_limited"] for value in cameras.values()),
                    "model_contexts": {str(key): {"active": key < self.worker_count,
                                                 "body": processor.body.status(),
                                                 "eyes": processor.eyes.status()}
                                       for key, processor in self.processors.items()},
                    "cameras": cameras}

    def _tracking_limited(self, camera_id, stats, now):
        # Při delší prodlevě než timeout nelze slibovat návaznost fyzického tracku.
        interval = (stats.get("service_interval_ms") or 0) / 1000
        waiting = now - self.last_started.get(camera_id, now) if camera_id in self.pending else 0
        return max(interval, waiting) > self.settings.track_timeout

    # Vrátí poslední popisky, čas jejich snímku a případnou chybu.
    def snapshot(self, camera_id="default") -> WorkerSnapshot:
        """Vrátí jeden WorkerSnapshot bez čekání na dokončení inference."""
        with self.condition:
            # Kopie seznamu brání tomu, aby hlavní vlákno přímo upravovalo interní seznam popisků.
            snapshot, _ = self.results.get(camera_id, (WorkerSnapshot([], 0.0, None), None))
            error = (self.error or (self.recognizer.error if self.recognizer is not None else None)
                     or (self.secondary.error if self.secondary is not None else None))
            return WorkerSnapshot(list(snapshot.labels), snapshot.published_at, error)

    def preview_snapshot(self, camera_id="default"):
        """Atomicky vrátí (snapshot, původní snímek) pro přepočet poloh do živého náhledu."""
        with self.condition:
            snapshot, frame = self.results.get(camera_id, (WorkerSnapshot([], 0.0, None), None))
            error = (self.error or (self.recognizer.error if self.recognizer is not None else None)
                     or (self.secondary.error if self.secondary is not None else None))
            return WorkerSnapshot(list(snapshot.labels), snapshot.published_at, error), frame

    def apply_command(self, command):
        """Vstup budoucího API adaptéru; přijme pouze set_vision a skutečné bool hodnoty.

        accepted znamená přijetí požadovaného stavu. Rozpracovaný snímek může doběhnout;
        nový stav se použije před dalším snímkem. Profily mění výhradně worker.
        """
        allowed = {"operation", "vision_enabled", "face_recognition_enabled"}
        if (not isinstance(command, dict) or set(command) - allowed
                or command.get("operation") != "set_vision" or len(command) < 2):
            raise ValueError("Ocekavam set_vision a vision_enabled / face_recognition_enabled.")
        changes = {key: value for key, value in command.items() if key != "operation"}
        if any(type(value) is not bool for value in changes.values()):
            raise ValueError("Prepinace musi byt bool, nikoli text nebo cislo.")
        with self.condition:
            if self.stopped:
                raise RuntimeError("EDGE worker je zastaveny.")
            updated = {**self.controls, **changes}
            if updated != self.controls:
                self.controls = updated
                self.control_version += 1
                # Nový příkaz nesmí v náhledu ponechat předchozí identitu.
                self.labels, self.published_at, self.result_frame = [], 0.0, None
                self.results.clear()
                self.body_results.clear()
                self.condition.notify_all()
            return {"status": "accepted", **self.controls}

    def _publish(self, labels, timestamp, frame, version):
        with self.condition:
            if self._can_publish(version):
                camera_id = self.job.value.camera_id
                retained = self._preview_frame(camera_id, frame)
                previous = self.results.get(camera_id)
                pipeline = self.pipelines.get(camera_id)
                if (not labels and previous is not None and pipeline is not None
                        and 0 <= timestamp - previous[0].published_at <= self.settings.preview_max_age):
                    held = tuple(f"T{track.track_id} " for track in pipeline.tracker.tracks.values()
                                 if track.missed_since is not None and not track.needs_revalidation
                                 and (track.identity_locked or (track.target_result is not None
                                      and track.target_result["state"] == "confirmed"))
                                 and 0 <= timestamp - track.last_seen <= pipeline.tracker.recovery_window(track))
                    labels = [label for label in previous[0].labels
                              if len(label) > 2 and label[2] == "confirmed" and label[1].startswith(held)]
                    if labels:
                        # GUI pokračuje optickým tokem ze skutečného starého snímku, čas neomlazujeme.
                        timestamp, retained = previous[0].published_at, previous[1]
                self.labels, self.published_at, self.result_frame = labels, timestamp, retained
                self.results[camera_id] = (WorkerSnapshot(labels, timestamp, None), retained)

    def _publish_detections(self, labels):
        job = self.job.value
        self._publish(labels, job.timestamp, job.frame, job.version)

    def _publish_bodies(self, annotations, timestamp, source_frame=None):
        job = self.job.value
        with self.condition:
            if self._can_publish(job.version):
                previous = self.body_results.get(job.camera_id)
                # Opakovaná publikace popisku nemění snímek, ze kterého pochází póza.
                if source_frame is None:
                    source_frame = (job.frame if timestamp == job.timestamp else
                                    previous[2] if previous is not None and previous[1] == timestamp else None)
                self.body_results[job.camera_id] = (annotations, timestamp,
                                                   self._preview_frame(job.camera_id, source_frame))

    def body_snapshot(self, camera_id):
        annotations, timestamp, _ = self.body_preview_snapshot(camera_id)
        return annotations, timestamp

    def body_preview_snapshot(self, camera_id):
        """Anotace a přesný výchozí snímek pro pohyb bodů v GUI."""
        with self.condition:
            annotations, timestamp, frame = self.body_results.get(camera_id, ([], 0.0, None))
            return list(annotations), timestamp, frame

    def _can_publish(self, version):
        # Volat pod condition. Starý výpočet nesmí obnovit anotace odpojeného zdroje.
        job = self.job.value
        return (not self.stopped and version == self.control_version
                and (self.active_cameras is None
                     or (job.camera_id in self.active_cameras
                         and job.epoch == self.camera_epochs[job.camera_id])))

    def _retire_pipeline(self, camera_id):
        pipeline = self.pipelines.pop(camera_id)
        self.pipeline_epochs.pop(camera_id, None)
        self.failed_cameras.discard(camera_id)
        for key, value in pipeline.stats.items():
            self.retired_stats[key] += value
        # Uvolní výřezy, důkazy identity a geometrii; uložené profily nemění.
        pipeline.configure(vision_enabled=False, face_recognition_enabled=False)

    # ==================== ČEKÁNÍ NA JEDINÝ NEJNOVĚJŠÍ VSTUP ====================

    def _take_pending(self, worker_index=0):
        """Počká na povolený výpočet; vrátí kameru a vstupní trojici, při zastavení None."""
        with self.condition:
            while True:
                if self.active_cameras is not None:
                    for camera_id in list(self.pipelines):
                        if camera_id not in self.busy and (camera_id in self.failed_cameras
                                or camera_id not in self.active_cameras
                                or self.pipeline_epochs[camera_id] != self.camera_epochs[camera_id]):
                            self._retire_pipeline(camera_id)
                else:
                    for camera_id in list(self.failed_cameras - self.busy):
                        self._retire_pipeline(camera_id)
                if self.stopped or self.error is not None:
                    return None
                if worker_index >= self.worker_count:
                    # Po odpojení kamery doběhne jen rozpracovaný snímek, pak se vlákno uspí.
                    self.condition.wait_for(lambda: self.stopped or self.error is not None
                                            or worker_index < self.worker_count)
                    continue
                now = monotonic()
                remaining = []
                eligible = []
                for camera_id in self.pending:
                    if camera_id in self.busy:
                        continue
                    delay = self.next_process.get(camera_id, 0.0) - now
                    if delay <= 0:
                        eligible.append(camera_id)
                    else:
                        remaining.append(delay)
                if eligible:
                    # Nejdelší dobu neobsloužená kamera má přednost, i když dodává méně snímků.
                    camera_id = min(eligible, key=lambda key: self.last_started.get(key, 0))
                    stats = self.camera_stats[camera_id]
                    previous_start = self.last_started.get(camera_id)
                    stats["service_interval_ms"] = (round((now - previous_start) * 1000, 1)
                                                    if previous_start is not None else None)
                    stats["queue_wait_ms"] = round((now - self.pending_since.pop(camera_id)) * 1000, 1)
                    self.last_started[camera_id] = now
                    self.busy.add(camera_id)
                    self.next_process[camera_id] = now + self.settings.process_interval
                    return (camera_id, self.camera_epochs.get(camera_id),
                            self.pending.pop(camera_id), dict(self.controls), self.control_version)
                # wait uvolňuje zámek; může přijít snímek jiné kamery, změna stavu či stop.
                self.condition.wait(timeout=min(remaining) if remaining else None)

    # ==================== VÝPOČETNÍ VLÁKNO ====================
    # Čeká na práci, dodržuje pauzy mezi výpočty a předává hotové výsledky.
    def _run(self, worker_index=0):
        """Řídí výpočty a publikuje výsledky; při chybě ji uloží do snapshot()."""
        try:
            processor = (self.initial_processor if worker_index == 0
                         else self.processor_factory())
            if self.processor_factory is not None:
                with self.condition:
                    self.processors[worker_index] = processor
            # Jedno vlákno vlastní jeden modelový kontext; jednu kameru počítá jen jedno vlákno.
            while True:
                pending = self._take_pending(worker_index)
                if pending is None:
                    return
                camera_id, epoch, (frame, observed_at, timestamp), controls, version = pending
                self.job.value = ProcessingInput(camera_id, epoch, frame, timestamp, version)
                pipeline = None
                try:
                    with self.condition:
                        if camera_id not in self.pipelines:
                            if self.pipeline_factory is None:
                                if self.pipelines:
                                    raise ValueError("Vice kamer vyzaduje vlastni pipeline pro kazdou kameru.")
                                pipeline = self.pipeline
                                pipeline.stats = dict.fromkeys(pipeline.stats, 0)
                            else:
                                pipeline = self.pipeline_factory()
                            self.pipelines[camera_id] = pipeline
                            self.pipeline_epochs[camera_id] = epoch
                        pipeline = self.pipelines[camera_id]
                        if self.processor_factory is not None:
                            # Celý rozpočet očí připadne jedinému kontextu při jedné kameře.
                            processor.eyes.interval = self.settings.eye_interval * max(
                                1, self.worker_count, len(self.busy))
                    pipeline.camera_id = camera_id
                    pipeline.recognizer = self.recognizer
                    pipeline.secondary = self.secondary
                    pipeline.processor = processor
                    pipeline.publish_labels = self._publish_detections
                    pipeline.publish_bodies = self._publish_bodies
                    pipeline.configure(**controls)
                    before = dict(pipeline.stats)
                    # Výpočty modelů neběží pod plánovacím ani galerijním zámkem.
                    started = monotonic()
                    calculation_started = perf_counter()
                    labels, events = pipeline.process(frame, observed_at, timestamp)
                    calculation_seconds = perf_counter() - calculation_started
                    finished = monotonic()
                    self._publish(labels, timestamp, frame, version)
                    for event in events:
                        sample = f" ({event['sample_role']})" if "sample_role" in event else ""
                        if "target_name" in event:
                            sample += f" CIL: {event['target_name']}"
                        print(f"[{camera_id}] T{event['track_id']} -> {event.get('person_id', '?')}: {event['status']}{sample}", flush=True)
                    with self.condition:
                        if (self.active_cameras is None or
                                self.camera_epochs.get(camera_id) == epoch):
                            stats = self.camera_stats.get(camera_id)
                            if stats is not None:
                                stats["error"], stats["consecutive_errors"] = None, 0
                                stats["processed"] += 1
                                stats["processing_ms"] = round(calculation_seconds * 1000, 1)
                                stats["input_age_ms"] = round(max(0, started - timestamp) * 1000, 1)
                                stats["detection_ms"] = round((pipeline.stats["detection_seconds"]
                                                               - before["detection_seconds"]) * 1000, 1)
                                stats["embedding_ms"] = round((pipeline.stats["embedding_seconds"]
                                                               - before["embedding_seconds"]) * 1000, 1)
                        if finished - self.last_report >= self.settings.metrics_interval:
                            self.previous_stats = self._report_metrics(self.previous_stats, finished - self.last_report)
                            self.last_report = finished
                except (ValueError, cv2.error) as error:
                    # Vadný vstup jedné kamery nesmí ukončit ostatní. Chyba galerie je fatální.
                    if pipeline is None or isinstance(error, ProfileDataError):
                        raise
                    self._camera_error(camera_id, epoch, error)
                finally:
                    self.job.value = None
                    with self.condition:
                        self.busy.discard(camera_id)
                        self.condition.notify_all()
        except Exception as error:
            with self.condition:
                # Výjimka z vedlejšího vlákna se do hlavního sama nepřenese, proto ji zde uložíme.
                if self.error is None:
                    self.error = error
                self.condition.notify_all()

    def _camera_error(self, camera_id, epoch, error):
        with self.condition:
            if self.active_cameras is not None and self.camera_epochs.get(camera_id) != epoch:
                return
            stats = self.camera_stats[camera_id]
            failures = min(stats.get("consecutive_errors", 0) + 1, 6)
            retry = min(30, 2 ** (failures - 1))
            stats.update(error=type(error).__name__, consecutive_errors=failures,
                         error_count=stats.get("error_count", 0) + 1)
            self.next_process[camera_id] = monotonic() + retry
            self.failed_cameras.add(camera_id)
            self.results.pop(camera_id, None)
            self.body_results.pop(camera_id, None)
            self.labels, self.result_frame = [], None
        # Text výjimky může obsahovat citlivé údaje; do stavu a logu patří jen typ.
        print(f"[{camera_id}] vision: {type(error).__name__}; dalsi pokus za {retry} s.", flush=True)

    # ==================== METRIKY A UKONČENÍ ====================

    def _report_metrics(self, previous, seconds) -> dict:
        """Vypíše metriky za uplynulé sekundy a vrátí novou kopii čítačů."""
        current = {key: self.retired_stats[key] + sum(pipeline.stats[key] for pipeline in self.pipelines.values())
                   for key in self.pipeline.stats}
        delta = {key: current[key] - previous[key] for key in current}  # Přírůstky za interval.
        # Průměrné doby v ms na volání; max chrání před nulovým počtem volání.
        average = 1000 * delta["embedding_seconds"] / max(1, delta["embeddings"])
        detection = 1000 * delta["detection_seconds"] / max(1, delta["frames"])
        print(f"Vision: {delta['frames'] / seconds:.1f} sn/s; "
              f"embeddingy: {delta['embeddings'] / seconds:.2f}/s ({average:.0f} ms/call); "
              f"matching: {delta['matches'] / seconds:.2f}/s; "
              f"vybrane zabery: {delta['frame_selections']} (starsi nejlepsi: {delta['selected_previous_frames']}); "
              f"detekce: {detection:.0f} ms/call; preskocene snimky: {self.dropped}", flush=True)
        for camera_id, stats in self.camera_stats.items():
            processed = stats["processed"]
            rate = max(0, processed - self.previous_processed.get(camera_id, 0)) / seconds
            stats["effective_fps"] = round(rate, 2)
            print(f"  [{camera_id}] {rate:.1f} sn/s; vypocet {stats['processing_ms']:.0f} ms; "
                  f"stari vstupu {stats['input_age_ms']:.0f} ms; "
                  f"detekce {stats.get('detection_ms', 0):.0f} ms; "
                  f"embedding {stats.get('embedding_ms', 0):.0f} ms; "
                  f"rozestup {stats.get('service_interval_ms') or 0:.0f} ms"
                  + ("; POZOR: pomale pro souvisly tracking"
                     if self._tracking_limited(camera_id, stats, monotonic()) else ""), flush=True)
        self.previous_processed = {key: value["processed"] for key, value in self.camera_stats.items()}
        return dict(current)

    # Požádá o konec a počká na běžící výpočet; čekající snímek už nezpracuje.
    def close(self):
        """Zahodí čekající vstup a počká na rozpracovaný; vrací None."""
        with self.condition:
            self.stopped = True
            self.pending.clear()
            self.pending_since.clear()
            self.condition.notify_all()
        for thread in self.threads:
            # Počkáme na konec výpočtu před posledním uložením profilů v main.py.
            thread.join()
        if self.recognizer is not None:
            self.recognizer.close()
        if self.secondary is not None:
            self.secondary.close()
        with self.condition:
            for camera_id in list(self.pipelines):
                self._retire_pipeline(camera_id)
            self.next_process.clear()
            self.last_started.clear()
            self.results.clear()
            self.body_results.clear()
            self.processors.clear()
            self.labels, self.result_frame = [], None
