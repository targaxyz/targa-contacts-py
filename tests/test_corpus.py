"""Replays the four corpora of the Rust crate, with the same bars.

innocents*.json hold honest messages full of numbers, dates, prices and the
words "at" and "dot": none may give a finding of medium or high confidence.
positives*.json hold messages that share a contact, with the label and value
expected: the share found may not drop below the Rust crate's bar.
"""

import json
from pathlib import Path

import targa_contacts as tc

HERE = Path(__file__).parent


def load(name):
    return json.loads((HERE / "data" / name).read_text(encoding="utf-8"))


def alarms(name):
    lines = load(name)
    loud, low = [], 0
    for line in lines:
        for f in tc.find(line["text"]):
            if f.confidence >= tc.Confidence.MEDIUM:
                loud.append(f"{f.confidence} {f.label} {f.value!r} in {line['text']!r}")
            else:
                low += 1
    print(f"{name}: {len(lines)} lines, medium or high findings: {len(loud)}, low findings: {low}")
    return len(lines), loud, low


def catch_rate(name):
    lines = load(name)
    items = caught = sure = 0
    for line in lines:
        found = tc.find(line["text"])
        for want in line["expect"]:
            items += 1
            hit = next((f for f in found if f.label == want["label"] and f.value == want["value"]), None)
            if hit is not None:
                caught += 1
                sure += hit.confidence >= tc.Confidence.MEDIUM
    print(f"{name}: {items} items, caught {caught} ({100 * caught / items:.1f}%), medium or high {sure}")
    return len(lines), items, caught


def test_innocent_lines_raise_no_alarm():
    lines, loud, low = alarms("innocents.json")
    assert lines >= 300
    assert not loud, "\n".join(loud)
    assert low == 2  # as in Rust


def test_positive_lines_are_caught():
    lines, items, caught = catch_rate("positives.json")
    assert lines >= 300
    assert 100 * caught / items >= 99.0
    assert (items, caught) == (378, 378)  # as in Rust


def test_second_corpus():
    lines, loud, low = alarms("innocents_2.json")
    assert lines >= 250
    assert not loud, "\n".join(loud)
    lines, items, caught = catch_rate("positives_2.json")
    assert lines >= 200
    assert 100 * caught / items >= 94.0
    assert (items, caught) == (234, 223)  # 95.3%, as in Rust
