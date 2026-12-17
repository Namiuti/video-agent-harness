# Architecture

`video-agent-harness` isolates planning, paid synthesis, technical validation, independent review, delivery, and public portfolio export into explicit gates backed by a local SQLite ledger.

## 1. Job lifecycle and invariants

Every video job moves through explicit `JobStage` states enforced by `transition_job`:

| Stage | Purpose | Guard |
|---|---|---|
| `RESERVED` | Topic locked across all tracks | Atomic `INSERT OR IGNORE` plus semantic fingerprint check |
| `SCRIPTED` | Script, scenes, and captions ready | Reuses normalized topic metadata |
| `AWAITING_SPEND_APPROVAL` | Holding before paid TTS or cloud render | Blocks `paid_step=True` transitions while `spend_approved=False` |
| `RENDERING_PREVIEW` | Low-cost sync and layout preview | Requires spend approval if `paid_step=True` |
| `PREVIEW_READY` | Preview available for inspection | Cannot jump directly to `DELIVERED` |
| `RENDERING_FINAL` | Full 9:16 H.264/AAC assembly | Requires selected fallback route |
| `AWAITING_QA` | Waiting for independent reviewer | Producer cannot self-approve |
| `REVISION_REQUESTED` | QA rejected current revision | Increments `revision` and `retry_count`; blocks after `max_retries` |
| `QA_APPROVED` | Reviewer passed exact revision | Binds `qa_approved_revision == revision` |
| `DELIVERED` | All files verified and queued | Requires exact revision QA match and `.mp4`-last order |
| `PUBLISHED` | Marked live downstream | Separate from local delivery |
| `BLOCKED` | Halted on exceeded retries or missing auth | Requires explicit remediation before resuming |
| `ARCHIVED` | Historical record kept for deduplication | Terminal state; still blocks topic reuse |

Preview approval never unlocks `DELIVERED`. Any rejection from `AWAITING_QA` increments `revision` and clears `qa_approved_revision`, forcing a full re-render and fresh review before delivery becomes eligible again.

## 2. Atomic SQLite reservation and normalized fingerprint deduplication

Parallel producer agents often read candidate topics before writing. Checking and inserting without an atomic key creates duplicate videos across tracks or languages.

`HarnessLedger.reserve_job` starts an immediate SQLite write transaction before checking the central question, technical mechanism, topic key, and source URL. That serializes competing writers around the read-and-insert boundary. It normalizes question and mechanism text via `normalize_fingerprint` (NFD Unicode decomposition, diacritic removal, lowercase, punctuation stripping, and bilingual stopword filtering). The query checks all rows in `jobs`, including `DELIVERED`, `PUBLISHED`, and `ARCHIVED`, then verifies the inserted row by reading back its job code and topic key. This is normalized-text collision detection, not a semantic model of meaning.

## 3. Bounded fallback routes

`select_render_route` evaluates an ordered `RouteCandidate` list such as local HTML-to-video rendering first, browser video generation second, and template fallback third. If an earlier route fails quota or session checks, the selector falls back cleanly without changing the script, caption, music, or QA standards, and refuses to fall through into a paid route unless `spend_approved=True`.

## 4. Audio mixing, music rotation, and light-clothing chroma cutouts

Background tracks must carry an explicit recognized commercial-use license (`CC0`, `CC BY`, `Royalty-Free`, `Public Domain`, or `MIT`), a source URL, and cannot repeat the previous job's `(title, artist)` pair. Noncommercial license variants are rejected. `build_audio_mix_command` uses `sidechaincompress` to duck music underneath narration and targets `-14.0` LUFS with `-1.5` dB true peak.

When cutting out character sprite sheets wearing white or cream clothing against a cream canvas, simple color-distance keying punches transparent holes inside the shirt. Production pipelines avoid this by sealing any open bottom torso edge against the frame border, exterior flood-filling the background to chroma green (`#A0D7A0`), keying against that green, and restoring the cream `--background` color variable before final HTML/FFmpeg composition.

## 5. Upload-last delivery atomicity and sanitized portfolio bridge

Cloud watch folders frequently trigger downstream publishing jobs as soon as an `.mp4` file lands. `evaluate_delivery_package` verifies every required sibling file (`.jpg` cover, UTF-8 `.txt` caption, and optional `.pdf` guide for `avatar_quad`), checks filename and SHA-256 uniqueness against prior deliveries, and emits `upload_order` with `.mp4` strictly last.

After delivery, `scan_paths` ensures no private workspace paths, secrets, national IDs, phone numbers, email addresses, or binary deliverables leak into public Markdown guides, news digests, or architecture repositories.
