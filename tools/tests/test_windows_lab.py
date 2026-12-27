"""Safety and capture invariants of the native Windows service launcher."""
import argparse
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import windows_lab as lab


def temporary_directory():
    root = lab.ROOT / "nl_lab/runtime/test_temp"
    root.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=root)


class CaptureTests(unittest.TestCase):
    def test_runtime_cannot_create_directories_in_original_capture(self):
        with temporary_directory() as directory:
            capture = Path(directory) / "immutable_capture"
            capture.mkdir()
            marker = capture / "original.txt"
            marker.write_text("original bytes", encoding="utf-8")
            for runtime in (capture, capture / "nested" / "runtime"):
                with self.subTest(runtime=runtime), self.assertRaisesRegex(ValueError, "outside the original capture"):
                    lab.runtime_paths(runtime, capture)
                self.assertEqual(list(capture.iterdir()), [marker])
                self.assertEqual(marker.read_text(encoding="utf-8"), "original bytes")

    def test_runtime_ancestor_does_not_modify_original_capture(self):
        with temporary_directory() as directory:
            runtime = Path(directory)
            capture = runtime / "immutable_capture"
            capture.mkdir()
            marker = capture / "original.txt"
            marker.write_text("original bytes", encoding="utf-8")
            lab.runtime_paths(runtime, capture)
            self.assertEqual(list(capture.iterdir()), [marker])
            self.assertTrue((runtime / "replay").is_dir())

    def test_hash_inventory_cannot_escape_capture(self):
        with temporary_directory() as directory:
            root = Path(directory)
            capture = root / "capture"
            capture.mkdir()
            external = root / "outside"
            external.write_text("private", encoding="utf-8")
            manifest = {"capture_format": 2, "one_hour_history_available": True,
                        "files_sha256": {"../outside": lab.file_hash(external), "snapshot/x": "bad"}}
            with patch("nl2promql.capture.load_capture", return_value=(None, manifest)):
                with self.assertRaisesRegex(ValueError, "Missing or changed"):
                    lab.verify_capture(capture)

    def test_unverified_snapshot_file_is_rejected(self):
        with temporary_directory() as directory:
            capture = Path(directory)
            block = capture / "snapshot" / "block"
            block.mkdir(parents=True)
            (block / "meta.json").write_text("{}", encoding="utf-8")
            (block / "extra").write_text("unverified", encoding="utf-8")
            manifest = {"capture_format": 2, "one_hour_history_available": True,
                        "files_sha256": {"snapshot/block/meta.json": lab.file_hash(block / "meta.json")}}
            with patch("nl2promql.capture.load_capture", return_value=(None, manifest)):
                with self.assertRaisesRegex(ValueError, "outside its verified inventory"):
                    lab.verify_capture(capture)


