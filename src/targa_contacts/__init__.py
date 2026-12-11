"""Find attempts to move a conversation off a platform.

Most romance, investment and job scams start the same way: "let's talk
somewhere else". This package reads a message and returns every phone
number, email address and messenger handle or invitation in it, including
the ones written to get past a filter: digits as words, digits spaced out,
"sampleuser at gmail dot com", "add me on whatsapp", ``wa.me`` links.

It works on plain strings and assumes no platform. Every result is a
:class:`targa_finding.Finding` with a label, the contact in its plain form,
where it sits in the text, how sure it is and why.

    >>> import targa_contacts as tc
    >>> found = tc.find("call me on nine one two 555 0100 or sampleuser (at) gmail (dot) com")
    >>> found[0].label, found[0].value, found[0].confidence.value
    ('phone', '9125550100', 'high')
    >>> found[1].label, found[1].value
    ('email', 'sampleuser@gmail.com')

A port of the Rust crate targa-contacts: the same rule files, the same
findings, the same JSON.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from targa_finding import Confidence, Finding, Kind, Reason, Span

from . import _apps, _email, _phone
from ._rules import rules as _rules
from ._scan import Candidate, Scan
from ._token import digit as _digit
from ._token import is_whitespace as _is_ws
from ._token import lower_text as _lower
from ._token import unicode_version as _unicode_version

__all__ = [
    "AllowList",
    "Confidence",
    "Finding",
    "Kind",
    "Options",
    "Reason",
    "Span",
    "find",
    "find_with",
    "labels",
    "UNICODE_VERSION",
]

__version__ = "0.1.0"


def _tuple(items: Iterable[str]) -> tuple[str, ...]:
    if isinstance(items, str):
        return (items,)
    return tuple(items)


@dataclass(frozen=True)
class AllowList:
    """Contacts that are the platform's own and are never reported: the
    support line, the help address, the official accounts.

    Lists may be given as any iterable of strings; they are stored as tuples.
    """

    #: Phone numbers, in any format. Only the digits are compared, and a number
    #: matches with or without its country code as long as seven or more
    #: digits agree from the end.
    phones: tuple[str, ...] = ()
    #: Email addresses; case does not matter.
    emails: tuple[str, ...] = ()
    #: Handles, with or without "@"; case does not matter. They are allowed
    #: under every app and as a bare @handle.
    handles: tuple[str, ...] = ()
    #: Domains whose email addresses are all allowed, subdomains included.
    domains: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("phones", "emails", "handles", "domains"):
            object.__setattr__(self, name, _tuple(getattr(self, name)))


@dataclass(frozen=True)
class Options:
    """What to look for and what to leave out. The default reports
    everything at every confidence and allows nothing."""

    #: Report phone numbers.
    phones: bool = True
    #: Report email addresses.
    emails: bool = True
    #: Report messenger apps: names with a handle or number, invitations and
    #: app links. When off, a number next to an app name is still reported as
    #: a ``phone``.
    messengers: bool = True
    #: Report @handles that name no app.
    handles: bool = True
    #: Leave out findings below this confidence.
    min_confidence: Confidence = Confidence.LOW
    #: The platform's own contacts, never reported.
    allow: AllowList = field(default_factory=AllowList)

    def __post_init__(self) -> None:
        if not isinstance(self.min_confidence, Confidence):
            object.__setattr__(self, "min_confidence", Confidence(self.min_confidence))


#: The version of the Unicode data the splitter uses for letters and case.
UNICODE_VERSION = _unicode_version()

_DETAILS = {
    "plain_number": "Written in a common phone number format.",
    "international_prefix": "Starts with a plus sign and a country code.",
    "bare_digits": "A run of digits as long as a phone number, with nothing else to go on.",
    "digits_as_words": "The digits are written as words.",
    "mixed_digits_and_words": "Digits and number words are mixed.",
    "spaced_digits": "The digits are separated one by one.",
    "emoji_digits": "The digits are written as emoji or styled characters.",
    "unicode_digits": "The digits are not the plain ASCII ones.",
    "invitation_phrase": "A phrase asking to call, write or add stands next to it.",
    "app_named": "A messaging app is named next to it.",
    "app_link": "A link in the app's own form.",
    "plain_email": "An email address written plainly.",
    "spelled_out_email": "The @ or a dot is written as a word or in brackets.",
    "spaced_email": "The @ or a dot is set apart with spaces.",
    "spaced_letters": "The letters are spaced out one by one.",
    "at_handle": "A handle that starts with @.",
}

_LEVEL = {Confidence.LOW: 1, Confidence.MEDIUM: 2, Confidence.HIGH: 3}
_CONFIDENCE = {1: Confidence.LOW, 2: Confidence.MEDIUM, 3: Confidence.HIGH}


def _digits(text: str) -> str:
    """The ASCII digits of a phone number in any format, any digit script."""
    out = []
    for c in text:
        d = _digit(c)
        if d is not None:
            out.append(chr(0x30 + d[0]))
    return "".join(out)


def _trim(s: str) -> str:
    start, end = 0, len(s)
    while start < end and _is_ws(s[start]):
        start += 1
    while end > start and _is_ws(s[end - 1]):
        end -= 1
    return s[start:end]


def _blen(s: str) -> int:
    return len(s.encode("utf-8", "surrogatepass"))


class _Allowed:
    """The allow list in the form it is compared in."""

    def __init__(self, allow: AllowList):
        def lower(items: tuple[str, ...], cut: str) -> list[str]:
            out = []
            for s in items:
                s = _lower(_trim(s).lstrip(cut) if cut else _trim(s))
                if s:
                    out.append(s)
            return out

        self.phones = [p for p in (_digits(p) for p in allow.phones) if p]
        self.emails = lower(allow.emails, "")
        self.handles = lower(allow.handles, "@")
        self.domains = lower(allow.domains, "@.")
        self.empty = not (self.phones or self.emails or self.handles or self.domains)

    def covers(self, candidate: Candidate) -> bool:
        if self.empty:
            return False
        value = _lower(candidate.value)
        if not value:
            return False
        if candidate.label == "email":
            domain = value.rsplit("@", 1)[-1]
            return value in self.emails or any(
                domain == d or (domain.endswith(d) and domain[: len(domain) - len(d)].endswith(".")) for d in self.domains
            )
        if value in self.handles:
            return True
        number = _digits(value)
        if not (_blen(number) + 1 >= _blen(value) and len(number) >= 7):
            return False
        for allowed in self.phones:
            short, long = (allowed, number) if len(allowed) <= len(number) else (number, allowed)
            if len(short) >= 7 and long.endswith(short):
                return True
        return False


class _Fenwick:
    """Counts of kept starts by position, for range queries."""

    __slots__ = ("tree",)

    def __init__(self, size: int):
        self.tree = [0] * (size + 1)

    def add(self, i: int) -> None:
        i += 1
        tree = self.tree
        while i < len(tree):
            tree[i] += 1
            i += i & -i

    def prefix(self, i: int) -> int:
        """Count at positions < i."""
        total = 0
        tree = self.tree
        while i > 0:
            total += tree[i]
            i -= i & -i
        return total


def find(text: str) -> list[Finding]:
    """Every contact in ``text`` with the default options.

    The findings are sorted by where they start and never overlap. Each has
    kind ``Kind.CONTACT``, a label (see :func:`labels`), the contact in plain
    form as ``value`` (a phone number as digits, with a leading "+" when one
    was written; an email in lower case; a handle without "@"; empty for an
    invitation that gives no handle), and a ``span`` into ``text``.
    """
    return find_with(text, Options())


def find_with(text: str, options: Options) -> list[Finding]:
    """Every contact in ``text`` with the given options.

    Never raises on any string, and the time taken grows in step with the
    length of ``text``.
    """
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, not {type(text).__name__}")
    scan = Scan(text, _rules())
    runs = _phone.runs(scan)
    candidates: list[Candidate] = []
    if options.messengers or options.handles:
        candidates.extend(_apps.candidates(scan, runs, options.messengers, options.handles))
    if options.emails:
        candidates.extend(_email.candidates(scan))
    if options.phones:
        for run in runs:
            c = _phone.candidate(scan, run)
            if c is not None:
                candidates.append(c)
    allow = _Allowed(options.allow)
    floor = _LEVEL[options.min_confidence]
    candidates = [
        c for c in candidates if c.level >= floor and c.first.start < c.last.end and not allow.covers(c)
    ]
    # The stronger finding wins where two overlap: an app with its number
    # over the number alone, an email over the handle inside it.
    candidates.sort(key=lambda c: (-c.rank, -c.level, -(c.last.bend - c.first.bstart), c.first.bstart))
    size = len(text)
    covered = bytearray(size + 1)
    starts = _Fenwick(size + 1)
    kept: list[Candidate] = []
    for c in candidates:
        s, e = c.first.start, c.last.end
        if covered[s] or starts.prefix(e) - starts.prefix(s + 1) > 0:
            continue
        kept.append(c)
        starts.add(s)
        covered[s:e] = b"\x01" * (e - s)
    kept.sort(key=lambda c: c.first.start)
    return [_finding(c) for c in kept]


def labels() -> list[str]:
    """The labels a finding can carry: ``phone``, ``email``, ``handle``, then
    one per app in ``data/apps.json``."""
    return ["phone", "email", "handle", *_rules().labels]


def _finding(c: Candidate) -> Finding:
    span = Span(c.first.start, c.last.end, c.first.bstart, c.last.bend, c.first.ustart, c.last.uend)
    seen: list[str] = []
    reasons = []
    for code in c.reasons:
        if code not in seen:
            seen.append(code)
            reasons.append(Reason(code, _DETAILS.get(code, "")))
    return Finding(
        kind=Kind.CONTACT,
        label=c.label,
        value=c.value,
        span=span,
        confidence=_CONFIDENCE[c.level],
        reasons=tuple(reasons),
    )
