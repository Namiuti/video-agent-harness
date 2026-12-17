"""Unit tests for the SQLite ledger, deduplication, QA review policy, and music rotation."""

from __future__ import annotations

import tempfile
from threading import Barrier, Lock, Thread
import unittest
from pathlib import Path

from video_harness.ledger import (
    DuplicateTopicError,
    HarnessLedger,
    IndependentReviewerError,
    MusicPolicyError,
    normalize_fingerprint,
)
from video_harness.models import JobStage, MusicTrack, QAVerdict, TopicSpec, TrackKind


class LedgerTests(unittest.TestCase):
    def test_normalize_fingerprint_strips_accents_stopwords_and_punctuation(self) -> None:
        a = normalize_fingerprint("Por que os astronautas flutuam na órbita?")
        b = normalize_fingerprint("por que astronautas flutuam em orbita!")
        self.assertEqual(a, b)

    def test_cross_track_dedupe_blocks_archived_and_reworded_topics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.sqlite"
            with HarnessLedger(db) as ledger:
                topic1 = TopicSpec(
                    topic_key="bridge-resonance",
                    central_question="Why do bridges oscillate when footstep cadence matches natural frequency?",
                    mechanism="Aeroelastic and pedestrian lateral resonance",
                    source_url="https://example.org/bridge-physics",
                    title="Lateral bridge resonance",
                )
                job = ledger.reserve_job("STORY-001", TrackKind.STORY_TRIO, topic1)
                self.assertEqual(job.stage, JobStage.RESERVED)
                ledger.advance_job("STORY-001", JobStage.ARCHIVED)

                # Different track, new job code, reworded question matching normalized fingerprint
                with self.assertRaises(DuplicateTopicError):
                    ledger.reserve_job(
                        "AVATAR-001",
                        TrackKind.AVATAR_QUAD,
                        TopicSpec(
                            topic_key="bridge-reworded",
                            central_question="Why do bridges oscillate when footstep cadence matches natural frequency!",
                            mechanism="Something different",
                            source_url="https://example.org/another",
                            title="Reworded bridge story",
                        ),
                    )

                # Same source URL also blocked
                with self.assertRaises(DuplicateTopicError):
                    ledger.reserve_job(
                        "AVATAR-002",
                        TrackKind.AVATAR_QUAD,
                        TopicSpec(
                            topic_key="bridge-same-url",
                            central_question="Completely distinct question about bridges",
                            mechanism="Different mechanism",
                            source_url="https://example.org/bridge-physics",
                            title="Same source URL",
                        ),
                    )

    def test_concurrent_reservations_serialize_mechanism_fingerprints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.sqlite"
            with HarnessLedger(db):
                pass

            start = Barrier(2)
            init_lock = Lock()
            outcomes: list[str] = []
            outcomes_lock = Lock()

            def reserve(index: int) -> None:
                with init_lock:
                    ledger = HarnessLedger(db)
                with ledger:
                    start.wait(timeout=5)
                    try:
                        ledger.reserve_job(
                            f"STORY-{index}",
                            TrackKind.STORY_TRIO,
                            TopicSpec(
                                topic_key=f"topic-{index}",
                                central_question=f"Question {index}?",
                                mechanism="Same shared mechanism",
                                source_url=f"https://example.org/{index}",
                                title=f"Topic {index}",
                            ),
                        )
                        outcome = "reserved"
                    except DuplicateTopicError:
                        outcome = "duplicate"
                    with outcomes_lock:
                        outcomes.append(outcome)

            threads = [Thread(target=reserve, args=(index,)) for index in (1, 2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=8)

            self.assertTrue(all(not thread.is_alive() for thread in threads))
            self.assertCountEqual(outcomes, ["reserved", "duplicate"])

    def test_independent_qa_reviewer_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.sqlite"
            with HarnessLedger(db) as ledger:
                ledger.reserve_job(
                    "STORY-002",
                    TrackKind.STORY_TRIO,
                    TopicSpec("k1", "Question one?", "Mech one", "https://example.org/1", "Title 1"),
                )
                ledger.advance_job("STORY-002", JobStage.SCRIPTED)
                ledger.advance_job("STORY-002", JobStage.RENDERING_PREVIEW)
                ledger.advance_job("STORY-002", JobStage.PREVIEW_READY)
                ledger.advance_job("STORY-002", JobStage.RENDERING_FINAL)
                ledger.advance_job("STORY-002", JobStage.AWAITING_QA)

                with self.assertRaises(IndependentReviewerError):
                    ledger.record_qa_review("STORY-002", "producer", QAVerdict.APPROVED)

                approved = ledger.record_qa_review("STORY-002", "qa-reviewer", QAVerdict.APPROVED, "Clean")
                self.assertEqual(approved.stage, JobStage.QA_APPROVED)
                self.assertEqual(approved.qa_approved_revision, 1)

    def test_music_rotation_and_commercial_license_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ledger.sqlite"
            with HarnessLedger(db) as ledger:
                with self.assertRaises(MusicPolicyError):
                    ledger.register_music(
                        MusicTrack("J1", "Track 1", "Artist A", "synth", "All Rights Reserved", "https://example.org/m1")
                    )
                with self.assertRaises(MusicPolicyError):
                    ledger.register_music(
                        MusicTrack("J1", "Track 1", "Artist A", "synth", "Not permitted for commercial use", "https://example.org/m1")
                    )
                with self.assertRaises(MusicPolicyError):
                    ledger.register_music(
                        MusicTrack("J1", "Track 1", "Artist A", "synth", "CC BY-NC 4.0", "https://example.org/m1")
                    )

                ledger.register_music(
                    MusicTrack("J1", "Neon Skyline", "Artist A", "1980s synthwave", "CC0 1.0", "https://example.org/m1")
                )
                with self.assertRaises(MusicPolicyError):
                    ledger.register_music(
                        MusicTrack("J2", "Neon Skyline", "Artist A", "1980s synthwave", "CC0 1.0", "https://example.org/m1")
                    )

                ledger.register_music(
                    MusicTrack("J2", "Paper Cranes", "Artist B", "lofi", "CC BY 4.0", "https://example.org/m2")
                )


if __name__ == "__main__":
    unittest.main()