class ProcessTests(unittest.TestCase):
    def test_pid_reuse_is_not_managed(self):
        record = {"identity": {"pid": 52, "created_ticks": 100, "executable": "python.exe"}}
        actual = dict(record["identity"], created_ticks=200)
        with patch.object(lab, "process_identity", return_value=actual):
            self.assertFalse(lab.managed_alive(record))

    def test_stop_skips_changed_identity_and_preserves_unmanaged(self):
        state = {"web": {"identity": {"pid": 52, "created_ticks": 100, "executable": "python.exe"}}}
        with temporary_directory() as directory, patch.object(lab, "managed_alive", return_value=False), patch.object(lab, "_windows_process") as process:
            result = lab.stop_managed(Path(directory), state)
        process.assert_not_called()
        self.assertEqual(result["already_stopped_or_identity_changed"], ["web"])
        self.assertTrue(result["unmanaged_services_preserved"])

    def test_web_does_not_take_over_unknown_port(self):
        args = argparse.Namespace(port=8765, replay_port=9091, capture_dir=Path("capture"), no_model=True, model="unused")
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=True), patch.object(lab, "launch") as launch:
            with self.assertRaisesRegex(RuntimeError, "unmanaged process"):
                lab.start_web(args, Path(directory), {})
        launch.assert_not_called()

    def test_web_launches_current_engine_without_model_by_default(self):
        args = argparse.Namespace(port=8765, replay_port=9091, capture_dir=Path("capture"), no_model=True, model="unused")
        state = {}
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=False), patch.object(lab, "launch", return_value={"identity": {"pid": 52}}) as launch, patch.object(lab, "wait_ready", return_value={"engine_version": "4.0.0"}):
            lab.start_web(args, Path(directory), state)
        command = launch.call_args.args[2]
        self.assertIn("nl2promql_v4.web", command)
        self.assertNotIn("--model", command)
        self.assertEqual(state["web"]["settings"]["application_module"], "nl2promql_v4.web")

    def test_web_passes_both_base_and_ft_models(self):
        args = argparse.Namespace(port=8765, replay_port=9091, capture_dir=Path("capture"),
                                  no_model=False, model="qwen2.5:3b-instruct-q4_k_m", model_ft="nt539-intent-qwen25-3b-ft")
        state = {}
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=False), patch.object(lab, "launch", return_value={"identity": {"pid": 52}}) as launch, patch.object(lab, "wait_ready", return_value={"engine_version": "4.0.0"}):
            lab.start_web(args, Path(directory), state)
        command = launch.call_args.args[2]
        self.assertIn("--model", command)
        self.assertIn("qwen2.5:3b-instruct-q4_k_m", command)
        self.assertIn("--model-ft", command)
        self.assertIn("nt539-intent-qwen25-3b-ft", command)
        self.assertEqual(state["web"]["settings"]["model"], "qwen2.5:3b-instruct-q4_k_m")
        self.assertEqual(state["web"]["settings"]["model_ft"], "nt539-intent-qwen25-3b-ft")

    def test_web_never_silently_reuses_previous_engine(self):
        args = argparse.Namespace(port=8765, replay_port=9091, capture_dir=Path("capture"), no_model=True, model="unused")
        state = {"web": {"identity": {"pid": 52}, "settings": {
            "capture_dir": str(Path("capture").resolve()), "port": 8765, "replay_port": 9091,
            "model": None, "application_module": "nl2promql_v2.web"}}}
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=True), patch.object(lab, "managed_alive", return_value=True), patch.object(lab, "launch") as launch:
            with self.assertRaisesRegex(RuntimeError, "different application version"):
                lab.start_web(args, Path(directory), state)
        launch.assert_not_called()

    def test_custom_ollama_model_is_never_pulled_when_missing(self):
        args = argparse.Namespace(model="nt539-intent-qwen25-3b-ft", ollama_exe=None)
        def response(url, path, timeout=15):
            return {"version": "0.0.test"} if path == "/api/version" else {"models": []}
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=True), patch.object(lab, "api", side_effect=response), patch.object(lab, "urlopen") as pull:
            with self.assertRaisesRegex(RuntimeError, "ollama create nt539-intent-qwen25-3b-ft"):
                lab.start_ollama(args, Path(directory), {})
        pull.assert_not_called()

    def test_replay_reuses_only_after_frozen_values_are_verified(self):
        args = argparse.Namespace(replay_port=9091, capture_dir=Path("capture"))
        with temporary_directory() as directory, patch.object(lab, "port_in_use", return_value=True), patch.object(lab, "verify_replay", side_effect=ValueError("different capture")), patch.object(lab, "launch") as launch:
            with self.assertRaisesRegex(ValueError, "different capture"):
                lab.start_replay(args, Path(directory), {}, Path("prometheus.exe"))
        launch.assert_not_called()

    def test_runtime_and_temp_paths_stay_on_selected_drive(self):
        with temporary_directory() as directory:
            runtime = lab.runtime_paths(directory)
            environment = lab.child_environment(runtime)
            for name in ("TEMP", "TMP", "TMPDIR"):
                self.assertEqual(Path(environment[name]).parent, runtime)
            self.assertEqual(environment["PYTHONDONTWRITEBYTECODE"], "1")

    @unittest.skipUnless(sys.platform == "win32", "Native Windows process identity")
    def test_process_identity_matches_current_process(self):
        import os
        identity = lab.process_identity(os.getpid())
        self.assertEqual(identity["pid"], os.getpid())
        self.assertGreater(identity["created_ticks"], 0)
        self.assertEqual(identity["executable"], os.path.normcase(str(Path(sys.executable).resolve())))


if __name__ == "__main__":
    unittest.main()
