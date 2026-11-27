# PŘÍJEM VIDEA Z RTSP NEBO LOKÁLNÍ WEBKAMERY.
# RTSP přenáší obraz po síti; OpenCV jej přes FFmpeg převádí na snímky.
# Tady se řeší pouze příjem, nikoli rozpoznávání nebo ovládání kamery.

"""RTSP a lokální webkamera se stejným rozhraním pro příjem BGR snímků."""

import os
from datetime import datetime, timezone
from threading import Condition, Thread
from time import monotonic

# Diagnostiku nastavujeme před importem cv2, aby nevypsala přihlašovací údaje z URL.
for name, value in {
    "OPENCV_LOG_LEVEL": "SILENT",
    "OPENCV_VIDEOIO_DEBUG": "0",
    "OPENCV_VIDEOCAPTURE_DEBUG": "0",
    "OPENCV_FFMPEG_DEBUG": "0",
    "OPENCV_FFMPEG_LOGLEVEL": "-8",
}.items():
    # name = jméno proměnné prostředí; value = hodnota potlačující citlivé logy knihoven.
    os.environ[name] = value

import cv2


# Srozumitelná chyba při otevírání nebo čtení streamu.
class StreamError(RuntimeError):
    pass


# Zdroj s vlastním čtecím vláknem a místem pouze pro nejnovější snímek.
class RTSPSource:
    # ==================== STAV A OTEVŘENÍ STREAMU ====================
    # Připraví stav objektu; spojení se otevře až metodou open.
    def __init__(self, url, decoder_threads=1):
        self.url = url  # Citlivá adresa RTSP; nevypisovat do terminálu.
        self.decoder_threads = decoder_threads
        self.capture = None  # OpenCV VideoCapture / FFmpeg spojení.
        # Condition je zámek s čekáním a probouzením; chrání společný stav různých vláken.
        self.condition = Condition()
        self.thread = None  # Čtecí Thread vytvořený v open().
        self.stopped = False  # Požadavek hlavního vlákna ukončit příjem.
        self.failed = False  # Čtečka skončila nebo selhala; read() ohlásí StreamError.
        self.frame = None  # Jediný nejnovější BGR snímek; None = zatím není nepřevzatý vstup.
        self.reported_fps = 0.0  # FPS nahlášené kamerou; nejde o změřený výkon aplikace.
        self.frame_time = 0.0
        self.observed_at = None

    def _open_capture(self):
        self.capture = cv2.VideoCapture()
        self.capture.open(
            self.url, cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
             cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000,
             cv2.CAP_PROP_N_THREADS, self.decoder_threads],
        )
        if not self.capture.isOpened():
            raise StreamError("RTSP nelze otevrit. Over adresu, ucet a dostupnost kamery.")
        self.reported_fps = float(self.capture.get(cv2.CAP_PROP_FPS))

    def start(self):
        """Připojí i čte na pozadí; nedostupná kamera nezablokuje hlavní okno."""
        self.thread = Thread(target=self._connect_and_receive, name="camera-reader", daemon=True)
        self.thread.start()

    def _connect_and_receive(self):
        try:
            self._open_capture()
            if not self.stopped:
                self._receive()
        except Exception:
            # OpenCV výjimka může obsahovat heslo ze streamu.
            pass
        finally:
            with self.condition:
                self.failed = True
                self.frame = None
                self.condition.notify_all()
            if self.capture is not None:
                self.capture.release()

    # Otevře stream, nastaví časové limity a spustí čtecí vlákno.
    def open(self):
        """Otevře RTSP a spustí _receive() v dalším vlákně; vrací None."""
        try:
            self._open_capture()
        except cv2.error:
            raise StreamError("Chyba pri otevirani RTSP spojeni.") from None
        # Thread spouští souběžnou práci. daemon vlákno samo neudržuje program naživu.
        self.thread = Thread(target=self._receive, name="rtsp-reader", daemon=True)
        self.thread.start()

    # ==================== PŘÍJEM NA POZADÍ ====================

    # Na pozadí čte video a novým snímkem přepisuje předchozí čekající snímek.
    def _receive(self):
        """Čte dekódované BGR obrazy do jediného slotu; vrací None při konci příjmu."""
        try:
            # DŮLEŽITÁ SMYČKA B: běží ve vlákně rtsp-reader nezávisle na modelech.
            while not self.stopped:
                success, frame = self.capture.read()  # bool úspěchu a ndarray pixelů, nebo None.
                if not success or frame is None or frame.size == 0:
                    break
                with self.condition:
                    if self.stopped:
                        break
                    self.frame = frame
                    self.frame_time = monotonic()
                    self.observed_at = datetime.now(timezone.utc)
                    self.condition.notify_all()
        except Exception:
            # Text výjimky dekodéru může obsahovat citlivou RTSP adresu.
            pass
        finally:
            with self.condition:
                self.failed = True
                self.frame = None
                self.condition.notify_all()
            self.capture.release()

    # ==================== PŘEDÁNÍ HLAVNÍ SMYČCE A UKONČENÍ ====================

    def poll(self):
        """Bez čekání vrátí (snímek, UTC, monotonic čas), nebo None; originál neměnit."""
        with self.condition:
            if self.failed:
                raise StreamError("Kamera neposila obraz. Muze byt odpojena, obsazena nebo bez opravneni.")
            if self.frame is None:
                return None
            frame, self.frame = self.frame, None
            return frame, self.observed_at, self.frame_time

    # Počká na snímek a předá jej volajícímu, typicky hlavní smyčce.
    def read(self):
        """Vrátí jeden nejnovější BGR snímek; při odpojení/timeoutu vyvolá StreamError."""
        with self.condition:
            # Čekání uvolní zámek a skončí po splnění podmínky nebo vypršení limitu.
            ready = self.condition.wait_for(
                lambda: self.frame is not None or self.failed, timeout=12,
            )
            # ready = podmínka byla splněna do 12 s; failed rozlišuje konec čtečky.
            if not ready or self.failed:
                raise StreamError("RTSP neposila snimky nebo bylo spojeni preruseno.")
            # Převezmeme snímek a vyprázdníme slot; další read čeká na další dostupný snímek.
            frame, self.frame = self.frame, None
            return frame

    # Požádá čtecí vlákno o konec a omezenou dobu počká na dokončení.
    def close(self, timeout=6):
        """Požádá čtečku o konec a čeká nejvýše timeout sekund; vrací None."""
        with self.condition:
            self.stopped = True
            self.frame = None
            self.condition.notify_all()
        if self.thread is not None:
            # join čeká na konec vlákna. FFmpeg má vlastní limit čtení, proto je čekání omezené.
            self.thread.join(timeout=timeout)
        elif self.capture is not None:
            self.capture.release()


class USBSource(RTSPSource):
    """Lokální kamera přes index OpenCV; stejný příjem a pipeline jako RTSP."""

    def __init__(self, index, width=1280, height=720):
        super().__init__(index)
        self.width, self.height = width, height

    def _open_capture(self):
        self.capture = cv2.VideoCapture()
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_V4L2
        self.capture.open(self.url, backend)
        if not self.capture.isOpened():
            raise StreamError("Webkameru nelze otevrit. Over pripojeni a opravneni kamery.")
        # Vyšší nativní rozlišení dává detektoru i výřezu více skutečných pixelů tváře.
        # Nepodporované nastavení ovladač může odmítnout; skutečný rozměr je ve snapshotu.
        self.capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        # Po změně formátu vyžádat i snímkovou frekvenci; ovladač ji může odmítnout.
        self.capture.set(cv2.CAP_PROP_FPS, 30)
        self.reported_fps = float(self.capture.get(cv2.CAP_PROP_FPS))
