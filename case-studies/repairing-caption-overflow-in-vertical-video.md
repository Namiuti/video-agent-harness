# Repairing caption overflow in a vertical video

An opening caption was clipped at the right edge of a 9:16 export. The caption text file had already passed its readiness check, so the defect was in the rendered card layout. The closing music credit also needed a safe width and line wrapping.

## What changed

Both cards received the same fixed safe width and explicit wrapping. The final render was sampled across the timeline, with a separate check at the opening frame where the caption had clipped and at the closing credit card.

The caption text file and cover image stayed unchanged. The video was rendered again, then remuxed with the previously approved AAC track. The decoded PCM checksum matched the approved audio, confirming that the video-only correction did not change the soundtrack.

## Checks on the delivered revision

- The H.264 export is 1080 × 1920 at 30 fps and runs for 44.4 seconds.
- Full decoding completed without errors.
- Sampled captions stayed inside the safe area, and the final music credit was legible.
- The JPEG cover was inspected at its native 1080 × 1920 size.
- EBU R128 measured −14.3 LUFS integrated loudness and −1.1 dBFS true peak.
- The external caption file remained UTF-8 plain text and matched the previously approved copy.

## Review pattern

1. Check the first frames and the closing card directly; a text linter cannot detect a rendered crop.
2. Sample frames across the full timeline to catch later captions with different lengths.
3. Give captions and credit cards a shared safe width, then verify the final export at the actual delivery resolution.
4. After a video-only render, compare the decoded audio with the approved track before delivery.
5. Bind approval to the exact exported revision. Any later edit requires the affected checks to run again.

These checks cover frame layout, file integrity, and audio continuity. They do not assess narration quality through subjective listening.
