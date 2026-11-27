# DOČASNÉ SLEDOVÁNÍ OBLIČEJŮ MEZI SNÍMKY.
# Track propojuje rámečky podle polohy; person_id připojí až rozpoznávací pipeline.
# Tracky jsou jen v paměti. Křížení a zakrytí osob mohou tento jednoduchý postup zmást.

"""Jednoduchý prostorový tracker. Track ID a důkazy identity existují pouze v paměti."""

from dataclasses import dataclass, field

import cv2
import numpy as np

from .body import shoulder_geometry


# IoU je plocha překryvu dělená plochou sjednocení rámečků.
# 0 znamená žádný překryv, 1 totožné rámečky; nejde o podobnost tváří.
def intersection_over_union(first, second):
    """Dva boxy (x, y, šířka, výška) → prostorový překryv 0 až 1."""
    x, y = max(first[0], second[0]), max(first[1], second[1])  # Levý horní roh průniku.
    right = min(first[0] + first[2], second[0] + second[2])  # Pravá hrana průniku.
    bottom = min(first[1] + first[3], second[1] + second[3])  # Dolní hrana průniku.
    intersection = max(0, right - x) * max(0, bottom - y)  # Plocha společné části, px².
    union = first[2] * first[3] + second[2] * second[3] - intersection  # Plocha sjednocení.
    return intersection / union if union > 0 else 0.0


# Stav sledovaného obličeje. dataclass vytvoří jeho datovou třídu.
@dataclass
class Track:
    # ID sledování v tomto běhu aplikace; po restartu se začíná znovu.
    track_id: int
    # Poslední rámeček: (x, y, šířka, výška).
    box: tuple
    last_seen: float  # Monotonic čas poslední přiřazené detekce; není to UTC datum.
    # Uložená osoba, nebo None, dokud rozpoznávání nepotvrdí identitu.
    person_id: str | None = None
    # Nejbližší povolené časy výpočtů brání jejich opakování při každém snímku.
    next_recognition: float = 0.0
    next_quality: float = 0.0
    # Jediný nejlepší záběr: (pozorování, UTC čas, monotonic čas, levná váha kvality).
    best_frame: tuple | None = None
    frame_window_started: float | None = None
    # Dočasné embeddingy pro založení nové osoby.
    # default_factory=list vytvoří každému tracku vlastní seznam.
    evidence: list = field(default_factory=list)
    evidence_started: float | None = None
    evidence_anchor: bool = False  # Čitelný frontální pohled nebo pohled shora.
    enrollment_last_seen: float | None = None
    enrollment_moderate: bool = False
    enrollment_sample: tuple | None = None  # Nejlepší skutečný výřez a jeho UTC čas.
    identity_note: str | None = None  # Důvod čekání; nevyjadřuje jistotu identity.
    # Kandidát existující osoby a počet jasných shod se stejným kandidátem.
    match_person: str | None = None
    match_votes: int = 0
    # (monotonic čas, jasně přijaté person_id nebo None, váha kvality); bez fotografií.
    match_history: list = field(default_factory=list)
    identity_confirmed_at: float | None = None
    identity_locked: bool = False  # Totožnost přidržuje souvislý jednoznačný track.
    identity_body_track_id: int | None = None  # Tělesný track, od kterého se vazba převzala.
    face_verified: bool = False  # Skutečná obličejová shoda v právě zpracovaném snímku.
    # První chybějící detekce; timeout vychází z last_seen, nikoli z času zjištění výpadku.
    missed_since: float | None = None
    occluded: bool = False  # Krátká paměť identity při překrytí jinou detekcí.
    # Příznak nejistého výsledku pro popisek v náhledu.
    ambiguous_identity: bool = False
    needs_revalidation: bool = False  # Geometrická návaznost po výpadku není nová biometrická shoda.
    velocity: tuple = (0.0, 0.0)  # Vyhlazený posun středu v pixelech/s, pouze pro přiřazování.
    body_track_id: int | None = None
    enrollment_not_before: float = 0.0
    # Historie známé tváře / známého těla blokuje duplicitní automatické založení.
    previous_person_id: str | None = None
    shoulder_width_ratio: float | None = None  # Jen doplňková geometrie tělesného tracku.
    head_box: tuple | None = None  # Hlava jako stabilnější kotva při změně tělesného boxu.
    head_velocity: tuple = (0.0, 0.0)
    recognition_version: int = 0  # Zneplatní staré výřezy po přerušení návaznosti.
    recognition_requested_at: float | None = None
    created_at: float | None = None
    target_generation: tuple | None = None
    target_result: dict | None = None
    target_history: list = field(default_factory=list)
    next_target_check: float = 0.0

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = self.last_seen


