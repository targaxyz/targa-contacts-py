"""Every input in parity.json gives exactly the findings the Rust crate gives.

parity.json holds the four corpora, the strings of the Rust tests and README,
the pathological pieces, option combinations and 3,000 random mixtures, each
with the Rust crate's output (serde JSON: spans in UTF-8 bytes).
"""

import json
from pathlib import Path

import targa_contacts as tc

HERE = Path(__file__).parent


def options(raw):
    if raw is None:
        return tc.Options()
    allow = raw.get("allow", {})
    return tc.Options(
        phones=raw.get("phones", True),
        emails=raw.get("emails", True),
        messengers=raw.get("messengers", True),
        handles=raw.get("handles", True),
        min_confidence=tc.Confidence(raw.get("min_confidence", "low")),
        allow=tc.AllowList(**{k: tuple(v) for k, v in allow.items()}),
    )


def mismatches():
    cases = json.loads((HERE / "parity.json").read_text(encoding="utf-8"))
    bad = []
    for case in cases:
        got = [f.to_dict() for f in tc.find_with(case["text"], options(case.get("options")))]
        if got != case["expect"]:
            bad.append((case["text"], case.get("options"), case["expect"], got))
    return cases, bad


def test_same_findings_as_rust():
    cases, bad = mismatches()
    assert len(cases) > 4000
    report = "\n".join(f"{t!r} {o}\n  rust:   {e}\n  python: {g}" for t, o, e, g in bad[:20])
    assert not bad, f"{len(bad)} of {len(cases)} differ:\n{report}"
