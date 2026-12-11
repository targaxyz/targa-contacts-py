"""Messenger apps: a name next to a handle or number, an invitation phrase
around a name, the apps' own links, and @handles with no app named."""

from __future__ import annotations

from typing import Optional

from ._phone import Run
from ._rules import CLOSER, COMMON_WORD, COPULA, CUE_CONTACT, HANDLE_WORD, JOINER, NAME
from ._scan import CUE, Candidate, Scan, handle_like, has_ascii_letter
from ._token import DIGITS, HAN, PUNCT, WORD, ascii_lower

PHONE = 0
AT_HANDLE = 1  # Written with "@".
HANDLE = 2  # Has digits, "_" or "." among its letters.
PLAIN_WORD = 3  # A plain word; a handle only by its place in the sentence.


class Value:
    """What stands with an app name."""

    __slots__ = ("text", "reasons", "start", "end", "kind", "solid", "far")

    def __init__(self, text: str, reasons: list[str] | tuple, start: int, end: int, kind: int, solid: bool, far: bool):
        self.text = text
        #: Reason codes carried over from a phone number.
        self.reasons = reasons
        #: Token range.
        self.start = start
        self.end = end
        self.kind = kind
        #: A phone number that stands well on its own.
        self.solid = solid
        #: A comma or the end of a sentence stood between the name and it.
        self.far = far


def _is_alias(w: tuple) -> Optional[bool]:
    return True if w[0] == "alias" else None


