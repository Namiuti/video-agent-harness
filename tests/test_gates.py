"""Unit tests for caption linting, media QA evaluation, delivery gate, and publish sanitizer."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from video_harness.gates.caption_lint import lint_caption
from video_harness.gates.delivery_gate import evaluate_delivery_package
from video_harness.gates.media_qa import evaluate_media_metrics, parse_ffprobe_json, parse_volumedetect
from video_harness.gates.publish_sanitizer import scan_paths
from video_harness.models import JobRecord, JobStage, QAVerdict, TrackKind


class GatesTests(unittest.TestCase):
    def test_caption_linter_checks_hook_hashtags_and_normalizes_punctuation(self) -> None:
        bad = "#fail first line\n\n#a #b #c #d #e #f"
        res_bad = lint_caption(bad)
        self.assertEqual(res_bad.status, "FAIL")
        self.assertEqual(len(res_bad.fails), 2)

        good = "Why ships float even with steel hulls\u2014explained in 30 seconds.\n\nComment GUIDE below.\n\n#physics #engineering"
        res_good = lint_caption(good)
        self.assertEqual(res_good.status, "READY")
        self.assertNotIn("\u2014", res_good.cleaned_text)
        self.assertLessEqual(len(res_good.preview_125), 125)

    def test_media_qa_parsers_and_thresholds(self) -> None:
        probe_payload = json.dumps({
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1080,
                    "height": 1920,
                    "avg_frame_rate": "30/1",
                    "pix_fmt": "yuv420p",
                    "duration": "32.5",
                },
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"duration": "32.5"},
        })
        metrics = parse_ffprobe_json(probe_payload)
        mean_db, max_db = parse_volumedetect("mean_volume: -16.2 dB\nmax_volume: -2.1 dB\n")
        ok = evaluate_media_metrics(metrics, mean_db, max_db)
        self.assertTrue(ok.passed)
        self.assertEqual(ok.issues, ())

        landscape = dict(metrics, width=1920, height=1080)
        bad = evaluate_media_metrics(landscape, -16.2, -0.2)
        self.assertFalse(bad.passed)
        self.assertTrue(any("vertical" in issue.lower() for issue in bad.issues))
        self.assertTrue(any("clipping" in issue.lower() for issue in bad.issues))

    def test_delivery_gate_enforces_complete_quad_and_mp4_last(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            job = JobRecord(
                job_code="AVATAR-005",
                track=TrackKind.AVATAR_QUAD,
                stage=JobStage.QA_APPROVED,
                revision=2,
                qa_verdict=QAVerdict.APPROVED,
                qa_approved_revision=2,
            )

            (pkg / "AVATAR-005.jpg").write_bytes(b"jpg")
            (pkg / "AVATAR-005.txt").write_text("Valid caption", encoding="utf-8")
            (pkg / "AVATAR-005.mp4").write_bytes(b"mp4")

            missing_pdf = evaluate_delivery_package(job, pkg)
            self.assertFalse(missing_pdf.eligible)
            self.assertEqual(missing_pdf.code, "BLOCK_INCOMPLETE_PACKAGE")

            (pkg / "AVATAR-005.pdf").write_bytes(b"%PDF-1.4\n")
            ready = evaluate_delivery_package(job, pkg)
            self.assertTrue(ready.eligible)
            self.assertEqual([a.extension for a in ready.upload_order], [".jpg", ".txt", ".pdf", ".mp4"])

            dup_hash = evaluate_delivery_package(
                job,
                pkg,
                existing_hashes={ready.upload_order[-1].sha256},
            )
            self.assertFalse(dup_hash.eligible)
            self.assertEqual(dup_hash.code, "BLOCK_DUPLICATE_HASH")

    def test_publish_sanitizer_blocks_dynamic_pii_and_secrets_and_allows_clean_docs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_readme = root / "README.md"
            clean_readme.write_text(
                "# Clean Project\n\n"
                "Run tests locally with `git clone git@github.com:Namiuti/video-agent-harness.git`.\n"
                "Contact placeholder: `you@example.com` inside `/home/user/workspace/` release `v0.1.0.0`.\n",
                encoding="utf-8",
            )
            clean_report = scan_paths([str(clean_readme)])
            self.assertTrue(clean_report["passed"], clean_report)

            git_metadata = root / ".git"
            git_metadata.mkdir()
            (git_metadata / "config").write_text("repository metadata", encoding="utf-8")
            root_report = scan_paths([str(root)])
            self.assertTrue(root_report["passed"], root_report)
            self.assertEqual(root_report["files_scanned"], 1)

            # Build synthetic secrets and PII dynamically so source files contain zero raw literals.
            fake_cpf = ".".join(["123", "456", "789"]) + "-00"
            fake_email = "".join(["maria", ".", "teste", "@", "mail-provider", ".org"])
            fake_phone = "(" + "11" + ") " + "98765" + "-" + "4321"
            fake_token = "ghp" + "_" + ("A" * 24)
            fake_jid = "5511999998888" + "@" + "s.whatsapp.net"
            fake_home = "/home/" + "person" + "/private/"

            dirty_doc = root / "notes.md"
            dirty_doc.write_text(
                "\n".join([
                    "# Notes",
                    f"CPF: {fake_cpf}",
                    f"Email: {fake_email}",
                    f"Phone: {fake_phone}",
                    f"Token: {fake_token}",
                    f"Chat: {fake_jid}",
                    f"Path: {fake_home}",
                ]) + "\n",
                encoding="utf-8",
            )
            dirty_report = scan_paths([str(dirty_doc)])
            self.assertFalse(dirty_report["passed"])
            rules = {item["rule"] for item in dirty_report["violations"]}
            self.assertTrue(
                {
                    "brazilian_cpf_formatted",
                    "personal_email",
                    "phone_br_ddd",
                    "github_pat_classic",
                    "whatsapp_jid",
                    "internal_home_path",
                }.issubset(rules),
                rules,
            )


if __name__ == "__main__":
    unittest.main()
