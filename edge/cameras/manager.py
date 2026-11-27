"""Stav a snímky kamer bez GUI. snapshot() vrací data pro budoucí API adaptér."""

from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic
from threading import Thread
from urllib.parse import urlsplit
from hashlib import blake2b

if "." in __package__:
    from ..config.settings import CameraConfig
else:
    from config.settings import CameraConfig
from .source import RTSPSource, StreamError, USBSource, cv2
from .devices import local_devices


@dataclass
class CameraState:
    config: CameraConfig
    configured: bool
    source: RTSPSource | None = None
    status: str = "checking"
    message: str = "Overuji prijem obrazu..."
    frame: object = None
    timestamp: float = 0.0
    last_frame_at: str | None = None
    retry_at: float = 0.0
    ever_online: bool = False
    started_at: float = 0.0
    fingerprint: bytes | None = None
    changed_at: float = 0.0
    changed_utc: datetime | None = None
    next_image_check: float = 0.0

    def public_status(self):
        """Záměrně neobsahuje URL, účet, heslo ani obrazové pole."""
        if self.config.type == "usb":
            connection = f"USB / lokalni index {self.config.source}"
        else:
            address = urlsplit(self.config.source)
            connection = f"RTSP / {address.hostname}:{address.port or 554}"
        height, width = self.frame.shape[:2] if self.frame is not None else (None, None)
        return {"id": self.config.id, "name": self.config.name, "type": self.config.type,
                "configured": self.configured, "discovered": not self.configured,
                "connection": connection, "status": self.status,
                "available": self.status == "online", "message": self.message,
                "location": self.config.location,
                "image_health": "suspected_frozen" if self.status == "frozen" else self.status,
                "last_image_change_at": self.changed_utc.isoformat() if self.changed_utc else None,
                "last_frame_at": self.last_frame_at, "width": width, "height": height}