class Reader:
    __slots__ = ("scan", "tokens", "rules", "n", "runs", "run_from", "run_to")

    def __init__(self, scan: Scan, runs: list[Run]):
        self.scan = scan
        self.tokens = scan.tokens
        self.rules = scan.rules
        self.n = scan.n
        self.runs = runs
        self.run_from = {run.start: i for i, run in enumerate(runs)}
        self.run_to = {run.end: i for i, run in enumerate(runs)}

    def phone(self, index: Optional[int]) -> Optional[Value]:
        if index is None:
            return None
        run = self.runs[index]
        if not run.plausible:
            return None
        solid = run.level >= 2 or len(run.value) >= 10
        return Value(run.value, run.reasons, run.start, run.end, PHONE, solid, False)

    def after(self, at: int, invited: bool, name_end: int) -> Optional[Value]:
        """The handle or number after an app name, starting at token
        ``at``."""
        scan, tokens, rules, n = self.scan, self.tokens, self.rules, self.n
        start = at
        marked = tagged = crossed = far = False
        while at - start < 5:
            if at >= n:
                return None
            token = tokens[at]
            if token.newline:
                return None
            if at in self.run_from:
                break
            length = rules.is_(tokens, at, HANDLE_WORD)
            if length is not None:
                at += length
                continue
            length = rules.is_(tokens, at, COPULA)
            if length is not None:
                marked = True
                at += length
                continue
            if token.is_any(",(?!"):
                crossed = crossed or token.is_any("?!")
                far = far or token.is_any(",?!")
                at += 1
                continue
            if token.is_("@") and scan.glued(at + 1):
                tagged = True
                at += 1
                break
            break
        value = self.phone(self.run_from.get(at))
        if value is not None:
            value.far = far
            return value
        # "wx123": one word, not a name and a handle.
        if at == name_end and scan.glued(at) and at > 0 and tokens[at - 1].kind == WORD:
            return None
        found = scan.handle(at)
        if found is None:
            return None
        handle, to = found
        if len(handle) < 2 or not has_ascii_letter(handle):
            return None
        if tagged:
            kind = AT_HANDLE
        elif handle_like(handle):
            kind = HANDLE
        else:
            known = any(rules.knows(tokens[i]) for i in range(at, to))
            goes_on = False
            if to < n:
                t = tokens[to]
                word = t.kind in (WORD, HAN) and scan.starts(to) == 0
                goes_on = not t.newline and (word or (t.is_any("'’") and not t.space))
            if len(handle) < 3 or known or goes_on or not (marked or (invited and not crossed)):
                return None
            kind = PLAIN_WORD
        return Value(handle, (), at, to, kind, True, far)

    def before(self, at: int) -> Optional[tuple[Value, bool]]:
        """The number or @handle before an app name that starts at token
        ``at``, and whether joining words stood between."""
        scan, tokens, rules = self.scan, self.tokens, self.rules
        start = at
        while at > 0 and start - at < 3:
            token = tokens[at - 1]
            joiner = token.is_any("(-:,") or rules.is_(tokens, at - 1, JOINER) == 1
            if not joiner or tokens[at].newline:
                break
            at -= 1
        joined = at < start
        value = self.phone(self.run_to.get(at))
        if value is not None:
            return value, joined
        # Walk back over a handle to its "@", or to its start when joining
        # words stand between: "anna_k_demo on telegram".
        frm = at
        while frm > 0 and at - frm < 40:
            token = tokens[frm - 1]
            if frm < at and tokens[frm].space:
                return None
            if token.is_("@"):
                found = scan.handle(frm)
                if found is None:
                    return None
                handle, to = found
                free = frm < 2 or tokens[frm - 1].space or tokens[frm - 2].kind == PUNCT
                if to == at and free:
                    return Value(handle, (), frm - 1, to, AT_HANDLE, True, False), joined
                return None
            part = token.kind in (WORD, DIGITS) or token.is_any("_.-")
            if not part or token.space or frm == 1:
                # The start of a word: a handle when it looks like one.
                first = frm - 1 if part else frm
                found = scan.handle(first)
                if found is None:
                    return None
                handle, to = found
                free = first == 0 or tokens[first].space
                if to == at and free and joined and first < at and "_" in handle:
                    return Value(handle, (), first, to, HANDLE, True, False), joined
                return None
            frm -= 1
        return None

    def named(self, at: int, end: int, app: int, cls: int, verb: bool) -> Optional[Candidate]:
        """The finding for the app name at tokens ``at..end``."""
        scan, tokens = self.scan, self.tokens
        # Part of a link, a handle or a host name: not a name in a sentence.
        if at > 0 and scan.glued(at) and tokens[at - 1].is_any("@./\\_-"):
            return None
        if scan.glued(end) and tokens[end].is_any("./_") and scan.glued(end + 1):
            return None
        invitation = self.rules.invitation(tokens, at, end, verb)
        frm, to = (invitation.start, invitation.end) if invitation else (at, end)
        soft = invitation is not None and invitation.soft
        # Only a plain request lets a plain last word be the handle, and not
        # across a question mark.
        direct = invitation is not None and (not invitation.soft or invitation.verb)
        invited = direct and not tokens[to - 1].is_any("?!")
        joined = False
        value = self.after(to, invited, end)
        # What stands right before the name is closer than what follows a
        # comma.
        if value is None or value.far:
            found = self.before(frm)
            if found is not None:
                found_value, with_words = found
                # "2025550123 line": a common word needs joining words.
                if with_words or (value is None and (cls != COMMON_WORD or invited)):
                    joined = True
                    value = found_value
        if value is None and (invitation is not None or cls == NAME):
            value = self.nearby(to)
            joined = joined or value is not None
        common = cls == COMMON_WORD
        after_all = to if value is None else max(value.end, to)
        if soft and self.goes_on(after_all) and (value is None or value.kind == PLAIN_WORD):
            # The words after make it another sentence.
            invitation = None
            frm, to = at, end
            if value is not None and value.kind == PLAIN_WORD:
                value = None
        invited = invitation is not None
        # "Seattle WA 98101-1234": a short code and a weak number say little.
        loose = not invited and not joined and not self.marked(end)
        if cls != NAME and loose and value is not None and not value.solid:
            return None
        kind = None if value is None else value.kind
        if kind is None:
            if not invited:
                return None
            level = 2
        elif kind == PHONE and common and not invited and not joined and not self.marked(end):
            # "hit my line 912 555 0100": the word is not the app.
            return None
        elif kind in (PHONE, AT_HANDLE):
            level = 3
        elif kind == HANDLE and common and not invited and not self.marked(end):
            level = 2
        elif kind == HANDLE:
            level = 3
        else:
            level = 2
        reasons = ["app_named"]
        if invited:
            reasons.append("invitation_phrase")
        text = ""
        if value is not None:
            frm = min(frm, value.start)
            to = max(to, value.end)
            reasons.extend(r for r in value.reasons if r not in ("bare_digits", "plain_number"))
            text = value.text
        return Candidate(self.rules.labels[app], text, tokens[frm], tokens[to - 1], level, reasons, 3)

    def nearby(self, to: int) -> Optional[Value]:
        """A number, an @handle or "id: name" within ten tokens after an app
        name, on the same line and before any other app name."""
        scan, tokens, rules, n = self.scan, self.tokens, self.rules, self.n
        for at in range(to, min(to + 10, n)):
            token = tokens[at]
            if token.newline or rules.find(tokens, at, _is_alias) is not None:
                return None
            value = self.phone(self.run_from.get(at))
            if value is not None and value.solid:
                value.far = True
                return value
            free = at == 0 or token.space or tokens[at - 1].kind == PUNCT
            if token.is_("@") and free and scan.glued(at + 1):
                found = scan.handle(at + 1)
                if found is None:
                    return None
                return Value(found[0], (), at, found[1], AT_HANDLE, True, True)
            length = rules.is_(tokens, at, HANDLE_WORD)
            if length is not None:
                # Only "id: name" and "id = name".
                if at + length < n and tokens[at + length].is_any(":="):
                    found = scan.handle(at + length + 1)
                    if found is None:
                        return None
                    if len(found[0]) >= 3:
                        return Value(found[0], (), at, found[1], HANDLE, True, True)
                    return None
        return None

    def goes_on(self, to: int) -> bool:
        """True when the sentence goes on after token ``to`` with a word that
        is not one of the closers."""
        if to >= self.n:
            return False
        t = self.tokens[to]
        return not t.newline and t.kind in (WORD, HAN) and self.rules.is_(self.tokens, to, CLOSER) is None

    def marked(self, at: int) -> bool:
        """True when the token after an app name introduces a value."""
        tokens, rules = self.tokens, self.rules
        return (
            rules.is_(tokens, at, COPULA) is not None
            or rules.is_(tokens, at, HANDLE_WORD) is not None
            or (at < self.n and tokens[at].is_("@"))
        )

    def link(self, at: int, end: int, app: int, param: Optional[str], ignore: tuple) -> Optional[Candidate]:
        """The finding for an app link whose fixed part is tokens
        ``at..end``."""
        scan, tokens = self.scan, self.tokens
        # "https://", "www." and nothing else may stand right before.
        frm = at
        if frm >= 2 and scan.glued(frm) and tokens[frm - 1].is_(".") and not tokens[frm - 1].space:
            if tokens[frm - 2].text != "www":
                return None
            frm -= 2
        if frm > 0 and scan.glued(frm):
            scheme = (
                frm >= 4
                and all(not tokens[frm - i + 1].space for i in (1, 2, 3))
                and tokens[frm - 1].is_("/")
                and tokens[frm - 2].is_("/")
                and tokens[frm - 3].is_(":")
                and tokens[frm - 4].text in ("http", "https")
            )
            if scheme:
                frm -= 4
            elif tokens[frm - 1].kind in (WORD, DIGITS) or tokens[frm - 1].is_any("@.-_"):
                return None
        value_at = end
        if param is not None:
            # "...?phone=123": find the parameter within the link.
            found_at = None
            i = end
            while scan.glued(i) and i - end < 60:
                if tokens[i].text == param and scan.glued(i + 1) and tokens[i + 1].is_("="):
                    found_at = i + 2
                    break
                i += 1
            if found_at is None:
                return None
            value_at = found_at
        if not scan.glued(value_at):
            return None
        while scan.glued(value_at) and tokens[value_at].is_any("~@"):
            value_at += 1
        plus = scan.glued(value_at) and tokens[value_at].is_("+")
        first = value_at + (1 if plus else 0)
        if not scan.glued(first):
            return None
        found = scan.handle(first)
        if found is None:
            return None
        handle, to = found
        lowered = ascii_lower(handle)
        if any(ascii_lower(word) == lowered for word in ignore):
            return None
        value = ("+" if plus else "") + handle
        return Candidate(self.rules.labels[app], value, tokens[frm], tokens[to - 1], 3, ["app_link"], 4)

    def handle(self, at: int) -> Optional[Candidate]:
        """The finding for an "@" at token ``at`` that starts a handle."""
        scan, tokens = self.scan, self.tokens
        if not tokens[at].is_("@") or not scan.glued(at + 1):
            return None
        # "sampleuser@gmail.com" is an email, not a handle.
        if at > 0 and scan.glued(at) and tokens[at - 1].kind in (WORD, DIGITS):
            return None
        found = scan.handle(at + 1)
        if found is None:
            return None
        handle, to = found
        if len(handle) < 2 or not has_ascii_letter(handle):
            return None
        reasons = ["at_handle"]
        level = 1
        if scan.near(at, to, CUE_CONTACT) == CUE:
            reasons.append("invitation_phrase")
            level = 2
        return Candidate("handle", handle, tokens[at], tokens[to - 1], level, reasons, 0)


def candidates(scan: Scan, runs: list[Run], messengers: bool, handles: bool) -> list[Candidate]:
    """Every app finding and every @handle in the message."""
    reader = Reader(scan, runs)
    found: list[Candidate] = []
    for at in range(scan.n):
        if handles:
            c = reader.handle(at)
            if c is not None:
                found.append(c)
        if not messengers:
            continue
        for what, length in scan.rules.each(scan.tokens, at):
            c = None
            if what[0] == "alias":
                c = reader.named(at, at + length, what[1], what[2], what[3])
            elif what[0] == "link":
                c = reader.link(at, at + length, what[1], what[2], what[3])
            if c is not None:
                found.append(c)
    return found
