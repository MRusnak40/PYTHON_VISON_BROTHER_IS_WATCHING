"""Regrese EDGE bez kamery a biometrických dat: optický tok, řízení a vlákna.

Spuštění z kořene: python -m unittest discover -s tests -v
"""

import os
import unittest
from datetime import datetime, timezone
from threading import Event, RLock
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from edge import main as application
from edge.config.settings import Settings, SettingsError, load_settings
from edge.vision.faces import FaceObservation, FaceProcessor
from edge.vision.live import LiveWorker, ProcessingInput
from edge.vision.pipeline import VisionPipeline
from edge.vision.tracking import PreviewTracker, Track
from edge.vision.targets import TargetMatcher
from edge.vision.recognition import RecognitionPool, PreparedFace


NOW = datetime(2026, 11, 13, tzinfo=timezone.utc)


def make_pipeline(**options):
    settings = Settings(rtsp_url="", **options)
    face = SimpleNamespace(box=(40, 30, 80, 80))
    processor = Mock()
    processor.detect.return_value = [face]
    processor.evaluate.return_value = {"usable": True, "score": 0.9, "view": "front"}
    processor.embed.return_value = SimpleNamespace(embedding=[1.0, 0.0], quality=processor.evaluate.return_value)
    store = Mock()
    store.match.return_value = (None, None, False)
    return VisionPipeline(processor, store, settings), settings


class AsyncIdentityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(rtsp_url="", body_enabled=False)
        self.processor, self.store = Mock(), Mock()
        self.store.lock = RLock()
        self.store.profiles = [{"person_id": "person-0001"}]
        self.store.match.return_value = (0, 0.1, False)
        self.quality = {"usable": True, "score": 0.9, "well_exposed": True}
        self.processor.evaluate.return_value = self.quality
        self.candidate = SimpleNamespace(quality=self.quality, embedding=[1.0, 0.0])
        self.pipeline = VisionPipeline(self.processor, self.store, self.settings)
        self.frame = np.zeros((480, 640, 3), np.uint8)

    def test_delayed_matches_vote_by_capture_time_without_widening_window(self):
        track = Track(1, (100, 100, 80, 100), 10)
        self.pipeline.tracker.tracks[1] = track
        track.match_history = [(10, "person-0001", 0.9)]
        result = self.pipeline._resolve(track, Mock(), NOW, 13, 11.5, self.candidate)
        self.assertEqual(result["status"], "bound")
        track.person_id, track.identity_locked = None, False
        track.match_history = [(10, "person-0001", 0.9)]
        self.assertIsNone(self.pipeline._resolve(track, Mock(), NOW, 15, 13.5, self.candidate))

    def test_target_votes_use_capture_time_and_survive_only_short_safe_gaps(self):
        store = SimpleNamespace(lock=RLock(), revision=1, entries=[{}],
                                match=lambda _: ({"target_id": "test", "name": "test"}, 0.1, False))
        matcher = TargetMatcher(store, self.settings)
        face = SimpleNamespace(box=(100, 100, 80, 100))
        track, _ = self.pipeline.tracker.update([face], 10, self.frame.shape)[0]
        for timestamp in (10.5, 11, 11.5):
            self.pipeline.tracker.update([face], timestamp, self.frame.shape)
        self.assertIsNone(matcher.check(track, self.candidate, "camera", NOW, 11.5, 10))
        for timestamp in (12, 12.5, 13):
            self.pipeline.tracker.update([face], timestamp, self.frame.shape)
        self.assertEqual(matcher.check(track, self.candidate, "camera", NOW, 13, 11.5)["status"], "target_found")
        self.pipeline.tracker.update([], 13.2, self.frame.shape)
        matcher.sync(track)
        self.assertEqual(track.target_result["state"], "confirmed")
        self.pipeline.tracker.update([], 14.2, self.frame.shape)
        matcher.sync(track)
        self.assertIsNone(track.target_result)

    def test_unconfirmed_heads_get_native_regions_and_stale_bodies_do_not(self):
        for index, x in enumerate((100, 400), 1):
            self.pipeline.tracker.tracks[index] = Track(index, (x, 100, 30, 40), 10,
                                                        head_box=(x, 100, 30, 40))
        self.assertEqual(len(self.pipeline._tracking_regions(self.frame, 10.1)), 2)
        self.pipeline.tracker.tracks.clear()
        self.pipeline.person_tracker.tracks[1] = Track(1, (50, 50, 180, 400), 10,
                                                      head_box=(100, 100, 30, 40))
        self.assertTrue(self.pipeline._tracking_regions(self.frame, 10.1))
        self.assertFalse(self.pipeline._tracking_regions(self.frame, 12))

    def test_slow_full_scan_leaves_next_frame_for_regional_detection(self):
        self.pipeline.face_recognition_enabled = False
        clock = [0.0]
        self.processor.detect.side_effect = lambda *args, **kwargs: (clock.__setitem__(0, clock[0] + 0.4) or [])
        with patch("edge.vision.pipeline.perf_counter", side_effect=lambda: clock[0]):
            self.pipeline.process(self.frame, NOW, 10)
            self.pipeline.process(self.frame, NOW, 10.45)
        self.assertTrue(self.processor.detect.call_args_list[0].kwargs["full_scan"])
        self.assertFalse(self.processor.detect.call_args_list[1].kwargs["full_scan"])

    def test_preview_gap_keeps_original_source_and_expires(self):
        track = Track(1, (100, 100, 80, 100), 10, person_id="person-0001", identity_locked=True)
        self.pipeline.tracker.tracks[1] = track
        worker = LiveWorker(self.pipeline, self.settings)
        worker.job.value = ProcessingInput("default", None, self.frame, 10, 0)
        worker._publish([(track.box, "T1 person-0001", "confirmed")], 10, self.frame, 0)
        self.pipeline.tracker.update([], 10.2, self.frame.shape)
        worker._publish([], 10.2, np.ones_like(self.frame), 0)
        snapshot, source = worker.preview_snapshot()
        self.assertTrue(snapshot.labels)
        self.assertEqual(snapshot.published_at, 10)
        self.assertIs(source, self.frame)
        self.pipeline.tracker.update([], 11.2, self.frame.shape)
        worker._publish([], 11.2, self.frame, 0)
        self.assertFalse(worker.snapshot().labels)

    def test_first_quality_model_preparation_refreshes_the_embedding_input(self):
        entered, released = Event(), Event()
        processor = Mock()
        processor.eyes = SimpleNamespace(interval=0)
        calls = []

        def evaluate(face):
            calls.append(face)
            if len(calls) == 1:
                entered.set()
                released.wait(2)
            return self.quality

        processor.evaluate.side_effect = evaluate
        processor.embed.return_value = self.candidate
        pool = RecognitionPool(self.settings, lambda: processor)
        key = ("camera", 1, 0)
        old = FaceObservation(self.frame, (100, 100, 80, 100), 0.99, {})
        fresh = FaceObservation(np.ones_like(self.frame), old.box, 0.99, {})
        try:
            self.assertTrue(pool.submit(key, (old, NOW, monotonic() - 1)))
            self.assertTrue(entered.wait(2))
            captured = monotonic()
            pool.refresh(key, fresh, NOW, captured)
            released.set()
            with pool.condition:
                self.assertTrue(pool.condition.wait_for(lambda: key in pool.results, timeout=2))
            result = pool.take_result(key)
            self.assertEqual(result.seen_at, captured)
            self.assertIs(result.observation.crop, fresh.crop)
        finally:
            released.set()
            pool.close()

    def test_old_result_still_cannot_confirm_identity(self):
        track = Track(1, (100, 100, 80, 100), 13)
        face = Mock()
        recognizer = Mock(error=None)
        recognizer.take_result.return_value = PreparedFace(face, NOW, 10, self.candidate, 0.1, 1, False)
        self.pipeline.recognizer = recognizer
        self.assertEqual(self.pipeline._collect_recognition([(track, face)], 13), [])
        self.store.match.assert_not_called()
        self.assertIsNone(track.person_id)

    def test_ambiguous_crossing_releases_person_and_target(self):
        track = Track(1, (100, 100, 80, 100), 10, person_id="person-0001", identity_locked=True)
        track.target_result = {"state": "confirmed", "target_id": "test"}
        self.pipeline.tracker.tracks[1] = track
        faces = [SimpleNamespace(box=(x, 100, 80, 100)) for x in (98, 102)]
        self.assertEqual(self.pipeline.tracker.update(faces, 10.2, self.frame.shape), [])
        self.assertFalse(track.identity_locked)
        self.assertIsNone(track.target_result)


