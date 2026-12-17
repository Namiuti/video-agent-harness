# video-agent-harness

Python harness for autonomous vertical video generation pipelines with no runtime dependencies.

Autonomous video agents fail in predictable ways: duplicate topics across parallel tracks, paid TTS calls running before human approval, half-uploaded bundles triggering watch folders, consecutive reuse of the same background track, and accidental PII leaks when publishing case studies. This repository encodes the operational gates, SQLite ledger, state machine, FFmpeg command builders, and publishing sanitizer as testable Python modules.

## Pipeline flow

```mermaid
flowchart LR
    Scout["Topic Scout"] --> Dedupe["Ledger Dedupe"]
    Dedupe --> Spend["Spend Approval Gate"]
    Spend --> Route["Fallback Route Selector"]
    Route --> Render["Render and FFmpeg Assembly"]
    Render --> MediaQA["Stream and Loudness QA"]
    MediaQA --> Review["Independent Reviewer"]
    Review -->|Rejected| Render
    Review -->|Approved rev match| Delivery["Upload-Last Package Gate"]
    Delivery --> Portfolio["Sanitized Portfolio Bridge"]
```

## Features

- SQLite job reservation (`HarnessLedger`) that serializes competing writers and compares normalized question, mechanism, topic-key, and source fingerprints across tracks.
- Strict job lifecycle state machine (`transition_job`) that blocks paid synthesis without explicit approval, tracks QA revisions, caps retries, and prevents delivery unless QA approved the current revision.
- Ordered fallback route selector (`select_render_route`) that respects spend gates and fails closed when every route is unavailable.
- Commercial music rotation checks that recognize common commercial-use license names, reject noncommercial variants, and block consecutive artist/title repeats.
- Bilingual Portuguese and English social caption linter checking the 125-character hook cutoff, hashtag cap, URL placement, invisible characters, and AI clichés.
- Stream and loudness verifier using `ffprobe` and `ffmpeg` `volumedetect` for 9:16 H.264/AAC vertical outputs, plus pure FFmpeg command builders for frame continuity, audio ducking, and 2 fps QA contact sheets.
- Pre-upload delivery gate guaranteeing complete 3-file (`story_trio`) or 4-file (`avatar_quad`) packages, valid UTF-8 captions, SHA-256 deduplication, and `.mp4`-last upload order.
- Portable security and PII sanitizer blocking secrets, emails, national IDs, phone numbers, street addresses, private IPs, and forbidden binaries before pushing to public repositories.

## Quickstart

Run the full unit test suite and self-contained simulation with zero external packages:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m video_harness.cli demo
```

Inspect a rendered vertical video file when `ffmpeg` and `ffprobe` are installed:

```bash
PYTHONPATH=src python3 -m video_harness.cli verify-media path/to/final.mp4
```

Scan a staging folder before pushing to a public repository:

```bash
PYTHONPATH=src python3 -m video_harness.cli sanitize path/to/staging
```

## CLI subcommands

| Subcommand | Purpose |
|---|---|
| `init-db` | Initialize the SQLite operational ledger |
| `reserve` | Reserve a topic atomically with cross-track collision checks |
| `music-check` | Validate free commercial licensing and avoid consecutive track repeats |
| `lint-caption` | Clean invisible characters and check 125-char hook and hashtag limits |
| `verify-media` | Run `ffprobe`, `volumedetect`, and stream decode checks on an MP4 |
| `delivery-gate` | Validate package completeness, QA revision match, hashes, and `.mp4`-last order |
| `sanitize` | Scan staged files for secrets, PII, private paths, and binary assets |
| `demo` | Run an end-to-end pipeline walkthrough in a temporary directory |

## Project layout

- `src/video_harness/models.py`: domain enums and immutable records.
- `src/video_harness/state_machine.py`: lifecycle transitions, spend lock, QA retry cap, and fallback route selector.
- `src/video_harness/ledger.py`: WAL-mode SQLite ledger for jobs, QA reviews, music rotation, and delivery hashes.
- `src/video_harness/assembly.py`: pure FFmpeg command builders for concatenation, last-frame extraction, audio ducking, and QA contact sheets.
- `src/video_harness/gates/`: `caption_lint.py`, `media_qa.py`, `delivery_gate.py`, and `publish_sanitizer.py`.
- `examples/adapters.py`: provider-agnostic protocols for scene generation, TTS, storage upload, and portfolio curation.
- `docs/ARCHITECTURE.md`: detailed design invariants and production failure patterns.
- `case-studies/`: sanitized production engineering write-ups covering physics explainers, caption layout, pipeline assembly, and safety review boundaries.

## License

MIT.
