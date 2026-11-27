"""Vstup EDGE: spuštění → příprava → hlavní smyčka → úklid.

Spuštění: python -X utf8 edge/main.py (v prostředí edge/.venv).
Mapa volání a proměnných: docs/EDGE_CODE_GUIDE.md.
Importované soubory nejsou samostatné procesy: používáme jejich třídy/metody.
"""

from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep
from traceback import extract_tb
from threading import Event, Thread
import json
import os
import subprocess
import sys

# Dvě varianty importu podporují přímé spuštění i python -m edge.main.
# Import sám neotevírá kameru ani nenačítá modely.
if __package__:
    from .cameras.source import StreamError
    from .cameras.manager import CameraManager
    from .cameras.preview import CameraPreview
    from .config.settings import SettingsError, load_settings
    from .vision.faces import FaceProcessor
    from .vision.profiles import ProfileDataError, ProfileStore
    from .vision.pipeline import VisionPipeline
    from .vision.observations import ObservationStore
    from .vision.reset import reset_people
    from .vision.targets import TargetStore, import_target
    from .vision.live import LiveWorker
    from .vision.tracking import PreviewTracker
    from .vision.occlusion import OcclusionModelError
else:
    from cameras.source import StreamError
    from cameras.manager import CameraManager
    from cameras.preview import CameraPreview
    from config.settings import SettingsError, load_settings
    from vision.faces import FaceProcessor
    from vision.profiles import ProfileDataError, ProfileStore
    from vision.pipeline import VisionPipeline
    from vision.observations import ObservationStore
    from vision.reset import reset_people
    from vision.targets import TargetStore, import_target
    from vision.live import LiveWorker
    from vision.tracking import PreviewTracker
    from vision.occlusion import OcclusionModelError


def report_runtime_error(error, stage):
    """Vypíše typ a místo chyby v dané fázi; vrací None, ne text výjimky s tajemstvími."""
    root = Path(__file__).resolve().parent  # Absolutní cesta k edge/.
    location = "nezname misto"  # Náhradní popis, pokud traceback nemá aplikační řádek.
    # Projdeme zásobník volání; ponecháme poslední místo uvnitř našeho kódu.
    for frame in extract_tb(error.__traceback__):
        path = Path(frame.filename).resolve()  # Soubor jednoho záznamu tracebacku.
        if path.is_relative_to(root) and ".venv" not in path.parts:
            location = f"{path.relative_to(root).as_posix()}:{frame.lineno}"
    print(f"EDGE chyba pri {stage}: {type(error).__name__} ({location}).", flush=True)


