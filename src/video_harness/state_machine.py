"""Strict job state machine and bounded fallback route selector."""

from __future__ import annotations

from dataclasses import replace

from .models import JobRecord, JobStage, QAVerdict, RouteCandidate, RouteDecision


class HarnessError(Exception):
    """Base error for deterministic harness policy violations."""


class InvalidTransitionError(HarnessError):
    """Raised when a job attempts a disallowed lifecycle transition."""


class SpendApprovalRequiredError(HarnessError):
    """Raised when a paid rendering or synthesis step runs without approval."""


class DeliveryGateError(InvalidTransitionError):
    """Raised when delivery is attempted without matching-revision QA approval."""


ALLOWED_TRANSITIONS: dict[JobStage, frozenset[JobStage]] = {
    JobStage.RESERVED: frozenset({JobStage.SCRIPTED, JobStage.BLOCKED, JobStage.ARCHIVED}),
    JobStage.SCRIPTED: frozenset({
        JobStage.AWAITING_SPEND_APPROVAL,
        JobStage.RENDERING_PREVIEW,
        JobStage.BLOCKED,
        JobStage.ARCHIVED,
    }),
    JobStage.AWAITING_SPEND_APPROVAL: frozenset({
        JobStage.RENDERING_PREVIEW,
        JobStage.BLOCKED,
        JobStage.ARCHIVED,
    }),
    JobStage.RENDERING_PREVIEW: frozenset({JobStage.PREVIEW_READY, JobStage.BLOCKED}),
    JobStage.PREVIEW_READY: frozenset({
        JobStage.RENDERING_FINAL,
        JobStage.REVISION_REQUESTED,
        JobStage.BLOCKED,
    }),
    JobStage.RENDERING_FINAL: frozenset({JobStage.AWAITING_QA, JobStage.BLOCKED}),
    JobStage.AWAITING_QA: frozenset({
        JobStage.QA_APPROVED,
        JobStage.REVISION_REQUESTED,
        JobStage.BLOCKED,
    }),
    JobStage.REVISION_REQUESTED: frozenset({
        JobStage.RENDERING_PREVIEW,
        JobStage.RENDERING_FINAL,
        JobStage.BLOCKED,
    }),
    JobStage.QA_APPROVED: frozenset({
        JobStage.DELIVERED,
        JobStage.REVISION_REQUESTED,
        JobStage.BLOCKED,
    }),
    JobStage.DELIVERED: frozenset({JobStage.PUBLISHED, JobStage.ARCHIVED}),
    JobStage.PUBLISHED: frozenset({JobStage.ARCHIVED}),
    JobStage.BLOCKED: frozenset({
        JobStage.RESERVED,
        JobStage.SCRIPTED,
        JobStage.AWAITING_SPEND_APPROVAL,
        JobStage.RENDERING_PREVIEW,
        JobStage.RENDERING_FINAL,
        JobStage.ARCHIVED,
    }),
    JobStage.ARCHIVED: frozenset(),
}


def transition_job(
    job: JobRecord,
    target: JobStage,
    *,
    paid_step: bool = False,
    max_retries: int = 2,
    reason: str | None = None,
) -> JobRecord:
    """Validate and apply a lifecycle transition on a JobRecord."""
    allowed = ALLOWED_TRANSITIONS.get(job.stage, frozenset())
    if target not in allowed:
        raise InvalidTransitionError(f"Transition {job.stage.value} -> {target.value} is not allowed.")

    if target in {JobStage.RENDERING_PREVIEW, JobStage.RENDERING_FINAL} and paid_step and not job.spend_approved:
        raise SpendApprovalRequiredError(
            f"Job {job.job_code} cannot enter {target.value} for a paid step without spend_approved=True."
        )

    if target == JobStage.DELIVERED:
        if job.qa_verdict != QAVerdict.APPROVED or job.qa_approved_revision != job.revision:
            raise DeliveryGateError(
                f"Job {job.job_code} requires QA_APPROVED on revision {job.revision} before delivery."
            )

    if target == JobStage.REVISION_REQUESTED:
        if job.stage == JobStage.AWAITING_QA:
            next_retries = job.retry_count + 1
            next_revision = job.revision + 1
            if next_retries > max_retries:
                return replace(
                    job,
                    stage=JobStage.BLOCKED,
                    revision=next_revision,
                    retry_count=next_retries,
                    qa_verdict=QAVerdict.REJECTED,
                    qa_approved_revision=None,
                    blocker_reason="Max QA retries exceeded",
                )
            return replace(
                job,
                stage=JobStage.REVISION_REQUESTED,
                revision=next_revision,
                retry_count=next_retries,
                qa_verdict=QAVerdict.REJECTED,
                qa_approved_revision=None,
                blocker_reason=reason,
            )

        return replace(
            job,
            stage=JobStage.REVISION_REQUESTED,
            revision=job.revision + 1,
            qa_verdict=QAVerdict.PENDING,
            qa_approved_revision=None,
            blocker_reason=reason,
        )

    if target == JobStage.QA_APPROVED:
        return replace(
            job,
            stage=JobStage.QA_APPROVED,
            qa_verdict=QAVerdict.APPROVED,
            qa_approved_revision=job.revision,
            blocker_reason=None,
        )

    if target == JobStage.BLOCKED:
        return replace(
            job,
            stage=JobStage.BLOCKED,
            blocker_reason=reason or job.blocker_reason or "Blocked",
        )

    cleared_reason = None if job.stage == JobStage.BLOCKED else job.blocker_reason
    return replace(job, stage=target, blocker_reason=cleared_reason)


def select_render_route(routes: list[RouteCandidate], *, spend_approved: bool) -> RouteDecision:
    """Pick the first eligible route from a fixed fallback chain without inventing extras."""
    if not routes:
        return RouteDecision(
            selected_route=None,
            blocked=True,
            blocker_reason="No rendering routes configured.",
            skipped=(),
        )

    skipped: list[tuple[str, str]] = []
    for candidate in routes:
        if not candidate.available:
            detail = candidate.unavailable_reason.strip() or "unavailable"
            skipped.append((candidate.name, detail))
            continue
        if candidate.paid and not spend_approved:
            skipped.append((candidate.name, "paid route requires spend approval"))
            continue
        return RouteDecision(
            selected_route=candidate.name,
            blocked=False,
            blocker_reason=None,
            skipped=tuple(skipped),
        )

    return RouteDecision(
        selected_route=None,
        blocked=True,
        blocker_reason="All configured rendering routes are unavailable or gated.",
        skipped=tuple(skipped),
    )