# Spravuje dočasné tracky a propojuje je s aktuálními detekcemi.
class FaceTracker:
    # ==================== STAV A JEDEN KROK TRACKINGU ====================
    # Začne s prázdným slovníkem tracků a číslem pro první track.
    def __init__(self, settings):
        self.settings = settings  # Settings: práh IoU, odstup kandidátů a timeout.
        self.tracks = {}  # track_id → Track; pouze stav aktuálního běhu v paměti.
        self.recent_known = {}  # person_id → (box, poslední čas, body_track_id), bez snímků.
        self.next_id = 1  # Nejbližší volné dočasné ID, po restartu se začíná od 1.
        self.body_matches = set()
        self.ambiguous_tracks = set()
        self.frame_shape = None

    # Vrátí dvojice (track, pozorování). now slouží intervalům, ne jako uložené datum.
    def update(self, observations, now, frame_shape=None):
        """Seznam FaceObservation + monotonic čas → seznam dvojic (Track, FaceObservation)."""
        self.frame_shape = frame_shape
        self._expire_missing(now)
        # scores[(track_id, index detekce)] = prostorový překryv starého a nového boxu.
        predicted = {key: self._predicted_box(track, now) for key, track in self.tracks.items()}
        motion = {(key, index): self._motion_similarity(track, observation, now)
                  for key, track in self.tracks.items() for index, observation in enumerate(observations)}
        scores = {(key, index): max(intersection_over_union(track.box, observation.box),
                                   intersection_over_union(predicted[key], observation.box))
                  for key, track in self.tracks.items() for index, observation in enumerate(observations)
                  if motion[key, index] is not None}
        shapes = [shoulder_geometry(getattr(observation, "points", {}), observation.box)
                  .get("shoulder_width_ratio") for observation in observations]
        for (key, index), score in scores.items():
            head = self._head_box(observations[index])
            if self.tracks[key].head_box is not None and head is not None:
                head_iou = max(intersection_over_union(self.tracks[key].head_box, head),
                               intersection_over_union(self._predicted_box(self.tracks[key], now, head=True), head))
                score = 0.6 * head_iou + 0.4 * score
                scores[key, index] = score
            previous, current = self.tracks[key].shoulder_width_ratio, shapes[index]
            if previous is not None and current is not None:
                # Mírná podpůrná penalizace; ramena nikdy nevytvoří shodu bez geometrie.
                scores[key, index] = max(0, score - 0.05 * min(abs(np.log(current / previous)), 1))
        possible = {(key, index): score for (key, index), score in scores.items()
                    if score >= self.settings.track_iou}  # Jen dvojice s dostatečným překryvem.
        # Rychlý pohyb může překryv ztratit; omezená návaznost podle středu a velikosti
        # nepřidělí nové ID; zachová jen již potvrzenou souvislou vazbu.
        self.motion_matches = set()
        for key, track in self.tracks.items():
            recovery = max(0.5, self.recovery_window(track))
            if not 0 < now - track.last_seen <= recovery + 1e-6:
                continue
            for index, observation in enumerate(observations):
                if (key, index) in possible:
                    continue
                similarity = motion[key, index]
                if similarity is not None:
                    pair = key, index
                    possible[pair] = self.settings.track_iou + 0.1 * similarity
                    self.motion_matches.add(pair)
        self.body_matches = set()
        # Tělo pomůže jen při jediné shodě a bez konkurenčního geometrického přiřazení.
        for key, track in self.tracks.items():
            if (track.body_track_id is None or any(pair[0] == key for pair in possible)
                    or sum(other.body_track_id == track.body_track_id for other in self.tracks.values()) != 1):
                continue
            matches = [index for index, observation in enumerate(observations)
                       if getattr(observation, "body_track_id", None) == track.body_track_id
                       and motion[key, index] is not None
                       and not any(pair[1] == index for pair in possible)]
            if len(matches) == 1:
                pair = key, matches[0]
                possible[pair] = self.settings.track_iou
                self.body_matches.add(pair)
        blocked_observations = self._discard_ambiguous(possible, len(observations))
        assigned = self._assign_existing(possible, blocked_observations, observations, now)
        result = [(track, observations[index]) for index, track in assigned.items()]
        assigned_tracks = {track.track_id for track in assigned.values()}  # Použitá stará ID.
        assigned_observations = set(assigned)  # Použité indexy detekcí.
        self._mark_missing(assigned_tracks, now, observations)
        visible_known = {track.person_id for track in assigned.values()
                         if track.person_id is not None and track.identity_locked and not track.needs_revalidation}
        # Nepřiřazené detekce dostanou nové tracky; tím ještě nevznikají profily osob.
        for index, observation in enumerate(observations):
            if index in assigned_observations or index in blocked_observations:
                continue
            track = Track(self.next_id, observation.box, now)
            track.body_track_id = getattr(observation, "body_track_id", None)
            track.shoulder_width_ratio = shapes[index]
            track.head_box = self._head_box(observation)
            # Nový blízký track po výpadku známé tváře nemusí být nový člověk.
            x, y, width, height = observation.box
            if any(previous.person_id is not None and previous.missed_since is not None
                   and abs(x + width / 2 - previous.box[0] - previous.box[2] / 2) < max(width, previous.box[2]) * 2
                   and abs(y + height / 2 - previous.box[1] - previous.box[3] / 2) < max(height, previous.box[3]) * 2
                   for previous in self.tracks.values()):
                track.enrollment_not_before = now + self.settings.track_timeout
            for previous_person, (previous_box, seen_at, body_id) in self.recent_known.items():
                # Rezerva patří ztracené osobě, nikoli jejímu současně viditelnému sousedovi.
                if previous_person in visible_known:
                    continue
                if (body_id is not None and track.body_track_id is not None
                        and body_id != track.body_track_id):
                    continue
                px, py, pw, ph = previous_box
                if (abs(x + width / 2 - px - pw / 2) < max(width, pw) * 2
                        and abs(y + height / 2 - py - ph / 2) < max(height, ph) * 2):
                    # Jen odklad založení; polohou nepřiřazujeme známou identitu.
                    track.enrollment_not_before = max(track.enrollment_not_before,
                                                      seen_at + self.settings.reacquisition_grace)
            self.next_id += 1
            self.tracks[track.track_id] = track
            result.append((track, observation))
        return result

    # ==================== ZÁNIK A NEJEDNOZNAČNÉ PŘEKRYVY ====================

    def _expire_missing(self, now) -> None:
        """Odstraní tracky po timeoutu od posledního skutečného pozorování."""
        for track in self.tracks.values():
            if track.missed_since is not None and now - track.last_seen > self.recovery_window(track):
                track.identity_locked = False
                track.identity_body_track_id = None
                track.needs_revalidation = track.person_id is not None
                track.target_result = None
            if track.person_id is not None:
                self.recent_known[track.person_id] = track.box, track.last_seen, track.body_track_id
        recent = sorted(self.recent_known.items(), key=lambda item: item[1][1])
        self.recent_known = {person_id: value for person_id, value in recent[-32:]
                             if 0 <= now - value[1] < self.settings.reacquisition_grace}
        self.tracks = {key: track for key, track in self.tracks.items()
                       if 0 <= now - track.last_seen < max(self.settings.track_timeout, self.recovery_window(track))}

    def recovery_window(self, track):
        return self.settings.occlusion_grace if track.occluded else self.settings.track_recovery_window

    @staticmethod
    def _head_box(observation):
        return getattr(observation, "face_box", observation.box)

    def _predicted_box(self, track, now, head=False):
        """Krátká omezená predikce, nikoli obnovení identity po dlouhém výpadku."""
        x, y, width, height = track.head_box if head else track.box
        velocity = track.head_velocity if head else track.velocity
        horizon = min(max(0.0, now - track.last_seen), 0.5)
        dx = float(np.clip(velocity[0] * horizon, -width * 2, width * 2))
        dy = float(np.clip(velocity[1] * horizon, -height * 2, height * 2))
        return x + dx, y + dy, width, height

    def _motion_similarity(self, track, observation, now):
        """Omezí skok středu a měřítka pro všechny cesty přiřazení; nejde o rychlost v m/s."""
        head = self._head_box(observation)
        use_head = head is not None and track.head_box is not None
        old = track.head_box if use_head else track.box
        new = head if use_head else observation.box
        if not np.isfinite((*old, *new)).all() or min(*old[2:], *new[2:]) <= 0:
            return None
        if not (0.5 <= new[2] / old[2] <= 2 and 0.5 <= new[3] / old[3] <= 2):
            return None
        extent = np.maximum(old[2:], new[2:])
        center = np.asarray(new[:2]) + np.asarray(new[2:]) / 2
        previous = np.asarray(old[:2]) + np.asarray(old[2:]) / 2
        expected = self._predicted_box(track, now, head=use_head)
        predicted = np.asarray(expected[:2]) + np.asarray(expected[2:]) / 2
        dt = min(max(0.0, now - track.last_seen), self.settings.track_timeout)
        limit = 0.75 + 2 * dt
        displacement = float(np.linalg.norm((center - previous) / extent))
        # Proměnlivé FPS a změna velikosti boxu mohou zkreslit rychlost.
        # Blízká skutečná poloha proto smí napravit chybnou predikci, nikdy vzdálený skok.
        distance = min(float(np.linalg.norm((center - predicted) / extent)), displacement)
        if distance > limit or displacement > 1 + 4 * dt:
            return None
        return max(0.0, 1 - distance / limit)

    def _leaving_frame(self, track):
        if self.frame_shape is None:
            return False
        x, y, width, height = track.head_box or track.box
        vx, vy = track.head_velocity if track.head_box is not None else track.velocity
        h, w = self.frame_shape[:2]
        sx, sy = max(5, width * 0.5), max(5, height * 0.5)
        return ((x <= 4 and vx < -sx) or (x + width >= w - 4 and vx > sx)
                or (y <= 4 and vy < -sy) or (y + height >= h - 4 and vy > sy))

    def _discard_ambiguous(self, possible, observation_count) -> set:
        """Zablokuje nejasné vazby; tracky ponechá do timeoutu pro další pozorování."""
        ambiguous_tracks = set()  # Track ID bez jednoznačného prostorového pokračování.
        blocked_observations = set()  # Indexy detekcí sdílené nejasnými kandidáty.
        # Nejasnost první možnosti: jeden starý track odpovídá více novým rámečkům.
        for key in self.tracks:
            ranked = sorted((score, index) for (track_id, index), score in possible.items() if track_id == key)
            # ranked: (IoU, index detekce), vzestupně; poslední dvě položky jsou nejlepší.
            if len(ranked) > 1 and ranked[-1][0] - ranked[-2][0] < self.settings.track_margin:
                ambiguous_tracks.add(key)
                blocked_observations.update(index for _, index in ranked)
        # Nejasnost opačné možnosti: jedna detekce pasuje k více starým trackům.
        for index in range(observation_count):
            ranked = sorted((score, key) for (key, obs_index), score in possible.items() if obs_index == index)
            if len(ranked) > 1 and ranked[-1][0] - ranked[-2][0] < self.settings.track_margin:
                blocked_observations.add(index)
                ambiguous_tracks.update(key for _, key in ranked)
        # Jediný nejasný snímek nemá zničit historii; nesmí ale potvrdit přiřazení.
        for pair in list(possible):
            if pair[0] in ambiguous_tracks:
                del possible[pair]
        self.ambiguous_tracks = ambiguous_tracks
        return blocked_observations

    # ==================== JEDNOZNAČNÁ PŘIŘAZENÍ A ZTRÁTA DETEKCE ====================

    def _assign_existing(self, possible, blocked_observations, observations, now) -> dict:
        """Vrátí mapu index detekce → Track a aktualizuje box/čas použitých tracků."""
        assigned_tracks = set()  # Již použitá track ID v tomto kroku.
        assigned_observations = set()  # Již použité indexy aktuálních detekcí.
        result = {}  # Index detekce → přiřazený Track, v pořadí nejlepšího IoU.
        # Jednoznačné dvojice přiřazujeme od nejlepšího překryvu.
        # Každý track i detekci smíme přiřadit nejvýše jednou.
        # DŮLEŽITÁ SMYČKA: nejlepší IoU první, každé ID a detekce nejvýše jednou.
        for (key, index), score in sorted(possible.items(), key=lambda pair: pair[1], reverse=True):
            # key = track_id; index = pozice detekce; score = jejich IoU.
            if (key not in self.tracks or key in assigned_tracks or index in assigned_observations
                    or index in blocked_observations):
                continue
            track = self.tracks[key]
            body_only = (key, index) in self.body_matches
            motion_only = (key, index) in self.motion_matches
            body_track_id = getattr(observations[index], "body_track_id", None)
            body_changed = (body_track_id is not None and track.body_track_id is not None
                            and body_track_id != track.body_track_id)
            continuous = track.identity_locked and not body_only
            if track.missed_since is not None or body_only or body_changed or motion_only:
                track.best_frame = None
            if body_changed:
                track.identity_body_track_id = None
            if track.missed_since is not None or body_only:
                if not continuous:
                    track.identity_locked = False
                if not continuous:
                    track.identity_body_track_id = None
                if body_only:
                    track.target_result = None
                track.frame_window_started = None
            if track.missed_since is not None or body_only:
                track.match_history.clear()
                track.match_person, track.match_votes = None, 0
                track.evidence.clear()
                track.evidence_started, track.enrollment_sample = None, None
                track.evidence_anchor = False
                track.enrollment_last_seen, track.enrollment_moderate = None, False
            if track.person_id is not None and not track.identity_locked:
                track.needs_revalidation = True
                track.identity_note = "overuji identitu po vypadku"
            elapsed = now - track.last_seen
            head = self._head_box(observations[index])
            if elapsed > 0 and head is not None and track.head_box is not None:
                previous = np.asarray(track.head_box[:2]) + np.asarray(track.head_box[2:]) / 2
                current = np.asarray(head[:2]) + np.asarray(head[2:]) / 2
                track.head_velocity = tuple((np.asarray(track.head_velocity) + (current - previous) / elapsed) / 2)
            else:
                track.head_velocity = (0.0, 0.0)
            track.head_box = head
            old_x, old_y, old_width, old_height = track.box
            x, y, width, height = observations[index].box
            if elapsed > 0 and not body_only:
                vx = (x + width / 2 - old_x - old_width / 2) / elapsed
                vy = (y + height / 2 - old_y - old_height / 2) / elapsed
                track.velocity = ((track.velocity[0] + vx) / 2, (track.velocity[1] + vy) / 2)
            else:
                track.velocity = (0.0, 0.0)
            if body_track_id is not None:
                track.body_track_id = body_track_id
            shape = shoulder_geometry(getattr(observations[index], "points", {}), observations[index].box)
            if "shoulder_width_ratio" in shape:
                track.shoulder_width_ratio = shape["shoulder_width_ratio"]
            track.box, track.last_seen, track.missed_since = observations[index].box, now, None
            track.occluded = False
            assigned_tracks.add(key)
            assigned_observations.add(index)
            result[index] = track
        return result

    def _mark_missing(self, assigned_tracks, now, observations=()) -> None:
        """Označí výpadek nepřiřazených tracků a smaže rozpracované důkazy."""
        for key, track in self.tracks.items():
            if key not in assigned_tracks:
                if track.missed_since is None and track.identity_locked:
                    # Překrytí pouze dovolí delší čekání. Nikdy nepotvrdí cizí detekci.
                    x, y, w, h = track.box
                    track.occluded = any(
                        max(0, min(x + w, o.box[0] + o.box[2]) - max(x, o.box[0]))
                        * max(0, min(y + h, o.box[1] + o.box[3]) - max(y, o.box[1]))
                        >= 0.25 * w * h for o in observations)
                # Chybějící detekce vymaže rozpracované důkazy identity.
                if track.missed_since is None:
                    track.recognition_version += 1
                    track.missed_since = now
                if (key in self.ambiguous_tracks or self._leaving_frame(track)
                        or now - track.last_seen > self.recovery_window(track)):
                    track.identity_locked = False
                    track.identity_body_track_id = None
                    track.target_result = None
                track.best_frame, track.frame_window_started = None, None
                # Oddělené série nespolehlivých pozorování nesmějí spojit hlasy identity.
                track.evidence.clear()
                track.evidence_started = None
                track.evidence_anchor = False
                track.enrollment_last_seen, track.enrollment_moderate = None, False
                track.enrollment_sample = None
                track.match_votes = 0
                track.match_person = None
                track.match_history.clear()
                if track.person_id is not None and not track.identity_locked:
                    track.needs_revalidation = True
                    track.identity_note = "overuji identitu po vypadku"


