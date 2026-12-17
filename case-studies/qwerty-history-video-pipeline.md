# Building a short video about QWERTY's debated origins

This case study describes a vertical video pipeline for a history topic whose explanation is still debated. The story follows the QWERTY arrangement shown in U.S. Patent 207,559, issued in 1878. Explanations involving typebar jams and telegraph operators' use of Morse code should be presented as hypotheses, not settled facts. The patent records a keyboard arrangement; it does not establish why it was chosen.

Source: [U.S. Patent 207,559](https://patents.google.com/patent/US207559A/en).

## Visual plan

The video combines generated clips with procedural scenes of a mechanical typewriter and a modern mobile keyboard. The typewriter scene shows the patent-era layout; the phone keyboard shows how the arrangement remains familiar today. Captions and narration distinguish documented evidence from competing explanations.

## Frame-rate conversion

Generated clips arrive at 24 frames per second, while the assembled vertical video targets 30. Motion-compensated interpolation creates the intermediate frames. The typewriter and keyboard scenes are rendered procedurally so their key positions and camera moves can be controlled independently of the generated clips.

Interpolation can introduce warped edges around moving keys and typebars. Review those areas at normal playback speed and in a frame-by-frame pass. If the motion looks unstable, simplify the move or use a cut instead of smoothing it.

## Narration and sound

Align local text-to-speech audio to the scene timing before the final mix. Duck the Creative Commons Attribution 4.0 music track beneath the narration, and include the required attribution with the published video.

The automated audio checks measure integrated loudness against a target of -14.4 LUFS and verify that the end card is silent, with a measured level near -91 dB. These readings flag mix and tail problems; listening through the full export still catches clicks, clipped words, or awkward transitions.

## Delivery checks

- Decode the final export with FFmpeg and confirm it plays from beginning to end.
- Check loudness and verify the end card has no audible tail.
- Preview the cover in 9:16, 4:5, and 1:1 crops so the keyboard and title remain visible.
- Run the caption linter for spelling, line breaks, and platform limits.
- Review the historical wording so the Morse and typebar explanations remain identified as debated hypotheses.

## Production pattern

Keep generated footage, procedural graphics, narration, and captions as separate inputs until assembly. That makes it possible to replace one scene or adjust timing without regenerating the entire video. Run media and caption checks on the final assembled revision, since edits after QA can invalidate earlier results.
