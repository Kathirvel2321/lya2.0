import contextlib
import io
import json
import subprocess
import unittest
from unittest.mock import patch

from tools import oci_boot_retry as retry


REGION = "ap-example-1"
BOOT = "ocid1.bootvolume.oc1.ap-example-1.synthetic"
ARGS = ["--region", REGION, "--boot-volume-id", BOOT,
        "--compartment-id", "ocid1.compartment.oc1..synthetic",
        "--subnet-id", "ocid1.subnet.oc1.ap-example-1.synthetic"]
HOME = [{"region-name": REGION, "is-home-region": True, "status": "READY"}]
VOLUME = {"id": BOOT, "lifecycle-state": "AVAILABLE", "availability-domain": "fake:AP-EXAMPLE-1-AD-1"}


def response(data):
    return subprocess.CompletedProcess([], 0, json.dumps({"data": data}), "")


def rejection(message="Out of host capacity.", code="InternalError", status=500):
    error = json.dumps({"status": status, "code": code, "message": message})
    return subprocess.CompletedProcess([], 1, "", f"ServiceError:\n{error}")


class BootRetryTests(unittest.TestCase):
    def exercise(self, outcomes, *flags):
        # All CLI calls are simulated, including the identity and boot-volume checks.
        with patch.object(retry.shutil, "which", return_value="fake-oci"), \
                patch.object(retry, "invoke", side_effect=outcomes) as invoke, \
                patch.object(retry.time, "sleep") as sleep, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = retry.main([*ARGS, *flags])
        return result, invoke, sleep

    def test_preview_makes_no_cli_calls(self):
        result, invoke, sleep = self.exercise([])
        self.assertEqual(result, 0)
        invoke.assert_not_called()
        sleep.assert_not_called()

    def test_retries_capacity_then_stops_on_accepted_launch(self):
        accepted = response({"id": "ocid1.instance.oc1.ap-example-1.synthetic", "lifecycle-state": "PROVISIONING"})
        result, invoke, sleep = self.exercise([response(HOME), response(VOLUME), rejection(), accepted], "--launch")
        self.assertEqual(result, 0)
        self.assertEqual(invoke.call_count, 4)
        sleep.assert_called_once_with(retry.RETRY_SECONDS)
        for call in invoke.call_args_list[2:]:
            cli, *request = call.args
            self.assertIn("--no-retry", cli)
            self.assertEqual(request[request.index("--source-boot-volume-id") + 1], BOOT)
            self.assertEqual(request[request.index("--availability-domain") + 1], VOLUME["availability-domain"])
            self.assertEqual(request[request.index("--assign-public-ip") + 1], "false")
            self.assertEqual(json.loads(request[request.index("--shape-config") + 1]), {"ocpus": 1, "memoryInGBs": 6})
            self.assertNotIn("--image-id", request)
            self.assertNotIn("--fault-domain", request)

    def test_stops_at_attempt_limit(self):
        result, invoke, sleep = self.exercise([response(HOME), response(VOLUME), rejection()], "--launch", "--attempts", "1")
        self.assertEqual(result, 2)
        self.assertEqual(invoke.call_count, 3)
        sleep.assert_not_called()

    def test_quota_timeout_and_unknown_success_stop_without_retry(self):
        for outcome in (rejection("Quota exceeded", "LimitExceeded", 400),
                        subprocess.TimeoutExpired("fake-oci", 120), response({})):
            with self.subTest(outcome=outcome):
                result, invoke, sleep = self.exercise([response(HOME), response(VOLUME), outcome], "--launch")
                self.assertEqual(result, 1)
                self.assertEqual(invoke.call_count, 3)
                sleep.assert_not_called()

    def test_rejects_non_home_region_and_unavailable_volume(self):
        for outcomes in ([response([])], [response(HOME), response({**VOLUME, "lifecycle-state": "FAULTY"})]):
            with self.subTest(outcomes=outcomes):
                result, invoke, sleep = self.exercise(outcomes, "--launch")
                self.assertEqual(result, 1)
                self.assertEqual(invoke.call_count, len(outcomes))
                sleep.assert_not_called()
