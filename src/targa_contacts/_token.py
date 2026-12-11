"""Splits text into tokens: words, digit runs, single Han characters and
single symbols, each with its place in the original text.

The same splitter reads the phrases in the rule files, so a phrase matches
text exactly when their tokens are equal.
"""

from __future__ import annotations

import json
from bisect import bisect_right
from functools import lru_cache
from importlib.resources import files

WORD = 0
DIGITS = 1
HAN = 2
PUNCT = 3

#: The digits were not all ASCII.
UNICODE_DIGITS = 1
#: Keycap emoji digits.
KEYCAP = 2
#: Circled, superscript and other styled digits.
STYLED = 4

# The code point of zero in every block of decimal digits. The nine digits
# after each one follow it in order.
_ZEROS = [
    0x30, 0x660, 0x6F0, 0x7C0, 0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66, 0xDE6, 0xE50, 0xED0,
    0xF20, 0x1040, 0x1090, 0x17E0, 0x1810, 0x1946, 0x19D0, 0x1A80, 0x1A90, 0x1B50, 0x1BB0, 0x1C40, 0x1C50, 0xA620,
    0xA8D0, 0xA900, 0xA9D0, 0xA9F0, 0xAA50, 0xABF0, 0xFF10, 0x104A0, 0x10D30, 0x10D40, 0x11066, 0x110F0, 0x11136,
    0x111D0, 0x112F0, 0x11450, 0x114D0, 0x11650, 0x116C0, 0x116D0, 0x116DA, 0x11730, 0x118E0, 0x11950, 0x11BF0,
    0x11C50, 0x11D50, 0x11DA0, 0x11F50, 0x16130, 0x16A60, 0x16AC0, 0x16B50, 0x16D70, 0x1CCF0, 0x1D7CE, 0x1D7D8,
    0x1D7E2, 0x1D7EC, 0x1D7F6, 0x1E140, 0x1E2F0, 0x1E4F0, 0x1E5F1, 0x1E950, 0x1FBF0,
]  # fmt: skip

# Styled digits outside the decimal blocks: first code point, the digit it
# stands for, how many follow in order.
_STYLED_RUNS = [
    (0xB2, 2, 2),  # ² ³
    (0xB9, 1, 1),  # ¹
    (0x2070, 0, 1),  # ⁰
    (0x2074, 4, 6),  # ⁴ to ⁹
    (0x2080, 0, 10),  # ₀ to ₉
    (0x2460, 1, 9),  # ① to ⑨
    (0x2474, 1, 9),  # ⑴ to ⑼
    (0x2488, 1, 9),  # ⒈ to ⒐
    (0x24EA, 0, 1),  # ⓪
    (0x24F5, 1, 9),  # ⓵ to ⓽
    (0x24FF, 0, 1),  # ⓿
    (0x2776, 1, 9),  # ❶ to ❾
    (0x2780, 1, 9),  # ➀ to ➈
    (0x278A, 1, 9),  # ➊ to ➒
]

# The White_Space property, as Rust's char::is_whitespace reads it.
_WHITESPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0        "
    "        　"
)
_NEWLINES = frozenset("\n\r  ")


@lru_cache(maxsize=None)
def _unicode() -> tuple[list[int], list[int], dict[str, str], str]:
    data = json.loads(files("targa_contacts").joinpath("_unicode.json").read_text(encoding="utf-8"))
    starts = [a for a, _ in data["alphabetic"]]
    ends = [b for _, b in data["alphabetic"]]
    lower = {chr(int(k)): v for k, v in data["lowercase"].items()}
    return starts, ends, lower, data["unicode_version"]


def is_whitespace(c: str) -> bool:
    return c in _WHITESPACE


def is_alphabetic(c: str) -> bool:
    """The Unicode Alphabetic property, from the bundled table."""
    if c < "\x80":
        return ("a" <= c <= "z") or ("A" <= c <= "Z")
    starts, ends, _, _ = _unicode()
    i = bisect_right(starts, ord(c)) - 1
    return i >= 0 and ord(c) <= ends[i]


def lower(c: str) -> str:
    """The full lower-case mapping of one character, from the bundled
    Unicode version."""
    if c < "\x80":
        return c.lower()
    return _unicode()[2].get(c) or c.lower()


def lower_text(s: str) -> str:
    if s.isascii():
        return s.lower()
    return "".join(lower(c) for c in s)


def ascii_lower(s: str) -> str:
    return "".join(c.lower() if "A" <= c <= "Z" else c for c in s)