class PreviewTracker:
    """Posouvá pouze kreslené rámečky mezi detekcemi; nikdy nemění tracky ani profily.

    Nejvýše 20 bodů na obličej, šířka 480 px a kontrola toku tam i zpět.
    Výchozí body pocházejí ze snímku detektoru, nikoli z pozdějšího živého obrazu.
    """

    def __init__(self, settings):
        self.width = settings.preview_tracking_width
        self.max_age = settings.preview_max_age
        self.detected_at = None
        self.frame = None
        self.gray = None
        self.points = None
        self.owners = None
        self.boxes = {}

    def _gray(self, frame):
        height, width = frame.shape[:2]
        small_width = min(width, self.width)
        small = cv2.resize(frame, (small_width, max(1, round(height * small_width / width))))
        return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    def _seed(self, frame, labels):
        self.gray = self._gray(frame)
        self.boxes = {}
        points, owners = [], []
        scale_x = self.gray.shape[1] / frame.shape[1]
        scale_y = self.gray.shape[0] / frame.shape[0]
        for index, annotation in enumerate(labels):
            (x, y, w, h), payload = annotation[0], annotation[1:]
            box = np.array([x * scale_x, y * scale_y, w * scale_x, h * scale_y])
            left, top = max(0, int(box[0])), max(0, int(box[1]))
            right = min(self.gray.shape[1], int(box[0] + box[2]))
            bottom = min(self.gray.shape[0], int(box[1] + box[3]))
            # Textura středu tváře má přednost před stojícím pozadím u hran boxu.
            inset_x, inset_y = int((right - left) * 0.1), int((bottom - top) * 0.1)
            left, right, top, bottom = left + inset_x, right - inset_x, top + inset_y, bottom - inset_y
            if right - left < 4 or bottom - top < 4:
                continue
            corners = cv2.goodFeaturesToTrack(self.gray[top:bottom, left:right],
                                              maxCorners=20, qualityLevel=0.03, minDistance=4)
            self.boxes[index] = (box, payload)
            if corners is not None and len(corners) >= 4:
                points.append(corners + np.array([left, top], dtype=np.float32))
                owners.extend([index] * len(corners))
        self.points = np.concatenate(points).astype(np.float32) if points else None
        self.owners = np.asarray(owners, dtype=int)

    def _move(self, current):
        if self.points is None or self.gray.shape != current.shape:
            self.boxes = {}
            return
        options = dict(winSize=(21, 21), maxLevel=3,
                       criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
        moved, forward, _ = cv2.calcOpticalFlowPyrLK(self.gray, current, self.points, None, **options)
        if moved is None or forward is None:
            self.boxes, self.points = {}, None
            return
        usable_forward = (forward[:, 0] == 1) & np.isfinite(moved[:, 0]).all(axis=1)
        # Neúspěšné body nemusejí mít platné souřadnice pro zpětné volání OpenCV.
        moved[~usable_forward] = self.points[~usable_forward]
        returned, backward, _ = cv2.calcOpticalFlowPyrLK(current, self.gray, moved, None, **options)
        if returned is None or backward is None:
            self.boxes, self.points = {}, None
            return
        original, destination = self.points[:, 0], moved[:, 0]
        valid = (usable_forward & (backward[:, 0] == 1)
                 & np.isfinite(destination).all(axis=1)
                 & (np.linalg.norm(returned[:, 0] - original, axis=1) <= 1.5)
                 & (destination[:, 0] >= 0) & (destination[:, 0] < current.shape[1])
                 & (destination[:, 1] >= 0) & (destination[:, 1] < current.shape[0]))
        keep = np.zeros(len(valid), dtype=bool)
        for index in list(self.boxes):
            selected = valid & (self.owners == index)
            if selected.sum() < 4:
                del self.boxes[index]
                continue
            # Podobnostní transformace sleduje i přiblížení a natočení tváře.
            matrix, inliers = cv2.estimateAffinePartial2D(
                original[selected], destination[selected], method=cv2.RANSAC,
                ransacReprojThreshold=2.0, maxIters=100, confidence=0.99)
            if (matrix is None or inliers is None or not np.isfinite(matrix).all()
                    or inliers.sum() < max(4, selected.sum() * 0.6)
                    or not 0.6 <= np.hypot(matrix[0, 0], matrix[1, 0]) <= 1.67):
                del self.boxes[index]
                continue
            selected[np.flatnonzero(selected)] = inliers[:, 0].astype(bool)
            box, label = self.boxes[index]
            center = matrix[:, :2] @ (box[:2] + box[2:] / 2) + matrix[:, 2]
            size = box[2:] * np.hypot(matrix[0, 0], matrix[1, 0])
            box = np.concatenate((center - size / 2, size))
            self.boxes[index] = (box, label)
            keep |= selected
        self.points, self.owners = moved[keep], self.owners[keep]
        if not len(self.points):
            self.points = None

    def update(self, frame, labels, published_at, source_frame, timestamp, gray=None):
        """Vrátí aktuální GUI rámečky v souřadnicích originálu, nebo prázdný seznam."""
        if not labels or source_frame is None or not 0 <= timestamp - published_at <= self.max_age:
            self.boxes, self.gray, self.points = {}, None, None
            self.detected_at = None
            self.frame = None
            return []
        # GUI může stejný kamerový snímek vykreslit opakovaně; tok počítáme jen jednou.
        current = self.gray if frame is self.frame else gray if gray is not None else self._gray(frame)
        if published_at != self.detected_at:
            self._seed(source_frame, labels)
            self.detected_at = published_at
            same_frame = frame is source_frame
        else:
            same_frame = frame is self.frame
            # Dokončený matching aktualizuje text, ale nevrací rámeček do staré polohy.
            for index, annotation in enumerate(labels):
                if index in self.boxes:
                    self.boxes[index] = (self.boxes[index][0], annotation[1:])
        if not same_frame:
            self._move(current)
        self.gray = current
        self.frame = frame
        scale_x, scale_y = frame.shape[1] / current.shape[1], frame.shape[0] / current.shape[0]
        return [(tuple(box * [scale_x, scale_y, scale_x, scale_y]), *payload)
                for box, payload in self.boxes.values()]

    def update_points(self, frame, bodies, published_at, source_frame, timestamp, gray=None):
        """Posune tři kreslené body lokálními texturami; výsledky modelu ani identitu nemění."""
        radius = 18 * frame.shape[1] / min(frame.shape[1], self.width)
        labels = [((x - radius, y - radius, 2 * radius, 2 * radius), (index, name))
                  for index, body in enumerate(bodies)
                  for name, (x, y) in body["points"].items()
                  if name in ("left_shoulder", "right_shoulder", "neck_estimate")]
        moved = self.update(frame, labels, published_at, source_frame, timestamp, gray=gray)
        if source_frame is None or not 0 <= timestamp - published_at <= self.max_age:
            return []
        result = [{**body, "points": {}} for body in bodies]
        for (x, y, width, height), (index, name) in moved:
            result[index]["points"][name] = [x + width / 2, y + height / 2]
        for original, body in zip(bodies, result):
            shifts = [np.asarray(point) - original["points"][name] for name, point in body["points"].items()]
            if shifts:
                dx, dy = np.median(shifts, axis=0)
                x, y, width, height = body["box"]
                body["box"] = (x + dx, y + dy, width, height)
                if body.get("head_box") is not None:
                    x, y, width, height = body["head_box"]
                    body["head_box"] = (x + dx, y + dy, width, height)
        return [body for body in result if body["points"] or body.get("identity_held")]
