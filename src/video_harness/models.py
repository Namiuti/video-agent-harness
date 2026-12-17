"""Domain models and value objects for the video agent harness."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class TrackKind(str, Enum):
    """Supported deliverable package shapes for vertical video pipelines."""

    STORY_TRIO = "story_trio"
    AVATAR_QUAD = "avatar_quad"


class JobStage(str, Enum):
    """Explicit lifecycle stages for a single video production job."""

    RESERVED = "RESERVED"
    SCRIPTED = "SCRIPTED"
    AWAITING_SPEND_APPROVAL = "AWAITING_SPEND_APPROVAL"
    RENDERING_PREVIEW = "RENDERING_PREVIEW"
    PREVIEW_READY = "PREVIEW_READY"
    RENDERING_FINAL = "RENDERING_FINAL"
    AWAITING_QA = "AWAITING_QA"
    REVISION_REQUESTED = "REVISION_REQUESTED"
    QA_APPROVED = "QA_APPROVED"
    DELIVERED = "DELIVERED"
    PUBLISHED = "PUBLISHED"
    BLOCKED = "BLOCKED"
    ARCHIVED = "ARCHIVED"


class QAVerdict(str, Enum):
    """Independent audiovisual quality review states."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class TopicSpec:
    """Normalized topic metadata used for cross-track fingerprint deduplication."""

    topic_key: str
    central_question: str
    mechanism: str
    source_url: str
    title: str
    language: str = "pt-BR"


@dataclass(frozen=True)
class MusicTrack:
    """Background music track entry with verified free commercial licensing."""

    job_code: str
    title: str
    artist: str
    style: str
    license_name: str
    source_url: str


@dataclass(frozen=True)
class JobRecord:
    """Persisted state of one video job."""

    job_code: str
    track: TrackKind
    stage: JobStage = JobStage.RESERVED
    revision: int = 1
    retry_count: int = 0
    spend_approved: bool = False
    qa_verdict: QAVerdict = QAVerdict.PENDING
    qa_approved_revision: int | None = None
    active_route: str | None = None
    blocker_reason: str | None = None


@dataclass(frozen=True)
class MediaSpec:
    """Technical video and audio thresholds for mobile 9:16 deliverables."""

    min_width: int = 720
    min_height: int = 1280
    target_fps: float = 30.0
    fps_tolerance: float = 1.5
    min_duration_s: float = 15.0
    max_duration_s: float = 60.0
    max_peak_db: float = -1.0
    min_mean_db: float = -30.0
    allowed_video_codecs: tuple[str, ...] = ("h264",)
    allowed_audio_codecs: tuple[str, ...] = ("aac",)


@dataclass(frozen=True)
class MediaReport:
    """Result of evaluating technical stream and loudness checks."""

    passed: bool
    width: int | None
    height: int | None
    fps: float | None
    duration_s: float | None
    video_codec: str | None
    audio_codec: str | None
    mean_volume_db: float | None
    max_volume_db: float | None
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class CaptionLintResult:
    """Structured output of the bilingual social caption linter."""

    status: str
    cleaned_text: str
    changes: tuple[str, ...]
    preview_125: str
    fails: tuple[str, ...]
    warns: tuple[str, ...]
    char_count: int


@dataclass(frozen=True)
class DeliveryArtifact:
    """Verified local file queued inside a delivery package."""

    extension: str
    filename: str
    path: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class DeliveryDecision:
    """Outcome of the pre-upload delivery gate."""

    eligible: bool
    code: str
    reason: str
    upload_order: tuple[DeliveryArtifact, ...] = ()


@dataclass(frozen=True)
class RouteCandidate:
    """Ordered rendering route in a bounded fallback chain."""

    name: str
    available: bool
    paid: bool = False
    unavailable_reason: str = ""


@dataclass(frozen=True)
class RouteDecision:
    """Selected rendering route or explicit blocked trace."""

    selected_route: str | None
    blocked: bool
    blocker_reason: str | None = None
    skipped: tuple[tuple[str, str], ...] = field(default_factory=tuple)
