"""Provider-agnostic adapter protocols and minimal reference stubs.

Implement these protocols to plug in your own generative video backend,
text-to-speech engine, cloud storage destination, or GitHub PR curator
without coupling domain gates to any specific vendor.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from video_harness.models import DeliveryArtifact, JobRecord, TopicSpec


class SceneGenerator(Protocol):
    """Generates or renders individual vertical video clips for a scripted job."""

    def generate_scene(self, job: JobRecord, scene_index: int, prompt: str, reference_frame: Path | None) -> Path:
        """Return the path to a rendered local video clip."""


class VoiceSynthesizer(Protocol):
    """Synthesizes speech narration after explicit spend approval."""

    def synthesize(self, job: JobRecord, script_text: str, output_audio: Path) -> Path:
        """Synthesize narration audio and return the output audio path."""


class StoragePublisher(Protocol):
    """Uploads verified package artifacts strictly in gate-approved order."""

    def upload_artifact(self, destination: str, artifact: DeliveryArtifact) -> str:
        """Upload one artifact and return its remote identifier or URL."""


class PortfolioCurator(Protocol):
    """Transforms completed jobs into sanitized public Markdown documentation."""

    def export_case_study(self, job: JobRecord, topic: TopicSpec, staging_dir: Path) -> Path:
        """Write sanitized Markdown to staging_dir and return the file path."""


class LocalStubStoragePublisher:
    """Reference publisher that copies verified artifacts into a local outbox in upload order."""

    def upload_artifact(self, destination: str, artifact: DeliveryArtifact) -> str:
        dest_dir = Path(destination)
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / artifact.filename
        target.write_bytes(Path(artifact.path).read_bytes())
        return str(target)