class CameraManager:
    """Každý zdroj má vlastní příjem; ověřuje se skutečný obraz, nikoli jen port."""

    def __init__(self, settings, observations=None):
        self.settings = settings
        self.observations = observations
        self.cameras = {config.id: CameraState(config, True) for config in settings.cameras}
        self.discovery_thread = None
        self.inventory = None
        self.discovery_error = None
        self.next_discovery = 0.0
        self.ignored_virtual_count = 0
        self.physical_indices = set()
        self.preview_cache = {}
        self.retired_sources = []

    def start(self):
        print("Pripojeni: USB / lokalni webkamera; RTSP / sitova kamera.", flush=True)
        print("Kontroluji nastavene kamery a hledam lokalni webkamery...", flush=True)
        for camera in self.cameras.values():
            if camera.config.type == "rtsp":
                self._connect(camera)
        self._discover()

    def _discover(self):
        self.inventory = None
        self.discovery_thread = Thread(target=self._read_inventory, name="camera-discovery", daemon=True)
        self.discovery_thread.start()
        self.next_discovery = monotonic() + 15

    def _read_inventory(self):
        try:
            self.inventory = local_devices()
            self.discovery_error = None
        except Exception:
            # Chyba inventáře nesmí otevřít všechny indexy včetně virtuálních kamer.
            self.discovery_error = "Nelze overit fyzicke lokalni kamery v OS."

    def _apply_inventory(self):
        devices, self.inventory = self.inventory, None
        if devices is None:
            return
        self.physical_indices = {device["index"] for device in devices if device["physical"]}
        self.ignored_virtual_count = sum(not device["physical"] for device in devices)
        for device in devices:
            matches = [camera for camera in self.cameras.values()
                       if camera.config.type == "usb" and camera.config.source == device["index"]]
            if not device["physical"]:
                for camera in matches:
                    if camera.source is not None:
                        camera.source.close(timeout=0)
                        self.retired_sources.append(camera.source)
                    self.preview_cache.pop(camera.config.id, None)
                    del self.cameras[camera.config.id]
                continue
            if not matches and device["index"] < self.settings.usb_scan_limit:
                camera_id = f"usb-auto-{device['index']}"
                while camera_id in self.cameras:
                    camera_id += "-auto"
                config = CameraConfig(camera_id, device["name"], "usb", device["index"])
                camera = self.cameras[camera_id] = CameraState(config, False)
                matches = [camera]
            for camera in matches:
                if camera.source is None:
                    self._connect(camera)
        for camera in self.cameras.values():
            if camera.config.type == "usb" and camera.source is None:
                self._set_status(camera, "offline", "Fyzicka kamera v OS nenalezena.")

    def _connect(self, camera):
        if camera.config.type == "usb" and camera.config.source not in self.physical_indices:
            return
        camera.source = (USBSource(camera.config.source, self.settings.usb_width, self.settings.usb_height)
                         if camera.config.type == "usb" else RTSPSource(
                             camera.config.source, decoder_threads=self.settings.rtsp_decoder_threads))
        camera.timestamp = 0.0
        camera.fingerprint, camera.changed_utc = None, None
        camera.changed_at = camera.next_image_check = 0.0
        camera.started_at = monotonic()
        camera.source.start()
        if camera.status == "offline":
            camera.message = "Nedostupna; znovu overuji pripojeni..."
        else:
            self._set_status(camera, "checking", "Overuji prijem obrazu...")

    def _set_status(self, camera, status, message):
        changed = camera.status != status
        camera.status, camera.message = status, message
        if changed and self.observations is not None:
            cutoff = (camera.changed_utc if status == "frozen" else
                      datetime.fromisoformat(camera.last_frame_at) if status == "offline" and camera.last_frame_at
                      else None)
            self.observations.camera_health(camera.config.id, status, message, cutoff,
                                            timestamp=camera.timestamp)
        if status == "offline":
            camera.frame, camera.timestamp = None, 0.0
            self.preview_cache.pop(camera.config.id, None)
        if changed and (camera.configured or camera.ever_online):
            print(f"{camera.config.name} [{camera.config.type.upper()}]: {status} - {message}", flush=True)

    def poll(self):
        """Vrátí pouze nové vstupy pro vision; ani otevírání, ani čtení zde nečeká."""
        now, frames = monotonic(), {}
        self.retired_sources = [source for source in self.retired_sources
                                if source.thread is not None and source.thread.is_alive()]
        if self.discovery_thread is not None and not self.discovery_thread.is_alive():
            self._apply_inventory()
            if now >= self.next_discovery:
                self._discover()
        for camera_id, camera in self.cameras.items():
            source = camera.source
            if source is None:
                if self.discovery_error and camera.config.type == "usb":
                    self._set_status(camera, "offline", self.discovery_error)
                continue
            if source.stopped:
                if not source.thread.is_alive() and now >= camera.retry_at:
                    self._connect(camera)
                continue
            try:
                received = source.poll()
                if received is not None:
                    frame, observed_at, timestamp = received
                    if not camera.ever_online:
                        height, width = frame.shape[:2]
                        print(f"[{camera_id}] Obraz: {width}x{height}; "
                              f"ovladac hlasi {source.reported_fps:.1f} sn/s.", flush=True)
                    camera.frame, camera.timestamp = frame, timestamp
                    camera.last_frame_at = observed_at.isoformat()
                    camera.ever_online = True
                    if now - timestamp <= 3:
                        self._check_image(camera, frame, observed_at, timestamp)
                        if camera.status == "online":
                            frames[camera_id] = received
                if camera.timestamp and now - camera.timestamp > 3:
                    raise StreamError("Kamera uz neposila aktualni obraz.")
                if not camera.timestamp and now - camera.started_at > 8:
                    raise StreamError("Kamera nedodala obraz v casovem limitu.")
            except StreamError as error:
                self._set_status(camera, "offline", str(error))
                camera.retry_at = now + (5 if camera.configured or camera.ever_online else 15)
                source.close(timeout=0)
        return frames

    def _check_image(self, camera, frame, observed_at, timestamp):
        if timestamp >= camera.next_image_check:
            # Kontrola v příjmu, nikoli podle rychlosti inference. Noise není potlačen.
            small = cv2.resize(frame, (96, 54), interpolation=cv2.INTER_AREA)
            fingerprint = blake2b(small.tobytes(), digest_size=16).digest()
            if fingerprint != camera.fingerprint:
                camera.fingerprint = fingerprint
                camera.changed_at, camera.changed_utc = timestamp, observed_at
            camera.next_image_check = timestamp + 0.5
        if timestamp - camera.changed_at >= self.settings.camera_freeze_seconds:
            self._set_status(camera, "frozen", "Podezreni na zamrzly obraz: opakuji se stejne pixely.")
        else:
            self._set_status(camera, "online", "Prijimam aktualni obraz.")

    def snapshot(self):
        """JSON kompatibilní stav; volat ze stejného řídicího vlákna jako poll()."""
        cameras = [camera.public_status() for camera in self.cameras.values()
                   if camera.configured or camera.ever_online]
        return {"checked_at": datetime.now(timezone.utc).isoformat(),
                "supported_connections": ["usb", "rtsp"],
                "configured_count": sum(camera["configured"] for camera in cameras),
                "online_count": sum(camera["available"] for camera in cameras),
                "discovering": self.discovery_thread is not None and self.discovery_thread.is_alive(),
                "ignored_virtual_count": self.ignored_virtual_count,
                "discovery_error": self.discovery_error,
                "rtsp_decoder_threads": self.settings.rtsp_decoder_threads,
                "preview": {"width": self.settings.web_preview_width,
                            "max_fps": self.settings.web_preview_fps,
                            "jpeg_quality": self.settings.web_preview_quality},
                "cameras": cameras}

    def preview_frame(self, camera_id):
        """Lazy JPEG pro API; nejvýše jeden nový náhled na kameru za nastavený interval.

        Vrací bytes a metadata, nikoli JSON tělo. Budoucí HTTP adaptér vrátí data
        jako image/jpeg. Volat v řídicím vlákně stejně jako snapshot()/poll().
        """
        camera = self.cameras.get(camera_id)
        if camera is None or camera.status != "online" or camera.frame is None:
            self.preview_cache.pop(camera_id, None)
            return None
        now = monotonic()
        cached = self.preview_cache.get(camera_id)
        if cached is not None and (now - cached["encoded_at"] < 1 / self.settings.web_preview_fps
                                   or camera.timestamp == cached["timestamp"]):
            return cached
        height, width = camera.frame.shape[:2]
        output_width = min(width, self.settings.web_preview_width)
        image = cv2.resize(camera.frame, (output_width, max(1, round(height * output_width / width))))
        encoded, jpeg = cv2.imencode(".jpg", image,
                                    [cv2.IMWRITE_JPEG_QUALITY, self.settings.web_preview_quality])
        if not encoded:
            return None
        result = {"data": jpeg.tobytes(), "content_type": "image/jpeg",
                  "width": image.shape[1], "height": image.shape[0],
                  "source_width": width, "source_height": height,
                  "captured_at": camera.last_frame_at, "timestamp": camera.timestamp,
                  "encoded_at": now}
        self.preview_cache[camera_id] = result
        return result

    def close(self):
        # Nejdřív zastavit všechny, teprve pak čekat; souběžně doběhnou timeouty RTSP.
        sources = [camera.source for camera in self.cameras.values() if camera.source is not None]
        sources.extend(self.retired_sources)
        for source in sources:
            source.close(timeout=0)
        deadline = monotonic() + 6
        for source in sources:
            source.close(timeout=max(0, deadline - monotonic()))
        self.preview_cache.clear()
        for camera in self.cameras.values():
            camera.frame = None
        self.retired_sources.clear()