class EdgeApplication:
    """Řídí život aplikace; čtení kamery a výpočty deleguje existujícím třídám.

    Každé run() patří nový objekt. Metody s příkazy vracejí None;
    metody s dotazem vracejí jeden výsledek. Stav zdrojů je uložený v self.
    """

    # ==================== 1. STAV A ŘÍZENÍ BĚHU ====================

    def __init__(self):
        """Připraví prázdný stav; zatím nic nepřipojuje ani nespouští."""
        self.settings = None  # Settings: konfigurace společná pro tento běh.
        self.store = None  # ProfileStore: lokální osoby, vzorky a zápis JSON.
        self.observations = None
        self.processor = None
        self.worker = None  # LiveWorker: vlákno volající vision pipeline.
        self.cameras = None  # CameraManager: zdroje, dostupnost a bezpečný stav pro API.
        self.preview_trackers = {}
        self.body_preview_trackers = {}
        self.preview = None  # Dočasné lokální GUI; příjem kamer na něm nezávisí.
        self.exit_code = 0  # Jediný konečný výsledek run(): 0 = úspěch, 1 = chyba.
        self.stage = "nacitani konfigurace"  # Poslední fáze pro bezpečné hlášení chyby.
        self.reset_thread = None
        self.reset_error = None
        self.reset_failed = False
        self.reset_controls = None
        self.targets = None
        self.target_thread = None
        self.target_message = None
        self.target_error = None
        self.target_dialog = None
        self.target_cancel = Event()

    def run(self) -> int:
        """Provede životní cyklus a vrátí návratový kód procesu (0 nebo 1)."""
        try:
            self._prepare_vision()
            self._open_camera()
            self._open_preview()
            self._preview_loop()
        except KeyboardInterrupt:
            print("Ukoncuji EDGE...")
        except (SettingsError, ProfileDataError, StreamError, OcclusionModelError) as error:
            # Tyto aplikační výjimky mají vlastní zprávy bez citlivých údajů.
            print(str(error))
            self.exit_code = 1
        except Exception as error:
            report_runtime_error(error, self.stage)
            self.exit_code = 1
        finally:
            # Úklid proběhne také po chybě uprostřed přípravy.
            self._shutdown()
        return self.exit_code

    # ==================== 2. JEDNORÁZOVÁ PŘÍPRAVA ====================

    def _prepare_vision(self) -> None:
        """Načte konfiguraci/profily a připraví worker; modely se načtou až při použití."""
        self.settings = load_settings()
        import cv2
        # Souběh řídí LiveWorker; každá DNN/GUI operace nemá obsadit všechna CPU jádra.
        cv2.setNumThreads(1)
        self.stage = "nacitani profilu"
        self.store = ProfileStore(self.settings)
        self.observations = ObservationStore(self.settings)
        self.stage = "nacitani cilu"
        self.targets = TargetStore(self.settings)
        print(f"Nacteno profilu: {len(self.store.profiles)}. Modely se nactou pri prvnim pouziti.", flush=True)
        self.stage = "priprave modelu"
        self.processor = FaceProcessor(self.settings)
        self.worker = self._make_worker()
        print(f"Vision: automaticky podle online kamer, nejvyse {self.worker.worker_limit} vypocetni vlakna; "
              f"TensorFlow CPU pool {self.settings.inference_threads}; OpenCV 1 vlakno/operaci.", flush=True)

    def _make_worker(self):
        processor = self.processor
        pipeline = VisionPipeline(processor, self.store, self.settings, self.observations, self.targets)
        return LiveWorker(pipeline, self.settings,
                          pipeline_factory=lambda: VisionPipeline(processor, self.store, self.settings, self.observations, self.targets),
                          processor_factory=lambda: FaceProcessor(self.settings))

    def _recognition_paused(self):
        return self.reset_thread is not None or self.reset_failed

    def apply_command(self, command):
        """Sem budoucí ověřený API klient předá příkaz. Síť ani autentizaci tato metoda neřeší."""
        if self.worker is None:
            raise RuntimeError("EDGE zatim neni pripraveny.")
        if self._recognition_paused():
            raise RuntimeError("Probiha reset dat nebo je nutne zopakovat mazani.")
        return self.worker.apply_command(command)

    def _open_camera(self) -> None:
        """Spustí kontroly nakonfigurovaných kamer a hledání lokálních webkamer."""
        self.stage = "pripojovani kamer"
        self.cameras = CameraManager(self.settings, self.observations)
        self.cameras.start()

    def camera_status(self):
        """Datový kontrakt pro budoucí API. Neobsahuje hesla ani závislost na GUI."""
        if self.cameras is None:
            raise RuntimeError("Kamery zatim nejsou pripravene.")
        status = self.cameras.snapshot()
        if self.targets is not None:
            status["targets"] = self.targets.status()
        if self.processor is not None:
            status["body"] = self.processor.body.status()
            status["eyes"] = self.processor.eyes.status()
        if self.worker is not None and not self._recognition_paused():
            status["vision"] = self.worker.status()
            if self.worker.secondary is not None:
                status["body"] = self.worker.secondary.status()
            if self.worker.recognizer is not None:
                status["eyes"] = self.worker.recognizer.eye_status()
        return status

    def pending_events(self, limit=100):
        """Lokální outbox pro budoucí autentizovaný adaptér, bez síťového odesílání."""
        return self.observations.pending_events(limit) if self.observations is not None else []

    def recent_observations(self, limit=100):
        return self.observations.recent(limit) if self.observations is not None else []

    def body_samples(self, limit=100):
        return self.observations.body_samples(limit) if self.observations is not None else []

    def camera_preview(self, camera_id):
        """Oddělený komprimovaný JPEG pro budoucí API; originální pixely nemění."""
        if self.cameras is None:
            return None
        preview = self.cameras.preview_frame(camera_id)
        if preview is not None and self.worker is not None and not self._recognition_paused():
            preview = dict(preview)
            snapshot, _ = self.worker.preview_snapshot(camera_id)
            bodies, bodies_at = self.worker.body_snapshot(camera_id)
            now = monotonic()
            labels = snapshot.labels if now - snapshot.published_at <= self.settings.preview_max_age else []
            # Původní dvojice v API zůstávají; stav je přidaný paralelní údaj pro webový renderer.
            preview["faces"] = [(item[0], item[1]) for item in labels]
            preview["face_states"] = [item[2] if len(item) > 2 else "unknown" for item in labels]
            preview["faces_at"] = snapshot.published_at
            preview["bodies"] = bodies if now - bodies_at <= self.settings.preview_max_age else []
            preview["bodies_at"] = bodies_at
        return preview

    def _open_preview(self) -> None:
        """Otevře GUI a spustí výpočetní vlákno; zůstáváme v hlavním vlákně."""
        self.stage = "priprave nahledu"
        if self.settings.preview_enabled:
            self.preview = CameraPreview(self.settings)
        self.worker.start()  # Spouští LiveWorker._run(), který čeká na submit().
        print("EDGE bezi. Ctrl+C ukonci zpracovani; v nahledu take Q / Esc.", flush=True)

    # ==================== 3. HLAVNÍ SMYČKA: NÁHLED A VSTUP ====================

    def _preview_loop(self) -> None:
        """Bez čekání obsluhuje všechny kamery, předává výpočet a vykresluje mřížku."""
        last_report = monotonic()  # Začátek intervalu měření náhledu, sekundy.
        preview_frames = 0  # Počet zobrazených snímků od posledního výpisu.
        camera_frames = {}
        next_preview_at = 0.0
        previous_frame, longest_gap = last_report, 0.0
        # DŮLEŽITÁ SMYČKA A: běží v hlavním vlákně; zde se nepočítají modely.
        while True:
            loop_started = monotonic()
            self._poll_reset()
            self._poll_target_import()
            self.stage = "cteni kamer"
            frames = self.cameras.poll()
            if not self._recognition_paused():
                self.worker.set_cameras(camera_id for camera_id, camera in self.cameras.cameras.items()
                                        if camera.status == "online")
            timestamp = monotonic()  # Relativní čas pro intervaly, nikoli datum do JSON.
            for camera_id, (frame, observed_at, received_at) in frames.items():
                camera_frames[camera_id] = camera_frames.get(camera_id, 0) + 1
                if not self._recognition_paused():
                    self.worker.submit(frame, observed_at, received_at, camera_id=camera_id)
            self.stage = "zpracovani vision"
            _, _, error = self.worker.snapshot() if not self._recognition_paused() else ([], 0, None)
            if error is not None:
                raise error
            if self.settings.preview_enabled:
                self.stage = "vykreslovani nahledu"
                if timestamp >= next_preview_at:
                    self._show_preview(timestamp)
                    displayed_at = monotonic()
                    next_preview_at = timestamp + 1 / self.settings.preview_fps
                    longest_gap = max(longest_gap, displayed_at - previous_frame)
                    previous_frame = displayed_at
                    preview_frames += 1
                if self._handle_input():
                    break
            if timestamp - last_report >= self.settings.metrics_interval:
                if self.settings.preview_enabled:
                    rates = ", ".join(f"{key}: {count / (timestamp - last_report):.1f} sn/s"
                                      for key, count in camera_frames.items())
                    print(f"Nahled: {preview_frames / (timestamp - last_report):.1f} sn/s; "
                          f"nejdelsi mezera: {longest_gap * 1000:.0f} ms; nove obrazy [{rates}]", flush=True)
                last_report, preview_frames = timestamp, 0
                camera_frames, longest_gap = {}, 0.0
            # Cíl 30 sn/s: čas vykreslení odečteme, nepřidáváme pevnou pauzu navíc.
            interval = 1 / 30 if self.settings.preview_enabled else 0.015
            sleep(max(0.001, interval - (monotonic() - loop_started)))

    def _show_preview(self, timestamp) -> None:
        """Připraví per-camera popisky; samotné rozložení řeší vyměnitelný adaptér GUI."""
        previews = {}
        status = self.camera_status()
        visible = set(self.preview.visible_camera_ids(status))
        if not self._recognition_paused():
            self.worker.set_preview_cameras(visible)
        online = {key for key, camera in self.cameras.cameras.items()
                  if camera.status == "online" and key in visible}
        for camera_id in self.preview_trackers.keys() - online:
            self.preview_trackers.pop(camera_id)
        for camera_id in self.body_preview_trackers.keys() - online:
            self.body_preview_trackers.pop(camera_id)
        for camera_id, camera in self.cameras.cameras.items():
            if camera_id not in visible:
                continue
            if camera.status != "online" or camera.frame is None:
                self.preview_trackers.pop(camera_id, None)
                self.body_preview_trackers.pop(camera_id, None)
                continue
            if self._recognition_paused():
                previews[camera_id] = camera.frame, [], []
                continue
            snapshot, source_frame = self.worker.preview_snapshot(camera_id)
            labels, published_at, _ = snapshot
            if self.settings.preview_tracking_enabled:
                tracker = self.preview_trackers.get(camera_id)
                if tracker is None:
                    tracker = self.preview_trackers[camera_id] = PreviewTracker(self.settings)
                labels = tracker.update(camera.frame, labels, published_at, source_frame, timestamp)
            if timestamp - published_at > self.settings.track_timeout:
                labels = []
            bodies, published_body_at, body_frame = self.worker.body_preview_snapshot(camera_id)
            if timestamp - published_body_at > self.settings.preview_max_age:
                bodies = []
            if self.settings.preview_tracking_enabled:
                body_tracker = self.body_preview_trackers.get(camera_id)
                if body_tracker is None:
                    body_tracker = self.body_preview_trackers[camera_id] = PreviewTracker(self.settings)
                bodies = body_tracker.update_points(camera.frame, bodies, published_body_at, body_frame, timestamp,
                                                    gray=tracker.gray)
            previews[camera_id] = camera.frame, labels, bodies
        self.preview.show(status, previews)

    def _handle_input(self) -> bool:
        """Obslouží okno; vrátí True pouze při žádosti o konec aplikace."""
        closed = self.preview.should_close()
        if not closed and self.preview.consume_reset():
            self._start_reset()
        if not closed and self.preview.consume_target_import():
            self._start_target_import()
        return closed

    def _start_reset(self):
        if self.reset_thread is not None or self.target_thread is not None:
            return
        with self.worker.condition:
            self.reset_controls = dict(self.worker.controls)
        self.reset_error = None
        self.reset_thread = Thread(target=self._reset_people, name="edge-reset-people", daemon=True)
        self.reset_thread.start()

    def _reset_people(self):
        try:
            reset_people(self.worker, self.store, self.observations, self.targets)
        except Exception as error:
            self.reset_error = error

    def _poll_reset(self):
        if self.reset_thread is None or self.reset_thread.is_alive():
            return
        self.reset_thread.join()
        self.reset_thread = None
        self.preview_trackers.clear()
        self.body_preview_trackers.clear()
        if self.reset_error is not None:
            self.reset_failed = True
            report_runtime_error(self.reset_error, "mazani osob")
            self.preview.finish_reset(False, "Mazani selhalo. Rozpoznavani pozastaveno; viz terminal.")
            return
        self.worker = self._make_worker()
        self.worker.apply_command({"operation": "set_vision", **self.reset_controls})
        self.worker.set_cameras(camera_id for camera_id, camera in self.cameras.cameras.items()
                                if camera.status == "online")
        self.worker.start()
        self.reset_failed = False
        self.preview.finish_reset(True, "Vymazano: osoby, fotky a historie. Zacinam od nuly.")
        print("Data osob vymazana; rozpoznavani zacina od nuly.", flush=True)

    def _start_target_import(self):
        if self.target_thread is not None:
            return
        if self._recognition_paused():
            self.preview.finish_target_import(False, "Nejdrive dokonci mazani dat.")
            return
        self.target_message, self.target_error = None, None
        self.target_cancel.clear()
        self.target_thread = Thread(target=self._import_target_dialog, name="edge-target-import", daemon=True)
        self.target_thread.start()

    def _import_target_dialog(self):
        dialog = None
        try:
            # Samostatný malý dialog lze při Q/Ctrl+C ukončit bez visícího Tk vlákna.
            script = ("import tkinter as tk,json\nfrom tkinter import filedialog\n"
                      "root=tk.Tk();root.withdraw();root.attributes('-topmost',True)\n"
                      "try:\n path=filedialog.askopenfilename(parent=root,title='Vyber fotografii cilove osoby',"
                      "filetypes=[('Fotografie','*.png *.jpg *.jpeg *.bmp *.webp')]);print(json.dumps(path))\n"
                      "finally:\n root.destroy()\n")
            dialog = subprocess.Popen([sys.executable, "-X", "utf8", "-c", script],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                      creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            self.target_dialog = dialog
            if self.target_cancel.is_set():
                dialog.terminate()
            output, _ = dialog.communicate()
            if self.target_cancel.is_set():
                return
            if dialog.returncode != 0:
                raise ValueError("Dialog fotografie nelze otevrit. Python potrebuje dostupny Tkinter.")
            selected = json.loads(output)
            if not selected:
                return
            entry, added = import_target(selected, FaceProcessor(self.settings), self.targets)
            self.target_message = ("Hledam cil: " if added else "Cil je jiz nahrany: ") + entry["name"]
        except (ValueError, OSError) as error:
            self.target_error = str(error)
        except Exception as error:
            self.target_error = "Fotografii nelze zpracovat (" + type(error).__name__ + ")."
        finally:
            if dialog is not None and dialog.poll() is None:
                dialog.terminate()
                try:
                    dialog.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    dialog.kill()
                    dialog.wait()
            self.target_dialog = None

    def _poll_target_import(self):
        if self.target_thread is None or self.target_thread.is_alive():
            return
        self.target_thread.join()
        self.target_thread = None
        self.preview.finish_target_import(self.target_error is None,
                                          self.target_error or self.target_message or "Vyber fotografie zrusen.")

    # ==================== 4. ÚKLID: POŘADÍ JE DŮLEŽITÉ ====================

    def _shutdown(self) -> None:
        """Zavře video → dokončí výpočet → uloží časy → zavře GUI."""
        self._close_source()
        if self.target_thread is not None:
            self.target_cancel.set()
            if self.target_dialog is not None and self.target_dialog.poll() is None:
                self.target_dialog.terminate()
            self.target_thread.join()
            self.target_thread = None
        if self.reset_thread is not None:
            self.reset_thread.join()
            self.reset_thread = None
            if self.reset_error is not None:
                report_runtime_error(self.reset_error, "mazani osob pri ukonceni")
                self.exit_code = 1
        self._close_worker()
        self._flush_store()
        if self.observations is not None:
            try:
                self.observations.close()
            except Exception:
                print("Pozorovani se nepodarilo korektne uzavrit.")
                self.exit_code = 1
        if self.preview is not None:
            self.preview.close()

    def _close_source(self) -> None:
        """Zastaví příjem streamu; jeho chyba nevynechá následující uložení."""
        if self.cameras is not None:
            try:
                self.cameras.close()
            except Exception:
                print("Prijem kamer se nepodarilo korektne uzavrit.")
                self.exit_code = 1

    def _close_worker(self) -> None:
        """Počká na rozpracovaný výpočet, aby už nikdo neměnil profily při flush()."""
        if self.worker is not None:
            self.worker.close()
            _, _, error = self.worker.snapshot()  # Popisky při ukončování nepotřebujeme.
            if error is not None and not self.exit_code:
                report_runtime_error(error, "zpracovani vision")
                self.exit_code = 1

    def _flush_store(self) -> None:
        """Vynutí poslední zápis změněných časů; vrací None."""
        if self.store is not None:
            try:
                self.store.flush(datetime.now(timezone.utc), force=True)
            except Exception:
                print("Posledni casy pozorovani se nepodarilo ulozit do profiles.json.")
                self.exit_code = 1


def main() -> int:
    """Vytvoří aplikaci pro jeden běh a vrátí její návratový kód."""
    return EdgeApplication().run()


# Při importu z testů se neprovede. SystemExit předá návratový kód operačnímu systému.
if __name__ == "__main__":
    raise SystemExit(main())
