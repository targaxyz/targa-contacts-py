"""Phone numbers: digits, number words, or both, with separators between.

The scanner reads maximal runs of number atoms (a digit token, a number
word, "double five", "(912)") joined by spaces and separators, then decides
from the shape of the run whether honest text looks like that. Every token
is read a bounded number of times.
"""

from __future__ import annotations

from typing import Optional

from ._rules import CONNECTOR, HUNDRED_WORD, NOT_AFTER, PLUS
from ._scan import CONTACT_CUES, CUE, NOT, Candidate, Scan
from ._token import DIGITS, HAN, KEYCAP, PUNCT, STYLED, UNICODE_DIGITS, WORD

SPACE = 1
HYPHEN = 2
DOT = 4
COMMA = 8
OTHER = 16
SLASH = 32

#: The most digits kept; a longer run is no phone number.
MAX_DIGITS = 40

_I64_MAX = 2**63 - 1
_MONEY = "$€£¥₽₹₩₴₺"


class Atom:
    __slots__ = ("digits", "word", "weak", "paren", "start", "end")

    def __init__(self, digits: str, word: bool, weak: bool, paren: bool, start: int, end: int):
        self.digits = digits
        #: Written as a word or a Han numeral.
        self.word = word
        #: Counts only next to other number atoms: "oh", "o".
        self.weak = weak
        #: Stood in round brackets.
        self.paren = paren
        #: Token range.
        self.start = start
        self.end = end


class Run:
    """One run of number atoms."""

    __slots__ = ("start", "end", "value", "level", "plausible", "reasons")

    def __init__(self, start: int, end: int, value: str, level: int, plausible: bool, reasons: list[str]):
        #: Token range.
        self.start = start
        self.end = end
        #: The digits, with a leading "+" when one was written.
        self.value = value
        self.level = level
        #: It has the length and shape a phone number can have.
        self.plausible = plausible
        self.reasons = reasons


def _pick_tens(w: tuple) -> Optional[str]:
    return w[1] if w[0] == "tens" else None


def _pick_unit(w: tuple) -> Optional[str]:
    return w[1] if w[0] == "digit" and len(w[1]) == 1 and w[1] != "0" else None


def _pick_digit(w: tuple) -> Optional[tuple[str, bool]]:
    return (w[1], w[2]) if w[0] == "digit" else None


def _pick_strong_digit(w: tuple) -> Optional[str]:
    return w[1] if w[0] == "digit" and not w[2] else None


def _pick_multiplier(w: tuple) -> Optional[int]:
    return w[1] if w[0] == "multiplier" else None


def _pick_hundreds(w: tuple) -> Optional[str]:
    return w[1] if w[0] == "hundreds" else None