class PreviewTrackingTests(unittest.TestCase):
    def setUp(self):
        self.tracker = PreviewTracker(Settings(rtsp_url=""))
        self.frame = np.zeros((180, 320, 3), dtype=np.uint8)
        random = np.random.default_rng(42)
        self.frame[40:120, 50:130] = random.integers(20, 240, (80, 80, 3), dtype=np.uint8)
        self.labels = [((50, 40, 80, 80), "T1 cekam na identitu")]

    def shifted(self, x, y):
        return cv2.warpAffine(self.frame, np.float32([[1, 0, x], [0, 1, y]]), (320, 180))

    def test_motion_without_new_detection_and_without_modifying_source(self):
        original = self.frame.copy()
        self.tracker.update(self.frame, self.labels, 1, self.frame, 1)
        for step in (1, 2, 3):
            result = self.tracker.update(self.shifted(5 * step, 2 * step), self.labels,
                                         1, self.frame, 1 + 0.03 * step)
            self.assertEqual(len(result), 1)
            self.assertAlmostEqual(result[0][0][0], 50 + 5 * step, delta=0.7)
            self.assertAlmostEqual(result[0][0][1], 40 + 2 * step, delta=0.7)
        np.testing.assert_array_equal(original, self.frame)

    def test_late_detection_is_anchored_to_its_actual_source_frame(self):
        result = self.tracker.update(self.shifted(12, 5), self.labels, 1, self.frame, 1.2)
        self.assertAlmostEqual(result[0][0][0], 62, delta=0.7)

    def test_identity_text_update_does_not_jump_back_to_old_coordinates(self):
        self.tracker.update(self.frame, self.labels, 1, self.frame, 1)
        self.tracker.update(self.shifted(8, 0), self.labels, 1, self.frame, 1.1)
        labels = [(self.labels[0][0], "T1 person-0001")]
        result = self.tracker.update(self.shifted(10, 0), labels, 1, self.frame, 1.2)
        self.assertAlmostEqual(result[0][0][0], 60, delta=0.7)
        self.assertEqual(result[0][1], "T1 person-0001")

    def test_expired_empty_and_missing_source_results_clear_rectangles(self):
        for labels, source, timestamp in ((self.labels, self.frame, 2.01),
                                           ([], self.frame, 1.1), (self.labels, None, 1.1)):
            with self.subTest(timestamp=timestamp, empty=not labels):
                self.tracker.update(self.frame, self.labels, 1, self.frame, 1)
                self.assertEqual(self.tracker.update(self.frame, labels, 1, source, timestamp), [])

    def test_lost_texture_drops_rectangle_instead_of_inventing_motion(self):
        self.tracker.update(self.frame, self.labels, 1, self.frame, 1)
        result = self.tracker.update(np.zeros_like(self.frame), self.labels, 1, self.frame, 1.1)
        self.assertEqual(result, [])

    def test_resolution_change_clears_flow(self):
        self.tracker.update(self.frame, self.labels, 1, self.frame, 1)
        changed = np.zeros((240, 320, 3), dtype=np.uint8)
        self.assertEqual(self.tracker.update(changed, self.labels, 1, self.frame, 1.1), [])

    def test_downscaled_flow_returns_original_resolution_coordinates(self):
        source = cv2.resize(self.frame, (1280, 720))
        labels = [((200, 160, 320, 320), "T1 person-0001")]
        current = cv2.warpAffine(source, np.float32([[1, 0, 20], [0, 1, 8]]), (1280, 720))
        result = self.tracker.update(current, labels, 1, source, 1.1)
        self.assertAlmostEqual(result[0][0][0], 220, delta=1.5)
        self.assertAlmostEqual(result[0][0][1], 168, delta=1.5)

    def test_two_rectangles_follow_separate_movements(self):
        source = self.frame.copy()
        source[50:110, 210:270] = np.random.default_rng(9).integers(20, 240, (60, 60, 3), dtype=np.uint8)
        current = np.zeros_like(source)
        current[42:122, 55:135] = source[40:120, 50:130]
        current[53:113, 204:264] = source[50:110, 210:270]
        labels = self.labels + [((210, 50, 60, 60), "T2 person-0002")]
        result = self.tracker.update(current, labels, 1, source, 1.1)
        self.assertEqual(len(result), 2)
        self.assertAlmostEqual(result[0][0][0], 55, delta=0.7)
        self.assertAlmostEqual(result[1][0][0], 204, delta=0.7)


