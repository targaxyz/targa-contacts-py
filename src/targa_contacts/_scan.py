"""What the scanners share: the tokens of one message with the cue words
marked, and the candidate findings they hand back."""

from __future__ import annotations

from typing import Optional

from . import _token
from ._rules import CUE_CONTACT, CUE_EMAIL, CUE_PHONE, NOT_BEFORE, Rules, TokenList
from ._token import DIGITS, HAN, PUNCT, WORD, Token

# What stands around a span.
NOTHING = 0
CUE = 1
NOT = 2

CONTACT_CUES = CUE_PHONE | CUE_CONTACT
EMAIL_CUES = CUE_EMAIL


class Candidate:
    """A finding before the options are applied and overlaps are settled."""

    __slots__ = ("label", "value", "first", "last", "level", "reasons", "rank")

    def __init__(self, label: str, value: str, first: Token, last: Token, level: int, reasons: list[str], rank: int):
        self.label = label
        self.value = value
        #: The first and last token it covers.
        self.first = first
        self.last = last
        #: 1 low, 2 medium, 3 high; 0 is not reported.
        self.level = level
        self.reasons = reasons
        #: Which finding wins when two overlap: higher first.
        self.rank = rank


class Scan:
    """One message, split into tokens, with what the rule files say about
    them."""

    __slots__ = ("text", "tokens", "rules", "cue_start", "cue_end", "n")

    def __init__(self, text: str, rules: Rules):
        self.text = text
        tokens = TokenList(_token.tokenize(text))
        tokens.matches = [rules.matches(tokens, at) for at in range(len(tokens))]
        self.tokens = tokens
        self.rules = rules
        self.n = len(tokens)
        self.cue_start = [0] * self.n
        self.cue_end = [0] * self.n
        for at in range(self.n):
            for what, length in tokens.matches[at]:
                if what[0] == "cue":
                    self.cue_start[at] |= what[1]
                    self.cue_end[at + length - 1] |= what[1]

    def glued(self, at: int) -> bool:
        """True when the token at ``at`` exists and has no white space before
        it."""
        return at < self.n and not self.tokens[at].space

    def starts(self, at: int) -> int:
        """The cues that start at token ``at``."""
        return self.cue_start[at] if at < self.n else 0

    def near(self, start: int, end: int, mask: int) -> int:
        """Looks up to three tokens before ``start`` and after ``end`` for a cue
        from ``mask``, without crossing the end of a sentence or a line. A word
        that says "not a phone number" just before wins over a cue further
        away."""
        tokens = self.tokens
        cue = False
        at = start
        for _ in range(4):
            if at == 0 or tokens[at].newline:
                break
            at -= 1
            if tokens[at].is_any(".!?。;"):
                break
            if mask & CUE_PHONE and self.cue_end[at] & NOT_BEFORE:
                return NOT
            cue = cue or bool(self.cue_end[at] & mask)
        if cue:
            return CUE
        for at in range(end, min(end + 4, self.n)):
            token = tokens[at]
            if token.newline or token.is_any(".!?。;"):
                break
            if self.cue_start[at] & mask:
                return CUE
        return NOTHING

    def written(self, start: int, end: int) -> str:
        """The original text of tokens ``start..end``, without the characters
        that take no room."""
        piece = self.text[self.tokens[start].start : self.tokens[end - 1].end]
        return "".join(c for c in piece if not _token.is_ignored(c))

    def handle(self, at: int) -> Optional[tuple[str, int]]:
        """A run of handle characters that starts at token ``at``: letters,
        digits, ``_``, ``.`` and ``-``, all ASCII, at most 32 characters,
        ending on a letter, digit or ``_``. Gives the handle as written and the
        token after it."""
        if at >= self.n:
            return None
        tokens = self.tokens
        end = at
        last_good = None
        while end < self.n:
            token = tokens[end]
            if (end > at and token.space) or end - at >= 40:
                break
            if not token.ascii:
                good = False
            elif token.kind in (WORD, DIGITS):
                good = True
            elif token.kind == PUNCT and token.text == "_":
                good = True
            elif token.kind == PUNCT:
                if not token.is_any(".-") or end == at:
                    break
                end += 1
                continue
            else:
                good = False
            if not good:
                break
            end += 1
            last_good = end
        if last_good is None:
            return None
        handle = self.written(at, last_good)
        return (handle, last_good) if len(handle.encode("utf-8", "surrogatepass")) <= 32 else None


def has_ascii_letter(s: str) -> bool:
    return any(("a" <= c <= "z") or ("A" <= c <= "Z") for c in s)


def handle_like(handle: str) -> bool:
    """True when a handle is more than a plain word: it has a digit, an
    underscore or a dot next to its letters."""
    return has_ascii_letter(handle) and any(("0" <= c <= "9") or c in "_." for c in handle)


__all__ = ["Candidate", "Scan", "HAN"]