class Reader:
    __slots__ = ("scan", "tokens", "rules", "n")

    def __init__(self, scan: Scan):
        self.scan = scan
        self.tokens = scan.tokens
        self.rules = scan.rules
        self.n = scan.n

    def word(self, at: int) -> Optional[tuple[str, int, bool]]:
        """A number word at token ``at``: its digits, the token after it,
        whether it is weak. Handles "twenty three" and "treinta y cuatro"."""
        tokens, rules = self.tokens, self.rules
        if at >= self.n or tokens[at].kind not in (WORD, HAN):
            return None
        tens = rules.find(tokens, at, _pick_tens)
        if tens is not None:
            digit, length = tens
            after = at + length
            unit = after
            if unit < self.n and tokens[unit].is_("-"):
                unit += 1
            else:
                connector = rules.is_(tokens, unit, CONNECTOR)
                if connector is not None:
                    unit += connector
            found = rules.find(tokens, unit, _pick_unit)
            if found is not None:
                return digit + found[0], unit + found[1], False
            return digit + "0", after, False
        found = rules.find(tokens, at, _pick_digit)
        if found is None:
            return None
        (digits, weak), length = found
        return digits, at + length, weak

    def plain_word(self, at: int) -> Optional[tuple[str, int]]:
        """A strong one-word number at ``at``."""
        if at >= self.n or self.tokens[at].kind not in (WORD, HAN):
            return None
        found = self.rules.find(self.tokens, at, _pick_strong_digit)
        if found is None:
            return None
        return found[0], at + found[1]

    def two_digits(self, at: int) -> Optional[tuple[str, int]]:
        """The two digits that follow a hundred."""
        found = self.word(at)
        if found is None or len(found[0]) != 2:
            return None
        return found[0], found[1]

    def atom(self, at: int) -> Optional[tuple[str, bool, bool, int, int]]:
        """One number atom at token ``at``: digits, written as a word, weak,
        the token after it, how the digits were written."""
        tokens, rules, n = self.tokens, self.rules, self.n
        if at >= n:
            return None
        token = tokens[at]
        if token.kind == PUNCT:
            return None
        if token.kind == DIGITS:
            # "abc123", "4k", "2nd": part of a word, not a number.
            # "six4six" is fine: the word is itself a number.
            before = False
            if at > 0 and not token.space and tokens[at - 1].kind == WORD:
                pw = self.plain_word(at - 1)
                before = pw is None or pw[1] != at
            after = (
                at + 1 < n and not tokens[at + 1].space and tokens[at + 1].kind == WORD and self.plain_word(at + 1) is None
            )
            if not before and not after:
                return token.text, False, False, at + 1, token.flags
            return None
        multiplier = rules.find(tokens, at, _pick_multiplier)
        if multiplier is not None:
            times, length = multiplier
            nxt = at + length
            single = None
            if nxt < n:
                t = tokens[nxt]
                if t.kind == DIGITS and len(t.text) == 1:
                    single = (t.text, nxt + 1)
                else:
                    w = self.word(nxt)
                    if w is not None and len(w[0]) == 1:
                        single = (w[0], w[1])
            if single is None:
                return None
            return single[0] * times, True, False, single[1], 0
        hundreds = rules.find(tokens, at, _pick_hundreds)
        if hundreds is not None:
            digit, length = hundreds
            nxt = at + length
            two = self.two_digits(nxt)
            if two is not None:
                return digit + two[0], True, False, two[1], 0
            return digit + "00", True, False, nxt, 0
        found = self.word(at)
        if found is None:
            return None
        digits, nxt, weak = found
        if len(digits) == 1:
            length = rules.is_(tokens, nxt, HUNDRED_WORD)
            if length is not None:
                nxt += length
                two = self.two_digits(nxt)
                if two is not None:
                    return digits + two[0], True, False, two[1], 0
                return digits + "00", True, False, nxt, 0
        return digits, True, weak, nxt, 0

    def group(self, at: int) -> Optional[tuple[Atom, int]]:
        """An atom, or an atom in round brackets, at token ``at``."""
        tokens = self.tokens
        if at < self.n and tokens[at].is_("("):
            found = self.atom(at + 1)
            if found is None:
                return None
            digits, word, weak, nxt, flags = found
            if not (nxt < self.n and tokens[nxt].is_(")")):
                return None
            return Atom(digits, word, weak, True, at, nxt + 1), flags
        found = self.atom(at)
        if found is None:
            return None
        digits, word, weak, nxt, flags = found
        return Atom(digits, word, weak, False, at, nxt), flags

    def run(self, at: int) -> tuple[Optional[Run], int]:
        """Reads the run that starts at token ``at``. Gives the run, when there
        is one, and the token to go on from, which is always past ``at``."""
        tokens, rules, n = self.tokens, self.rules, self.n
        plus = False
        cursor = at
        if tokens[at].is_("+"):
            # "+1", not "1+1" and not "C++".
            math = at > 0 and not tokens[at].space and tokens[at - 1].kind in (DIGITS, WORD)
            if math or not self.scan.glued(at + 1):
                return None, at + 1
            plus = True
            cursor += 1
        else:
            length = rules.is_(tokens, at, PLUS)
            if length is not None and self.group(at + length) is not None:
                plus = True
                cursor += length
        atoms: list[Atom] = []
        gaps: list[int] = []
        flags = 0
        nxt = self.group(cursor)
        while nxt is not None:
            atom, atom_flags = nxt
            nxt = None
            cursor = atom.end
            flags |= atom_flags
            atoms.append(atom)
            # Separators, then another atom, or the run ends here.
            ahead = cursor
            gap = 0
            while ahead < n:
                token = tokens[ahead]
                if token.newline or ahead - cursor >= 3:
                    break
                if token.kind != PUNCT:
                    break
                c = token.text
                if c == "-" or "‐" <= c <= "―":
                    bit = HYPHEN
                elif c == ".":
                    bit = DOT
                elif c == ",":
                    bit = COMMA
                elif c == "/":
                    bit = SLASH
                elif c in "·•_*|~":
                    bit = OTHER
                else:
                    break
                gap |= bit | (SPACE if token.space else 0)
                ahead += 1
            if ahead >= n:
                break
            token = tokens[ahead]
            if token.newline:
                break
            if token.space:
                gap |= SPACE
            following = self.group(ahead)
            if following is None:
                break
            # A comma or a full stop followed by a space ends the run, unless
            # words or single digits are being listed.
            last = atoms[-1]
            nxt_atom = following[0]
            breaks = bool(gap & SPACE) and bool(gap & (COMMA | DOT))
            if breaks and not (last.word or nxt_atom.word or (_single(last) and _single(nxt_atom))):
                break
            gaps.append(gap)
            nxt = following
        consumed = max(cursor, at + 1)
        # "oh" and "o" count only inside a number written in words.
        while len(atoms) > 1 and atoms[-1].weak and not atoms[-2].word:
            atoms.pop()
            gaps.pop()
        if len(atoms) == 1 and atoms[0].weak:
            atoms.clear()
        while len(atoms) > 1 and atoms[0].weak and not atoms[1].word:
            atoms.pop(0)
            gaps.pop(0)
        if not atoms:
            return None, consumed
        start = at if plus else atoms[0].start
        end = atoms[-1].end
        total = 0
        for atom in atoms:
            total += len(atom.digits)
            if total > MAX_DIGITS:
                return None, consumed
        digits = "".join(atom.digits for atom in atoms)
        if self.dead(start, end):
            level, plausible, reasons = 0, False, []
        else:
            level, plausible, reasons = _classify(atoms, gaps, digits, plus, flags)
        value = "+" + digits if plus else digits
        return Run(start, end, value, level, plausible, reasons), consumed

    def dead(self, start: int, end: int) -> bool:
        """True when what stands right before or after says this is a price,
        a part of a longer code, a time, a measurement."""
        scan = self.scan
        tokens, n = self.tokens, self.n
        if start > 0:
            before = tokens[start - 1]
            if before.is_any(_MONEY) or before.is_any("#№"):
                return True
            if scan.glued(start):
                if before.kind == WORD or before.is_any("=/\\_@%&?^"):
                    return True

                def glued_to(kinds: tuple[int, ...]) -> bool:
                    return start >= 2 and not before.space and tokens[start - 2].kind in kinds

                if (before.is_any(".,-'") and glued_to((WORD, DIGITS))) or (before.is_(":") and glued_to((DIGITS,))):
                    return True
        if end < n:
            after = tokens[end]
            if after.is_any(_MONEY) or after.is_any("%°"):
                return True
            if not after.space:
                if after.kind == WORD or after.is_any("/=_@#^"):
                    return True
                joined = end + 1 < n and not tokens[end + 1].space and tokens[end + 1].kind in (WORD, DIGITS)
                if after.is_any(".,:-") and joined:
                    return True
            if scan.starts(end) & NOT_AFTER:
                return True
        return False


