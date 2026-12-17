"""Command-line interface and self-contained verification demo for video-agent-harness."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .gates.caption_lint import lint_caption
from .gates.delivery_gate import evaluate_delivery_package
from .gates.media_qa import inspect_media_file
from .gates.publish_sanitizer import scan_paths
from .ledger import DuplicateTopicError, HarnessLedger, MusicPolicyError
from .models import JobStage, MusicTrack, QAVerdict, TopicSpec, TrackKind
from .state_machine import InvalidTransitionError, SpendApprovalRequiredError


def _cmd_init_db(args: argparse.Namespace) -> int:
    with HarnessLedger(args.db):
        pass
    print(json.dumps({"ok": True, "db": str(args.db)}))
    return 0


def _cmd_reserve(args: argparse.Namespace) -> int:
    topic = TopicSpec(
        topic_key=args.topic_key,
        central_question=args.question,
        mechanism=args.mechanism,
        source_url=args.source_url,
        title=args.title,
        language=args.language,
    )
    with HarnessLedger(args.db) as ledger:
        job = ledger.reserve_job(args.job_code, TrackKind(args.track), topic)
    print(json.dumps({"ok": True, "job_code": job.job_code, "stage": job.stage.value, "track": job.track.value}))
    return 0


def _cmd_music_check(args: argparse.Namespace) -> int:
    track = MusicTrack(
        job_code=args.job_code,
        title=args.title,
        artist=args.artist,
        style=args.style,
        license_name=args.license,
        source_url=args.source_url,
    )
    with HarnessLedger(args.db) as ledger:
        ledger.register_music(track)
    print(json.dumps({"ok": True, "job_code": args.job_code, "title": args.title, "artist": args.artist}))
    return 0


def _cmd_lint_caption(args: argparse.Namespace) -> int:
    path = Path(args.file)
    raw = path.read_text(encoding="utf-8")
    result = lint_caption(raw, auto_clean=True)
    if args.fix and result.changes:
        path.write_text(result.cleaned_text + "\n", encoding="utf-8")
    payload = {
        "status": result.status,
        "char_count": result.char_count,
        "preview_125": result.preview_125,
        "changes": list(result.changes),
        "fails": list(result.fails),
        "warns": list(result.warns),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if result.status == "FAIL" else 0


def _cmd_verify_media(args: argparse.Namespace) -> int:
    report = inspect_media_file(args.file)
    payload = {
        "passed": report.passed,
        "width": report.width,
        "height": report.height,
        "fps": report.fps,
        "duration_s": report.duration_s,
        "video_codec": report.video_codec,
        "audio_codec": report.audio_codec,
        "mean_volume_db": report.mean_volume_db,
        "max_volume_db": report.max_volume_db,
        "issues": list(report.issues),
    }
    print(json.dumps(payload, indent=2))
    return 0 if report.passed else 1


def _cmd_delivery_gate(args: argparse.Namespace) -> int:
    with HarnessLedger(args.db) as ledger:
        job = ledger.get_job(args.job_code)
        names, hashes = ledger.existing_delivery_inventory()
        decision = evaluate_delivery_package(
            job,
            args.package_dir,
            existing_names=names,
            existing_hashes=hashes,
        )
    payload = {
        "eligible": decision.eligible,
        "code": decision.code,
        "reason": decision.reason,
        "upload_order": [
            {"filename": a.filename, "extension": a.extension, "size_bytes": a.size_bytes, "sha256": a.sha256}
            for a in decision.upload_order
        ],
    }
    print(json.dumps(payload, indent=2))
    return 0 if decision.eligible else 1


def _cmd_sanitize(args: argparse.Namespace) -> int:
    report = scan_paths(args.paths)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if report["passed"]:
            print(f"PASS: {report['files_scanned']} file(s) scanned, 0 violations.")
        else:
            print(f"FAIL: {report['files_scanned']} file(s) scanned, {report['violations_count']} violation(s):")
            for item in report["violations"]:
                loc = f":{item['line']}" if item["line"] is not None else ""
                print(f"  - [{item['rule']}] {item['file']}{loc} ({item['snippet']})")
    return 0 if report["passed"] else 1


def _cmd_demo(_args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory(prefix="video_harness_demo_") as tmp:
        root = Path(tmp)
        db_path = root / "harness.sqlite"
        pkg_dir = root / "delivery"
        pkg_dir.mkdir()
        portfolio_dir = root / "portfolio"
        portfolio_dir.mkdir()

        with HarnessLedger(db_path) as ledger:
            job = ledger.reserve_job(
                "STORY-001",
                TrackKind.STORY_TRIO,
                TopicSpec(
                    topic_key="orbital-free-fall",
                    central_question="Why do astronauts float if gravity is still strong in orbit?",
                    mechanism="Orbital free fall around Earth's curvature",
                    source_url="https://example.org/microgravity",
                    title="Orbital free fall explained",
                    language="en",
                ),
            )

            duplicate_blocked = False
            try:
                ledger.reserve_job(
                    "AVATAR-001",
                    TrackKind.AVATAR_QUAD,
                    TopicSpec(
                        topic_key="microgravity-reworded",
                        central_question="Why do astronauts float when gravity still pulls on them?",
                        mechanism="Orbital free fall around Earth curvature!",
                        source_url="https://example.org/other",
                        title="Microgravity myth",
                        language="en",
                    ),
                )
            except DuplicateTopicError:
                duplicate_blocked = True
            assert duplicate_blocked

            ledger.register_music(
                MusicTrack(
                    job_code="STORY-001",
                    title="Night Drive",
                    artist="Synth Collective",
                    style="1980s synthwave",
                    license_name="CC0 1.0",
                    source_url="https://example.org/tracks/night-drive",
                )
            )
            repeat_blocked = False
            try:
                ledger.register_music(
                    MusicTrack(
                        job_code="STORY-002",
                        title="Night Drive",
                        artist="Synth Collective",
                        style="1980s synthwave",
                        license_name="CC0 1.0",
                        source_url="https://example.org/tracks/night-drive",
                    )
                )
            except MusicPolicyError:
                repeat_blocked = True
            assert repeat_blocked

            ledger.register_music(
                MusicTrack(
                    job_code="STORY-002",
                    title="Glass Harbor",
                    artist="Acoustic Studio",
                    style="ambient",
                    license_name="CC BY 4.0",
                    source_url="https://example.org/tracks/glass-harbor",
                )
            )

            raw_caption = "Why astronauts float\u2014and never hit the ground\u2026\n\nOrbital speed matches curvature.\n\n#space #physics #science"
            lint_res = lint_caption(raw_caption)
            assert lint_res.status == "READY"

            ledger.advance_job("STORY-001", JobStage.SCRIPTED)
            ledger.advance_job("STORY-001", JobStage.AWAITING_SPEND_APPROVAL)

            spend_blocked = False
            try:
                ledger.advance_job("STORY-001", JobStage.RENDERING_PREVIEW, paid_step=True)
            except SpendApprovalRequiredError:
                spend_blocked = True
            assert spend_blocked

            ledger.approve_spend("STORY-001")
            ledger.advance_job("STORY-001", JobStage.RENDERING_PREVIEW, paid_step=True, active_route="local-html")
            ledger.advance_job("STORY-001", JobStage.PREVIEW_READY)
            ledger.advance_job("STORY-001", JobStage.RENDERING_FINAL, paid_step=True)
            ledger.advance_job("STORY-001", JobStage.AWAITING_QA)

            job = ledger.record_qa_review("STORY-001", reviewer="qa-reviewer", verdict=QAVerdict.REJECTED, notes="Fix audio pause")
            assert job.revision == 2

            stale_delivery_blocked = False
            try:
                ledger.advance_job("STORY-001", JobStage.DELIVERED)
            except InvalidTransitionError:
                stale_delivery_blocked = True
            assert stale_delivery_blocked

            ledger.advance_job("STORY-001", JobStage.RENDERING_FINAL, paid_step=True)
            ledger.advance_job("STORY-001", JobStage.AWAITING_QA)
            job = ledger.record_qa_review("STORY-001", reviewer="qa-reviewer", verdict=QAVerdict.APPROVED, notes="Verified v2")
            assert job.stage == JobStage.QA_APPROVED and job.qa_approved_revision == 2

            (pkg_dir / "STORY-001.jpg").write_bytes(b"cover-bytes")
            (pkg_dir / "STORY-001.txt").write_text(lint_res.cleaned_text + "\n", encoding="utf-8")
            (pkg_dir / "STORY-001.mp4").write_bytes(b"final-video-bytes")

            names, hashes = ledger.existing_delivery_inventory()
            decision = evaluate_delivery_package(job, pkg_dir, existing_names=names, existing_hashes=hashes)
            assert decision.eligible
            assert [a.extension for a in decision.upload_order] == [".jpg", ".txt", ".mp4"]
            ledger.record_delivery("STORY-001", decision)

        digest = portfolio_dir / "2026-12-14-orbital-free-fall.md"
        digest.write_text(
            "# Orbital Free Fall\n\n"
            "Astronauts float because spacecraft fall continuously around Earth's curve at orbital velocity.\n\n"
            "Source: https://example.org/microgravity\n",
            encoding="utf-8",
        )
        san_report = scan_paths([str(portfolio_dir)])
        assert san_report["passed"]

        summary = {
            "demo_passed": True,
            "job_final_stage": "DELIVERED",
            "cross_track_duplicate_blocked": duplicate_blocked,
            "music_repeat_blocked": repeat_blocked,
            "spend_gate_blocked_unapproved": spend_blocked,
            "stale_qa_delivery_blocked": stale_delivery_blocked,
            "upload_order": [a.filename for a in decision.upload_order],
            "caption_preview_125": lint_res.preview_125,
            "portfolio_sanitizer_passed": san_report["passed"],
        }
        print(json.dumps(summary, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(prog="video-harness", description="Multi-agent vertical video pipeline harness.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-db", help="Initialize SQLite harness ledger.")
    p_init.add_argument("--db", required=True, help="Path to SQLite ledger file.")
    p_init.set_defaults(func=_cmd_init_db)

    p_res = sub.add_parser("reserve", help="Atomically reserve a topic with cross-track dedupe.")
    p_res.add_argument("--db", required=True)
    p_res.add_argument("--job-code", required=True)
    p_res.add_argument("--track", choices=[t.value for t in TrackKind], required=True)
    p_res.add_argument("--topic-key", required=True)
    p_res.add_argument("--question", required=True)
    p_res.add_argument("--mechanism", required=True)
    p_res.add_argument("--source-url", default="")
    p_res.add_argument("--title", required=True)
    p_res.add_argument("--language", default="pt-BR")
    p_res.set_defaults(func=_cmd_reserve)

    p_music = sub.add_parser("music-check", help="Validate commercial license and non-repeat music policy.")
    p_music.add_argument("--db", required=True)
    p_music.add_argument("--job-code", required=True)
    p_music.add_argument("--title", required=True)
    p_music.add_argument("--artist", required=True)
    p_music.add_argument("--style", default="")
    p_music.add_argument("--license", required=True)
    p_music.add_argument("--source-url", required=True)
    p_music.set_defaults(func=_cmd_music_check)

    p_lint = sub.add_parser("lint-caption", help="Validate and optionally normalize a social caption file.")
    p_lint.add_argument("file")
    p_lint.add_argument("--fix", action="store_true")
    p_lint.set_defaults(func=_cmd_lint_caption)

    p_media = sub.add_parser("verify-media", help="Inspect vertical video stream and loudness with ffprobe/ffmpeg.")
    p_media.add_argument("file")
    p_media.set_defaults(func=_cmd_verify_media)

    p_deliv = sub.add_parser("delivery-gate", help="Verify deliverable package completeness and mp4-last order.")
    p_deliv.add_argument("--db", required=True)
    p_deliv.add_argument("--job-code", required=True)
    p_deliv.add_argument("--package-dir", required=True)
    p_deliv.set_defaults(func=_cmd_delivery_gate)

    p_san = sub.add_parser("sanitize", help="Run PII and secret sanitizer gate across staged portfolio files.")
    p_san.add_argument("paths", nargs="+")
    p_san.add_argument("--json", action="store_true")
    p_san.set_defaults(func=_cmd_sanitize)

    p_demo = sub.add_parser("demo", help="Run end-to-end self-contained pipeline simulation.")
    p_demo.set_defaults(func=_cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the video-harness CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
