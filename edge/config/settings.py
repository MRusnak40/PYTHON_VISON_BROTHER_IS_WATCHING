# NASTAVENÍ APLIKACE.
# Settings je společný přehled hodnot předávaných jednotlivým modulům.
# Citlivá adresa kamery se načítá z prostředí nebo místního config/.env.

"""Místní nastavení EDGE; přihlašovací údaje kamery patří do config/.env."""

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


# Cesty odvodíme od souboru, aby nezávisely na složce otevřené v terminálu.
EDGE_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = Path(__file__).resolve().parent


# Vlastní typ chyby pro neplatnou konfiguraci.
class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class CameraConfig:
    """Lokální konfigurace zdroje. source může obsahovat heslo; nepatří do API."""

    id: str
    name: str
    type: str
    source: str | int = field(repr=False)
    location: str | None = None


# dataclass vytvoří objekt s těmito položkami a výchozími hodnotami.
# frozen=True brání běžnému přepisování položek za běhu; typy za dvojtečkou jsou nápověda.
@dataclass(frozen=True)
class Settings:
    """Jeden neměnný balíček nastavení; časové intervaly jsou v sekundách."""

    # ==================== ZDROJ A NAČASOVÁNÍ ====================
    # Síťová adresa streamu; str je text, bool ano/ne, float desetinné číslo a int celé číslo.
    rtsp_url: str = field(default="", repr=False)
    cameras: tuple[CameraConfig, ...] = ()
    usb_scan_limit: int = 4
    usb_width: int = 1280
    usb_height: int = 720
    rtsp_decoder_threads: int = 1
    # Kořen místních dat: JSON ve storage/ a fotky v profiles/.
    data_dir: Path = EDGE_DIR
    edge_id: str = ""  # Prázdné = trvalé místní UUID v úložišti pozorování.
    occlusion_grace: float = 3.0
    camera_freeze_seconds: float = 5.0
    # Nejmenší interval mezi začátky výpočtů jedné kamery; ostatní mohou mezitím počítat.
    process_interval: float = 0.0  # 0 = další nejnovější snímek ihned po dokončení výpočtu.
    # Omezený fond, ne nový modelový kontext pro každou připojenou kameru.
    vision_workers: int = field(default_factory=lambda: min(2, max(1, (os.cpu_count() or 2) // 2)))
    inference_threads: int = field(default_factory=lambda: min(4, max(1, (os.cpu_count() or 2) // 2)))
    recognition_workers: int = field(default_factory=lambda: min(2, max(1, (os.cpu_count() or 2) // 2)))
    recognition_queue_size: int = 64
    recognition_max_age: float = 2.0
    face_scan_interval: float = 0.25
    tracking_roi_budget: int = 4
    # Nejmenší rozestup pokusů o identifikaci neznámého tracku.
    recognition_interval: float = 0.2
    # Z krátké série vybereme jeden nejlepší skutečný záběr před embeddingem.
    frame_selection_window: float = 0.4
    # Interval kontrol kvality dalších vzorků známého tracku.
    quality_interval: float = 0.4
    # Největší šířka pro detektor; výřezy zůstávají z originálu.
    detection_width: int = 960
    # Největší šířka náhledu v pixelech.
    preview_width: int = 960
    # Na zařízení bez monitoru lze vypnout pouze GUI; příjem i vision dále běží.
    preview_enabled: bool = True
    preview_tracking_enabled: bool = True
    # Stránkování omezuje kreslení i optický tok; skryté kamery se dál rozpoznávají.
    preview_max_cameras: int = 9
    preview_fps: float = 15.0
    # Optický tok běží jen v malém náhledu, nikdy nepotvrzuje identitu.
    preview_tracking_width: int = 480
    preview_max_age: float = 1.0
    # Úsporný přenos pro budoucí web; nemění vstup modelů ani uložené originály.
    web_preview_width: int = 480
    web_preview_fps: float = 5.0
    web_preview_quality: int = 45
    # Postava a ramena jsou podpůrná detekce, nikoli náhrada biometrické shody.
    body_enabled: bool = True
    body_interval: float = 0.5
    body_max_people: int = 16
    body_pose_budget: int = 2
    person_model: Path = EDGE_DIR / "models" / "person_detection_mediapipe_2023mar.onnx"
    pose_model: Path = EDGE_DIR / "models" / "pose_estimation_mediapipe_2023mar.onnx"
    # Počáteční stav; za běhu jej mění pouze předem definovaný příkaz set_vision.
    vision_enabled: bool = True
    face_recognition_enabled: bool = True
    # ==================== TRACKING A POTVRZENÍ IDENTITY ====================
    # Zachování tracku od poslední skutečné detekce. Jeho zánik neprokazuje odchod člověka.
    track_timeout: float = 1.5
    # Krátký vnitřní výpadek zachová vazbu, ale chybějící objekt se nevykresluje.
    track_recovery_window: float = 1.0
    # Minimální překryv rámečků pro možné propojení mezi snímky.
    track_iou: float = 0.20
    # Příliš podobné překryvy více kandidátů znamenají nejasné prostorové přiřazení.
    track_margin: float = 0.10
    # Počet kvalitních konzistentních pozorování pro první profil prázdné galerie.
    identity_observations: int = 3
    # První profil musí mít kvalitní sérii a čitelný pohled zepředu nebo shora.
    identity_min_duration: float = 0.6
    # Střední kvalita vyžaduje delší konzistentní sérii; silná zachovává rychlý postup.
    enrollment_quality: float = 0.70
    enrollment_strong_quality: float = 0.80
    enrollment_evidence_gap: float = 2.0
    # Další osoba v neprázdné galerii vyžaduje delší souvislou sérii než první.
    new_person_observations: int = 5
    new_person_min_duration: float = 2.0
    # Krátká ztráta známé tváře nesmí hned povolit založení blízké nové stopy.
    reacquisition_grace: float = 6.0
    # Počet jasných shod se stejným profilem pro potvrzení identity.
    match_observations: int = 2
    # Krátká historie jasných shod; nejde o jistotu vyjádřenou procentem.
    match_window: float = 2.0
    match_history_size: int = 10
    match_consensus: float = 0.75
    # Nižší kvalita smí zkusit známou identitu, ale vyžaduje o jednu shodu více.
    recognition_quality: float = 0.50
    # Přísnější práh pro učení galerie; nekvalitní shoda nesmí měnit vzorky.
    identity_quality: float = 0.65
    # Interval výpisu statistik v sekundách.
    metrics_interval: float = 5.0
    # ==================== MODEL A MATCHING ====================
    # Model převádějící obličej na embedding, tedy vektor pro porovnávání.
    model_name: str = "Facenet512"
    # Počet čísel v jednom embeddingu použitého modelu.
    embedding_size: int = 512
    # Nejvyšší přijatelná vzdálenost vektorů: menší znamená podobnější.
    # Nejde o pravděpodobnost nebo procento jistoty.
    match_distance: float = 0.30
    # Odlišná kamera/kvalita může překročit práh shody. V širším nejistém pásmu
    # čekáme na lepší podklad; nezvyšujeme tím toleranci pro potvrzení identity.
    new_person_distance: float = 0.65
    # Nejlepší dva profily musí mít dostatečně odlišné vzdálenosti.
    match_margin: float = 0.05
    # Model kontroly zakrytí je samostatný od modelu identity; nemění staré embeddingy.
    occlusion_model: Path = EDGE_DIR / "models" / "face_occlusion_segmentation_ort.onnx"
    occlusion_min_visibility: float = 0.70
    # Doplňující kontrola a jemná korekce očí; jeden CPU interpreter na výpočetní vlákno.
    eyes_enabled: bool = True
    eye_model: Path = EDGE_DIR / "models" / "face_mesh_v2.tflite"
    eye_interval: float = 0.25
    # ==================== VÝBĚR VZORKŮ A ZÁPIS ====================
    # Nejvyšší počet uložených fotek jedné osoby.
    max_samples: int = 20
    # Doplňky ke čtyřem hlavním pohledům; celkový limit max_samples má přednost.
    extra_samples: int = 16
    samples_per_view: int = 5
    # Požadované zlepšení skóre pro výměnu obsazeného pohledu.
    quality_improvement: float = 0.05
    # Minimální rozestup mezi uloženými fotkami jedné osoby.
    sample_interval: float = 0.5
    # Interval zápisu změněných časů pozorování do JSON.
    flush_interval: float = 5.0


# Načte .env a ověří nastavení. Již existující proměnné prostředí mají přednost.
def _environment_bool(name, default):
    value = os.environ.get(name, "1" if default else "0").strip().lower()
    if value not in ("0", "1", "false", "true"):
        raise SettingsError(f"{name} musi byt 0/1 nebo false/true.")
    return value in ("1", "true")


def _environment_number(name, default, convert, minimum, maximum):
    try:
        value = convert(os.environ.get(name, str(default)))
        if not minimum <= value <= maximum:
            raise ValueError
        return value
    except (ValueError, OverflowError):
        raise SettingsError(f"{name} musi byt cislo od {minimum} do {maximum}.") from None


def _validate_rtsp(url):
    try:
        address = urlsplit(url)
        if address.scheme not in ("rtsp", "rtsps") or not address.hostname:
            raise ValueError
        _ = address.port
    except ValueError:
        raise SettingsError("Nastav platnou RTSP adresu v edge/config/.env.") from None


def _load_cameras(url):
    """Volitelný JSON seznam; původní CAMERA_RTSP_URL zůstává podporovaná."""
    try:
        entries = json.loads(os.environ.get("EDGE_CAMERAS", "[]"))
        if not isinstance(entries, list):
            raise ValueError
        cameras, ids, sources = [], set(), set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError
            camera_id, name, kind = entry["id"], entry["name"], entry["type"]
            if (not isinstance(camera_id, str) or not camera_id.strip() or camera_id in ids
                    or not isinstance(name, str) or not name.strip() or kind not in ("usb", "rtsp")):
                raise ValueError
            source = entry["index"] if kind == "usb" else entry["url"]
            if kind == "usb":
                if type(source) is not int or not 0 <= source <= 63:
                    raise ValueError
            elif not isinstance(source, str):
                raise ValueError
            else:
                _validate_rtsp(source)
            if (kind, source) in sources:
                raise ValueError
            ids.add(camera_id)
            sources.add((kind, source))
            location = entry.get("location")
            if location is not None and (not isinstance(location, str) or not location.strip()):
                raise ValueError
            cameras.append(CameraConfig(camera_id, name, kind, source, location))
        if url and ("rtsp", url) not in sources:
            if "rtsp-main" in ids:
                raise ValueError
            cameras.insert(0, CameraConfig("rtsp-main", "Sitova kamera", "rtsp", url))
        return tuple(cameras)
    except (ValueError, KeyError, TypeError):
        raise SettingsError("EDGE_CAMERAS musi byt JSON seznam s jedinecnymi id, name, type a url / index.") from None


def load_settings():
    """Načte místní .env/prostředí → jeden Settings, při neplatné hodnotě SettingsError."""
    # interpolate=False ponechá znaky v hodnotách doslova bez rozbalování odkazů na proměnné.
    load_dotenv(CONFIG_DIR / ".env", interpolate=False)
    url = os.environ.get("CAMERA_RTSP_URL", "").strip()  # Citlivý text streamu po odstranění okrajových mezer.
    if url:
        _validate_rtsp(url)

    # setdefault nastavuje jen chybějící hodnotu. sys.prefix ukazuje na Python prostředí s cache modelu.
    os.environ.setdefault("DEEPFACE_HOME", sys.prefix)
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    settings = Settings(
        rtsp_url=url,
        edge_id=os.environ.get("EDGE_ID", "").strip(),
        occlusion_grace=_environment_number("EDGE_OCCLUSION_GRACE", 3.0, float, 1, 10),
        camera_freeze_seconds=_environment_number("EDGE_CAMERA_FREEZE_SECONDS", 5.0, float, 2, 60),
        cameras=_load_cameras(url),
        usb_scan_limit=_environment_number("EDGE_USB_SCAN_LIMIT", 4, int, 0, 64),
        usb_width=_environment_number("EDGE_USB_WIDTH", 1280, int, 320, 3840),
        usb_height=_environment_number("EDGE_USB_HEIGHT", 720, int, 240, 2160),
        rtsp_decoder_threads=_environment_number("EDGE_RTSP_DECODER_THREADS", 1, int, 1, 16),
        preview_enabled=_environment_bool("EDGE_PREVIEW_ENABLED", True),
        preview_tracking_enabled=_environment_bool("EDGE_PREVIEW_TRACKING_ENABLED", True),
        preview_max_cameras=_environment_number("EDGE_PREVIEW_MAX_CAMERAS", 9, int, 1, 25),
        preview_fps=_environment_number("EDGE_PREVIEW_FPS", 15.0, float, 1, 60),
        vision_enabled=_environment_bool("EDGE_VISION_ENABLED", True),
        face_recognition_enabled=_environment_bool("EDGE_FACE_RECOGNITION_ENABLED", True),
        detection_width=_environment_number("EDGE_DETECTION_WIDTH", 960, int, 160, 1920),
        preview_width=_environment_number("EDGE_PREVIEW_WIDTH", 960, int, 160, 1920),
        web_preview_width=_environment_number("EDGE_WEB_PREVIEW_WIDTH", 480, int, 160, 1280),
        web_preview_fps=_environment_number("EDGE_WEB_PREVIEW_FPS", 5.0, float, 1, 15),
        web_preview_quality=_environment_number("EDGE_WEB_PREVIEW_QUALITY", 45, int, 20, 90),
        body_enabled=_environment_bool("EDGE_BODY_ENABLED", True),
        eyes_enabled=_environment_bool("EDGE_EYES_ENABLED", True),
        eye_interval=_environment_number("EDGE_EYE_INTERVAL", 0.25, float, 0.1, 10),
        frame_selection_window=_environment_number("EDGE_FRAME_SELECTION_WINDOW", 0.4, float, 0, 0.5),
        body_interval=_environment_number("EDGE_BODY_INTERVAL", 0.5, float, 0.1, 10),
        process_interval=_environment_number("EDGE_PROCESS_INTERVAL", 0.0, float, 0, 60),
        vision_workers=_environment_number("EDGE_VISION_WORKERS", min(2, max(1, (os.cpu_count() or 2) // 2)), int, 1, 32),
        inference_threads=_environment_number("EDGE_INFERENCE_THREADS", min(4, max(1, (os.cpu_count() or 2) // 2)), int, 1, 32),
        recognition_workers=_environment_number("EDGE_RECOGNITION_WORKERS", min(2, max(1, (os.cpu_count() or 2) // 2)), int, 1, 4),
        recognition_queue_size=_environment_number("EDGE_RECOGNITION_QUEUE_SIZE", 64, int, 4, 256),
        face_scan_interval=_environment_number("EDGE_FACE_SCAN_INTERVAL", 0.25, float, 0.1, 1),
        body_max_people=_environment_number("EDGE_BODY_MAX_PEOPLE", 16, int, 1, 64),
        body_pose_budget=_environment_number("EDGE_BODY_POSE_BUDGET", 2, int, 1, 16),
    )
    # Nastavit před prvním importem TensorFlow; jeho pool je společný pro celý proces.
    os.environ["TF_NUM_INTRAOP_THREADS"] = str(settings.inference_threads)
    os.environ["TF_NUM_INTEROP_THREADS"] = "1"
    os.environ.setdefault("OMP_NUM_THREADS", str(settings.inference_threads))
    return settings