def _single(a: Atom) -> bool:
    return not a.word and len(a.digits) == 1


def _is_year(digits: str) -> bool:
    return len(digits) == 4 and (digits.startswith("19") or digits.startswith("20"))


def _i64(digits: str) -> int:
    """The value as Rust's ``parse::<i64>().unwrap_or(0)`` gives it."""
    value = int(digits) if digits else 0
    return value if value <= _I64_MAX else 0


def _is_sequence(atoms: list[Atom]) -> bool:
    """Counting up or down, or steps of a fixed size, or lottery-like
    numbers in rising order."""
    values = [_i64(a.digits) for a in atoms]
    same_step = rising = best_unit = best_step = best_rising = 1
    for i in range(1, len(values)):
        step = values[i] - values[i - 1]
        previous = values[i - 1] - values[i - 2] if i >= 2 else step
        same_step = same_step + 1 if step != 0 and step == previous else 2
        rising = rising + 1 if step > 0 else 1
        if abs(step) == 1:
            best_unit = max(best_unit, same_step)
        best_step = max(best_step, same_step)
        best_rising = max(best_rising, rising)
    multi = any(len(a.digits) > 1 for a in atoms)
    return (
        best_unit >= 6
        or (best_unit >= 5 and best_unit == len(values))
        or best_step >= 6
        or (multi and best_rising >= 5 and best_rising == len(values))
    )


def _is_counting(digits: str) -> bool:
    """"1234567", "9876543210": the digits themselves count up or down."""
    up = down = 1
    for a, b in zip(digits, digits[1:]):
        x, y = ord(a) - 48, ord(b) - 48
        up = up + 1 if (x + 1) % 10 == y else 1
        down = down + 1 if (y + 1) % 10 == x else 1
        if up >= 7 or down >= 7:
            return True
    return False


