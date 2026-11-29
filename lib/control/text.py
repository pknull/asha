"""Shared terminal-safe Unicode admission policy for Control text."""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any


ZWJ = "\u200d"
KEYCAP = "\u20e3"


_LONG_RUN = re.compile(r'[\x21-\x7e]{129,}')
_SHORTENED_RUN = re.compile(
    r'''\ue000\S*[ \t]*[:=][ \t]*("[^"\n]*"|'[^'\n]*'|\S+)|\ue000\S*'''
)


def _cut_tail(value):
    boundary = next((i for i in range(len(value) - 1, -1, -1)
                     if value[i].isspace() or ord(value[i]) > 127), -1)
    return value[:boundary + 1].rstrip()


def _cut_head(value):
    boundary = next((i for i, char in enumerate(value)
                     if char.isspace() or ord(char) > 127), len(value))
    return value[boundary:].lstrip()


def redacted_excerpt(value, redact, *, head, tail, keep_newlines=False, deadline=None):
    """Return (text, truncated) or (None, False). Redact first, excerpt second."""
    if not isinstance(value, str):
        return None, False
    value = value.replace('\x00', '').replace('\ue000', '').strip()
    controls = r'[\x01-\x08\x0b-\x1f\x7f-\x9f]' if keep_newlines else r'[\x01-\x1f\x7f-\x9f]'
    sources = [value[:8000], value[-64000:]] if len(value) > 72000 else [value]
    clean = []
    for source in sources:
        lost_quote = False

        def shorten_token(match):
            nonlocal lost_quote
            token = match[0]
            if not _LONG_RUN.search(token):
                return token
            # A discarded quote could hide a value boundary beyond the token.
            lost_quote |= '"' in token[:-64] or "'" in token[:-64]
            return '\ue000' + token[-64:]

        # Match the redactor's token boundaries, then check the ASCII stretch.
        # Separate linear scans avoid backtracking over long non-ASCII prose.
        source = re.sub(r'\S+', shorten_token, source)
        if deadline is not None and time.monotonic() >= deadline:
            return None, False
        markers = source.count('\ue000')
        source = redact(source)
        # Check before disposing of the private marker: even a glued PEM
        # fragment must poison its source if the redactor left it behind.
        if (lost_quote or source.count('\ue000') != markers or
                any(marker in source.upper() for marker in ('-----BEGIN', '-----END', 'PRIVATE KEY-----'))):
            clean.append(None)
            continue
        # Keep the marker until stable so a shortened value that becomes the
        # next assignment's label cannot leave that assignment's value behind.
        # Retain that value's suffix too: it may end in a glued '=' or ':'.
        for _ in range(8):
            replaced = _SHORTENED_RUN.sub(
                lambda match: match[1] if match.lastindex and match[1].startswith('\ue000') else '\ue000',
                source,
            )
            if replaced == source:
                break
            source = replaced
        else:
            clean.append(None)
            continue
        source = source.replace('\ue000', '[long-token-omitted]')
        clean.append(re.sub(controls, ' ', source))
    if len(clean) == 1:
        source = clean[0]
        if source is None or not source.strip():
            return None, False
        if len(source) <= head + tail + 7:
            return source, False
        first, last = _cut_tail(source[:head]), _cut_head(source[-tail:] if tail else '')
    else:
        first, last = clean
        first = _cut_tail(first[:head]) if first is not None and len(first) >= head + 256 else ''
        last = _cut_head(last[-tail:] if tail else '') if last is not None and len(last) >= tail + 256 else ''
    return ((first + ' [...] ' + last).strip() if first or last else None), True


# ESC-introduced sequences: CSI, OSC (BEL or ST terminated, or cut off), the
# DCS/SOS/PM/APC string family, tmux's ESC k title, and two-byte escapes; then
# their 8-bit C1 forms. An unterminated string runs to the end of the text.
_ESCAPES = re.compile(r"""
    \x1b\[[0-?]*[ -/]*[@-~]?
  | \x1b[\]PX^_k][^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?
  | \x1b[ -/]*[0-~]?
  | \x9b[0-?]*[ -/]*[@-~]?
  | [\x90\x98\x9d\x9e\x9f][^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?
""", re.VERBOSE)


def sanitize(text: Any) -> str:
    """Printable text only: escape sequences and control/format characters removed, tabs as a space."""
    text = _ESCAPES.sub('', str(text)).replace('\t', ' ')
    return ''.join(ch for ch in text if ch.isprintable() and unicodedata.category(ch) not in {'Cf', 'Cs'})


