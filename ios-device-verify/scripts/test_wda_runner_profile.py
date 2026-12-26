#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path


MODULE_PATH = Path(__file__).with_name("wda_runner_profile.py")
SPEC = importlib.util.spec_from_file_location("wda_runner_profile", MODULE_PATH)
assert SPEC and SPEC.loader
wda_runner_profile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wda_runner_profile)


class WdaRunnerProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 24, 7, 23, tzinfo=timezone.utc)
        self.device = "00008020-TEST"
        self.payload = {
            "ExpirationDate": datetime(2026, 12, 31, 7, 14, tzinfo=timezone.utc),
            "ProvisionedDevices": [self.device],
            "TeamIdentifier": ["TEAM123456"],
            "UUID": "profile-uuid",
        }

    def test_valid_profile_for_requested_device(self) -> None:
        code, result = wda_runner_profile.classify_profile(
            self.payload, self.device, now=self.now
        )
        self.assertEqual(code, wda_runner_profile.EXIT_VALID)
        self.assertEqual(result["status"], "valid")
        self.assertTrue(result["device_provisioned"])

    def test_expired_profile_has_stable_classification(self) -> None:
        payload = dict(self.payload)
        payload["ExpirationDate"] = datetime(
            2026, 12, 24, 7, 14, tzinfo=timezone.utc
        )
        code, result = wda_runner_profile.classify_profile(
            payload, self.device, now=self.now
        )
        self.assertEqual(code, wda_runner_profile.EXIT_EXPIRED)
        self.assertEqual(result["status"], "expired")
        self.assertLess(result["seconds_remaining"], 0)

    def test_missing_device_requires_renewal(self) -> None:
        payload = dict(self.payload)
        payload["ProvisionedDevices"] = ["00008160-OTHER"]
        code, result = wda_runner_profile.classify_profile(
            payload, self.device, now=self.now
        )
        self.assertEqual(code, wda_runner_profile.EXIT_DEVICE_NOT_PROVISIONED)
        self.assertEqual(result["status"], "device_not_provisioned")
        self.assertFalse(result["device_provisioned"])

    def test_invalid_profile_without_expiration_is_not_treated_as_expired(self) -> None:
        payload = dict(self.payload)
        payload.pop("ExpirationDate")
        code, result = wda_runner_profile.classify_profile(
            payload, self.device, now=self.now
        )
        self.assertEqual(code, wda_runner_profile.EXIT_INVALID)
        self.assertEqual(result["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
