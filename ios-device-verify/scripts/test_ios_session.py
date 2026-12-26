#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).with_name("ios_session.py")
SPEC = importlib.util.spec_from_file_location("ios_session", MODULE_PATH)
assert SPEC and SPEC.loader
ios_session = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ios_session)


class IOSSessionTest(unittest.TestCase):
    def test_device_lock_is_exclusive_and_releasable(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = ios_session.create_session(
                root, "00008160-TEST", "com.example.app", "Example"
            )
            with self.assertRaises(ios_session.SessionFailure) as raised:
                ios_session.acquire_device_lock(
                    root, "00008160-TEST", "second-session"
                )
            self.assertEqual(raised.exception.code, "DEVICE_LOCKED")
            ios_session.release_device_lock(root, session)
            path, _ = ios_session.acquire_device_lock(
                root, "00008160-TEST", "second-session"
            )
            self.assertTrue(path.is_file())

    def test_blocked_session_keeps_lock_when_cleanup_is_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = ios_session.create_session(
                root, "00008160-TEST", "com.example.app", "Example"
            )
            failure = ios_session.SessionFailure(
                "runner", "WDA_STOP_DEFERRED", "runner still active"
            )
            ios_session.mark_blocked(session, failure, release_lock=False)
            with self.assertRaises(ios_session.SessionFailure) as raised:
                ios_session.acquire_device_lock(
                    root, "00008160-TEST", "second-session"
                )
            self.assertEqual(raised.exception.code, "DEVICE_LOCKED")
            self.assertTrue(session["cleanup_required"])

    def test_choose_free_port_returns_bindable_port(self) -> None:
        port = ios_session.choose_free_port()
        self.assertGreater(port, 0)
        self.assertLessEqual(port, 65535)

    def test_failure_stage_and_classification(self) -> None:
        output = "WDA_BOOTSTRAP_FAILED\nstage: ready\nproduct verification: not run"
        self.assertEqual(ios_session.parse_failure_stage(output), "ready")
        self.assertTrue(
            ios_session.looks_like_infra_failure(
                "curl: (7) Failed to connect to 127.0.0.1"
            )
        )
        self.assertFalse(
            ios_session.looks_like_infra_failure("expected label was not found")
        )

    def test_result_keeps_product_and_infra_cases_separate(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = ios_session.create_session(
                root, "00008160-TEST", "com.example.app", "Example"
            )
            session["cases"] = [
                {"case_id": "one", "status": "PASS"},
                {"case_id": "two", "status": "FAIL_PRODUCT"},
                {"case_id": "three", "status": "INCONCLUSIVE"},
            ]
            session["layers"]["control"] = {"status": "blocked"}
            session["blocked"] = {"stage": "control", "code": "WDA_CONTROL_FAILED"}
            result = ios_session.build_result(session)
            self.assertEqual(result["cases"]["PASS"], 1)
            self.assertEqual(result["cases"]["FAIL_PRODUCT"], 1)
            self.assertEqual(result["cases"]["INCONCLUSIVE"], 1)
            self.assertEqual(result["blocked_stage"], "control")

    def test_app_record_does_not_count_nested_extension_as_second_app(self) -> None:
        payload = {
            "result": {
                "apps": [
                    {
                        "bundleIdentifier": "com.example.main",
                        "name": "去哪儿旅行",
                        "extensions": [
                            {
                                "bundleIdentifier": "com.example.main.share",
                                "name": "Share",
                            }
                        ],
                    }
                ]
            }
        }
        apps = ios_session.collect_apps(payload)
        self.assertEqual(
            apps,
            [{"bundle_id": "com.example.main", "name": "去哪儿旅行"}],
        )

    def test_case_failure_is_classified_without_infra_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = ios_session.create_session(
                root, "00008160-TEST", "com.example.app", "Example"
            )
            session["target"] = {"bundle_id": "com.example.app"}
            session["status"] = "READY"
            ios_session.save_session(session)
            args = types.SimpleNamespace(
                state_root=temp,
                session_id=session["session_id"],
                case_id="assertion",
                timeout=10,
                runtime_check_command=None,
                command=["fake-case"],
            )

            def write_failure(*_args, stdout_path, stderr_path, **_kwargs):
                stdout_path.write_text("expected label missing\n")
                stderr_path.write_text("")
                return 1, False

            with mock.patch.object(
                ios_session, "run_to_files", side_effect=write_failure
            ):
                code = ios_session.command_run(args)
            updated = ios_session.load_session(root, session["session_id"])
            self.assertEqual(code, ios_session.EXIT_PRODUCT_FAIL)
            self.assertEqual(updated["status"], "READY")
            self.assertEqual(updated["cases"][0]["status"], "FAIL_PRODUCT")

    def test_infra_failure_marks_case_inconclusive(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = ios_session.create_session(
                root, "00008160-TEST", "com.example.app", "Example"
            )
            session["target"] = {"bundle_id": "com.example.app"}
            session["status"] = "READY"
            ios_session.save_session(session)
            args = types.SimpleNamespace(
                state_root=temp,
                session_id=session["session_id"],
                case_id="interaction",
                timeout=10,
                runtime_check_command=None,
                command=["fake-case"],
            )

            def write_infra(*_args, stdout_path, stderr_path, **_kwargs):
                stdout_path.write_text("curl: (7) Failed to connect\n")
                stderr_path.write_text("")
                return 1, False

            def recover(current, _reason, runtime_check_command=None):
                current["status"] = "READY"
                ios_session.save_session(current)

            with mock.patch.object(
                ios_session, "run_to_files", side_effect=write_infra
            ), mock.patch.object(ios_session, "recover_session", side_effect=recover):
                code = ios_session.command_run(args)
            updated = ios_session.load_session(root, session["session_id"])
            self.assertEqual(code, ios_session.EXIT_INCONCLUSIVE)
            self.assertEqual(updated["status"], "READY")
            self.assertEqual(updated["cases"][0]["status"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