class VisionControlTests(unittest.TestCase):
    def test_detection_only_never_embeds_matches_or_updates_people(self):
        pipeline, _ = make_pipeline(face_recognition_enabled=False)
        result = pipeline.process(None, NOW, 1)
        self.assertIn("face rec vypnuto", result.labels[0][1])
        pipeline.processor.detect.assert_called_once()
        pipeline.processor.embed.assert_not_called()
        pipeline.store.match.assert_not_called()
        pipeline.store.update_person.assert_not_called()
        pipeline.store.touch.assert_not_called()
        self.assertEqual(result.events, [])

    def test_vision_off_skips_detection(self):
        pipeline, _ = make_pipeline(vision_enabled=False)
        self.assertEqual(pipeline.process(None, NOW, 1), ([], []))
        pipeline.processor.detect.assert_not_called()

    def test_reenable_does_not_reuse_old_person_binding(self):
        pipeline, _ = make_pipeline(face_recognition_enabled=False)
        pipeline.process(None, NOW, 1)
        old = next(iter(pipeline.tracker.tracks.values()))
        old.person_id = "person-0001"
        pipeline.configure(True, True)
        self.assertEqual(pipeline.tracker.tracks, {})
        pipeline.process(None, NOW, 2)
        current = next(iter(pipeline.tracker.tracks.values()))
        self.assertNotEqual(current.track_id, old.track_id)
        self.assertIsNone(current.person_id)

    def test_positions_are_published_before_embedding(self):
        pipeline, _ = make_pipeline()
        calls = []
        pipeline.publish_labels = lambda labels: calls.append(("positions", labels))
        pipeline.processor.embed.side_effect = lambda _: calls.append(("embedding", []))
        pipeline.process(None, NOW, 1)
        self.assertEqual([name for name, _ in calls], ["positions", "embedding"])
        self.assertEqual(calls[0][1][0][0], (40, 30, 80, 80))

    def test_processors_do_not_import_heavy_models_until_needed(self):
        import builtins
        actual_import = builtins.__import__

        def checked_import(name, *args, **kwargs):
            if name in ("mtcnn", "deepface"):
                raise AssertionError("disabled model imported")
            return actual_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=checked_import):
            processor = FaceProcessor(Settings(rtsp_url=""))
        self.assertIsNone(processor.detector)
        self.assertIsNone(processor.deepface)

    def test_each_lazy_model_is_loaded_only_once(self):
        detector, deepface = Mock(), Mock()
        detector.detect_faces.return_value = []
        deepface.represent.return_value = [{"embedding": [1.0, 0.0]}]
        mtcnn = SimpleNamespace(MTCNN=Mock(return_value=detector))
        with patch.dict("sys.modules", {"mtcnn": mtcnn, "deepface": SimpleNamespace(DeepFace=deepface)}):
            processor = FaceProcessor(Settings(rtsp_url=""))
            frame = np.zeros((120, 120, 3), dtype=np.uint8)
            face = FaceObservation(frame, (0, 0, 120, 120), 0.99, {}, {"usable": True})
            for _ in range(2):
                list(processor.detect(frame))
                self.assertIsNotNone(processor.embed(face))
        mtcnn.MTCNN.assert_called_once()
        deepface.build_model.assert_called_once_with("Facenet512")