def digit(c: str) -> tuple[int, int] | None:
    """The value of a digit character and how it was written."""
    code = ord(c)
    if 0x30 <= code <= 0x39:
        return code - 0x30, 0
    if code < 0xB2:
        return None
    block = bisect_right(_ZEROS, code)
    if block > 0 and code - _ZEROS[block - 1] < 10:
        return code - _ZEROS[block - 1], UNICODE_DIGITS
    for first, value, count in _STYLED_RUNS:
        if first <= code < first + count:
            return value + code - first, STYLED
    return None


def _is_han(code: int) -> bool:
    return (
        code == 0x3007
        or 0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x323AF
    )


def is_ignored(c: str) -> bool:
    """Characters that take no room and are skipped: zero-width characters,
    the soft hyphen, variation selectors and the keycap mark."""
    code = ord(c)
    return (
        code == 0xAD
        or 0x200B <= code <= 0x200F
        or 0x2060 <= code <= 0x2064
        or 0xFE00 <= code <= 0xFE0F
        or code == 0xFEFF
        or code == 0x20E3
    )


class Token:
    """One token. Offsets in code points, UTF-8 bytes and UTF-16 units."""

    __slots__ = ("kind", "text", "start", "end", "bstart", "bend", "ustart", "uend", "space", "newline", "flags", "ascii")

    def __init__(
        self, kind: int, start: int, end: int, bstart: int, bend: int, ustart: int, uend: int, space: bool, newline: bool
    ) -> None:
        self.kind = kind
        self.text = ""
        self.start = start
        self.end = end
        self.bstart = bstart
        self.bend = bend
        self.ustart = ustart
        self.uend = uend
        self.space = space
        self.newline = newline
        self.flags = 0
        self.ascii = True

    def is_(self, c: str) -> bool:
        """True for a symbol token that is exactly this character."""
        return self.kind == PUNCT and self.text == c

    def is_any(self, chars: str) -> bool:
        """True for a symbol token that is one of these characters."""
        return self.kind == PUNCT and self.text in chars

    def __repr__(self) -> str:  # pragma: no cover
        return f"Token({self.kind}, {self.text!r}, {self.start}..{self.end})"


def tokenize(text: str) -> list[Token]:
    """Splits ``text`` into tokens."""
    tokens: list[Token] = []
    parts: list[list[str]] = []
    space = False
    newline = False
    # True while the last token can still grow: nothing but skipped
    # characters since it ended.
    open_ = False
    b = 0
    u = 0
    for i, raw in enumerate(text):
        code = ord(raw)
        blen = 1 if code < 0x80 else 2 if code < 0x800 else 3 if code < 0x10000 else 4
        ulen = 1 if code < 0x10000 else 2
        bstart, ustart = b, u
        b += blen
        u += ulen
        if is_ignored(raw):
            if open_ and tokens:
                last = tokens[-1]
                if last.kind == DIGITS:
                    if code == 0x20E3:
                        last.flags |= KEYCAP
                    last.end, last.bend, last.uend = i + 1, b, u
            continue
        if raw in _WHITESPACE:
            space = True
            newline = newline or raw in _NEWLINES
            open_ = False
            continue
        c = chr(code - 0xFEE0) if 0xFF01 <= code <= 0xFF5E else raw
        value = None
        flags = 0
        d = digit(raw)
        if d is not None:
            kind = DIGITS
            value, flags = d
        elif _is_han(ord(c)):
            kind = HAN
        elif is_alphabetic(c) or (open_ and 0x300 <= ord(c) <= 0x36F):
            kind = WORD
        else:
            kind = PUNCT
        grows = open_ and kind in (WORD, DIGITS) and bool(tokens) and tokens[-1].kind == kind
        if not grows:
            tokens.append(Token(kind, i, i + 1, bstart, b, ustart, u, space, newline))
            parts.append([])
        last = tokens[-1]
        last.end, last.bend, last.uend = i + 1, b, u
        last.flags |= flags
        if code >= 0x80:
            last.ascii = False
        if value is not None:
            parts[-1].append(chr(0x30 + value))
        elif kind == WORD:
            parts[-1].append(lower(c))
        else:
            parts[-1].append(c)
        space = False
        newline = False
        open_ = True
    for token, part in zip(tokens, parts):
        token.text = "".join(part)
    return tokens


def phrase(text: str) -> tuple[str, ...]:
    """The matching forms of the tokens of a phrase from a rule file."""
    return tuple(token.text for token in tokenize(text))


def unicode_version() -> str:
    return _unicode()[3]
