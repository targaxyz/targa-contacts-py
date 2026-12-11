"""The rules read from the files under ``data/``: app names and links, number
words, "at" and "dot" words, invitation phrases and the words that tell a
phone number from an order number.

Every phrase is stored as the tokens it is made of, keyed by its first
token, so looking up what starts at a position in a message is one dict
lookup and a few short comparisons.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from typing import Any, Callable, NamedTuple, Optional, TypeVar

from . import _token
from ._token import Token

T = TypeVar("T")

CUE_PHONE = 1
CUE_EMAIL = 2
CUE_CONTACT = 4
NOT_BEFORE = 8
NOT_AFTER = 16

# How sure a name is to mean the app.
NAME = 0
ABBREVIATION = 1
COMMON_WORD = 2

# What a phrase means: tuples whose first item is the meaning.
HUNDRED_WORD = ("hundred_word",)
CONNECTOR = ("connector",)
PLUS = ("plus",)
STOP_LOCAL = ("stop_local",)
HANDLE_WORD = ("handle_word",)
COPULA = ("copula",)
JOINER = ("joiner",)
NOT_HANDLE = ("not_handle",)
CLOSER = ("closer",)

_LANGUAGE_KEYS = frozenset(
    [
        "version", "language", "digits", "weak_digits", "tens", "hundreds", "hundred_words", "multipliers",
        "connectors", "plus", "at_strong", "at_weak", "dot_strong", "dot_weak", "symbols", "stop_locals",
        "phone_cues", "email_cues", "contact_cues", "not_phone_before", "not_phone_after", "invitations",
        "soft_invitations", "closers", "handle_words", "copulas", "joiners", "not_handles", "comment",
    ]
)  # fmt: skip


class RuleError(ValueError):
    """A rule file is not valid."""


class Invitation(NamedTuple):
    """An invitation phrase found around an app name: its token range."""

    start: int
    end: int
    soft: bool
    verb: bool


class _Template(NamedTuple):
    before: tuple[str, ...]
    after: tuple[str, ...]
    verb: bool
    soft: bool


def _strings(doc: Any, key: str) -> list[str]:
    value = doc.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise RuleError(f'"{key}" must be a list of strings')
    return value


def _pairs(doc: Any, key: str) -> list[tuple[str, str]]:
    value = doc.get(key)
    if value is None:
        return []
    if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
        raise RuleError(f'"{key}" must be an object of strings')
    return list(value.items())


def _digits_only(text: str, most: int) -> bool:
    return 0 < len(text) <= most and all("0" <= c <= "9" for c in text)


def _one_digit(text: str) -> Optional[str]:
    return text if len(text) == 1 and "0" <= text <= "9" else None


class Rules:
    """All rules, ready for matching."""

    def __init__(self) -> None:
        self.labels: list[str] = []
        self.phrases: dict[str, list[tuple[tuple[str, ...], tuple]]] = {}
        self.templates: list[_Template] = []
        self.by_before: dict[str, list[int]] = {}
        self.by_after: dict[str, list[int]] = {}
        self.tlds: set[str] = set()
        self.spoken_tlds: set[str] = set()
        self.providers: set[str] = set()

    @classmethod
    def load(cls, docs: list[tuple[str, str]]) -> Rules:
        """Builds the rules from ``(name, contents)`` pairs with names relative
        to ``data/``, in name order."""
        rules = cls()
        for name, text in sorted(docs):
            try:
                doc = json.loads(text)
            except ValueError as e:
                raise RuleError(f"data/{name}: {e}") from None
            try:
                if not isinstance(doc, dict) or doc.get("version") != 1 or isinstance(doc.get("version"), bool):
                    raise RuleError('"version" must be 1')
                if name == "apps.json":
                    rules._load_apps(doc)
                elif name == "email.json":
                    rules._load_email(doc)
                elif name.startswith("languages/"):
                    rules._load_language(doc)
                else:
                    raise RuleError("not a known rule file (apps.json, email.json, languages/*.json)")
            except RuleError as e:
                raise RuleError(f"data/{name}: {e}") from None
        if not rules.labels:
            raise RuleError("data/apps.json is missing or names no app")
        for entries in rules.phrases.values():
            # Longest first, so the first match is the longest one.
            entries.sort(key=lambda entry: -len(entry[0]))
        return rules

    def _add(self, text: str, what: tuple) -> None:
        tokens = _token.phrase(text)
        if not tokens:
            raise RuleError(f"the phrase {text!r} is empty")
        first, rest = tokens[0], tokens[1:]
        entries = self.phrases.setdefault(first, [])
        if not any(e[0] == rest and e[1] == what for e in entries):
            entries.append((rest, what))

    def _add_all(self, doc: Any, key: str, what: tuple) -> None:
        for text in _strings(doc, key):
            self._add(text, what)

    def _load_apps(self, doc: Any) -> None:
        apps = doc.get("apps") or []
        for app in apps:
            label = app.get("label") if isinstance(app, dict) else None
            if not isinstance(label, str):
                raise RuleError('an app needs a "label"')
            plain = bool(label) and all(("a" <= c <= "z") or c == "_" for c in label)
            if not plain or label in ("phone", "email", "handle") or label in self.labels:
                raise RuleError(f"the label {label!r} is taken or not lower-case letters")
            index = len(self.labels)
            self.labels.append(label)
            verbs = _strings(app, "verbs")
            for key, cls in (("names", NAME), ("abbreviations", ABBREVIATION), ("common_words", COMMON_WORD)):
                for name in _strings(app, key):
                    self._add(name, ("alias", index, cls, name in verbs))
            for link in app.get("links") or []:
                prefix = link.get("prefix") if isinstance(link, dict) else None
                if not isinstance(prefix, str):
                    raise RuleError('a link needs a "prefix"')
                param = link.get("param")
                param = _token.lower_text(param) if isinstance(param, str) else None
                ignore = tuple(_token.lower_text(w) for w in _strings(link, "ignore"))
                self._add(prefix, ("link", index, param, ignore))

    def _load_email(self, doc: Any) -> None:
        self.tlds.update(_token.lower_text(s) for s in _strings(doc, "tlds"))
        self.spoken_tlds.update(_token.lower_text(s) for s in _strings(doc, "spoken_tlds"))
        self.providers.update(_token.lower_text(s) for s in _strings(doc, "providers"))

    def _load_language(self, doc: Any) -> None:
        for key in doc:
            if key not in _LANGUAGE_KEYS:
                raise RuleError(f'unknown key "{key}"')
        for key, weak in (("digits", False), ("weak_digits", True)):
            for word, digits in _pairs(doc, key):
                if not _digits_only(digits, 3):
                    raise RuleError(f'"{key}"."{word}" must be one to three digits')
                self._add(word, ("digit", digits, weak))
        for word, d in _pairs(doc, "tens"):
            one = _one_digit(d)
            if one is None:
                raise RuleError(f'"tens"."{word}" must be one digit')
            self._add(word, ("tens", one))
        for word, d in _pairs(doc, "hundreds"):
            one = _one_digit(d)
            if one is None:
                raise RuleError(f'"hundreds"."{word}" must be one digit')
            self._add(word, ("hundreds", one))
        for word, times in _pairs(doc, "multipliers"):
            one = _one_digit(times)
            if one is None or not "2" <= one <= "4":
                raise RuleError(f'"multipliers"."{word}" must be 2, 3 or 4')
            self._add(word, ("multiplier", int(one)))
        for word, symbol in _pairs(doc, "symbols"):
            if symbol not in ("_", "-", "."):
                raise RuleError(f'"symbols"."{word}" must be "_", "-" or "."')
            self._add(word, ("symbol", symbol))
        for key, what in (
            ("hundred_words", HUNDRED_WORD),
            ("connectors", CONNECTOR),
            ("plus", PLUS),
            ("at_strong", ("at", True)),
            ("at_weak", ("at", False)),
            ("dot_strong", ("dot", True)),
            ("dot_weak", ("dot", False)),
            ("stop_locals", STOP_LOCAL),
            ("phone_cues", ("cue", CUE_PHONE)),
            ("email_cues", ("cue", CUE_EMAIL)),
            ("contact_cues", ("cue", CUE_CONTACT)),
            ("not_phone_before", ("cue", NOT_BEFORE)),
            ("not_phone_after", ("cue", NOT_AFTER)),
            ("handle_words", HANDLE_WORD),
            ("copulas", COPULA),
            ("joiners", JOINER),
            ("not_handles", NOT_HANDLE),
            ("closers", CLOSER),
        ):
            self._add_all(doc, key, what)
        lines = [(line, False) for line in _strings(doc, "invitations")]
        lines += [(line, True) for line in _strings(doc, "soft_invitations")]
        for line, soft in lines:
            app_at, verb_at = line.find("{app}"), line.find("{verb}")
            if app_at >= 0 and verb_at < 0:
                slot, verb = (app_at, app_at + 5), False
            elif app_at < 0 and verb_at >= 0:
                slot, verb = (verb_at, verb_at + 6), True
            else:
                raise RuleError(f"the invitation {line!r} needs one {{app}} or {{verb}}")
            before = _token.phrase(line[: slot[0]])
            after = _token.phrase(line[slot[1] :])
            if not before and not after:
                raise RuleError(f"the invitation {line!r} needs words around the app")
            index = len(self.templates)
            if before:
                self.by_before.setdefault(before[-1], []).append(index)
            elif after:
                self.by_after.setdefault(after[0], []).append(index)
            self.templates.append(_Template(before, after, verb, soft))

    def matches(self, tokens: list[Token], at: int) -> list[tuple[tuple, int]]:
        """Every phrase that starts at token ``at`` and how many tokens it
        covers, longest first, computed afresh."""
        if at >= len(tokens):
            return []
        entries = self.phrases.get(tokens[at].text)
        if not entries:
            return []
        out = []
        for rest, what in entries:
            end = at + 1 + len(rest)
            if end <= len(tokens) and all(rest[i] == tokens[at + 1 + i].text for i in range(len(rest))):
                out.append((what, 1 + len(rest)))
        return out

    def each(self, tokens: list[Token], at: int) -> list[tuple[tuple, int]]:
        """Every phrase that starts at token ``at`` and how many tokens it
        covers, longest first. Uses the table a :class:`TokenList` carries."""
        cache = getattr(tokens, "matches", None)
        if cache is None:
            return self.matches(tokens, at)
        return cache[at] if at < len(cache) else []

    def find(self, tokens: list[Token], at: int, pick: Callable[[tuple], Optional[T]]) -> Optional[tuple[T, int]]:
        """The longest phrase starting at token ``at`` that ``pick`` accepts,
        with the number of tokens it covers."""
        for what, n in self.each(tokens, at):
            value = pick(what)
            if value is not None:
                return value, n
        return None

    def is_(self, tokens: list[Token], at: int, want: tuple) -> Optional[int]:
        """The length in tokens of a phrase of this meaning at ``at``."""
        for what, n in self.each(tokens, at):
            if what == want:
                return n
        return None

    def knows(self, token: Token) -> bool:
        """True when any phrase at all starts with this token."""
        return token.text in self.phrases

    def invitation(self, tokens: list[Token], start: int, end: int, verb: bool) -> Optional[Invitation]:
        """The invitation phrase around the app name at tokens
        ``start..end``."""
        best: Optional[Invitation] = None
        candidates: list[int] = []
        if start > 0:
            candidates += self.by_before.get(tokens[start - 1].text, [])
        if end < len(tokens):
            candidates += self.by_after.get(tokens[end].text, [])
        for index in candidates:
            template = self.templates[index]
            if template.verb and not verb:
                continue
            first = start - len(template.before)
            last = end + len(template.after)
            if first < 0 or last > len(tokens):
                continue
            same_before = all(w == t.text for w, t in zip(template.before, tokens[first:start]))
            same_after = all(w == t.text for w, t in zip(template.after, tokens[end:last]))
            if same_before and same_after and (best is None or last - first > best.end - best.start):
                best = Invitation(first, last, template.soft, template.verb)
        return best


class TokenList(list):  # type: ignore[type-arg]
    """The tokens of one message with the phrases at each position worked
    out once."""

    matches: list[list[tuple[tuple, int]]]


def _data_files() -> list[tuple[str, str]]:
    root = files("targa_contacts").joinpath("data")
    out = []
    for entry in root.iterdir():
        if entry.name.endswith(".json"):
            out.append((entry.name, entry.read_text(encoding="utf-8")))
    for entry in root.joinpath("languages").iterdir():
        if entry.name.endswith(".json"):
            out.append((f"languages/{entry.name}", entry.read_text(encoding="utf-8")))
    return out


@lru_cache(maxsize=None)
def rules() -> Rules:
    return Rules.load(_data_files())
