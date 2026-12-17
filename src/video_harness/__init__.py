"""Zero-dependency Python harness for multi-agent vertical video generation."""

from .ledger import DuplicateTopicError, HarnessLedger, IndependentReviewerError, MusicPolicyError, normalize_fingerprint
from .models import (
    CaptionLintResult,
    DeliveryArtifact,
    DeliveryDecision,
    JobRecord,
    JobStage,
    MediaReport,
    MediaSpec,
    MusicTrack,
    QAVerdict,
    RouteCandidate,
    RouteDecision,
    TopicSpec,
    TrackKind,
)
from .state_machine import (
    ALLOWED_TRANSITIONS,
    DeliveryGateError,
    HarnessError,
    InvalidTransitionError,
    SpendApprovalRequiredError,
    select_render_route,
    transition_job,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ALLOWED_TRANSITIONS",
    "CaptionLintResult",
    "DeliveryArtifact",
    "DeliveryDecision",
    "DeliveryGateError",
    "DuplicateTopicError",
    "HarnessError",
    "HarnessLedger",
    "IndependentReviewerError",
    "InvalidTransitionError",
    "JobRecord",
    "JobStage",
    "MediaReport",
    "MediaSpec",
    "MusicPolicyError",
    "MusicTrack",
    "QAVerdict",
    "RouteCandidate",
    "RouteDecision",
    "SpendApprovalRequiredError",
    "TopicSpec",
    "TrackKind",
    "normalize_fingerprint",
    "select_render_route",
    "transition_job",
]
