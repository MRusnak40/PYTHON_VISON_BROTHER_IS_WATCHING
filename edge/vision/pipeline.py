# POSTUP ROZPOZNÁVÁNÍ JEDNOHO SNÍMKU.
# Spojuje detektor, tracker a úložiště osob, ale sama nečte kameru.
# Neznámému tracku potvrzuje identitu; známému vybírá vhodné další vzorky.

"""Život identity: detekce → tracking → potvrzení osoby → zlepšování vzorků."""

from dataclasses import replace
from time import perf_counter
from typing import NamedTuple
from uuid import uuid4

from .profiles import cosine_distance
from .body import shoulder_geometry
from .quality import evaluate_face, quality_description, recognition_weight
from .tracking import FaceTracker, intersection_over_union
from .body_samples import full_body_sample
from .quality import estimate_view
from .targets import TargetMatcher


_COMPUTE_EMBEDDING = object()


class PipelineResult(NamedTuple):
    """Jediný výsledek snímku; lze číst .labels/.events i rozbalit jako původní dvojici."""

    labels: list  # [(box, text, state)], state: unknown / tentative / confirmed.
    events: list  # Slovníky změn identity/vzorků: status, person_id, track_id, případně distance.


# Řídí pořadí kroků a počítá statistiky jejich náročnosti.
class VisionPipeline:
    # ==================== STAV A MĚŘENÍ ====================
    # Převezme modely, úložiště a nastavení; vytvoří dočasný tracker.
    def __init__(self, processor, store, settings, observations=None, targets=None):
        self.processor = processor  # FaceProcessor: detekce, kvalita a embeddingy.
        self.store = store  # ProfileStore: galerie a zápis vybraných vzorků.
        self.settings = settings  # Settings: intervaly a prahy rozhodování.
        self.tracker = FaceTracker(settings)  # Tracky aktuálního běhu, nikoli trvalé osoby.
        # Stejné geometrické IoU přiřazování, samostatný stav pro celé postavy.
        self.person_tracker = FaceTracker(settings)
        self.people = []
        self.assigned_people = []
        self.people_at = 0.0
        self.next_body = 0.0
        self.next_face_scan = 0.0
        self.roi_cursor = 0
        self.camera_id = "default"
        self.observations = observations
        self.observation_owner = uuid4().hex
        self.presence = {}
        self.last_input = None
        self.next_body_sample = {}
        self.recognizer = None  # Sdílený fond z LiveWorker; samostatné API zůstává synchronní.
        self.targets = targets
        self.target_matcher = TargetMatcher(targets, settings)
        self.secondary = None
        self.body_frame = None
        self.people_now = None
        self.people_changed = False
        self.body_faces = ()
        self.vision_enabled = settings.vision_enabled
        self.face_recognition_enabled = settings.face_recognition_enabled
        # Worker sem připojí publikování poloh ještě před drahými embeddingy.
        self.publish_labels = None
        self.publish_bodies = None
        # Kumulativní počítadla; *_seconds jsou doby výpočtu, ostatní počty volání.
        self.stats = {"frames": 0, "embeddings": 0, "matches": 0,
                      "embedding_seconds": 0.0, "detection_seconds": 0.0,
                      "frame_selections": 0, "selected_previous_frames": 0}

    # Spočítá embedding a změří délku volání; finally zaznamená pokus i při chybě.
    def _embed(self, observation, prepared=_COMPUTE_EMBEDDING):
        """Vrátí FaceCandidate nebo None; současně započítá dobu výpočtu embeddingu."""
        if prepared is not _COMPUTE_EMBEDDING:
            return prepared
        started = perf_counter()  # Přesné stopky tohoto jediného volání.
        try:
            return self.processor.embed(observation)
        finally:
            self.stats["embeddings"] += 1
            self.stats["embedding_seconds"] += perf_counter() - started

    # ==================== NEZNÁMÝ TRACK: POTVRZENÍ IDENTITY ====================
    def _select_frame(self, track, observation, now, timestamp):
        """Jeden nejlepší záběr v krátkém okně; žádné skládání ani fronta embeddingů."""
        window = self.settings.frame_selection_window
        # Konec okna se zjistí až při dalším zpracovaném snímku, s omezenou rezervou.
        # Nulová plánovací pauza nesmí zrušit rezervu pro dokončení výběru záběru.
        grace = min(self.settings.process_interval or self.settings.recognition_interval, 0.25)
        max_age = window + grace if window else 0
        if (track.best_frame is not None
                and not 0 <= timestamp - track.best_frame[2] <= max_age):
            track.best_frame = None
        quality = evaluate_face(observation.crop, observation.confidence, observation.keypoints)
        usable = quality["usable"] and quality["score"] >= self.settings.recognition_quality
        if usable:
            rank = recognition_weight(quality)
            if track.frame_window_started is None:
                track.frame_window_started = timestamp
            if track.best_frame is None or rank >= track.best_frame[3]:
                # Kontext je pohled do celého snímku. Kopie drží pouze příslušný výřez.
                saved = replace(observation, context_crop=(observation.context_crop.copy()
                                if observation.context_crop is not None else None))
                track.best_frame = saved, now, timestamp, rank
        due = track.next_recognition if track.person_id is None else track.next_quality
        if timestamp < due:
            return None
        first_async = self.recognizer is not None and track.recognition_requested_at is None
        if usable and not first_async and timestamp - track.frame_window_started < window:
            track.identity_note = "vybiram nejlepsi zaber"
            return None
        best = track.best_frame
        track.best_frame = None
        track.frame_window_started = timestamp if usable else None
        if self.recognizer is not None:
            # Drahé ověření aktuálního i nejlepšího snímku patří výhradně do fondu.
            current = replace(observation, keypoints=dict(observation.keypoints),
                              context_crop=observation.context_crop.copy() if observation.context_crop is not None else None)
            self.stats["frame_selections"] += 1
            return (current, now, timestamp), best
        # Aktuální tvář musí projít i zarovnáním, expozicí a kontrolou zakrytí.
        # Starší ostrá fotka nesmí přebít aktuální zakrytí nebo neověřené body.
        current_quality = self.processor.evaluate(observation)
        selected = observation, now, timestamp
        if (usable and current_quality["usable"] and best is not None
                and best[2] != timestamp):
            previous, captured_at, seen_at, _ = best
            previous_quality = self.processor.evaluate(previous)
            if (previous_quality["usable"]
                    and recognition_weight(previous_quality) > recognition_weight(current_quality)):
                selected = previous, captured_at, seen_at
                self.stats["selected_previous_frames"] += 1
        self.stats["frame_selections"] += 1
        return selected

    @staticmethod
    def _clear_enrollment(track):
        track.evidence.clear()
        track.evidence_started = None
        track.evidence_anchor = False
        track.enrollment_last_seen, track.enrollment_moderate = None, False
        track.enrollment_sample = None

    @classmethod
    def _clear_pending(cls, track):
        cls._clear_enrollment(track)
        track.match_history.clear()
        track.match_person, track.match_votes = None, 0
        track.best_frame, track.frame_window_started = None, None

    def _match_consensus(self, track, timestamp):
        """Historie vůči času posledního snímku; pomalá inference nezkracuje sérii."""
        window = self.settings.match_window
        track.match_history[:] = [entry for entry in track.match_history
                                  if 0 <= timestamp - entry[0] <= window][-self.settings.match_history_size:]
        weights, counts, total = {}, {}, 0.0
        for seen_at, person_id, quality in track.match_history:
            weight = quality * (1 - 0.5 * (timestamp - seen_at) / window)
            total += weight
            if person_id is not None:
                weights[person_id] = weights.get(person_id, 0.0) + weight
                counts[person_id] = counts.get(person_id, 0) + 1
        winner = max(weights, key=weights.get) if weights else None
        track.match_person, track.match_votes = winner, counts.get(winner, 0)
        return winner, track.match_votes, weights.get(winner, 0.0) / total if total else 0.0

    def _resolve(self, track, observation, now, timestamp, sample_timestamp=None, prepared=_COMPUTE_EMBEDDING):
        """Vrátí událost nebo None, pokud identita zatím není potvrzená.

        track = dočasný stav; observation = výřez jedné detekce;
        now = datum UTC do profilu; timestamp = monotonic sekundy pro intervaly.
        """
        seen_at = timestamp if sample_timestamp is None else sample_timestamp
        if timestamp < track.next_recognition:
            return None
        track.next_recognition = seen_at + self.settings.recognition_interval
        self._match_consensus(track, seen_at)
        quality = self.processor.evaluate(observation)  # Slovník usable/score/view/fingerprint.
        # Identitu nerozhodujeme z malého, rozmazaného nebo jinak nekvalitního výřezu.
        if not quality["usable"] or quality["score"] < self.settings.recognition_quality:
            self._clear_enrollment(track)
            if quality.get("occluded") is True:
                self._clear_pending(track)
            track.ambiguous_identity = False
            track.identity_note = quality_description(quality)
            return None
        track.identity_note = None
        candidate = self._embed(observation, prepared)
        if candidate is None:
            self._clear_enrollment(track)
            return None
        # Embedding je hotový; rozhodnutí a případný zápis galerie jsou atomické.
        with self.store.lock:
            self.stats["matches"] += 1
            # Porovnáme vektor s uloženými profily; menší distance znamená podobnější.
            index, distance, ambiguous = self.store.match(candidate.embedding)
            # index = pozice profilu nebo None; distance = cosine distance;
            # ambiguous = dva profily vyšly příliš podobně, nikoli pravděpodobnost.
            track.ambiguous_identity = ambiguous
            # Dvě osoby vyšly příliš podobně: počkáme na lepší podklad a nic nezakládáme.
            if ambiguous:
                self._clear_enrollment(track)
                track.match_history.append((seen_at, None, recognition_weight(quality)))
                self._match_consensus(track, seen_at)
                track.identity_note = "nejista galerie; cekam na dalsi snimek"
                return None
            # Existující profil potvrdíme až po opakované jasné shodě se stejným ID.
            if index is not None:
                person_id = self.store.profiles[index]["person_id"]  # Trvalé lokální ID, ne track_id.
                return self._confirm_existing(track, candidate, person_id, distance, now, timestamp, seen_at)

            track.match_history.append((seen_at, None, recognition_weight(quality)))
            self._match_consensus(track, seen_at)
            if track.match_person is not None:
                self._clear_enrollment(track)
                track.identity_note = "predchozi shoda; cekam na dalsi pohled"
                return None

            if timestamp < track.enrollment_not_before:
                self._clear_pending(track)
                track.identity_note = "cekam po ztrate blizkeho znameho tracku"
                return None
            if track.target_result and track.target_result["state"] == "tentative":
                self._clear_enrollment(track)
                track.ambiguous_identity = True
                track.identity_note = "nejista shoda s cilem; overuji dalsi zaber"
                return None
            return self._confirm_new(track, candidate, now, timestamp, seen_at)


    def _confirm_existing(self, track, candidate, person_id, distance, now, timestamp, sample_timestamp=None):
        """Sbírá hlasy pro existující profil; vrátí událost bound, nebo None."""
        self._clear_enrollment(track)
        seen_at = timestamp if sample_timestamp is None else sample_timestamp
        track.match_history.append((seen_at, person_id, recognition_weight(candidate.quality)))
        winner, votes, support = self._match_consensus(track, seen_at)
        weak = (candidate.quality["score"] < self.settings.identity_quality
                or not candidate.quality.get("well_exposed", True))
        required = self.settings.match_observations + weak
        if winner != person_id or votes < required or support < self.settings.match_consensus:
            track.identity_note = f"sbiram shody {votes}/{required}"
            return None
        # DŮLEŽITÁ KONTROLA: dva současné tracky nesmějí získat stejnou osobu.
        # other je jiný aktivní Track, nikoli další vzorek galerie.
        if any(other is not track and other.person_id == person_id
               for other in self.tracker.tracks.values()):
            return None
        if any(body.identity_locked and body.person_id == person_id
               and body.missed_since is None and body.track_id != track.body_track_id
               for body, _ in self.assigned_people):
            track.identity_note = "identita uz patri jine pritomne postave"
            return None
        track.person_id = person_id
        track.needs_revalidation = False
        track.ambiguous_identity = False
        track.identity_confirmed_at = seen_at
        track.identity_locked, track.face_verified = True, True
        track.identity_body_track_id = None
        track.identity_note = None
        track.match_person, track.match_votes = None, 0
        if not weak:
            self.store.update_person(person_id, candidate, now)
        else:
            self.store.touch(person_id, now)
        return {"status": "bound", "person_id": person_id, "distance": distance}

    def _confirm_new(self, track, candidate, now, timestamp, sample_timestamp=None):
        """Sbírá konzistentní embeddingy; vrátí událost z observe(), nebo None."""
        track.match_person, track.match_votes = None, 0
        quality = candidate.quality
        seen_at = timestamp if sample_timestamp is None else sample_timestamp
        has_profiles = bool(self.store.profiles)
        required = self.settings.identity_observations
        duration = self.settings.identity_min_duration
        if has_profiles:
            required = max(required, self.settings.new_person_observations)
            duration = max(duration, self.settings.new_person_min_duration)
        if track.previous_person_id is not None:
            self._clear_enrollment(track)
            track.identity_note = f"navaznost na {track.previous_person_id}; cekam na oblicejovou shodu"
            return None
        if (track.enrollment_last_seen is not None
                and not 0 <= seen_at - track.enrollment_last_seen <= self.settings.enrollment_evidence_gap):
            self._clear_enrollment(track)
        if quality["score"] < self.settings.enrollment_quality or not quality.get("well_exposed", True):
            if not quality.get("well_exposed", True):
                self._clear_enrollment(track)
            track.identity_note = f"novy profil ceka: {quality_description(quality)}"
            return None
        # Když v galerii není shoda, sbíráme důkazy pro novou osobu.
        # Nový embedding musí odpovídat předchozím embeddingům stejného tracku.
        if any(cosine_distance(candidate.embedding, previous) > self.settings.match_distance
               for previous in track.evidence):  # previous = starší embedding téhož tracku.
            self._clear_pending(track)
        track.enrollment_moderate |= quality["score"] < self.settings.enrollment_strong_quality
        if track.enrollment_moderate:
            required = max(required, 7 if has_profiles else 5)
            duration = max(duration, 3.0 if has_profiles else 1.0)
        if track.evidence_started is None:
            track.evidence_started = seen_at
        track.evidence_anchor |= quality.get("view") in ("front", "above")
        if track.enrollment_sample is None or quality["score"] > track.enrollment_sample[0].quality["score"]:
            track.enrollment_sample = candidate, now
        track.evidence.append(candidate.embedding)
        track.enrollment_last_seen = seen_at
        # Série může čekat na čas/pohled; její paměť zůstává omezená.
        track.evidence[:] = track.evidence[-required:]
        # Jedna fotka nestačí; vyžadujeme předepsaný počet konzistentních důkazů.
        if (len(track.evidence) < required
                or seen_at - track.evidence_started < duration
                or not track.evidence_anchor):
            track.identity_note = f"overuji novou osobu {len(track.evidence)}/{required}"
            return None
        # Jiná kamera mohla doplnit galerii během sběru důkazů. Nestačí ověřit
        # jen nejostřejší fotku: některý další vzorek už může odpovídat známé osobě.
        best_candidate, captured_at = track.enrollment_sample
        for embedding in track.evidence:
            self.stats["matches"] += 1
            index, _, ambiguous = self.store.match(embedding)
            if index is not None or ambiguous:
                self._clear_pending(track)
                track.ambiguous_identity = True
                track.identity_note = "serie ma moznou shodu s existujicim profilem"
                return None
        self.stats["matches"] += 1
        result = self.store.observe(best_candidate, captured_at)
        if result.get("person_id"):
            track.person_id = result["person_id"]
            track.needs_revalidation = False
            track.ambiguous_identity = False
            track.identity_confirmed_at = seen_at
            track.identity_locked, track.face_verified = True, True
            track.identity_body_track_id = None
            self._clear_pending(track)
        return result

    # ==================== ZNÁMÝ TRACK: ZLEPŠOVÁNÍ VZORKŮ ====================

    def _improve_known(self, track, observation, now, timestamp, sample_timestamp=None, prepared=_COMPUTE_EMBEDDING):
        """Zlepší známý track; po nejistém navázání nejprve znovu ověří galerii."""
        seen_at = timestamp if sample_timestamp is None else sample_timestamp
        if timestamp < track.next_quality:
            return None
        track.next_quality = seen_at + self.settings.quality_interval
        if (track.identity_confirmed_at is None
                or seen_at - track.identity_confirmed_at > self.settings.match_window):
            track.needs_revalidation = True
        self._match_consensus(track, seen_at)
        quality = self.processor.evaluate(observation)  # Levné posouzení bez embeddingu.
        if not quality["usable"] or quality["score"] < self.settings.recognition_quality:
            self._clear_enrollment(track)
            if quality.get("occluded") is True:
                track.needs_revalidation = True
                self._clear_pending(track)
            track.identity_note = quality_description(quality)
            return None
        if track.needs_revalidation:
            return self._revalidate_known(track, observation, now, timestamp, sample_timestamp, prepared)
        if quality["score"] < self.settings.identity_quality or not quality.get("well_exposed", True):
            track.identity_note = "slabsi snimek; pouzita cerstva predchozi shoda"
            return None
        track.identity_note = None
        if not self.store.wants_sample(track.person_id, quality, now):
            self.store.touch(track.person_id, now)
            return None
        candidate = self._embed(observation, prepared)
        if candidate is None:
            return None
        # Jiný úhel se smí naučit jen tehdy, když stále biometricky odpovídá známé osobě.
        # Samotné pokračování prostorového tracku nestačí k přepsání jejích vzorků.
        # Embedding je hotový; rozhodnutí a případný zápis galerie jsou atomické.
        with self.store.lock:
            self.stats["matches"] += 1
            index, distance, ambiguous = self.store.match(candidate.embedding)
            if ambiguous or index != self.store.indexes[track.person_id]:
                track.needs_revalidation = True
                self._clear_pending(track)
                track.identity_note = "novy vzorek identity nepotvrzen"
                return None
            track.identity_confirmed_at = seen_at
            track.match_history.append((seen_at, track.person_id, recognition_weight(quality)))
            self._match_consensus(track, seen_at)
            return self.store.update_person(track.person_id, candidate, now)


    def _revalidate_known(self, track, observation, now, timestamp, sample_timestamp=None, prepared=_COMPUTE_EMBEDDING):
        """Po výpadku znovu vyžaduje galerijní shodu; tělesná stopa ji nenahrazuje."""
        seen_at = timestamp if sample_timestamp is None else sample_timestamp
        candidate = self._embed(observation, prepared)
        if candidate is None:
            self._clear_pending(track)
            return None
        # Embedding je hotový; rozhodnutí a případný zápis galerie jsou atomické.
        with self.store.lock:
            self.stats["matches"] += 1
            index, distance, ambiguous = self.store.match(candidate.embedding)
            track.ambiguous_identity = ambiguous
            if ambiguous:
                self._clear_enrollment(track)
                track.match_history.append((seen_at, None, recognition_weight(candidate.quality)))
                self._match_consensus(track, seen_at)
                track.identity_note = "nejista shoda po vypadku"
                return None
            person_id = self.store.profiles[index]["person_id"] if index is not None else None
            if person_id != track.person_id:
                track.previous_person_id = track.person_id
                track.person_id = None
                track.needs_revalidation = False
                track.enrollment_not_before = timestamp + self.settings.track_timeout
                self._clear_pending(track)
                track.identity_note = "puvodni identita po vypadku nepotvrzena"
                if person_id is not None:
                    return self._confirm_existing(track, candidate, person_id, distance, now, timestamp, seen_at)
                return None
            result = self._confirm_existing(track, candidate, person_id, distance, now, timestamp, seen_at)
            track.identity_note = None if result is not None else "overuji identitu po vypadku"
            return result


    def configure(self, vision_enabled, face_recognition_enabled) -> None:
        """Volá pouze worker mezi snímky. Profily nemění, rozpracované vazby zahodí."""
        if (vision_enabled, face_recognition_enabled) != (self.vision_enabled, self.face_recognition_enabled):
            if self.secondary is not None:
                self.secondary.cancel(self.observation_owner)
            if self.recognizer is not None:
                self.recognizer.cancel(self.observation_owner)
            if self.observations is not None:
                self.observations.end_owner(self.observation_owner, "vision_reset")
            self.presence.clear()
            self.next_body_sample.clear()
            self.last_input = None
            self.tracker.tracks.clear()
            self.person_tracker.tracks.clear()
            self.tracker.recent_known.clear()
            self.person_tracker.recent_known.clear()
            self.people, self.assigned_people = [], []
            self.body_frame, self.people_now = None, None
            self.body_faces = ()
            self.next_body = 0.0
            self.next_face_scan = 0.0
        self.vision_enabled = vision_enabled
        self.face_recognition_enabled = face_recognition_enabled

    def _labels(self, assigned, unassigned=()):
        labels = []
        for track, _ in assigned:
            state = "unknown"
            if not self.face_recognition_enabled:
                name = "face rec vypnuto"
            else:
                if track.person_id is not None:
                    state = "tentative" if track.needs_revalidation else "confirmed"
                elif track.ambiguous_identity or track.match_person is not None:
                    state = "tentative"
                if track.person_id is not None:
                    name = f"overuji {track.person_id}" if track.needs_revalidation else track.person_id
                elif track.ambiguous_identity:
                    name = "nejista shoda"
                elif track.match_person is not None:
                    name = f"mozna shoda: {track.match_person}"
                else:
                    name = "cekam na identitu"
                if track.identity_note:
                    name = (f"{name} ({track.identity_note})" if state != "unknown"
                            else track.identity_note)
            duration = self._duration_label(track.person_id)
            if self.face_recognition_enabled and track.target_result:
                target = track.target_result
                state = target["state"]
                name += f" | {'CIL' if state == 'confirmed' else 'MOZNY CIL'}: {target['name']}"
            if (self.face_recognition_enabled and not track.identity_locked and self.last_input is not None
                    and (not track.target_result or track.target_result["state"] != "confirmed")):
                waiting = self.last_input - track.created_at
                if waiting >= 15:
                    name += f" / cekam {waiting:.0f}s"
            labels.append((track.box, f"T{track.track_id} {name}{duration}", state))
        labels.extend((observation.box, "nejasna prostorova stopa", "unknown")
                      for observation in unassigned)
        visible_ids = {track.person_id for track, _ in assigned if track.identity_locked}
        for tracker in (self.tracker, self.person_tracker):
            for track in tracker.tracks.values():
                if (track.person_id is not None and track.identity_locked and track.occluded
                        and track.missed_since is not None and track.person_id not in visible_ids):
                    labels.append((track.head_box or track.box,
                                   f"{track.person_id} zakryti / poloha odhad" + self._duration_label(track.person_id),
                                   "tentative"))
                    visible_ids.add(track.person_id)
        return labels

    def _duration_label(self, person_id):
        entry = self.presence.get(person_id)
        if entry is None:
            return ""
        value = f" / pozorovano {entry['observed_seconds']:.1f}s"
        if entry["estimated_gap_seconds"]:
            value += f" (+{entry['estimated_gap_seconds']:.1f}s odhad)"
        return value

    # ==================== JEDEN SNÍMEK OD WORKERU ====================

    def _hold_identities(self, assigned, timestamp):
        """Přenese jen nepřerušenou identitu postavy; ztráta vyžaduje novou shodu."""
        fresh = 0 <= timestamp - self.people_at <= self._body_age_limit()
        present = {track.track_id: track for track, _ in self.assigned_people
                   if fresh and track.missed_since is None and not track.needs_revalidation}
        for body in self.person_tracker.tracks.values():
            suspended = (body.identity_locked and body.missed_since is not None
                         and timestamp - body.last_seen <= self.person_tracker.recovery_window(body))
            if (body.person_id is not None and not suspended
                    and (body.track_id not in present or not body.identity_locked)):
                body.previous_person_id = body.person_id
                body.person_id, body.identity_locked = None, False
        if assigned is None:
            return
        # Dva obličeje nesmějí současně převzít jednu tělesnou stopu.
        for body_id, body in present.items():
            if sum(track.body_track_id == body_id for track, _ in assigned) > 1:
                body.previous_person_id = body.person_id
                body.person_id, body.identity_locked = None, False
        held = {key: body for key, body in present.items() if body.identity_locked and body.person_id is not None}
        visible = {track.track_id for track, _ in assigned}
        for track in self.tracker.tracks.values():
            if track.identity_body_track_id is not None and track.identity_body_track_id not in held:
                head_continues = track.track_id in visible and track.identity_locked and not track.needs_revalidation
                suspended = (track.identity_locked and track.missed_since is not None
                             and timestamp - track.last_seen <= self.tracker.recovery_window(track))
                if head_continues:
                    track.identity_body_track_id = None
                    continue
                if suspended:
                    continue
                track.identity_locked = False
                track.identity_body_track_id = None
                track.needs_revalidation = track.person_id is not None
                self._clear_pending(track)
        for track, _ in assigned:
            body = held.get(track.body_track_id)
            if body is not None:
                if track.person_id is not None and track.person_id != body.person_id:
                    # Souvislá hlava nesmí změnit ID kvůli cizímu překrývajícímu se tělu.
                    track.identity_body_track_id = None
                    if not track.identity_locked:
                        track.needs_revalidation = True
                        self._clear_pending(track)
                    continue
                track.person_id = body.person_id
                track.previous_person_id = body.person_id
                track.identity_locked, track.needs_revalidation = True, False
                track.identity_body_track_id = body.track_id
                self._clear_pending(track)
            if track.identity_locked:
                track.identity_note = "identita drzena sledovanim"

    def _body_labels(self, faces):
        verified = set()
        for body_track, person in self.assigned_people:
            if self.face_recognition_enabled and person.face_box is not None:
                x, y, width, height = person.face_box
                if self.secondary is not None:
                    # Identita musí být známá již ve zdrojovém snímku pózy a stejná
                    # hlava musí bez přerušení pokračovat do aktuálního snímku.
                    source_faces = [(self.tracker.tracks.get(key), version, identity, box)
                                    for key, version, identity, box in self.body_faces]
                    matches = [track for track, version, identity, box in source_faces
                               if identity is not None and track is not None and track.person_id == identity
                               and track.recognition_version == version and track.identity_locked
                               and not track.needs_revalidation and track.body_track_id == body_track.track_id
                               and x <= box[0] + box[2] / 2 <= x + width
                               and y <= box[1] + box[3] / 2 <= y + height]
                else:
                    matches = [track for track, face in faces if track.person_id is not None and not track.needs_revalidation
                               and track.identity_locked and track.body_track_id == body_track.track_id
                               and x <= face.box[0] + face.box[2] / 2 <= x + width
                               and y <= face.box[1] + face.box[3] / 2 <= y + height]
                if len(matches) == 1:
                    face = matches[0]
                    if body_track.identity_locked and body_track.person_id != face.person_id:
                        continue
                    # Jedna identita nemůže současně obsluhovat dvě tělesné stopy kamery.
                    for other in self.person_tracker.tracks.values():
                        if other is not body_track and other.person_id == face.person_id:
                            other.previous_person_id = other.person_id
                            other.person_id, other.identity_locked = None, False
                    body_track.person_id = face.person_id
                    if face.target_result and face.target_result["state"] == "confirmed":
                        body_track.target_result = dict(face.target_result)
                        body_track.target_generation = (self.targets.revision, body_track.recognition_version)
                    body_track.identity_locked, body_track.needs_revalidation = True, False
                    face.identity_body_track_id = body_track.track_id
                    if face.face_verified:
                        verified.add(body_track.track_id)
        annotations = []
        for body_track, person in self.assigned_people:
            self.target_matcher.sync(body_track)
            confirmed = body_track.track_id in verified
            label = f"P{body_track.track_id} postava"
            if body_track.person_id is not None:
                label += f" / {'oblicej' if confirmed else 'sledovani'}: {body_track.person_id}"
                label += self._duration_label(body_track.person_id)
                if body_track.target_result and body_track.target_result["state"] == "confirmed":
                    label += " | CIL: " + body_track.target_result["name"]
            annotations.append({"box": person.box, "points": person.points, "label": label,
                                "head_box": person.face_box,
                                "person_id": body_track.person_id, "face_confirmed": confirmed,
                                "identity_held": body_track.identity_locked,
                                "identity_source": "face" if confirmed else "tracking" if body_track.identity_locked else None,
                                "observation": self.presence.get(body_track.person_id),
                                "neck_is_estimate": True, **shoulder_geometry(person.points, person.box)})
        return annotations

    def process(self, frame, now, timestamp) -> PipelineResult:
        """BGR snímek + datum UTC + monotonic čas → jeden PipelineResult."""
        if self.last_input is not None and not 0 < timestamp - self.last_input <= self.settings.track_timeout:
            if self.recognizer is not None:
                self.recognizer.cancel(self.observation_owner)
            if self.secondary is not None:
                self.secondary.cancel(self.observation_owner)
            # Při přetížení nebo přerušení vstupu neodhadujeme identitu přes mezeru.
            if self.observations is not None:
                self.observations.end_owner(self.observation_owner, "processing_gap")
            self.tracker.tracks.clear()
            self.person_tracker.tracks.clear()
            self.people, self.assigned_people, self.presence = [], [], {}
            self.body_frame, self.people_now = None, None
            self.body_faces = ()
            self.next_body = 0.0
            self.next_face_scan = 0.0
        self.last_input = timestamp
        if not self.vision_enabled:
            if self.publish_bodies is not None:
                self.publish_bodies([], timestamp)
            self.store.flush(now)
            return PipelineResult([], [])
        started = perf_counter()  # Stopky aktuální detekce, nikoli čas pozorování.
        self.people_changed = False
        if self.secondary is not None:
            result = self.secondary.take_body(self.observation_owner)
            if result is not None and 0 <= timestamp - result.timestamp <= self._body_age_limit():
                self.people, self.people_at, self.people_now = result.people, result.timestamp, result.observed_at
                self.body_faces = result.faces
                self.body_frame, self.people_changed = result.frame, True
                self.assigned_people = self.person_tracker.update(self.people, self.people_at, result.frame.shape)
        elif self.settings.body_enabled and timestamp >= self.next_body:
            self.people = self.processor.body.detect(frame)
            self.people_at, self.next_body = timestamp, timestamp + self.settings.body_interval
            self.body_frame, self.people_now, self.people_changed = frame, now, True
            self.assigned_people = self.person_tracker.update(self.people, timestamp, frame.shape)
        self._hold_identities(None, timestamp)
        if self.publish_bodies is not None:
            self._publish_body_labels(self._body_labels([]))
        scan = timestamp >= self.next_face_scan
        observations = list(self.processor.detect(frame, self.people,
                            context_current=self.people_at == timestamp,
                            full_scan=scan, tracking_regions=self._tracking_regions(frame, timestamp)))
        if scan:
            # Doba pomalého celkového průchodu nesmí spotřebovat i pauzu pro rychlé ROI.
            self.next_face_scan = timestamp + (perf_counter() - started) + self.settings.face_scan_interval
        for observation in observations:
            observation.camera_id = self.camera_id
            observation.body_track_id = None
        if timestamp - self.people_at <= self._body_age_limit():
            associations = []
            for observation in observations:
                x, y, width, height = observation.box
                cx, cy = x + width / 2, y + height / 2
                matches = []
                for body, person in self.assigned_people:
                    region = (self.person_tracker._predicted_box(body, timestamp, head=True)
                              if self.secondary is not None and body.head_box is not None else person.face_box
                              or (person.box if body.identity_locked else None))
                    if (body.missed_since is None and region is not None
                            and region[0] <= cx <= region[0] + region[2]
                            and region[1] <= cy <= region[1] + region[3]):
                        matches.append(body.track_id)
                associations.append(matches[0] if len(matches) == 1 else None)
            for observation, body_id in zip(observations, associations):
                if body_id is not None and associations.count(body_id) == 1:
                    observation.body_track_id = body_id
        self.stats["detection_seconds"] += perf_counter() - started
        self.stats["frames"] += 1
        events = []  # Změny určené výpisu v terminálu.
        for track in self.tracker.tracks.values():
            track.face_verified = False
        assigned = self.tracker.update(observations, timestamp, frame.shape)
        for track, _ in assigned:
            self.target_matcher.sync(track)
        self._hold_identities(assigned, timestamp)
        for track, _ in assigned:
            body = self.person_tracker.tracks.get(track.body_track_id)
            if body is not None and body.person_id is not None:
                track.previous_person_id = body.person_id
            if (track.person_id is not None and not track.identity_locked and (track.identity_confirmed_at is None
                    or timestamp - track.identity_confirmed_at > self.settings.match_window)):
                track.needs_revalidation = True
        assigned_ids = {id(observation) for _, observation in assigned}
        unassigned = [observation for observation in observations if id(observation) not in assigned_ids]
        if self.publish_labels is not None:
            self.publish_labels(self._labels(assigned, unassigned))
        if self.recognizer is not None:
            events.extend(self._collect_recognition(assigned, timestamp))
        # DŮLEŽITÁ SMYČKA D: jeden průchod pro každý viditelný přiřazený obličej.
        # track nese historii; observation obsahuje výřez právě z tohoto snímku.
        for track, observation in sorted(assigned, key=lambda pair: pair[0].recognition_requested_at or 0):
            if not self.face_recognition_enabled:
                continue  # Detekce běží; embeddingy, matching i změny profilů jsou vypnuté.
            if track.identity_locked:
                self.store.touch(track.person_id, now)
                if not self.target_matcher.due(track, timestamp):
                    continue
            key = (self.observation_owner, track.track_id, track.recognition_version)
            if self.recognizer is not None and self.recognizer.has(key):
                self.recognizer.refresh(key, observation, now, timestamp)
                track.identity_note = self.recognizer.stage(key)
                continue
            selected = self._select_frame(track, observation, now, timestamp)
            if selected is None:
                continue
            if self.recognizer is not None:
                current, best = selected
                budget = 5 if track.person_id is not None or (self.targets is not None and self.targets.entries) else 10
                if self.recognizer.submit(key, current, best, deadline=timestamp + budget):
                    track.recognition_requested_at = timestamp
                    track.identity_note = "rozpoznavani na pozadi"
                else:
                    track.identity_note = "cekam na volny vypocet"
                continue
            selected_observation, captured_at, seen_at = selected
            result = None  # Událost změny profilu/identity, nebo žádná změna.
            candidate = self._embed(selected_observation) if self.targets is not None and self.targets.entries else _COMPUTE_EMBEDDING
            target_event = self.target_matcher.check(track, candidate, self.camera_id, captured_at, timestamp, seen_at) if candidate is not _COMPUTE_EMBEDDING else None
            if track.identity_locked:
                pass
            elif track.person_id is None:
                result = self._resolve(track, selected_observation, captured_at, timestamp, seen_at, candidate)
            else:
                result = self._improve_known(track, selected_observation, captured_at, timestamp, seen_at, candidate)
            if result is not None:
                result["track_id"] = track.track_id
                events.append(result)
            if target_event:
                self._publish_target_event(track, target_event, captured_at, events)
        bodies = self._body_labels(assigned)
        # Sekundární práce se zadává až po zveřejnění tváří a předání embeddingů.
        if self.secondary is not None and self.settings.body_enabled and timestamp >= self.next_body:
            face_anchors = tuple((track.track_id, track.recognition_version, track.person_id, tuple(face.box))
                                 for track, face in assigned if track.identity_locked)
            self.secondary.submit_body(self.observation_owner, frame, now, timestamp, face_anchors)
            self.next_body = timestamp + self.settings.body_interval
        if self.observations is not None and self.face_recognition_enabled:
            self._record_presence(assigned, now, timestamp)
            if self.people_changed:
                self._save_bodies(self.body_frame, assigned, self.people_now, self.people_at)
            bodies = self._body_labels(assigned)
        if self.face_recognition_enabled and self.people_changed:
            for body, _ in self.assigned_people:
                if body.identity_locked and body.person_id is not None:
                    self.store.touch(body.person_id, self.people_now)
        # Změny časů zapisujeme v intervalech, nikoli při každé detekci.
        self.store.flush(now)
        if self.publish_bodies is not None:
            self._publish_body_labels(bodies)
        if self.targets is not None:
            for track, _ in assigned:
                if track.target_result and track.target_result["state"] == "confirmed" and track.missed_since is None:
                    self.targets.report(track.target_result, self.camera_id, now)
            if self.people_changed:
                for track, _ in self.assigned_people:
                    if track.target_result and track.target_result["state"] == "confirmed" and track.missed_since is None:
                        self.targets.report(track.target_result, self.camera_id, self.people_now)
        self.body_frame = None
        return PipelineResult(self._labels(assigned, unassigned), events)

    def _body_age_limit(self):
        return min(self.settings.track_timeout, max(self.settings.body_interval, 1.0))

    def _publish_body_labels(self, labels):
        if self.secondary is not None:
            self.publish_bodies(labels, self.people_at, self.body_frame)
        else:
            self.publish_bodies(labels, self.people_at)

    def _collect_recognition(self, assigned, timestamp):
        if self.recognizer.error is not None:
            raise self.recognizer.error
        valid = {(self.observation_owner, track.track_id, track.recognition_version)
                 for track, _ in assigned if not track.identity_locked or self.target_matcher.due(track, timestamp)}
        self.recognizer.cancel(self.observation_owner, valid)
        events = []
        for track, _ in assigned:
            key = self.observation_owner, track.track_id, track.recognition_version
            prepared = self.recognizer.take_result(key)
            if prepared is None:
                continue
            if prepared.error is not None:
                raise prepared.error
            self.stats["embeddings"] += prepared.embedding_calls
            self.stats["embedding_seconds"] += prepared.embedding_seconds
            self.stats["selected_previous_frames"] += prepared.selected_previous
            if not 0 <= timestamp - prepared.seen_at <= self.settings.recognition_max_age:
                continue
            target_event = self.target_matcher.check(track, prepared.candidate, self.camera_id,
                                                     prepared.captured_at, timestamp, prepared.seen_at)
            event = None
            if not track.identity_locked:
                resolve = self._resolve if track.person_id is None else self._improve_known
                event = resolve(track, prepared.observation, prepared.captured_at, timestamp,
                                prepared.seen_at, prepared.candidate)
            if event is not None:
                event["track_id"] = track.track_id
                events.append(event)
            if target_event:
                self._publish_target_event(track, target_event, prepared.captured_at, events)
        return events

    def _publish_target_event(self, track, event, now, events):
        event["person_id"] = track.person_id
        events.append(event)
        if self.observations is not None:
            self.observations.target_found(event, now)

    def _tracking_regions(self, frame, timestamp):
        """Nativní výřezy navazujících hlav; rotace omezuje cenu při více lidech."""
        regions = []
        heads = [(tracker, track) for tracker in (self.tracker, self.person_tracker)
                 for track in tracker.tracks.values()
                 if track.head_box is not None
                 and 0 <= timestamp - track.last_seen <= (
                     self._body_age_limit() if tracker is self.person_tracker else tracker.recovery_window(track))]
        unique, boxes, identities = [], [], set()
        for tracker, track in sorted(heads, key=lambda item: item[1].missed_since is not None):
            box = tracker._predicted_box(track, timestamp, head=True)
            # ROI je jen dotaz detektoru; smí vzniknout i před potvrzením identity.
            if ((track.person_id is not None and track.person_id in identities)
                    or any(intersection_over_union(box, previous) > 0.25 for previous in boxes)):
                continue
            unique.append((tracker, track))
            boxes.append(box)
            if track.person_id is not None:
                identities.add(track.person_id)
        heads = unique
        if not heads:
            return regions
        start = self.roi_cursor % len(heads)
        rotated = heads[start:] + heads[:start]
        for tracker, track in rotated:
            x, y, w, h = tracker._predicted_box(track, timestamp, head=True)
            margin = max(16, w * 0.7, h * 0.4) + min(timestamp - track.last_seen, 0.5) * max(w, h)
            left, top = max(0, int(x - margin)), max(0, int(y - margin))
            right, bottom = min(frame.shape[1], int(x + w + margin)), min(frame.shape[0], int(y + h + margin))
            region = (left, top, right - left, bottom - top)
            if region[2] > 0 and region[3] > 0 and region not in regions:
                regions.append(region)
            if len(regions) >= self.settings.tracking_roi_budget:
                break
        self.roi_cursor = start + len(regions)
        return regions

    def _record_presence(self, assigned, now, timestamp):
        visible, held, supports, seen_times = {}, {}, {}, {}
        for tracker in (self.tracker, self.person_tracker):
            for track in tracker.tracks.values():
                if track.person_id is not None and track.identity_locked and not track.needs_revalidation:
                    grace = tracker.recovery_window(track)
                    if 0 <= timestamp - track.last_seen <= grace:
                        held[track.person_id] = max(held.get(track.person_id, 0), grace)
                        supports.setdefault(track.person_id, []).append(track.missed_since is not None)
        for track, _ in assigned:
            if track.person_id in held and track.identity_locked and not track.needs_revalidation:
                body = self.person_tracker.tracks.get(track.body_track_id)
                visible[track.person_id] = (f"body:{body.track_id}" if body is not None and body.identity_locked
                                            and body.person_id == track.person_id else f"face:{track.track_id}")
        if self.people_changed:
            for track, _ in self.assigned_people:
                if track.person_id in held and track.identity_locked and not track.needs_revalidation:
                    if track.person_id not in visible:
                        visible[track.person_id] = f"body:{track.track_id}"
                        seen_times[track.person_id] = self.people_now, self.people_at
        self.presence = self.observations.record(self.observation_owner, self.camera_id,
                                                 now, timestamp, visible, held,
                                                 {person for person, gaps in supports.items() if all(gaps)}, seen_times)

    def _save_bodies(self, frame, assigned, now, timestamp):
        from .tracking import intersection_over_union
        for track, person in self.assigned_people:
            if (not track.identity_locked or track.needs_revalidation or track.person_id is None
                    or track.person_id not in self.presence
                    or timestamp < self.next_body_sample.get(track.track_id, 0)):
                continue
            self.next_body_sample[track.track_id] = timestamp + 2
            # Překrytá postava by do vzorku mohla uložit cizí tělo/oblečení.
            if any(other is not person and intersection_over_union(person.box, other.box) > 0.1
                   for other in self.people):
                continue
            source_faces = assigned if timestamp == self.last_input else []
            views = [estimate_view(face.keypoints) for face_track, face in source_faces
                     if face_track.body_track_id == track.track_id and face_track.identity_locked
                     and face_track.person_id == track.person_id and not face_track.needs_revalidation]
            sample = full_body_sample(frame, person, views[0] if len(views) == 1 else "unknown")
            if sample is not None:
                crop, metadata = sample
                metadata["observation_id"] = self.presence[track.person_id]["observation_id"]
                if self.secondary is not None:
                    self.secondary.save_sample(self.observation_owner, self.observations, self.camera_id,
                                               track.person_id, crop, metadata, now, timestamp)
                else:
                    self.observations.save_body(self.camera_id, track.person_id, crop, metadata, now, timestamp)
        self.next_body_sample = {key: value for key, value in self.next_body_sample.items()
                                 if key in self.person_tracker.tracks}
