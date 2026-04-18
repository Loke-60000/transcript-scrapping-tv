"""Transcript formatting helpers."""

from __future__ import annotations

import re


SPEAKER_LINE_RE = re.compile(
    r"^(?P<speaker>[A-Z][A-Za-z0-9 .&'()\-/]+):\s*(?P<dialogue>.*)$"
)
STAGE_DIRECTION_RE = re.compile(r"^(\[.*\]|\(.*\)|Opening Credits|Closing Credits|Commercial Break|End)$")


class SpeakerFormatter:
    def count_explicit_speaker_lines(self, transcript: str) -> tuple[int, int, int]:
        explicit = 0
        total = 0
        stage_directions = 0
        for raw_line in transcript.splitlines():
            line = self.normalize_line(raw_line)
            if not line:
                continue
            if self.is_stage_direction(line):
                stage_directions += 1
                continue
            total += 1
            if SPEAKER_LINE_RE.match(line):
                explicit += 1
        return explicit, total, stage_directions

    def normalize_line(self, line: str) -> str:
        return re.sub(r"\s+", " ", line).strip()

    def normalize_speaker(self, speaker: str) -> str:
        return self.normalize_line(speaker)

    def is_stage_direction(self, line: str) -> bool:
        return bool(STAGE_DIRECTION_RE.match(line))

    def format(self, transcript: str) -> dict[str, object]:
        explicit_count, total_count, stage_direction_count = self.count_explicit_speaker_lines(transcript)
        speaker_ratio = (explicit_count / total_count) if total_count else 0.0
        continuation_mode = speaker_ratio >= 0.2

        output_lines: list[str] = []
        current_speaker: str | None = None
        current_parts: list[str] = []
        speaker_line_count = 0

        def flush() -> None:
            nonlocal current_speaker, current_parts, speaker_line_count
            if current_speaker is None:
                return

            dialogue = self.normalize_line(" ".join(current_parts))
            if dialogue:
                output_lines.append(f"{current_speaker}: {dialogue}")
            else:
                output_lines.append(f"{current_speaker}:")
            speaker_line_count += 1
            current_speaker = None
            current_parts = []

        for raw_line in transcript.splitlines():
            line = self.normalize_line(raw_line)
            if not line:
                continue

            speaker_match = SPEAKER_LINE_RE.match(line)
            if speaker_match:
                flush()
                current_speaker = self.normalize_speaker(speaker_match.group("speaker"))
                dialogue = self.normalize_line(speaker_match.group("dialogue"))
                if dialogue:
                    current_parts.append(dialogue)
                continue

            if self.is_stage_direction(line):
                flush()
                output_lines.append(line)
                continue

            if continuation_mode and current_speaker is not None:
                current_parts.append(line)
            else:
                flush()
                output_lines.append(line)

        flush()

        return {
            "text": "\n".join(output_lines),
            "speaker_line_count": speaker_line_count,
            "applied": speaker_line_count > 0 and total_count > 0 and speaker_line_count == total_count,
            "mode": "continuation" if continuation_mode else "explicit-only",
            "total_dialogue_lines": total_count,
            "stage_direction_lines": stage_direction_count,
        }