class WorkerTests(unittest.TestCase):
    def test_rejects_unknown_or_invalid_commands_atomically(self):
        pipeline, settings = make_pipeline()
        worker = LiveWorker(pipeline, settings)
        for command in (None, {}, {"operation": "shell", "vision_enabled": False},
                        {"operation": "set_vision"},
                        {"operation": "set_vision", "face_recognition_enabled": "false"},
                        {"operation": "set_vision", "vision_enabled": 0},
                        {"operation": "set_vision", "vision_enabled": False, "extra": True}):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    worker.apply_command(command)
                self.assertTrue(worker.controls["vision_enabled"])
                self.assertTrue(worker.controls["face_recognition_enabled"])

    def test_partial_command_preserves_other_setting(self):
        pipeline, settings = make_pipeline()
        worker = LiveWorker(pipeline, settings)
        result = worker.apply_command({"operation": "set_vision", "face_recognition_enabled": False})
        self.assertEqual(result, {"status": "accepted", "vision_enabled": True,
                                  "face_recognition_enabled": False})
        self.assertTrue(pipeline.face_recognition_enabled)  # Aplikace až ve workeru.

    def test_snapshot_is_available_while_embedding_is_blocked_and_stop_clears_old_result(self):
        pipeline, settings = make_pipeline(process_interval=0.01)
        entered, release, disabled = Event(), Event(), Event()

        def embed(_):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test release missing")
            return None

        pipeline.processor.embed.side_effect = embed
        configure = pipeline.configure

        def apply(**controls):
            configure(**controls)
            disabled.set()

        pipeline.configure = apply
        worker = LiveWorker(pipeline, settings)
        frame = np.zeros((180, 320, 3), dtype=np.uint8)
        worker.start()
        try:
            worker.submit(frame, NOW, 1)
            self.assertTrue(entered.wait(2))
            snapshot, source = worker.preview_snapshot()
            self.assertEqual(len(snapshot.labels), 1)
            self.assertIs(source, frame)
            worker.apply_command({"operation": "set_vision", "vision_enabled": False})
            self.assertEqual(worker.snapshot().labels, [])
            worker.submit(frame, NOW, 2)
            release.set()
            self.assertTrue(disabled.wait(2))
        finally:
            release.set()
            worker.close()
        self.assertEqual(worker.snapshot().labels, [])
        self.assertIsNone(worker.snapshot().error)
        with self.assertRaises(RuntimeError):
            worker.apply_command({"operation": "set_vision", "vision_enabled": True})

    def test_slow_processing_does_not_add_another_full_pause(self):
        pipeline, settings = make_pipeline()
        pipeline.process = Mock(return_value=([], []))
        worker = LiveWorker(pipeline, settings)
        with patch.object(worker, "_take_pending", side_effect=[(None, NOW, 1), None]) as take, \
                patch("edge.vision.live.monotonic", side_effect=[10, 11, 12]):
            worker._run()
        self.assertEqual(take.call_args_list[1].args[0], 11.25)

    def test_latest_frame_replaces_pending_work(self):
        pipeline, settings = make_pipeline()
        worker = LiveWorker(pipeline, settings)
        worker.submit("old", NOW, 1)
        worker.submit("new", NOW, 2)
        self.assertEqual(worker._take_pending(0)[0], "new")
        self.assertEqual(worker.dropped, 1)


