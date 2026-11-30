from pathlib import Path
import threading
import unittest
from unittest.mock import Mock

from lab.common import load_json
from lab.scenarios import PROFILES, ScenarioManager, validate_request
from support import test_directory


class ScenarioTests(unittest.TestCase):
    def test_invalid_requests_do_not_touch_namespace_or_files(self):
        for request in ({"run_id": "../other", "profile": "smoke"},
                        {"run_id": "valid", "scenario": "arbitrary_command"},
                        {"run_id": "valid", "scenario": "normal", "duration": -1}):
            with self.subTest(request=request), self.assertRaises(ValueError):
                validate_request(request)

    def test_dataset_profile_has_more_than_one_hour_history(self):
        self.assertEqual(sum(seconds for _, seconds in PROFILES["dataset"]), 4800)
        self.assertEqual(PROFILES["dataset"][-1][0], "backup")

    def test_failed_scenario_restores_network_and_records_failure(self):
        with test_directory() as temporary:
            network = Mock()
            network.execute.side_effect = RuntimeError("link operation failed")
            manager = ScenarioManager(network, threading.Lock(), temporary, Mock())
            manager.submit({"run_id": "failed_run", "scenario": "interface_down", "duration": 15})
            manager.thread.join(timeout=3)
            self.assertFalse(manager.thread.is_alive())
            result = manager.status()
            self.assertEqual(result["status"], "failed")
            self.assertIn("link operation failed", result["error"])
            self.assertEqual(network.reset.call_count, 2)
            network.spawn.assert_not_called()
            stored = load_json(Path(temporary) / "runs" / "failed_run" / "run.json")
            self.assertEqual(stored["status"], "failed")

    def test_cancelled_run_restores_network(self):
        with test_directory() as temporary:
            network = Mock()
            manager = ScenarioManager(network, threading.Lock(), temporary, Mock())
            manager.state = {"run_id": "cancelled_run", "status": "running"}
            manager.cancel()
            manager._worker("cancelled_run", [("normal", 15)])
            self.assertEqual(manager.status()["status"], "cancelled")
            network.reset.assert_called_once()
            network.spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()