def is_variation_selector(character: str) -> bool:
    codepoint = ord(character)
    return 0xFE00 <= codepoint <= 0xFE0F or 0xE0100 <= codepoint <= 0xE01EF


def is_emoji_modifier(character: str) -> bool:
    return 0x1F3FB <= ord(character) <= 0x1F3FF


def is_regional_indicator(character: str) -> bool:
    return 0x1F1E6 <= ord(character) <= 0x1F1FF


def is_emoji_base(character: str) -> bool:
    codepoint = ord(character)
    return (
        0x1F000 <= codepoint <= 0x1FAFF or
        0x2600 <= codepoint <= 0x27FF or
        codepoint in {0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x3030, 0x303D}
    )


def is_emoji_modifier_base(character: str) -> bool:
    codepoint = ord(character)
    return (
        codepoint in {0x261D, 0x26F9, 0x1F385, 0x1F3C7, 0x1F47C, 0x1F48F,
                      0x1F491, 0x1F4AA, 0x1F57A, 0x1F590, 0x1F6A3,
                      0x1F6C0, 0x1F6CC, 0x1F926, 0x1F90C, 0x1F90F,
                      0x1F977, 0x1F9BB} or
        0x270A <= codepoint <= 0x270D or
        0x1F3C2 <= codepoint <= 0x1F3C4 or
        0x1F3CA <= codepoint <= 0x1F3CC or
        0x1F442 <= codepoint <= 0x1F443 or
        0x1F446 <= codepoint <= 0x1F450 or
        0x1F466 <= codepoint <= 0x1F478 or
        0x1F481 <= codepoint <= 0x1F483 or
        0x1F485 <= codepoint <= 0x1F487 or
        0x1F574 <= codepoint <= 0x1F575 or
        0x1F595 <= codepoint <= 0x1F596 or
        0x1F645 <= codepoint <= 0x1F647 or
        0x1F64B <= codepoint <= 0x1F64F or
        0x1F6B4 <= codepoint <= 0x1F6B6 or
        0x1F918 <= codepoint <= 0x1F91F or
        0x1F930 <= codepoint <= 0x1F939 or
        0x1F93C <= codepoint <= 0x1F93E or
        0x1F9B5 <= codepoint <= 0x1F9B6 or
        0x1F9B8 <= codepoint <= 0x1F9B9 or
        0x1F9CD <= codepoint <= 0x1F9CF or
        0x1F9D1 <= codepoint <= 0x1F9DD or
        0x1FAC3 <= codepoint <= 0x1FAC5 or
        0x1FAF0 <= codepoint <= 0x1FAF8
    )


def is_cluster_extension(character: str) -> bool:
    return (
        bool(unicodedata.combining(character)) or
        unicodedata.category(character) in {"Mn", "Me"} or
        is_variation_selector(character)
    )


_PROFESSION_BASES = frozenset({"👨", "👩", "🧑"})
_PROFESSION_TARGET = "💻"


def is_supported_zwj_prefix(value: str) -> bool:
    if value.count(ZWJ) != 1 or not value.endswith(ZWJ):
        return False
    left = value[:-1]
    bases = [
        character for character in left
        if not is_variation_selector(character) and
        not is_emoji_modifier(character)
    ]
    modifiers = [character for character in left if is_emoji_modifier(character)]
    return (
        len(bases) == 1 and bases[0] in _PROFESSION_BASES and
        len(modifiers) <= 1
    )


def is_supported_zwj_sequence(value: str) -> bool:
    if value.count(ZWJ) != 1:
        return False
    left, right = value.split(ZWJ)
    if not is_supported_zwj_prefix(left + ZWJ):
        return False
    return "".join(
        character for character in right
        if not is_variation_selector(character)
    ) == _PROFESSION_TARGET


