"""Unit tests for the job state machine and bounded fallback route selector."""

from __future__ import annotations

import unittest

from video_harness.models import JobRecord, JobStage, QAVerdict, RouteCandidate, TrackKind
from video_harness.state_machine import (
    DeliveryGateError,
    InvalidTransitionError,
    SpendApprovalRequiredError,
    select_render_route,
    transition_job,
)


class StateMachineTests(unittest.TestCase):
    def test_spend_gate_blocks_paid_render_until_approved(self) -> None:
        job = JobRecord(job_code="AVATAR-010", track=TrackKind.AVATAR_QUAD)
        job = transition_job(job, JobStage.SCRIPTED)
        job = transition_job(job, JobStage.AWAITING_SPEND_APPROVAL)

        with self.assertRaises(SpendApprovalRequiredError):
            transition_job(job, JobStage.RENDERING_PREVIEW, paid_step=True)

        approved = JobRecord(
            job_code=job.job_code,
            track=job.track,
            stage=job.stage,
            spend_approved=True,
        )
        rendering = transition_job(approved, JobStage.RENDERING_PREVIEW, paid_step=True)
        self.assertEqual(rendering.stage, JobStage.RENDERING_PREVIEW)

    def test_preview_never_unlocks_delivery(self) -> None:
        job = JobRecord(job_code="STORY-010", track=TrackKind.STORY_TRIO, stage=JobStage.PREVIEW_READY)
        with self.assertRaises(InvalidTransitionError):
            transition_job(job, JobStage.DELIVERED)

    def test_qa_rejection_increments_revision_and_blocks_after_max_retries(self) -> None:
        job = JobRecord(job_code="STORY-011", track=TrackKind.STORY_TRIO, stage=JobStage.AWAITING_QA)

        r1 = transition_job(job, JobStage.REVISION_REQUESTED, max_retries=2, reason="Fix lip sync")
        self.assertEqual(r1.stage, JobStage.REVISION_REQUESTED)
        self.assertEqual(r1.revision, 2)
        self.assertEqual(r1.retry_count, 1)

        r1_final = transition_job(r1, JobStage.RENDERING_FINAL)
        r1_qa = transition_job(r1_final, JobStage.AWAITING_QA)
        r2 = transition_job(r1_qa, JobStage.REVISION_REQUESTED, max_retries=2, reason="Audio low")
        self.assertEqual(r2.stage, JobStage.REVISION_REQUESTED)
        self.assertEqual(r2.revision, 3)
        self.assertEqual(r2.retry_count, 2)

        r2_final = transition_job(r2, JobStage.RENDERING_FINAL)
        r2_qa = transition_job(r2_final, JobStage.AWAITING_QA)
        r3_blocked = transition_job(r2_qa, JobStage.REVISION_REQUESTED, max_retries=2, reason="Still bad")
        self.assertEqual(r3_blocked.stage, JobStage.BLOCKED)
        self.assertEqual(r3_blocked.blocker_reason, "Max QA retries exceeded")

    def test_stale_qa_revision_cannot_deliver(self) -> None:
        stale = JobRecord(
            job_code="STORY-012",
            track=TrackKind.STORY_TRIO,
            stage=JobStage.QA_APPROVED,
            revision=2,
            qa_verdict=QAVerdict.APPROVED,
            qa_approved_revision=1,
        )
        with self.assertRaises(DeliveryGateError):
            transition_job(stale, JobStage.DELIVERED)

        matched = JobRecord(
            job_code="STORY-012",
            track=TrackKind.STORY_TRIO,
            stage=JobStage.QA_APPROVED,
            revision=2,
            qa_verdict=QAVerdict.APPROVED,
            qa_approved_revision=2,
        )
        delivered = transition_job(matched, JobStage.DELIVERED)
        self.assertEqual(delivered.stage, JobStage.DELIVERED)

    def test_fallback_route_selector_skips_unavailable_and_paid_when_unapproved(self) -> None:
        routes = [
            RouteCandidate(name="local-html", available=False, unavailable_reason="node runtime missing"),
            RouteCandidate(name="paid-cloud", available=True, paid=True),
            RouteCandidate(name="browser-gen", available=True, paid=False),
        ]
        decision = select_render_route(routes, spend_approved=False)
        self.assertFalse(decision.blocked)
        self.assertEqual(decision.selected_route, "browser-gen")
        self.assertEqual(len(decision.skipped), 2)

        all_blocked = select_render_route(routes[:2], spend_approved=False)
        self.assertTrue(all_blocked.blocked)
        self.assertIsNone(all_blocked.selected_route)


if __name__ == "__main__":
    unittest.main()
