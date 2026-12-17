"""SQLite persistence for atomic topic reservation, QA history, music rotation, and delivery audit."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .models import (
    DeliveryDecision,
    JobRecord,
    JobStage,
    MusicTrack,
    QAVerdict,
    TopicSpec,
    TrackKind,
)
from .state_machine import HarnessError, transition_job


class DuplicateTopicError(HarnessError):
    """Raised when normalized topic fingerprints collide with existing work."""


class IndependentReviewerError(HarnessError):
    """Raised when QA is recorded without an independent reviewer identifier."""


class MusicPolicyError(HarnessError):
    """Raised when background music lacks commercial license proof or repeats consecutively."""


STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "by", "com", "da", "das", "de", "do",
    "dos", "e", "em", "for", "from", "how", "in", "is", "na", "nas", "no", "nos",
    "o", "of", "on", "or", "os", "ou", "para", "por", "que", "se", "the", "to",
    "um", "uma", "why", "with",
})

COMMERCIAL_SAFE_LICENSE_PATTERNS = (
    re.compile(r"\bcc0\b"),
    re.compile(r"\bcc by(?: sa| nd)?\b"),
    re.compile(r"\bcreative commons attribution(?: sharealike| no derivatives)?\b"),
    re.compile(r"\bpublic domain\b"),
    re.compile(r"\broyalty free\b"),
    re.compile(r"\bmit\b"),
)
NONCOMMERCIAL_LICENSE_PATTERN = re.compile(
    r"\b(?:nc|noncommercial|non commercial|not for commercial|no commercial)\b"
)

DISALLOWED_REVIEWERS = frozenset({"", "producer", "self", "auto", "generator"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_fingerprint(text: str) -> str:
    """Normalize text across accents, possessives, punctuation, casing, and common stopwords."""
    nfd = unicodedata.normalize("NFD", text.lower().strip())
    ascii_like = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    ascii_like = re.sub(r"['\u2019]s\b", "", ascii_like)
    tokens = re.findall(r"[a-z0-9]+", ascii_like)
    filtered = [tok for tok in tokens if tok not in STOPWORDS]
    return " ".join(filtered if filtered else tokens)


class HarnessLedger:
    """SQLite-backed operational ledger for video production jobs."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def __enter__(self) -> HarnessLedger:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection cleanly."""
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_code TEXT PRIMARY KEY,
                track TEXT NOT NULL,
                topic_key TEXT NOT NULL UNIQUE,
                question_fp TEXT NOT NULL UNIQUE,
                mechanism_fp TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                language TEXT NOT NULL,
                stage TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1,
                retry_count INTEGER NOT NULL DEFAULT 0,
                spend_approved INTEGER NOT NULL DEFAULT 0,
                qa_verdict TEXT NOT NULL DEFAULT 'PENDING',
                qa_approved_revision INTEGER,
                active_route TEXT,
                blocker_reason TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_mechanism_fp ON jobs (mechanism_fp);

            CREATE TABLE IF NOT EXISTS music_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_code TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                style TEXT NOT NULL,
                license_name TEXT NOT NULL,
                source_url TEXT NOT NULL,
                used_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS qa_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_code TEXT NOT NULL,
                revision INTEGER NOT NULL,
                reviewer TEXT NOT NULL,
                verdict TEXT NOT NULL,
                notes TEXT NOT NULL,
                reviewed_at TEXT NOT NULL,
                FOREIGN KEY (job_code) REFERENCES jobs(job_code)
            );

            CREATE TABLE IF NOT EXISTS deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_code TEXT NOT NULL UNIQUE,
                package_hash TEXT NOT NULL,
                files_json TEXT NOT NULL,
                delivered_at TEXT NOT NULL,
                FOREIGN KEY (job_code) REFERENCES jobs(job_code)
            );
            """
        )
        self._conn.commit()

    def _row_to_job(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_code=row["job_code"],
            track=TrackKind(row["track"]),
            stage=JobStage(row["stage"]),
            revision=int(row["revision"]),
            retry_count=int(row["retry_count"]),
            spend_approved=bool(row["spend_approved"]),
            qa_verdict=QAVerdict(row["qa_verdict"]),
            qa_approved_revision=row["qa_approved_revision"],
            active_route=row["active_route"],
            blocker_reason=row["blocker_reason"],
        )

    def get_job(self, job_code: str) -> JobRecord:
        """Fetch a single job by code or raise KeyError if missing."""
        row = self._conn.execute("SELECT * FROM jobs WHERE job_code = ?", (job_code,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown job_code: {job_code}")
        return self._row_to_job(row)

    def _save_job(self, job: JobRecord) -> JobRecord:
        self._conn.execute(
            """
            UPDATE jobs
               SET stage = ?,
                   revision = ?,
                   retry_count = ?,
                   spend_approved = ?,
                   qa_verdict = ?,
                   qa_approved_revision = ?,
                   active_route = ?,
                   blocker_reason = ?,
                   updated_at = ?
             WHERE job_code = ?
            """,
            (
                job.stage.value,
                job.revision,
                job.retry_count,
                1 if job.spend_approved else 0,
                job.qa_verdict.value,
                job.qa_approved_revision,
                job.active_route,
                job.blocker_reason,
                _utc_now(),
                job.job_code,
            ),
        )
        self._conn.commit()
        return self.get_job(job.job_code)

    def reserve_job(self, job_code: str, track: TrackKind, topic: TopicSpec) -> JobRecord:
        """Atomically reserve a job slot after checking cross-track semantic collisions."""
        question_fp = normalize_fingerprint(topic.central_question)
        mechanism_fp = normalize_fingerprint(topic.mechanism)
        topic_key = topic.topic_key.strip()
        source_url = topic.source_url.strip()

        if not job_code.strip() or not topic_key or not question_fp or not mechanism_fp:
            raise ValueError("job_code, topic_key, central_question, and mechanism must be non-empty.")

        self._conn.execute("BEGIN IMMEDIATE")
        try:
            conflict = self._conn.execute(
                """
                SELECT job_code, track, stage
                  FROM jobs
                 WHERE job_code = ?
                    OR topic_key = ?
                    OR question_fp = ?
                    OR mechanism_fp = ?
                    OR (? != '' AND source_url = ?)
                 LIMIT 1
                """,
                (job_code, topic_key, question_fp, mechanism_fp, source_url, source_url),
            ).fetchone()
            if conflict is not None:
                raise DuplicateTopicError(
                    f"Normalized topic fingerprints collide with existing job {conflict['job_code']} "
                    f"(track={conflict['track']}, stage={conflict['stage']})."
                )

            self._conn.execute(
                """
                INSERT OR IGNORE INTO jobs (
                    job_code, track, topic_key, question_fp, mechanism_fp, source_url,
                    title, language, stage, revision, retry_count, spend_approved,
                    qa_verdict, qa_approved_revision, active_route, blocker_reason, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, 'PENDING', NULL, NULL, NULL, ?)
                """,
                (
                    job_code,
                    track.value,
                    topic_key,
                    question_fp,
                    mechanism_fp,
                    source_url,
                    topic.title.strip(),
                    topic.language.strip() or "pt-BR",
                    JobStage.RESERVED.value,
                    _utc_now(),
                ),
            )

            row = self._conn.execute(
                "SELECT * FROM jobs WHERE job_code = ? AND topic_key = ?",
                (job_code, topic_key),
            ).fetchone()
            if row is None:
                raise DuplicateTopicError(f"Failed atomic ownership verification for {job_code} / {topic_key}.")
            self._conn.commit()
            return self._row_to_job(row)
        except Exception:
            self._conn.rollback()
            raise

    def advance_job(
        self,
        job_code: str,
        target: JobStage,
        *,
        paid_step: bool = False,
        max_retries: int = 2,
        reason: str | None = None,
        active_route: str | None = None,
    ) -> JobRecord:
        """Transition a persisted job via state-machine invariants and save it."""
        current = self.get_job(job_code)
        updated = transition_job(current, target, paid_step=paid_step, max_retries=max_retries, reason=reason)
        if active_route is not None:
            updated = JobRecord(
                job_code=updated.job_code,
                track=updated.track,
                stage=updated.stage,
                revision=updated.revision,
                retry_count=updated.retry_count,
                spend_approved=updated.spend_approved,
                qa_verdict=updated.qa_verdict,
                qa_approved_revision=updated.qa_approved_revision,
                active_route=active_route,
                blocker_reason=updated.blocker_reason,
            )
        return self._save_job(updated)

    def approve_spend(self, job_code: str) -> JobRecord:
        """Record explicit spend approval for paid TTS or cloud rendering."""
        current = self.get_job(job_code)
        updated = JobRecord(
            job_code=current.job_code,
            track=current.track,
            stage=current.stage,
            revision=current.revision,
            retry_count=current.retry_count,
            spend_approved=True,
            qa_verdict=current.qa_verdict,
            qa_approved_revision=current.qa_approved_revision,
            active_route=current.active_route,
            blocker_reason=current.blocker_reason,
        )
        return self._save_job(updated)

    def record_qa_review(
        self,
        job_code: str,
        reviewer: str,
        verdict: QAVerdict,
        notes: str = "",
        *,
        max_retries: int = 2,
    ) -> JobRecord:
        """Log an independent QA review and transition the job accordingly."""
        clean_reviewer = reviewer.strip()
        if clean_reviewer.lower() in DISALLOWED_REVIEWERS:
            raise IndependentReviewerError("QA requires an explicit independent reviewer name.")

        current = self.get_job(job_code)
        if verdict == QAVerdict.APPROVED:
            next_job = transition_job(current, JobStage.QA_APPROVED, max_retries=max_retries)
        elif verdict == QAVerdict.REJECTED:
            next_job = transition_job(
                current,
                JobStage.REVISION_REQUESTED,
                max_retries=max_retries,
                reason=notes or "QA rejected",
            )
        else:
            raise ValueError("QA verdict recorded in review must be APPROVED or REJECTED.")

        self._conn.execute(
            """
            INSERT INTO qa_reviews (job_code, revision, reviewer, verdict, notes, reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (job_code, current.revision, clean_reviewer, verdict.value, notes.strip(), _utc_now()),
        )
        return self._save_job(next_job)

    def register_music(self, track: MusicTrack) -> None:
        """Enforce commercial licensing and forbid consecutive repeats before saving music usage."""
        title = track.title.strip()
        artist = track.artist.strip()
        license_name = track.license_name.strip()
        source_url = track.source_url.strip()

        if not title or not artist or not license_name or not source_url:
            raise MusicPolicyError("Music track requires title, artist, license_name, and source_url.")

        lic_normalized = re.sub(r"[^a-z0-9]+", " ", license_name.lower()).strip()
        has_noncommercial_term = NONCOMMERCIAL_LICENSE_PATTERN.search(lic_normalized) is not None
        has_commercial_license = any(pattern.search(lic_normalized) for pattern in COMMERCIAL_SAFE_LICENSE_PATTERNS)
        if has_noncommercial_term or not has_commercial_license:
            raise MusicPolicyError(
                f"License '{license_name}' does not indicate verified free commercial use."
            )

        last = self._conn.execute(
            "SELECT job_code, title, artist FROM music_history ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if last is not None:
            if (last["title"].strip().lower(), last["artist"].strip().lower()) == (
                title.lower(),
                artist.lower(),
            ):
                raise MusicPolicyError(
                    f"Track '{title}' by '{artist}' was already used on the previous project ({last['job_code']})."
                )

        self._conn.execute(
            """
            INSERT INTO music_history (job_code, title, artist, style, license_name, source_url, used_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (track.job_code, title, artist, track.style.strip(), license_name, source_url, _utc_now()),
        )
        self._conn.commit()

    def existing_delivery_inventory(self) -> tuple[set[str], set[str]]:
        """Return previously delivered filenames and SHA-256 hashes for duplicate prevention."""
        names: set[str] = set()
        hashes: set[str] = set()
        rows = self._conn.execute("SELECT files_json FROM deliveries").fetchall()
        for row in rows:
            files = json.loads(row["files_json"])
            for item in files:
                names.add(item["filename"])
                hashes.add(item["sha256"])
        return names, hashes

    def record_delivery(self, job_code: str, decision: DeliveryDecision) -> JobRecord:
        """Persist a verified delivery package and transition the job to DELIVERED."""
        if not decision.eligible or not decision.upload_order:
            raise ValueError("Cannot record an ineligible or empty delivery decision.")

        current = self.get_job(job_code)
        delivered_job = transition_job(current, JobStage.DELIVERED)
        files_payload = [
            {
                "extension": item.extension,
                "filename": item.filename,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
            }
            for item in decision.upload_order
        ]
        package_hash = "|".join(item.sha256 for item in decision.upload_order)

        self._conn.execute(
            """
            INSERT INTO deliveries (job_code, package_hash, files_json, delivered_at)
            VALUES (?, ?, ?, ?)
            """,
            (job_code, package_hash, json.dumps(files_payload), _utc_now()),
        )
        return self._save_job(delivered_job)