def display_clusters(value: str) -> list[str]:
    clusters: list[str] = []
    for character in value:
        if not clusters:
            clusters.append(character)
            continue
        current = clusters[-1]
        if is_emoji_modifier(character):
            visible = [
                item for item in current
                if not is_cluster_extension(item) and item != ZWJ and
                not is_emoji_modifier(item) and item != KEYCAP
            ]
            if (ZWJ not in current and visible and
                    is_emoji_modifier_base(visible[-1]) and
                    not any(is_emoji_modifier(item) for item in current)):
                clusters[-1] += character
            else:
                clusters.append(character)
            continue
        if character == KEYCAP:
            plain = "".join(
                item for item in current if not is_variation_selector(item)
            )
            if (not current.endswith(ZWJ) and KEYCAP not in current and
                    len(plain) == 1 and plain in "#*0123456789"):
                clusters[-1] += character
            else:
                clusters.append(character)
            continue
        if current.endswith(ZWJ) and is_supported_zwj_sequence(current + character):
            clusters[-1] += character
            continue
        if character == ZWJ:
            if is_supported_zwj_prefix(current + character):
                clusters[-1] += character
            else:
                clusters.append(character)
            continue
        if is_cluster_extension(character):
            clusters[-1] += character
            continue
        if (is_regional_indicator(character) and
                sum(is_regional_indicator(item) for item in current) % 2 == 1 and
                all(is_regional_indicator(item) for item in current)):
            clusters[-1] += character
            continue
        clusters.append(character)
    return clusters


def prompt_character_allowed(value: str, character: str) -> bool:
    category = unicodedata.category(character)
    if character == ZWJ:
        return bool(value) and is_supported_zwj_prefix(
            display_clusters(value)[-1] + ZWJ,
        )
    if is_variation_selector(character):
        if not value:
            return False
        cluster = display_clusters(value)[-1]
        return (
            not cluster.endswith(ZWJ) and
            not any(is_variation_selector(item) for item in cluster) and
            any(is_emoji_base(item) or item in "#*0123456789" for item in cluster)
        )
    if is_emoji_modifier(character):
        if not value:
            return False
        cluster = display_clusters(value)[-1]
        visible = [
            item for item in cluster
            if not is_cluster_extension(item) and item != ZWJ and
            not is_emoji_modifier(item) and item != KEYCAP
        ]
        return (
            ZWJ not in cluster and bool(visible) and
            is_emoji_modifier_base(visible[-1]) and
            not any(is_emoji_modifier(item) for item in cluster)
        )
    if character == KEYCAP:
        if not value:
            return False
        cluster = display_clusters(value)[-1]
        plain = "".join(
            item for item in cluster if not is_variation_selector(item)
        )
        return (
            not cluster.endswith(ZWJ) and KEYCAP not in cluster and
            len(plain) == 1 and plain in "#*0123456789"
        )
    if is_cluster_extension(character) and not value:
        return False
    if value.endswith(ZWJ):
        return is_supported_zwj_sequence(display_clusters(value)[-1] + character)
    return character.isprintable() and category not in {"Cc", "Cf", "Cs"}


def terminal_text_is_complete(value: str) -> bool:
    """Return whether every cluster follows Control's admitted text grammar."""
    if not value:
        return True
    for cluster in display_clusters(value):
        if any(
            unicodedata.category(character) in {"Cc", "Cs"} or
            (unicodedata.category(character) == "Cf" and character != ZWJ)
            for character in cluster
        ):
            return False
        if ZWJ in cluster and not is_supported_zwj_sequence(cluster):
            return False
        visible = [
            character for character in cluster
            if not is_cluster_extension(character) and character != ZWJ and
            not is_emoji_modifier(character) and character != KEYCAP
        ]
        if not visible or any(not character.isprintable() for character in visible):
            return False
        modifiers = [character for character in cluster if is_emoji_modifier(character)]
        if modifiers and (
            len(modifiers) != 1 or not is_emoji_modifier_base(visible[0])
        ):
            return False
        selectors = [character for character in cluster if is_variation_selector(character)]
        if selectors and (
            len(selectors) != 1 or
            not any(is_emoji_base(item) or item in "#*0123456789" for item in visible)
        ):
            return False
        if KEYCAP in cluster and not (
            cluster.count(KEYCAP) == 1 and len(visible) == 1 and
            visible[0] in "#*0123456789"
        ):
            return False
        regional = [item for item in visible if is_regional_indicator(item)]
        if regional and (len(regional) not in {1, 2} or len(regional) != len(visible)):
            return False
    return True


def terminal_safe(value: Any) -> Any:
    """Escape C0/C1, bidi/format controls and surrogates even in text output."""
    if isinstance(value, str):
        return "".join(
            f"\\u{ord(c):04x}" if unicodedata.category(c) in {"Cc", "Cf", "Cs"} else c
            for c in value
        )
    if isinstance(value, dict):
        return {terminal_safe(k): terminal_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [terminal_safe(v) for v in value]
    return value
