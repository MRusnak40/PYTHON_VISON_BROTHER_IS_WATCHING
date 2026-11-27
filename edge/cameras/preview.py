"""Dočasná lokální mřížka. Přijímá stavová data; neotevírá ani nespravuje kamery."""

from math import ceil, sqrt
from time import monotonic
import re
import unicodedata

import numpy as np

from .source import cv2


WINDOW = "EDGE - kamery | Q / Esc: konec"
COLORS = {"online": (100, 210, 100), "offline": (90, 90, 245), "checking": (70, 200, 240),
          "frozen": (0, 165, 255)}
FACE_COLORS = {"unknown": (0, 0, 255), "tentative": (0, 165, 255), "confirmed": (0, 220, 0)}
STATUS_LABELS = {"online": "FUNGUJE", "offline": "NEDOSTUPNA", "checking": "OVERUJI",
                 "frozen": "PODEZRENI NA ZAMRZNUTI"}


def _text(image, value, x, y, color=(225, 225, 225), scale=0.5, max_width=None):
    # OpenCV Hershey font neumí české znaky; API a konfigurace je zachovávají.
    value = "".join(char for char in unicodedata.normalize("NFKD", str(value))
                    if not unicodedata.combining(char)).encode("ascii", "replace").decode()
    if max_width is not None:
        original = value
        while value and cv2.getTextSize(value, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)[0][0] > max_width:
            original = original[:-1]
            value = original + "..." if original else ""
    cv2.putText(image, value, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def _head_annotations(labels, bodies):
    """Jeden box hlavy; tělo pouze doplní hlavu, kterou obličejový detektor minul."""
    heads = [(item[0], item[1], item[2] if len(item) > 2 else "unknown") for item in labels]
    for body in bodies:
        head = body.get("head_box")
        if not body.get("identity_held") or not body.get("person_id") or head is None:
            continue
        if any(state == "confirmed" and re.search(r"\b" + re.escape(body["person_id"]) + r"\b", text)
               for _, text, state in heads):
            continue
        x, y, width, height = head
        cx, cy = x + width / 2, y + height / 2
        if any((bx <= cx <= bx + bw and by <= cy <= by + bh)
               or (x <= bx + bw / 2 <= x + width and y <= by + bh / 2 <= y + height)
               for (bx, by, bw, bh), _, _ in heads):
            continue
        heads.append((head, body.get("label", body["person_id"]), "confirmed"))
    result = []
    for box, text, state in heads:
        match = re.search(r"\bperson-\d+\b", text.split("|", 1)[0])
        name = match.group() if match else "person"
        if match and state != "confirmed":
            name += " ?"
        if "face rec vypnuto" in text:
            name += " (rozpoznani vypnuto)"
        if "zakryti" in text:
            name += " (zakryti, odhad)"
        target = re.search(r"\| ((?:MOZNY )?CIL: .+?)(?= / cekam | / pozorovano |$)", text)
        if target:
            name += " | " + target[1]
        waiting = re.search(r" / cekam (\d+)s", text)
        if waiting:
            reason = re.sub(r"^T\d+\s+", "", text).split(" / cekam ", 1)[0]
            name += f" / {waiting[1]}s: {reason}"
        duration = re.search(r"pozorovano \d+(?:\.\d+)?s(?: \(\+\d+(?:\.\d+)?s odhad\))?", text)
        if duration:
            name += " / " + duration.group()
        result.append((box, name, state))
    return result


class CameraPreview:
    def __init__(self, settings):
        self.width = max(640, settings.preview_width)
        self.max_cameras = settings.preview_max_cameras
        self.page, self.page_count = 0, 1
        self.reset_confirmation = False
        self.reset_requested = False
        self.reset_busy = False
        self.target_requested = False
        self.target_loading = False
        self.notice = ""
        self.notice_ok = True
        self.buttons = {}
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW, self.width, 650)
        cv2.setMouseCallback(WINDOW, self._on_mouse)

    def _button(self, canvas, action, text, x, width, danger=False):
        box = x, 10, width, 33
        color = (55, 55, 145) if danger else (65, 68, 75)
        cv2.rectangle(canvas, (x, 10), (x + width, 43), color, -1)
        _text(canvas, text, x + 9, 32, scale=0.47, max_width=width - 18)
        self.buttons[action] = box

    def _on_mouse(self, event, x, y, flags, param):
        if event != cv2.EVENT_LBUTTONUP or self.reset_busy or self.target_loading:
            return
        for action, (left, top, width, height) in self.buttons.items():
            if not left <= x < left + width or not top <= y < top + height:
                continue
            if action == "reset":
                self.reset_confirmation = True
            elif action == "cancel":
                self.reset_confirmation = False
            elif action == "confirm" and self.reset_confirmation:
                self.reset_requested = True
                self.reset_confirmation = False
                self.reset_busy = True
                self.notice = "Mazani probiha. Kamery pokracuji, rozpoznavani je pozastavene."
                self.notice_ok = True
            elif action == "target":
                self.target_requested = True
                self.target_loading = True
                self.notice = "Vyber fotografii s jednim nezakrytym oblicejem."
                self.notice_ok = True
            # Staré oblasti nesmějí po změně dialogu přijmout další kliknutí.
            self.buttons = {}
            return

    def consume_reset(self):
        requested, self.reset_requested = self.reset_requested, False
        return requested

    def finish_reset(self, success, message):
        self.reset_busy = False
        self.notice_ok, self.notice = success, message

    def consume_target_import(self):
        requested, self.target_requested = self.target_requested, False
        return requested

    def finish_target_import(self, success, message):
        self.target_loading = False
        self.notice_ok, self.notice = success, message

    def visible_camera_ids(self, status):
        """Velikost stránky omezuje i počet kamer s optickým tokem v main.py."""
        cameras = status["cameras"]
        self.page_count = max(1, ceil(len(cameras) / self.max_cameras))
        self.page = min(self.page, self.page_count - 1)
        start = self.page * self.max_cameras
        return [camera["id"] for camera in cameras[start:start + self.max_cameras]]

    def show(self, status, previews):
        """Stav z manager.snapshot() + camera_id → (BGR, popisky) → jedno okno."""
        visible = set(self.visible_camera_ids(status))
        cameras = [camera for camera in status["cameras"] if camera["id"] in visible]
        count = len(cameras)
        blink_on = int(monotonic() * 4) % 2 == 0  # Dva cykly/s, nezávisle na inferenci.
        columns = max(1, ceil(sqrt(count)))
        rows = max(1, ceil(count / columns))
        cell_width = self.width // columns
        image_height = max(140, round(cell_width * 9 / 16))
        cell_height = image_height + 83
        target_status = status.get("targets", {})
        found = target_status.get("last_found")
        header_height = 120 if self.notice or self.reset_confirmation or found else 92
        canvas = np.full((header_height + rows * cell_height + 46, self.width, 3), (24, 25, 29), np.uint8)
        self.buttons = {}
        title = "Opravdu odstranit vse?" if self.reset_confirmation else "KAMERY EDGE"
        _text(canvas, title, 14, 25, scale=0.65,
              max_width=self.width - 340)
        if self.reset_confirmation:
            self._button(canvas, "cancel", "Zrusit", self.width - 290, 105)
            self._button(canvas, "confirm", "Potvrdit smazani", self.width - 175, 161, danger=True)
        elif self.reset_busy:
            _text(canvas, "MAZU DATA...", self.width - 169, 32, color=(90, 175, 255), max_width=155)
        elif self.target_loading:
            _text(canvas, "NACITAM CIL...", self.width - 169, 32, color=(90, 175, 255), max_width=155)
        else:
            self._button(canvas, "target", "Pridat cil (foto)", self.width - 340, 155)
            self._button(canvas, "reset", "Odstranit vse", self.width - 175, 161, danger=True)
        _text(canvas, f"Nastavene: {status['configured_count']}   Funguji: {status['online_count']}"
              f"   Celkem: {len(status['cameras'])} | Strana {self.page + 1}/{self.page_count}"
              f" | Cile: {target_status.get('count', 0)}", 14, 49,
              max_width=self.width - 28)
        rtsp = any(camera["type"] == "rtsp" for camera in status["cameras"])
        connections = "USB / lokalni webkamera | RTSP / sit: " + ("nastaveno" if rtsp else "nenastaveno")
        if status["discovering"]:
            connections += " | Hledam webkamery..."
        elif status.get("discovery_error"):
            connections += " | " + status["discovery_error"]
        elif status.get("ignored_virtual_count"):
            connections += f" | Virtualni vynechany: {status['ignored_virtual_count']}"
        if status.get("body", {}).get("error"):
            connections += " | Postava nedostupna (viz terminal)"
        limited = status.get("vision", {}).get("tracking_limited_count", 0)
        if limited:
            connections += f" | Vision pomala pro tracking: {limited} (viz terminal)"
        late = status.get("vision", {}).get("recognition", {}).get("late_count", 0)
        if late:
            connections += f" | Zpozdene rozpoznavani: {late}"
        _text(canvas, connections, 14, 73, color=(165, 170, 180), max_width=self.width - 28)
        if self.reset_confirmation or self.notice or found:
            notice = ("Trvale smazat osoby, cile, fotografie, historii a neodeslane udalosti?"
                      if self.reset_confirmation else self.notice)
            if found and not self.reset_confirmation and not self.reset_busy and not self.target_loading:
                notice = f"CIL NALEZEN: {found['name']} | kamera: {found['camera_id']}"
            _text(canvas, notice, 14, 101, max_width=self.width - 28,
                  color=(100, 210, 100) if (self.notice_ok or found) and not self.reset_confirmation else (90, 175, 255))
        for index, camera in enumerate(cameras):
            x, y = (index % columns) * cell_width, header_height + (index // columns) * cell_height
            color = COLORS[camera["status"]]
            cv2.rectangle(canvas, (x + 3, y + 3), (x + cell_width - 4, y + cell_height - 4), color, 1)
            label = "nastavena" if camera["configured"] else "automaticky nalezena"
            _text(canvas, f"{camera['name']} | {camera['type'].upper()} | {label}", x + 12, y + 23,
                  max_width=cell_width - 24)
            _text(canvas, STATUS_LABELS[camera["status"]] + " | " + camera["connection"],
                  x + 12, y + 46, color=color, max_width=cell_width - 24)
            vision = status.get("vision", {}).get("cameras", {}).get(camera["id"], {})
            message = (f"Vision: {vision['error']}; opakuji za {vision.get('retry_in_seconds', 0):.0f} s"
                       if vision.get("error") else camera["message"])
            _text(canvas, message, x + 12, y + 68, max_width=cell_width - 24,
                  color=FACE_COLORS["unknown"] if vision.get("error") else (225, 225, 225))
            if camera["available"] and camera["id"] in previews:
                frame, labels, bodies = previews[camera["id"]]
                height, width = frame.shape[:2]
                scale = min((cell_width - 20) / width, (image_height - 10) / height)
                resized = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))))
                h, w = resized.shape[:2]
                left = x + (cell_width - w) // 2
                top = y + 78 + (image_height - h) // 2
                for (bx, by, bw, bh), text, state in _head_annotations(labels, bodies):
                    color = FACE_COLORS.get(state, FACE_COLORS["unknown"])
                    bx, by, bw, bh = [round(value * scale) for value in (bx, by, bw, bh)]
                    if state != "tentative" or blink_on:
                        cv2.rectangle(resized, (bx, by), (bx + bw, by + bh), color, 2)
                    _text(resized, text, max(0, bx), max(18, by - 6), color=color,
                          max_width=max(0, w - max(0, bx)))
                canvas[top:top + h, left:left + w] = resized
            else:
                _text(canvas, "Cekam na obraz..." if camera["status"] == "checking" else "Bez aktualniho obrazu",
                      x + 15, y + 90 + image_height // 2, color=color, max_width=cell_width - 30)
        if not count:
            _text(canvas, "Zatim zadna kamera. Pripoj webkameru nebo nastav RTSP.", 20, header_height + 63,
                  max_width=self.width - 40)
        footer = ("N / P: dalsi / predchozi strana | " if self.page_count > 1 else "")
        _text(canvas, "Cil odezvy po priprave: znama 1-5 s | nova 3-10 s | nejista = overovani",
              14, canvas.shape[0] - 27, color=(165, 170, 180), scale=0.43, max_width=self.width - 28)
        _text(canvas, footer + "Q / Esc: konec | Odpojene kamery se znovu overuji automaticky.",
              14, canvas.shape[0] - 8, color=(165, 170, 180), max_width=self.width - 28)
        cv2.imshow(WINDOW, canvas)

    def should_close(self):
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("n"), ord("N")):
            self.page = (self.page + 1) % self.page_count
        elif key in (ord("p"), ord("P")):
            self.page = (self.page - 1) % self.page_count
        return key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1

    def close(self):
        try:
            cv2.destroyWindow(WINDOW)
        except cv2.error as error:
            # Ve Windows už může být okno odstraněné zavřením přes křížek.
            if error.code != cv2.Error.StsNullPtr:
                raise
