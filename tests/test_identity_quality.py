"""Kontrola zakrytí, odkládání identity a automatický vznik nových návštěvníků.

Používá syntetické výřezy, vektory a masky; neměří přesnost na skutečných lidech.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import cv2

from edge.config.settings import Settings
from edge.vision.faces import FaceCandidate, FaceObservation, FaceProcessor
from edge.vision.occlusion import OcclusionEvaluator, OcclusionModelError
from edge.vision.pipeline import VisionPipeline
from edge.vision.profiles import ProfileStore


def quality(**changes):
    return {"usable": True, "score": 0.9, "view": "front", "fingerprint": "0" * 16,
            "well_exposed": True, "occlusion_checked": True, "occluded": False, **changes}


class OcclusionTests(unittest.TestCase):
    def setUp(self):
        self.crop = np.full((120, 120, 3), 120, dtype=np.uint8)
        self.points = {"left_eye": (36, 40), "right_eye": (84, 40), "nose": (60, 65),
                       "mouth_left": (42, 90), "mouth_right": (78, 90)}
        self.evaluator = OcclusionEvaluator("unused.onnx")
        self.evaluator.net = Mock()
        self.output = np.ones((1, 1, 224, 224), dtype=np.float32)
        self.evaluator.net.forward.return_value = self.output

    def evaluate(self, points=None):
        return self.evaluator.evaluate(self.crop, self.points if points is None else points, (0, 0, 120, 120))

    def test_visible_feature_regions_pass(self):
        result = self.evaluate()
        self.assertTrue(result["occlusion_checked"])
        self.assertFalse(result["occluded"])
        self.assertEqual(result["face_visibility"], 1)
        blob = self.evaluator.net.setInput.call_args.args[0]
        self.assertEqual(blob.shape, (1, 3, 224, 224))
        self.assertAlmostEqual(float(blob.max()), 120 / 255, places=5)

    def test_hidden_mouth_blocks_the_face_even_when_eyes_are_visible(self):
        self.output[:, :, 142:, :] = -1
        result = self.evaluate()
        self.assertTrue(result["occluded"])
        self.assertEqual(result["face_visibility"], 0)

    def test_hidden_eye_blocks_face_even_if_mouth_is_visible(self):
        self.output[:, :, 50:100, 40:90] = -1
        self.assertTrue(self.evaluate()["occluded"])

    def test_missing_or_outside_points_are_unknown_not_asserted_occlusion(self):
        for points in ({}, {**self.points, "nose": (-1, 40)},
                       {**self.points, "nose": (float("nan"), 40)}):
            with self.subTest(points=points):
                result = self.evaluate(points)
                self.assertFalse(result["occlusion_checked"])
                self.assertIsNone(result["occluded"])
        self.evaluator.net.forward.assert_not_called()

    def test_absolute_landmarks_are_mapped_into_the_crop(self):
        shifted = {name: (x + 200, y + 300) for name, (x, y) in self.points.items()}
        result = self.evaluator.evaluate(self.crop, shifted, (200, 300, 120, 120))
        self.assertFalse(result["occluded"])

    def test_bad_model_output_never_passes(self):
        for output in (np.zeros((1, 2), np.float32), np.full((1, 1, 224, 224), np.nan)):
            with self.subTest(shape=output.shape):
                self.evaluator.net.forward.return_value = output
                with self.assertRaises(OcclusionModelError):
                    self.evaluate()

    def test_missing_model_gives_setup_error_instead_of_bypassing_check(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        evaluator = OcclusionEvaluator(Path(temporary) / "missing.onnx")
        with self.assertRaisesRegex(OcclusionModelError, "download_occlusion_model"):
            evaluator.evaluate(self.crop, self.points, (0, 0, 120, 120))

    def test_processor_rejects_occluded_crop_and_caches_the_check(self):
        processor = FaceProcessor(Settings(rtsp_url=""))
        processor.occlusion = self.evaluator
        self.output[:, :, 142:, :] = -1
        face = FaceObservation(self.crop, (0, 0, 120, 120), 0.99, self.points)
        with patch("edge.vision.faces.evaluate_face", return_value=quality()):
            first = processor.evaluate(face)
            second = processor.evaluate(face)
        self.assertIs(first, second)
        self.assertFalse(first["usable"])
        self.assertTrue(first["occluded"])
        self.evaluator.net.forward.assert_called_once()

    def test_poor_crop_skips_model_inference(self):
        processor = FaceProcessor(Settings(rtsp_url=""))
        processor.occlusion = self.evaluator
        face = FaceObservation(self.crop, (0, 0, 120, 120), 0.99, self.points)
        with patch("edge.vision.faces.evaluate_face", return_value=quality(usable=False)):
            self.assertFalse(processor.evaluate(face)["usable"])
        self.evaluator.net.forward.assert_not_called()

    def test_extreme_exposure_skips_occlusion_and_embedding(self):
        processor = FaceProcessor(Settings(rtsp_url=""))
        processor.occlusion = self.evaluator
        face = FaceObservation(self.crop, (0, 0, 120, 120), 0.99, self.points)
        with patch("edge.vision.faces.evaluate_face", return_value=quality(well_exposed=False)):
            self.assertIsNone(processor.embed(face))
        self.assertEqual(face.quality["rejection_reason"], "nevhodne osvetleni")
        self.assertIsNone(processor.deepface)
        self.evaluator.net.forward.assert_not_called()

    def test_detection_stays_small_but_saved_sample_keeps_original_resolution(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        settings = Settings(rtsp_url="", data_dir=Path(directory), embedding_size=3, detection_width=320)
        processor = FaceProcessor(settings)
        processor.detector = Mock()
        processor.detector.detect_faces.return_value = [{
            "box": (10, 10, 50, 50), "confidence": 0.99,
            "keypoints": {"left_eye": (25, 25), "right_eye": (45, 25), "nose": (35, 35),
                          "mouth_left": (27, 45), "mouth_right": (43, 45)},
        }]
        processor.occlusion = Mock()
        processor.occlusion.evaluate.return_value = {"occlusion_checked": True, "occluded": False}
        processor.deepface = Mock()
        processor.deepface.represent.return_value = [{"embedding": [1, 0, 0]}]
        frame = np.random.default_rng(6).integers(50, 200, (720, 1280, 3), dtype=np.uint8)
        observation = next(processor.detect(frame))
        self.assertEqual(processor.detector.detect_faces.call_args.args[0].shape[:2], (180, 320))
        self.assertEqual(observation.crop.shape[:2], (200, 200))
        candidate = processor.embed(observation)
        store = ProfileStore(settings)
        result = store.observe(candidate, datetime(2026, 11, 13, tzinfo=timezone.utc))
        self.assertEqual(result["status"], "created")
        image = cv2.imread(str(settings.data_dir / store.profiles[0]["face_samples"][0]["path"]))
        self.assertEqual(image.shape[:2], (200, 200))


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.settings = Settings(rtsp_url="", data_dir=Path(directory), embedding_size=3)
        self.store = ProfileStore(self.settings)
        self.processor = Mock()
        self.crop = np.random.default_rng(1).integers(50, 200, (120, 120, 3), dtype=np.uint8)
        self.current_quality = quality()
        self.vector = [1.0, 0.0, 0.0]
        self.face = FaceObservation(self.crop, (0, 0, 120, 120), 0.99, {})
        self.processor.detect.return_value = [self.face]
        self.processor.evaluate.side_effect = lambda _: self.current_quality
        self.processor.embed.side_effect = lambda _: self.candidate()
        self.pipeline = VisionPipeline(self.processor, self.store, self.settings)
        self.now = datetime(2026, 11, 13, tzinfo=timezone.utc)

    def candidate(self):
        return FaceCandidate(self.crop, self.face.box, self.current_quality.copy(), self.vector.copy())

    def step(self, seconds):
        return self.pipeline.process(None, self.now + timedelta(seconds=seconds), seconds)

    def seed_gallery(self):
        return self.store.observe(self.candidate(), self.now)["person_id"]

    def establish(self):
        for tick in (0, 0.5, 1.0, 1.5, 2.0):
            self.step(tick)
        self.assertEqual(len(self.store.profiles), 1)
        return self.store.profiles[0]["person_id"]

    def test_new_visitor_is_created_automatically_after_five_good_frames(self):
        for tick in (0, 0.5, 1.0, 1.5):
            self.step(tick)
            self.assertEqual(self.store.profiles, [])
        result = self.step(2.0)
        self.assertEqual(result.events[0]["status"], "created")
        self.assertEqual(len(self.store.profiles), 1)

    def test_borderline_distance_stays_uncertain_without_duplicate(self):
        self.seed_gallery()
        self.vector = [0.65, float(np.sqrt(1 - 0.65 ** 2)), 0.0]  # cosine distance 0.35
        match = self.store.match(self.vector)
        self.assertIsNone(match.index)
        self.assertAlmostEqual(match.distance, 0.35)
        self.assertTrue(match.ambiguous)
        for tick in range(15):
            self.step(tick * 0.5)
        self.assertEqual(len(self.store.profiles), 1)
        self.assertIsNone(next(iter(self.pipeline.tracker.tracks.values())).person_id)

    def test_far_away_new_visitor_still_gets_a_separate_profile(self):
        old = self.seed_gallery()
        self.vector = [0.0, 1.0, 0.0]
        for tick in (0, 0.5, 1.0, 1.5, 2.0):
            self.step(tick)
        self.assertEqual(len(self.store.profiles), 2)
        self.assertNotEqual(next(iter(self.pipeline.tracker.tracks.values())).person_id, old)

    def test_covered_face_never_creates_person_and_clears_previous_evidence(self):
        self.step(0)
        self.step(0.5)
        self.current_quality = quality(usable=False, occluded=True, rejection_reason="zakryty oblicej")
        for tick in (1, 1.5, 2):
            result = self.step(tick)
            self.assertIn("zakryty", result.labels[0][1])
        self.assertEqual(self.store.profiles, [])
        self.assertEqual(self.processor.embed.call_count, 2)
        self.current_quality = quality()
        for tick in (2.5, 3, 3.5, 4):
            self.step(tick)
        self.assertEqual(self.store.profiles, [])
        self.step(4.5)
        self.assertEqual(len(self.store.profiles), 1)

    def test_known_person_with_covered_face_cannot_update_samples_or_last_seen(self):
        person_id = self.establish()
        original = self.store.profiles[0].copy()
        before = self.processor.embed.call_count
        self.current_quality = quality(usable=False, occluded=True, rejection_reason="zakryty oblicej")
        result = self.step(3)
        self.assertIn(person_id, result.labels[0][1])
        self.assertIn("zakryty", result.labels[0][1])
        self.assertEqual(self.processor.embed.call_count, before)
        self.assertEqual(self.store.profiles[0], original)

    def test_weak_quality_can_match_existing_person_but_cannot_enroll_a_new_one(self):
        person_id = self.seed_gallery()
        self.current_quality = quality(score=0.70)
        self.step(0)
        self.step(0.5)
        self.assertEqual(next(iter(self.pipeline.tracker.tracks.values())).person_id, person_id)
        self.pipeline.tracker.tracks.clear()
        self.vector = [0, 1, 0]
        for tick in range(10):
            self.step(1 + tick * 0.5)
        self.assertEqual(len(self.store.profiles), 1)

    def test_overexposed_new_person_is_deferred(self):
        self.current_quality = quality(well_exposed=False)
        for tick in range(10):
            self.step(tick * 0.5)
        self.assertEqual(self.store.profiles, [])

    def test_five_frames_alone_are_not_enough_without_minimum_duration(self):
        self.settings = replace(self.settings, recognition_interval=0)
        self.pipeline = VisionPipeline(self.processor, self.store, self.settings)
        for tick in (0, 0.1, 0.2, 0.3, 0.4):
            self.step(tick)
        self.assertEqual(self.store.profiles, [])
        self.step(2)
        self.assertEqual(len(self.store.profiles), 1)

    def test_new_person_waits_for_at_least_one_front_view(self):
        self.current_quality = quality(view="left")
        for tick in range(8):
            self.step(tick * 0.5)
        self.assertEqual(self.store.profiles, [])
        track = next(iter(self.pipeline.tracker.tracks.values()))
        self.assertLessEqual(len(track.evidence), self.settings.identity_observations)
        self.current_quality = quality(view="front")
        self.step(4)
        self.assertEqual(len(self.store.profiles), 1)

    def test_missing_detection_clears_duration_and_front_view_evidence(self):
        self.step(0)
        self.processor.detect.return_value = []
        self.step(0.5)
        track = next(iter(self.pipeline.tracker.tracks.values()))
        self.assertEqual(track.evidence, [])
        self.assertIsNone(track.evidence_started)
        self.assertFalse(track.evidence_front)

    def test_poor_frame_interrupts_existing_person_confirmation(self):
        self.seed_gallery()
        self.step(0)
        self.current_quality = quality(usable=False)
        self.step(0.5)
        self.current_quality = quality()
        self.step(1)
        self.assertIsNone(next(iter(self.pipeline.tracker.tracks.values())).person_id)
        self.step(1.5)
        self.assertIsNotNone(next(iter(self.pipeline.tracker.tracks.values())).person_id)

    def test_return_after_track_expiry_matches_original_person_without_duplicate(self):
        person_id = self.establish()
        self.processor.detect.return_value = []
        self.step(2.5)
        self.step(4.5)
        self.assertEqual(self.pipeline.tracker.tracks, {})
        self.processor.detect.return_value = [self.face]
        self.step(5)
        self.step(5.5)
        self.assertEqual(next(iter(self.pipeline.tracker.tracks.values())).person_id, person_id)
        self.assertEqual(len(self.store.profiles), 1)

    def test_inconsistent_vectors_restart_the_new_person_series(self):
        for tick in range(12):
            self.vector = [1, 0, 0] if tick % 2 else [0, 1, 0]
            self.step(tick * 0.5)
        self.assertEqual(self.store.profiles, [])
        track = next(iter(self.pipeline.tracker.tracks.values()))
        self.assertEqual(len(track.evidence), 1)
        self.assertEqual(track.evidence_started, 5.5)


if __name__ == "__main__":
    unittest.main()
