"""Unit tests for FFmpeg assembly command builders."""

from __future__ import annotations

import unittest
from pathlib import Path

from video_harness.assembly import (
    build_audio_mix_command,
    build_concat_command,
    build_contact_sheet_command,
    build_last_frame_command,
)


class AssemblyTests(unittest.TestCase):
    def test_build_concat_command_normalizes_fps_and_vertical_aspect(self) -> None:
        cmd = build_concat_command([Path("c1.mp4"), Path("c2.mp4")], Path("out.mp4"), width=1080, height=1920, fps=30)
        joined = " ".join(cmd)
        self.assertIn("fps=30,scale=1080:1920", joined)
        self.assertIn("concat=n=2:v=1:a=1", joined)
        self.assertIn("libx264", cmd)
        self.assertEqual(cmd[-1], "out.mp4")

    def test_build_last_frame_command(self) -> None:
        cmd = build_last_frame_command(Path("scene1.mp4"), Path("frame.jpg"))
        self.assertIn("-sseof", cmd)
        self.assertEqual(cmd[-1], "frame.jpg")

    def test_build_audio_mix_command_uses_ducking_and_loudnorm(self) -> None:
        cmd = build_audio_mix_command(Path("v.mp4"), Path("narr.wav"), Path("bgm.mp3"), Path("final.mp4"))
        fc_index = cmd.index("-filter_complex") + 1
        self.assertIn("sidechaincompress", cmd[fc_index])
        self.assertIn("loudnorm=I=-14.0", cmd[fc_index])

    def test_build_contact_sheet_command(self) -> None:
        cmd = build_contact_sheet_command(Path("final.mp4"), Path("sheet.jpg"), fps=2, cols=4, rows=4)
        vf_index = cmd.index("-vf") + 1
        self.assertEqual(cmd[vf_index], "fps=2,scale=270:480,tile=4x4")


if __name__ == "__main__":
    unittest.main()