class ApplicationTests(unittest.TestCase):
    def test_gui_normal_exit_and_worker_error_both_cleanup_in_order(self):
        for error in (None, RuntimeError("private decoder message")):
            with self.subTest(error=type(error).__name__):
                settings = Settings(rtsp_url="")
                events = []
                source, worker, store = Mock(), Mock(), Mock()
                frame = np.zeros((120, 160, 3), dtype=np.uint8)
                source.reported_fps = 25.0
                source.read.return_value = frame
                worker.preview_snapshot.return_value = (([], 0, error), None)
                worker.snapshot.return_value = ([], 0, error)
                store.profiles = []
                source.close.side_effect = lambda: events.append("source")
                worker.close.side_effect = lambda: events.append("worker")
                store.flush.side_effect = lambda *a, **kw: events.append("flush")
                with patch.object(application, "load_settings", return_value=settings), \
                        patch.object(application, "ProfileStore", return_value=store), \
                        patch.object(application, "FaceProcessor"), \
                        patch.object(application, "RTSPSource", return_value=source), \
                        patch.object(application, "LiveWorker", return_value=worker), \
                        patch.object(application, "cv2") as gui:
                    gui.resize.return_value = frame.copy()
                    gui.waitKey.return_value = ord("q")
                    gui.destroyAllWindows.side_effect = lambda: events.append("windows")
                    self.assertEqual(application.main(), int(error is not None))
                self.assertEqual(events, ["source", "worker", "flush", "windows"])

    def test_headless_run_has_no_gui_calls_and_flushes_after_worker_close(self):
        settings = Settings(rtsp_url="", preview_enabled=False)
        events = []
        source, worker, store = Mock(), Mock(), Mock()
        source.reported_fps = 25.0
        source.read.side_effect = [np.zeros((20, 20, 3), dtype=np.uint8), KeyboardInterrupt()]
        worker.preview_snapshot.return_value = (([], 0, None), None)
        worker.snapshot.return_value = ([], 0, None)
        source.close.side_effect = lambda: events.append("source")
        worker.close.side_effect = lambda: events.append("worker")
        store.flush.side_effect = lambda *args, **kwargs: events.append("flush")
        store.profiles = []
        with patch.object(application, "load_settings", return_value=settings), \
                patch.object(application, "ProfileStore", return_value=store), \
                patch.object(application, "FaceProcessor"), \
                patch.object(application, "RTSPSource", return_value=source), \
                patch.object(application, "LiveWorker", return_value=worker), \
                patch.object(application, "cv2") as gui:
            self.assertEqual(application.main(), 0)
        self.assertEqual(events, ["source", "worker", "flush"])
        gui.namedWindow.assert_not_called()
        gui.imshow.assert_not_called()
        gui.waitKey.assert_not_called()
        gui.destroyAllWindows.assert_not_called()

    def test_application_command_is_forwarded_after_preparation(self):
        app = application.EdgeApplication()
        command = {"operation": "set_vision", "face_recognition_enabled": False}
        with self.assertRaises(RuntimeError):
            app.apply_command(command)
        app.worker = Mock()
        app.apply_command(command)
        app.worker.apply_command.assert_called_once_with(command)


class EnvironmentTests(unittest.TestCase):
    def load(self, changes):
        with patch.dict(os.environ, {"CAMERA_RTSP_URL": "rtsp://camera.invalid/live", **changes}, clear=True), \
                patch("edge.config.settings.load_dotenv"):
            return load_settings()

    def test_configuration_for_headless_smaller_device(self):
        settings = self.load({"EDGE_PREVIEW_ENABLED": "0", "EDGE_FACE_RECOGNITION_ENABLED": "false",
                              "EDGE_DETECTION_WIDTH": "640", "EDGE_PROCESS_INTERVAL": "0.5"})
        self.assertFalse(settings.preview_enabled)
        self.assertFalse(settings.face_recognition_enabled)
        self.assertEqual(settings.detection_width, 640)
        self.assertEqual(settings.process_interval, 0.5)

    def test_invalid_values_are_rejected(self):
        for name, value in (("EDGE_PREVIEW_ENABLED", "maybe"), ("EDGE_PROCESS_INTERVAL", "nan"),
                            ("EDGE_PROCESS_INTERVAL", "inf"), ("EDGE_PROCESS_INTERVAL", "0"),
                            ("EDGE_DETECTION_WIDTH", "-1"), ("EDGE_DETECTION_WIDTH", "3.5")):
            with self.subTest(name=name, value=value):
                with self.assertRaises(SettingsError):
                    self.load({name: value})


if __name__ == "__main__":
    unittest.main()
