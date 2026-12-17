"""Pre-upload delivery gate enforcing complete packages, QA revision match, deduplication, and mp4-last order."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ..models import DeliveryArtifact, DeliveryDecision, JobRecord, JobStage, QAVerdict, TrackKind

REQUIRED_EXTENSIONS: dict[TrackKind, tuple[str, ...]] = {
    TrackKind.STORY_TRIO: (".jpg", ".txt", ".mp4"),
    TrackKind.AVATAR_QUAD: (".jpg", ".txt", ".pdf", ".mp4"),
}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def evaluate_delivery_package(
    job: JobRecord,
    package_dir: Path | str,
    *,
    existing_names: set[str] | None = None,
    existing_hashes: set[str] | None = None,
) -> DeliveryDecision:
    """Validate deliverable completeness, revision QA, plain-text caption, uniqueness, and upload order."""
    if job.stage != JobStage.QA_APPROVED or job.qa_verdict != QAVerdict.APPROVED:
        return DeliveryDecision(
            eligible=False,
            code="BLOCK_QA_NOT_APPROVED",
            reason=f"Job {job.job_code} is at stage {job.stage.value} with QA {job.qa_verdict.value}.",
        )

    if job.qa_approved_revision != job.revision:
        return DeliveryDecision(
            eligible=False,
            code="BLOCK_QA_NOT_APPROVED",
            reason=f"QA approval is for revision {job.qa_approved_revision}, current revision is {job.revision}.",
        )

    root = Path(package_dir)
    if not root.is_dir():
        return DeliveryDecision(
            eligible=False,
            code="BLOCK_INCOMPLETE_PACKAGE",
            reason=f"Delivery directory does not exist: {root}",
        )

    required_exts = REQUIRED_EXTENSIONS[job.track]
    names_seen = existing_names or set()
    hashes_seen = existing_hashes or set()
    artifacts: list[DeliveryArtifact] = []

    for ext in required_exts:
        filename = f"{job.job_code}{ext}"
        file_path = root / filename
        if not file_path.is_file():
            return DeliveryDecision(
                eligible=False,
                code="BLOCK_INCOMPLETE_PACKAGE",
                reason=f"Missing required artifact: {filename}",
            )

        size_bytes = file_path.stat().st_size
        if size_bytes <= 0:
            return DeliveryDecision(
                eligible=False,
                code="BLOCK_INCOMPLETE_PACKAGE",
                reason=f"Artifact is empty: {filename}",
            )

        if ext == ".txt":
            try:
                caption = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                return DeliveryDecision(
                    eligible=False,
                    code="BLOCK_INVALID_CAPTION_TEXT",
                    reason=f"Caption file {filename} is not valid UTF-8 plain text: {exc}",
                )
            if not caption.strip():
                return DeliveryDecision(
                    eligible=False,
                    code="BLOCK_INVALID_CAPTION_TEXT",
                    reason=f"Caption file {filename} contains only whitespace.",
                )

        if filename in names_seen:
            return DeliveryDecision(
                eligible=False,
                code="BLOCK_DUPLICATE_NAME",
                reason=f"Destination already contains artifact named {filename}.",
            )

        file_hash = _sha256_file(file_path)
        if file_hash in hashes_seen:
            return DeliveryDecision(
                eligible=False,
                code="BLOCK_DUPLICATE_HASH",
                reason=f"Destination already contains identical file hash for {filename}.",
            )

        artifacts.append(
            DeliveryArtifact(
                extension=ext,
                filename=filename,
                path=str(file_path),
                size_bytes=size_bytes,
                sha256=file_hash,
            )
        )

    return DeliveryDecision(
        eligible=True,
        code="ELIGIBLE_FOR_UPLOAD",
        reason="All artifacts verified; upload in order with .mp4 last.",
        upload_order=tuple(artifacts),
    )
