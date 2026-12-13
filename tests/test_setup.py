import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import soe_setup  # noqa: E402


class ModelChoiceTests(unittest.TestCase):
    def test_big_gpu_gets_large_models(self):
        models = soe_setup.choose_models({"memory_gb": 16, "nvidia_gb": 12})
        self.assertEqual(models["vision"], soe_setup.VISION_LARGE)
        self.assertEqual(models["speech"], soe_setup.SPEECH_GPU)

    def test_16gb_mac_gets_large_vision_and_cpu_speech(self):
        models = soe_setup.choose_models({"memory_gb": 16, "nvidia_gb": 0, "apple_silicon": True})
        self.assertEqual(models["vision"], soe_setup.VISION_LARGE)
        self.assertEqual(models["speech"], soe_setup.SPEECH_CPU)

    def test_small_machine_gets_small_vision(self):
        models = soe_setup.choose_models({"memory_gb": 8, "nvidia_gb": 0})
        self.assertEqual(models["vision"], soe_setup.VISION_SMALL)

    def test_saved_choice_applies_without_overriding_env(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(soe_setup, "_choice_file", return_value=Path(folder) / "setup.json"):
            soe_setup.save_choice({"vision": soe_setup.VISION_SMALL, "speech": soe_setup.SPEECH_GPU})
            env = {}
            soe_setup.apply_saved_choice(env)
            self.assertEqual(env["SOE_OLLAMA_MODEL"], soe_setup.VISION_SMALL)
            self.assertEqual(env["SOE_WHISPER_GPU_MODEL"], soe_setup.SPEECH_GPU)
            env = {"SOE_OLLAMA_MODEL": "custom:1b"}
            soe_setup.apply_saved_choice(env)
            self.assertEqual(env["SOE_OLLAMA_MODEL"], "custom:1b")


class DownloadSafetyTests(unittest.TestCase):
    def test_only_official_https_hosts(self):
        self.assertTrue(soe_setup.safe_download_url("https://ollama.com/download/OllamaSetup.exe"))
        self.assertTrue(soe_setup.safe_download_url("https://release-assets.githubusercontent.com/x"))
        self.assertFalse(soe_setup.safe_download_url("http://ollama.com/download/OllamaSetup.exe"))
        self.assertFalse(soe_setup.safe_download_url("https://ollama.com.evil.example/OllamaSetup.exe"))

    def test_unsigned_windows_installer_is_rejected(self):
        fake = SimpleNamespace(returncode=0, stdout="NotSigned|", stderr="")
        with mock.patch.object(soe_setup, "_run", return_value=fake):
            with self.assertRaises(RuntimeError):
                soe_setup.verify_windows_signature(Path("OllamaSetup.exe"))

    def test_signed_windows_installer_passes(self):
        fake = SimpleNamespace(returncode=0, stdout="Valid|CN=Ollama Inc., O=Ollama Inc.", stderr="")
        with mock.patch.object(soe_setup, "_run", return_value=fake):
            soe_setup.verify_windows_signature(Path("OllamaSetup.exe"))

    def test_mac_app_from_another_developer_is_rejected(self):
        ok = SimpleNamespace(returncode=0, stdout="", stderr="Authority=Developer ID Application: Someone Else (ABC)")
        with mock.patch.object(soe_setup, "_run", return_value=ok):
            with self.assertRaises(RuntimeError):
                soe_setup.verify_mac_signature(Path("Ollama.app"))


class FakeIngest:
    DEFAULT_VISUAL_AI_MODEL = "qwen3.5:9b"

    def __init__(self, installed=False, ready=False, models=None):
        self.installed, self.ready, self.pulled = installed, ready, []
        self.models = list(models if models is not None else (["qwen3.5:9b"] if ready else []))
        self.state = {}

    def ollama_api_tags(self, timeout=2.0):
        if not self.installed:
            raise OSError("not running")
        return {"models": [{"name": name} for name in self.models]}

    def inspect_visual_ai(self, timeout=2.0):
        return {"ready": self.ready, "server_ready": self.installed}

    def ollama_binary_path(self):
        return "/opt/ollama" if self.installed else None

    def set_visual_ai_setup_state(self, **updates):
        self.state.update(updates)

    def run_visual_ai_setup(self, allow_download=False):
        self.pulled.append((self.DEFAULT_VISUAL_AI_MODEL, allow_download))
        self.state.update(status="ready")

    def visual_ai_setup_snapshot(self):
        return dict(self.state)


class RunSetupTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patches = [
            mock.patch.object(soe_setup, "_choice_file", return_value=Path(self.folder.name) / "setup.json"),
            mock.patch.object(soe_setup, "machine_profile", return_value={"memory_gb": 8, "nvidia_gb": 0}),
            mock.patch.object(soe_setup, "speech_model_ready", return_value=False),
            mock.patch.object(soe_setup, "fetch_speech_model"),
            mock.patch.dict(os.environ, {}, clear=False),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_installs_ollama_then_pulls_sized_model_and_speech(self):
        ingest = FakeIngest(installed=False)

        def fake_install(progress):
            progress(50)
            ingest.installed = True

        with mock.patch.object(soe_setup, "install_ollama", side_effect=fake_install) as install:
            soe_setup.run_setup(ingest)
        install.assert_called_once()
        self.assertEqual(ingest.pulled, [(soe_setup.VISION_SMALL, True)])
        soe_setup.fetch_speech_model.assert_called_once_with(soe_setup.SPEECH_CPU)
        self.assertEqual(soe_setup.snapshot()["status"], "ready")
        self.assertEqual(soe_setup.load_choice()["vision"], soe_setup.VISION_SMALL)

    def test_keeps_a_vision_model_that_already_works(self):
        ingest = FakeIngest(installed=True, ready=True)
        with mock.patch.object(soe_setup, "install_ollama") as install:
            soe_setup.run_setup(ingest)
        install.assert_not_called()
        self.assertEqual(ingest.pulled, [("qwen3.5:9b", True)])

    def test_reuses_any_model_already_downloaded(self):
        ingest = FakeIngest(installed=True, models=["llama3:8b", "qwen3.5:4b"])
        with mock.patch.object(soe_setup, "machine_profile", return_value={"memory_gb": 32, "nvidia_gb": 12}), \
                mock.patch.object(soe_setup, "install_ollama") as install:
            soe_setup.run_setup(ingest)
            result = soe_setup.plan(ingest)
        install.assert_not_called()
        self.assertEqual(ingest.pulled, [("qwen3.5:4b", True)])  # verify only; already installed
        self.assertEqual(soe_setup.load_choice()["vision"], "qwen3.5:4b")
        self.assertTrue(result["steps"][1]["ready"])

    def test_skips_speech_model_already_downloaded(self):
        ingest = FakeIngest(installed=True, ready=True)
        with mock.patch.object(soe_setup, "speech_model_ready", return_value=True):
            soe_setup.run_setup(ingest)
            self.assertFalse(soe_setup.plan(ingest)["needed"])
        soe_setup.fetch_speech_model.assert_not_called()

    def test_failed_install_reports_error(self):
        ingest = FakeIngest(installed=False)
        with mock.patch.object(soe_setup, "install_ollama", side_effect=RuntimeError("bad signature")):
            soe_setup.run_setup(ingest)
        self.assertEqual(soe_setup.snapshot()["status"], "error")
        self.assertIn("bad signature", soe_setup.snapshot()["error"])
        self.assertEqual(ingest.pulled, [])

    def test_plan_lists_what_is_missing_and_downloads_nothing(self):
        ingest = FakeIngest(installed=True, ready=False)
        result = soe_setup.plan(ingest)
        self.assertTrue(result["needed"])
        self.assertEqual([step["ready"] for step in result["steps"]], [True, False, False])
        soe_setup.fetch_speech_model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