def _classify(atoms: list[Atom], gaps: list[int], digits: str, plus: bool, flags: int) -> tuple[int, bool, list[str]]:
    n = len(digits)
    distinct = len(set(digits))
    if not 7 <= n <= 15 or distinct < 3 or (len(atoms) == 1 and _is_counting(digits)) or _is_sequence(atoms):
        return 0, False, []
    words = sum(1 for a in atoms if a.word)
    singles = sum(1 for a in atoms if not a.word and len(a.digits) == 1)
    years = sum(1 for a in atoms if not a.word and _is_year(a.digits))
    reasons: list[str] = []
    if words >= 2:
        only_big = all(len(a.digits) >= 2 for a in atoms)
        level = 3 if n >= 9 and not only_big else 2
        reasons.append("digits_as_words" if words == len(atoms) else "mixed_digits_and_words")
    elif words == 1:
        base = _plain(atoms, gaps, digits, plus)
        if base is None:
            return 0, False, []
        level = max(base, 2 if 9 <= n <= 13 else 1)
        if years >= 2:
            level = 1
        reasons.append("mixed_digits_and_words")
    elif singles >= 5 and singles * 2 >= n:
        if n >= 9 and distinct == n:
            # Each digit once: a puzzle row, not a number.
            return 0, False, []
        level = 3 if n >= 10 or plus else 2
        if any(g & COMMA for g in gaps):
            level -= 1
        reasons.append("spaced_digits")
    else:
        base = _plain(atoms, gaps, digits, plus)
        if base is None:
            return 0, False, []
        level = base
        if plus:
            reasons.append("international_prefix")
        elif len(atoms) == 1:
            reasons.append("bare_digits")
        else:
            reasons.append("plain_number")
    if flags & (KEYCAP | STYLED):
        level = 3
        reasons.append("emoji_digits")
    if flags & UNICODE_DIGITS:
        reasons.append("unicode_digits")
    return level, True, reasons


def _plain(atoms: list[Atom], gaps: list[int], digits: str, plus: bool) -> Optional[int]:
    """The level of a run read as plain digit groups; ``None`` when the
    groups are a date, an IP address, a decimal, a number with thousands
    separators or an ISBN."""
    n = len(digits)
    k = len(atoms)

    def ln(i: int) -> int:
        return len(atoms[i].digits)

    def all_gaps(bits: int) -> bool:
        return bool(gaps) and all(g == bits for g in gaps)

    def year_at(i: int) -> bool:
        return _is_year(atoms[i].digits)

    if any(g & COMMA for g in gaps):
        grouped = all(ln(i) == 3 for i in range(1, k))
        return 2 if all_gaps(COMMA) and not grouped and 10 <= n <= 12 and not plus else None
    if k == 2 and gaps[0] == DOT:
        return None
    if k == 4 and all_gaps(DOT) and all(int(a.digits) <= 255 for a in atoms):
        return None
    if k == 2 and gaps[0] & SLASH:
        return None
    short_date = all(g & SLASH for g in gaps) and all(ln(i) <= 2 for i in range(k))
    if k == 3 and short_date:
        return None
    if k == 3 and ((year_at(0) and ln(1) <= 2 and ln(2) <= 2) or (year_at(2) and ln(0) <= 2 and ln(1) <= 2)):
        return None
    if k == 2 and year_at(0) and year_at(1):
        return None
    if (n == 13 and (digits.startswith("978") or digits.startswith("979"))) or (n == 10 and k == 4 and ln(3) == 1):
        return None
    if plus:
        return 3 if n >= 8 else 0
    thousands = k >= 3 and all(ln(i) == 3 for i in range(1, k)) and ln(0) <= 3 and not digits.startswith("0")
    if thousands and (all_gaps(DOT) or all_gaps(SPACE)):
        return 1 if ln(0) == 3 and k == 3 else None
    if any(a.paren for a in atoms):
        return 3 if n >= 10 else 2
    if k == 1:
        return 1 if 9 <= n <= 12 else 0
    if any(ln(i) == 1 for i in range(1, k)) or all(ln(i) == 4 for i in range(k)):
        return 1
    trunk = digits.startswith("0")
    if k == 2:
        return 2 if trunk and 9 <= n <= 11 else 1
    if not 9 <= n <= 13:
        return 1
    if all(ln(i) == 2 for i in range(k)) and not (trunk and k == 5):
        return 1
    written = any(g & (HYPHEN | DOT | SLASH) for g in gaps)
    level = 3 if written and 10 <= n <= 12 else 2
    if n < 10 and any(year_at(i) for i in range(k)):
        level = 1
    return level


def runs(scan: Scan) -> list[Run]:
    """Every run of number atoms in the message, in order."""
    reader = Reader(scan)
    out: list[Run] = []
    at = 0
    while at < scan.n:
        run, at = reader.run(at)
        if run is not None:
            out.append(run)
    return out


def candidate(scan: Scan, run: Run) -> Optional[Candidate]:
    """The run as a phone finding, once the words around it are weighed."""
    if not run.plausible:
        return None
    level = run.level
    reasons = list(run.reasons)
    near = scan.near(run.start, run.end, CONTACT_CUES)
    if near == NOT:
        level = max(level - 2, 0)
    elif near == CUE:
        level = min(level + 1, 3)
        reasons.append("invitation_phrase")
    if level <= 0:
        return None
    return Candidate("phone", run.value, scan.tokens[run.start], scan.tokens[run.end - 1], level, reasons, 1)
