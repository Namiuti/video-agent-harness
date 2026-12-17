"""Bilingual social caption cleaner and linter."""

from __future__ import annotations

import re
import unicodedata

from ..models import CaptionLintResult

INVISIBLE_CHARS = frozenset({
    "\u200b", "\u200c", "\u200d", "\u200e", "\u200f",
    "\u2060", "\ufeff", "\u00ad", "\u00a0", "\u202f",
})

GENERIC_HASHTAGS = frozenset({"#viral", "#fyp", "#explorepage", "#foryou", "#reelsviral"})

SLOP_PATTERNS: tuple[str, ...] = (
    r"\bno mundo (acelerado |atual )?de hoje\b",
    r"\bvale (a pena )?(destacar|ressaltar|lembrar)\b",
    r"\bem suma\b",
    r"\bdiante disso\b",
    r"\bneste v[íi]deo vou te mostrar\b",
    r"\bpare de rolar\b",
    r"\bsiga para mais\b",
    r"\bmarque algu[ée]m que\b",
    r"\bn[ãa]o [ée] (apenas|s[óo]) .{1,40}, [ée] \b",
    r"\bn[ãa]o s[óo] .{1,40} mas tamb[ée]m\b",
    r"\bin today's fast-paced world\b",
    r"\bdelve into\b",
    r"\bnot just .{1,40}, it'?s\b",
    r"\bstop scrolling\b",
    r"\bfollow for more\b",
    r"\bcrucial\b",
)

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "]",
    flags=re.UNICODE,
)


def clean_caption_text(text: str) -> tuple[str, list[str]]:
    """Strip invisible format characters and normalize machine typography."""
    changes: list[str] = []

    cleaned = "".join(
        ch for ch in text
        if ch not in INVISIBLE_CHARS and unicodedata.category(ch) != "Cf"
    )
    if cleaned != text:
        changes.append("removed invisible format characters")

    normalized = (
        cleaned.replace("\u2014", ", ")
        .replace("\u2013", "-")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u2026", "...")
    )
    normalized = re.sub(r" ,", ",", normalized)
    normalized = re.sub(r",  +", ", ", normalized)
    if normalized != cleaned:
        changes.append("normalized dashes, quotes, and ellipsis")

    return normalized, changes


def lint_caption(
    text: str,
    *,
    max_chars: int = 2200,
    hook_limit: int = 125,
    max_hashtags: int = 5,
    auto_clean: bool = True,
) -> CaptionLintResult:
    """Validate caption length, opening hook cut, hashtag limits, and AI clichés."""
    if auto_clean:
        working, changes = clean_caption_text(text)
    else:
        working, changes = text, []

    stripped = working.strip()
    if not stripped:
        return CaptionLintResult(
            status="FAIL",
            cleaned_text="",
            changes=tuple(changes),
            preview_125="",
            fails=("Caption is empty.",),
            warns=(),
            char_count=0,
        )

    fails: list[str] = []
    warns: list[str] = []

    if len(stripped) > max_chars:
        fails.append(f"Exceeds max length ({len(stripped)}/{max_chars} chars).")

    first_line = stripped.splitlines()[0].strip()
    if first_line.startswith("#"):
        fails.append("First line starts with a hashtag.")
    if EMOJI_RE.match(first_line):
        warns.append("First line starts with an emoji.")
    if len(first_line) > hook_limit:
        warns.append(f"First line is {len(first_line)} chars (feed cut is ~{hook_limit}).")

    hashtags = re.findall(r"#[\w\u00C0-\u00FF]+", stripped, flags=re.IGNORECASE)
    if len(hashtags) > max_hashtags:
        fails.append(f"Found {len(hashtags)} hashtags (maximum allowed: {max_hashtags}).")

    generic_found = [tag for tag in hashtags if tag.lower() in GENERIC_HASHTAGS]
    if generic_found:
        warns.append(f"Generic low-signal hashtags: {', '.join(generic_found)}.")

    if re.search(r"https?://\S+", stripped):
        warns.append("URL detected inside caption body.")

    emojis = EMOJI_RE.findall(stripped)
    density = (len(emojis) / max(len(stripped), 1)) * 100.0
    if density > 4.0:
        warns.append(f"High emoji density ({len(emojis)} emojis, {density:.1f}/100 chars).")

    for pattern in SLOP_PATTERNS:
        match = re.search(pattern, stripped, flags=re.IGNORECASE)
        if match:
            warns.append(f"Possible AI cliché detected: '{match.group(0)}'.")

    preview = stripped[:hook_limit].replace("\n", " ")
    status = "FAIL" if fails else ("WARN" if warns else "READY")
    return CaptionLintResult(
        status=status,
        cleaned_text=stripped,
        changes=tuple(changes),
        preview_125=preview,
        fails=tuple(fails),
        warns=tuple(warns),
        char_count=len(stripped),
    )
