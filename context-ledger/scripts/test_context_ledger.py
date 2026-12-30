#!/usr/bin/env python3
"""Regression tests for context-ledger image archiving."""

from __future__ import annotations

import base64
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path


SCRIPT = Path(__file__).with_name("context_ledger.py")


def png_bytes(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    raw = b"".join(b"\x00" + bytes([255, 0, 0]) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


class ContextLedgerImageTests(unittest.TestCase):
    def run_cli(
        self,
        *args: str,
        input_text: str | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", str(SCRIPT), *args],
            input=input_text,
            text=True,
            capture_output=True,
            check=check,
        )

    def test_archive_extracts_images_and_verifies(self) -> None:
        with tempfile.TemporaryDirectory(prefix="context-ledger-test-") as temp_dir:
            root = Path(temp_dir)
            home = root / "ledger"
            cwd = root / "project"
            cwd.mkdir()
            image = png_bytes(2, 3)
            data_url = "data:image/png;base64," + base64.b64encode(image).decode()
            rows = [
                {
                    "type": "response_item",
                    "payload": {
                        "type": "function_call_output",
                        "call_id": "c1",
                        "output": [
                            {
                                "type": "input_image",
                                "image_url": data_url,
                                "detail": "high",
                            }
                        ],
                    },
                },
                {
                    "type": "response_item",
                    "payload": {
                        "type": "function_call_output",
                        "call_id": "c2",
                        "output": [
                            {
                                "type": "input_image",
                                "image_url": data_url,
                                "detail": "low",
                            }
                        ],
                    },
                },
                {
                    "type": "response_item",
                    "payload": {
                        "type": "function_call_output",
                        "call_id": "c3",
                        "output": [
                            {
                                "type": "input_image",
                                "image_url": "https://example.com/image.png",
                            }
                        ],
                    },
                },
                {
                    "type": "response_item",
                    "payload": {
                        "type": "function_call_output",
                        "call_id": "c4",
                        "output": [
                            {
                                "type": "input_image",
                                "image_url": "data:image/png;base64,not-valid!!!",
                            }
                        ],
                    },
                },
            ]
            transcript = root / "transcript.jsonl"
            transcript.write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )

            archived = json.loads(
                self.run_cli(
                    "archive",
                    "--transcript",
                    str(transcript),
                    "--session",
                    "s1",
                    "--cwd",
                    str(cwd),
                    "--home",
                    str(home),
                ).stdout
            )
            snapshot = Path(archived["snapshot_dir"])
            manifest = json.loads((snapshot / "manifest.json").read_text())
            entries = [
                json.loads(line)
                for line in (snapshot / "images.jsonl").read_text().splitlines()
            ]

            self.assertEqual(manifest["schema_version"], 2)
            self.assertEqual(manifest["images"]["count"], 4)
            self.assertEqual(manifest["images"]["extracted_count"], 2)
            self.assertEqual(manifest["images"]["unique_files"], 1)
            self.assertEqual(manifest["images"]["external_count"], 1)
            self.assertEqual(manifest["images"]["error_count"], 1)
            extracted = [entry for entry in entries if entry["status"] == "extracted"]
            self.assertEqual((extracted[0]["width"], extracted[0]["height"]), (2, 3))
            self.assertEqual(extracted[0]["path"], extracted[1]["path"])
            self.assertEqual((snapshot / extracted[0]["path"]).read_bytes(), image)
            self.assertNotIn("iVBORw0KGgo", (snapshot / "digest.md").read_text())
            self.assertNotIn("iVBORw0KGgo", (snapshot / "index.jsonl").read_text())

            verify = json.loads(
                self.run_cli("verify", "--snapshot", str(snapshot)).stdout
            )
            self.assertTrue(verify["ok"])
            self.assertEqual(verify["image_entries"], 4)
            self.assertEqual(verify["image_files"], 1)

            listing = json.loads(
                self.run_cli(
                    "images", "--snapshot", str(snapshot), "--json"
                ).stdout
            )
            self.assertEqual(listing["count"], 4)
            self.assertTrue(
                any(entry.get("resolved_path") for entry in listing["images"])
            )

            hook_event = json.dumps(
                {"source": "compact", "session_id": "s1", "cwd": str(cwd)}
            )
            hook = json.loads(
                self.run_cli(
                    "hook-session-start",
                    "--home",
                    str(home),
                    input_text=hook_event,
                ).stdout
            )
            context = hook["hookSpecificOutput"]["additionalContext"]
            self.assertIn(
                "Images: 4 occurrences, 2 extracted, 1 unique files",
                context,
            )
            self.assertIn("images --snapshot", context)

            resume_hook = self.run_cli(
                "hook-session-start",
                "--home",
                str(home),
                input_text=json.dumps(
                    {
                        "source": "resume",
                        "session_id": "s1",
                        "cwd": str(cwd),
                    }
                ),
            )
            self.assertEqual(resume_hook.stdout.strip(), "")

    def test_extract_images_backfills_legacy_snapshot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="context-ledger-test-") as temp_dir:
            root = Path(temp_dir)
            home = root / "ledger"
            transcript = root / "transcript.jsonl"
            data_url = "data:image/png;base64," + base64.b64encode(
                png_bytes(1, 1)
            ).decode()
            transcript.write_text(
                json.dumps(
                    {
                        "type": "response_item",
                        "payload": {
                            "type": "function_call_output",
                            "output": [
                                {"type": "input_image", "image_url": data_url}
                            ],
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            archived = json.loads(
                self.run_cli(
                    "archive",
                    "--transcript",
                    str(transcript),
                    "--session",
                    "legacy",
                    "--home",
                    str(home),
                ).stdout
            )
            snapshot = Path(archived["snapshot_dir"])
            legacy = root / "legacy-snapshot"
            shutil.copytree(snapshot, legacy)
            shutil.rmtree(legacy / "images")
            (legacy / "images.jsonl").unlink()
            manifest = json.loads((legacy / "manifest.json").read_text())
            manifest["schema_version"] = 1
            manifest.pop("images", None)
            manifest.pop("images_path", None)
            (legacy / "manifest.json").write_text(
                json.dumps(manifest, indent=2) + "\n",
                encoding="utf-8",
            )

            legacy_verify = json.loads(
                self.run_cli("verify", "--snapshot", str(legacy)).stdout
            )
            self.assertTrue(legacy_verify["ok"])
            self.assertEqual(legacy_verify["image_entries"], 0)

            rebuilt = json.loads(
                self.run_cli("extract-images", "--snapshot", str(legacy)).stdout
            )
            self.assertEqual(rebuilt["images"]["count"], 1)
            self.assertEqual(rebuilt["images"]["extracted_count"], 1)
            rebuilt_verify = json.loads(
                self.run_cli("verify", "--snapshot", str(legacy)).stdout
            )
            self.assertTrue(rebuilt_verify["ok"])
            self.assertEqual(rebuilt_verify["image_files"], 1)


if __name__ == "__main__":
    unittest.main()
