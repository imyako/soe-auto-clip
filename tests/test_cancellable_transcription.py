from __future__ import annotations

import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soe_clip_factory


class FakeAudio:
    def __init__(self, sample_count: int):
        self.sample_count = sample_count

    def __len__(self) -> int:
        return self.sample_count

    def __getitem__(self, item):
        if isinstance(item, slice):
            start, stop, step = item.indices(self.sample_count)
            return FakeAudio(len(range(start, stop, step)))
        raise TypeError("FakeAudio only supports slices")


class CancellableTranscriptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.audio = FakeAudio(31 * 16000)
        self.chunk_sizes: list[int] = []
        self.languages: list[str | None] = []
        self.model_loads: list[tuple[str, str]] = []

        class FakeWhisperModel:
            def __init__(inner_self, model_name, device, compute_type):
                self.model_loads.append((device, compute_type))
                inner_self.model_name = model_name
                inner_self.device = device
                inner_self.compute_type = compute_type

            def transcribe(inner_self, chunk, **kwargs):
                self.chunk_sizes.append(len(chunk))
                self.languages.append(kwargs.get("language"))
                segment = types.SimpleNamespace(
                    start=0.1,
                    end=0.8,
                    text="test moment",
                    words=[
                        types.SimpleNamespace(word="test", start=0.2, end=0.4)
                    ],
                )
                info = types.SimpleNamespace(language="en")
                return iter([segment]), info

        whisper_module = types.ModuleType("faster_whisper")
        whisper_module.__path__ = []
        whisper_module.WhisperModel = FakeWhisperModel
        audio_module = types.ModuleType("faster_whisper.audio")
        audio_module.decode_audio = lambda _path, sampling_rate: self.audio

        self.fake_modules = {
            "faster_whisper": whisper_module,
            "faster_whisper.audio": audio_module,
        }

    def test_long_audio_is_transcribed_in_bounded_windows_with_absolute_timestamps(self):
        with patch.dict(sys.modules, self.fake_modules), patch(
            "soe_clip_factory.check_process_cancelled"
        ):
            segments, words, language = soe_clip_factory.transcribe(
                Path("fake-source.wav")
            )

        self.assertEqual(self.chunk_sizes, [5 * 16000, 5 * 16000, 5 * 16000, 5 * 16000, 5 * 16000, 5 * 16000, 1 * 16000])
        self.assertEqual(self.languages, [None, "en", "en", "en", "en", "en", "en"])
        self.assertEqual(language, "en")
        self.assertEqual([round(item.start, 1) for item in segments], [0.1, 5.1, 10.1, 15.1, 20.1, 25.1, 30.1])
        self.assertEqual([round(item["start"], 1) for item in words], [0.2, 5.2, 10.2, 15.2, 20.2, 25.2, 30.2])

    def test_two_sources_reuse_model_but_reset_language_and_offsets(self):
        with (
            patch.dict(sys.modules, self.fake_modules),
            patch("soe_clip_factory._cuda_is_definitely_absent", return_value=False),
        ):
            result_one = soe_clip_factory.transcribe(Path("first.wav"))
            result_two = soe_clip_factory.transcribe(Path("second.wav"))
        self.assertEqual(self.model_loads, [("cuda", "float16")])
        self.assertEqual([i for i, lang in enumerate(self.languages) if lang is None], [0, 7])
        self.assertEqual(result_one, result_two)

    def test_scan_and_live_workers_do_not_share_whisper_instance(self):
        errors = []

        def worker():
            try:
                soe_clip_factory.transcribe(Path("independent-live.wav"))
            except Exception as exc:
                errors.append(str(exc))

        with (
            patch.dict(sys.modules, self.fake_modules),
            patch("soe_clip_factory._cuda_is_definitely_absent", return_value=True),
        ):
            soe_clip_factory.transcribe(Path("first.wav"))
            live = threading.Thread(target=worker)
            live.start()
            live.join(timeout=5)
            self.assertFalse(live.is_alive())
            soe_clip_factory.transcribe(Path("second.wav"))
        self.assertEqual(errors, [])
        self.assertEqual(self.model_loads, [("cpu", "int8"), ("cpu", "int8")])

    def test_a_failed_warm_cuda_model_is_replaced_after_cpu_fallback(self):
        factory = self.fake_modules["faster_whisper"].WhisperModel
        original_transcribe = factory.transcribe
        failed = set()

        def fail_one_warm_model(model, *args, **kwargs):
            if model.device == "cuda" and model in failed:
                raise RuntimeError("device reset")
            return original_transcribe(model, *args, **kwargs)

        with (
            patch.dict(sys.modules, self.fake_modules),
            patch("soe_clip_factory._cuda_is_definitely_absent", return_value=False),
            patch.object(factory, "transcribe", fail_one_warm_model),
        ):
            soe_clip_factory.transcribe(Path("first.wav"))
            failed.add(soe_clip_factory._WHISPER_CACHE.model)
            soe_clip_factory.transcribe(Path("second.wav"))
            soe_clip_factory.transcribe(Path("third.wav"))
        self.assertEqual(self.model_loads, [("cuda", "float16"), ("cpu", "int8"), ("cuda", "float16")])

    def test_cancel_between_windows_stops_before_transcribing_the_next_window(self):
        checks = 0

        def cancel_before_second_window() -> None:
            nonlocal checks
            checks += 1
            # Checks: model setup, before and after decode, first window,
            # yielded segment, and end of the first window. Stop before the next window.
            if checks == 6:
                raise InterruptedError("Scan cancelled by user.")

        with patch.dict(sys.modules, self.fake_modules), patch(
            "soe_clip_factory.check_process_cancelled",
            side_effect=cancel_before_second_window,
        ):
            with self.assertRaisesRegex(InterruptedError, "Scan cancelled by user"):
                soe_clip_factory.transcribe(Path("fake-source.wav"))

        self.assertEqual(self.chunk_sizes, [5 * 16000])


if __name__ == "__main__":
    unittest.main()
