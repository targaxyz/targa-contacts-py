"""Email addresses, plain and written to dodge filters: "sampleuser at gmail
dot com", "sampleuser(at)gmail(dot)com", "sampleuser @ gmail . com".

The scanner looks for something that can stand for "@", then reads a few
tokens to the left for the name and a few to the right for the domain. The
work per "@" is bounded, so the time is linear in the message.
"""

from __future__ import annotations

from typing import Optional

from ._rules import STOP_LOCAL
from ._scan import CUE, EMAIL_CUES, Candidate, Scan, handle_like, has_ascii_letter
from ._token import DIGITS, HAN, PUNCT, WORD, ascii_lower

PLAIN = 0  # The symbol, with nothing around it.
SPACED = 1  # The symbol, with spaces around it.
STRONG = 2  # In brackets, or a word that means nothing else: "(at)", "arroba".
WEAK = 3  # A word that is also an ordinary word: "at", "dot".

_OPEN = "([{<"
_CLOSES = {"(": ")", "[": "]", "{": "}", "<": ">"}


def _all_ascii_letters(s: str) -> bool:
    return all(("a" <= c <= "z") or ("A" <= c <= "Z") for c in s)


class Reader:
    __slots__ = ("scan", "tokens", "rules", "n")

    def __init__(self, scan: Scan):
        self.scan = scan
        self.tokens = scan.tokens
        self.rules = scan.rules
        self.n = scan.n

    def _word(self, at: int, symbol: str) -> Optional[tuple[bool, int]]:
        kind = "at" if symbol == "@" else "dot"
        return self.rules.find(self.tokens, at, lambda w: w[1] if w[0] == kind else None)

    def mark(self, at: int, symbol: str) -> Optional[tuple[int, int]]:
        """A mark for ``symbol`` ('@' or '.') at token ``at``: how it was
        written and how many tokens it covers."""
        if at >= self.n:
            return None
        tokens = self.tokens
        token = tokens[at]
        if token.is_(symbol):
            tight = at > 0 and not token.space and self.scan.glued(at + 1)
            return (PLAIN if tight else SPACED), 1
        if token.is_any(_OPEN):
            close = _CLOSES[token.text]
            if at + 1 < self.n and tokens[at + 1].is_(symbol):
                inner = 1
            else:
                word = self._word(at + 1, symbol)
                if word is None:
                    return None
                inner = word[1]
            if at + 1 + inner < self.n and tokens[at + 1 + inner].is_(close):
                return STRONG, inner + 2
            return None
        if token.kind not in (WORD, HAN):
            return None
        word = self._word(at, symbol)
        if word is None:
            return None
        return (STRONG if word[0] else WEAK), word[1]

    def mark_before(self, end: int) -> Optional[tuple[str, int]]:
        """A mark that ends just before token ``end``, looking at most four
        tokens back: the dot or symbol word inside a spelled-out name."""
        tokens = self.tokens
        for length in range(1, min(4, end) + 1):
            at = end - length
            found = self.mark(at, ".")
            if found is not None:
                mark, covered = found
                # "sorry. nora" is the end of a sentence, not a spelled dot.
                stop = tokens[at].is_(".") and not tokens[at].space
                if covered == length and mark != PLAIN and not stop:
                    return ".", at
            symbol = self.rules.find(tokens, at, lambda w: w[1] if w[0] == "symbol" else None)
            if symbol is not None and symbol[1] == length:
                return symbol[0], at
        return None

    def piece_before(self, end: int) -> Optional[int]:
        """A piece of a name that ends just before token ``end``: letters,
        digits and ``._+-`` with nothing between them. Gives its first
        token."""
        tokens = self.tokens
        start = end
        first_good = None
        while start > 0 and end - start < 24:
            token = tokens[start - 1]
            if start < end and tokens[start].space:
                break
            if not token.ascii:
                break
            if token.kind in (WORD, DIGITS):
                first_good = start - 1
            elif token.kind == PUNCT and token.is_any("._+-") and start < end:
                pass
            else:
                break
            start -= 1
        return first_good

    def single(self, at: int) -> bool:
        """True for a token that is one ASCII letter or digit."""
        if at >= self.n:
            return False
        t = self.tokens[at]
        return t.kind in (WORD, DIGITS) and len(t.text) == 1 and t.ascii and t.text < "\x80"

    def letters_before(self, end: int) -> Optional[int]:
        """Letters spaced out one by one that end just before token ``end``."""
        tokens = self.tokens
        start = end
        while start > 0 and end - start < 40 and self.single(start - 1) and (start == end or tokens[start].space):
            start -= 1
        return start if end - start >= 3 else None

    def letters_from(self, at: int) -> Optional[tuple[str, int]]:
        """Letters spaced out one by one from token ``at`` on, as one word,
        with the token after them."""
        tokens = self.tokens
        to = at
        word = []
        while to - at < 40 and self.single(to) and (to == at or tokens[to].space):
            word.append(tokens[to].text)
            to += 1
        return ("".join(word), to) if to - at >= 2 else None

    def local(self, at: int, mark: int) -> Optional[tuple[str, int, bool]]:
        """The name before the mark at token ``at``: its text, its first token
        and whether its letters were spaced out."""
        scan, tokens = self.scan, self.tokens
        if at == 0 or (mark == PLAIN and tokens[at].space):
            return None
        if mark != PLAIN:
            start = self.letters_before(at)
            if start is not None:
                return "".join(t.text for t in tokens[start:at]), start, True
        start = self.piece_before(at)
        if start is None:
            return None
        local = ascii_lower(scan.written(start, at))
        # "test dot buyer", "demo guion bajo 92".
        for _ in range(3):
            found = self.mark_before(start)
            if found is None:
                break
            symbol, mark_at = found
            piece = self.piece_before(mark_at)
            if piece is None:
                break
            part = ascii_lower(scan.written(piece, mark_at))
            local = f"{part}{symbol}{local}"
            start = piece
        # "I'm at risk": the "m" is the end of another word.
        cut = start > 0 and not tokens[start].space and tokens[start - 1].is_any("'’")
        if len(local.encode("utf-8", "surrogatepass")) <= 64 and not cut:
            return local, start, False
        return None

    def domain(self, at: int, first_tight: bool) -> list[tuple[str, int, int]]:
        """The domain after token ``at``: labels, how each dot was written,
        and the token after each label."""
        scan, tokens, n = self.scan, self.tokens, self.n
        labels: list[tuple[str, int, int]] = []
        mark = PLAIN
        tight = first_tight
        while len(labels) < 5:
            start = at
            if not tight:
                letters = self.letters_from(at)
                if letters is not None:
                    label, to = letters
                    labels.append((label, mark, to))
                    at = to
                    found = self.mark(at, ".")
                    if found is None:
                        break
                    mark = found[0]
                    tight = mark == PLAIN
                    at += found[1]
                    continue
            while at < n:
                token = tokens[at]
                inside = at > start
                if (token.space and (inside or tight)) or at - start >= 12:
                    break
                good = token.ascii and (token.kind in (WORD, DIGITS) or (inside and token.is_("-")))
                if not good:
                    break
                at += 1
            # A label does not end with a hyphen.
            while at > start and tokens[at - 1].is_("-"):
                at -= 1
            if at == start:
                break
            labels.append((ascii_lower(scan.written(start, at)), mark, at))
            found = self.mark(at, ".")
            if found is None:
                break
            mark = found[0]
            tight = mark == PLAIN
            at += found[1]
        return labels

    def email(self, at: int) -> Optional[Candidate]:
        """The email around the "@" mark at token ``at``, when there is one."""
        scan, rules, tokens = self.scan, self.rules, self.tokens
        found = self.mark(at, "@")
        if found is None:
            return None
        at_mark, at_len = found
        local_found = self.local(at, at_mark)
        if local_found is None:
            return None
        local, start, spaced_letters = local_found
        labels = self.domain(at + at_len, at_mark == PLAIN)
        # "look up @quiet.harbordemo": an @ glued to what follows starts a handle,
        # unless a mail provider follows.
        tag = tokens[at].is_("@") and tokens[at].space and scan.glued(at + 1)
        if tag and not (labels and labels[0][0] in rules.providers):
            return None
        # The longest domain that ends in a top-level domain.
        weak_at = at_mark == WEAK
        cut = None
        all_plain = True
        for i in range(1, len(labels)):
            label, mark, _ = labels[i]
            all_plain = all_plain and mark == PLAIN
            letters = len(label) >= 2 and _all_ascii_letters(label)
            provider = labels[0][0] in rules.providers
            if not all_plain:
                known = label in rules.spoken_tlds or (provider and label in rules.tlds)
            elif at_mark == PLAIN:
                known = letters
            else:
                # "see you @ work.it": only a real ending counts.
                known = label in rules.tlds
            if known:
                cut = (i, all_plain)
        if cut is None:
            return None
        last, plain_dots = cut
        domain = [label for label, _, _ in labels[: last + 1]]
        to = labels[last][2]
        marks = [at_mark] + [mark for _, mark, _ in labels[1 : last + 1]]
        reasons: list[str] = []
        if weak_at:
            stop = start + 1 == at and rules.is_(tokens, start, STOP_LOCAL) is not None
            if stop or len(local) < 2 or not has_ascii_letter(local):
                return None
            reasons.append("spelled_out_email")
            cue = scan.near(start, to, EMAIL_CUES) == CUE
            if cue:
                reasons.append("invitation_phrase")
            if domain[0] in rules.providers or cue:
                level = 3
            elif handle_like(local):
                level = 2
            else:
                level = 1
        elif at_mark == PLAIN and plain_dots:
            reasons.append("plain_email")
            level = 3
        else:
            if any(m in (STRONG, WEAK) for m in marks):
                reasons.append("spelled_out_email")
            if any(m == SPACED for m in marks):
                reasons.append("spaced_email")
            level = 3
        if spaced_letters:
            reasons.append("spaced_letters")
        value = f"{local}@{'.'.join(domain)}"
        return Candidate("email", value, tokens[start], tokens[to - 1], level, reasons, 2)


def candidates(scan: Scan) -> list[Candidate]:
    """Every email in the message."""
    reader = Reader(scan)
    out = []
    for at in range(scan.n):
        found = reader.email(at)
        if found is not None:
            out.append(found)
    return out
