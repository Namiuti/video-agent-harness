"""Integration tests for CLI commands including the self-contained demo."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from video_harness.cli import main


class CliTests(unittest.TestCase):
    def test_demo_succeeds_end_to_end(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["demo"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["demo_passed"])
        self.assertTrue(payload["cross_track_duplicate_blocked"])
        self.assertTrue(payload["music_repeat_blocked"])
        self.assertTrue(payload["spend_gate_blocked_unapproved"])
        self.assertTrue(payload["stale_qa_delivery_blocked"])
        self.assertEqual(payload["upload_order"], ["STORY-001.jpg", "STORY-001.txt", "STORY-001.mp4"])
        self.assertTrue(payload["portfolio_sanitizer_passed"])

    def test_cli_init_reserve_and_delivery_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "harness.sqlite"
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(main(["init-db", "--db", str(db)]), 0)
                self.assertEqual(
                    main([
                        "reserve",
                        "--db", str(db),
                        "--job-code", "STORY-900",
                        "--track", "story_trio",
                        "--topic-key", "t900",
                        "--question", "Why is steel shaped into I-beams?",
                        "--mechanism", "Moment of inertia concentrates flange material away from neutral axis",
                        "--title", "I-beams explained",
                    ]),
                    0,
                )


if __name__ == "__main__":
    unittest.main()
