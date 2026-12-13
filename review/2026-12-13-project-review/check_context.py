"""Only the reviewed synthetic context selection, with external launches disabled."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
CASES = [
    'test_project_memory',
    'test_answering_context',
    'test_answer_verification',
    'test_brain_workflow.BrainChecks.test_session_notes_clear_on_identity_change_sleep_and_idle',
    'test_system_power',
]


def main():
    sys.path.insert(0, str(ROOT))
    with patch('subprocess.Popen', side_effect=AssertionError("External launch blocked")) as launch:
        suite = unittest.defaultTestLoader.loadTestsFromNames(CASES)
        result = unittest.TextTestRunner().run(suite)
        launch.assert_not_called()
    return int(not result.wasSuccessful() or bool(result.skipped) or not result.testsRun)


if __name__ == "__main__":
    sys.exit(main())
