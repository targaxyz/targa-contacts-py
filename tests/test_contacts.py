import dataclasses
import json

import pytest

import targa_contacts as tc
from targa_contacts._rules import RuleError, Rules


def found(text, **options):
    return [(f.label, f.value) for f in tc.find_with(text, tc.Options(**options))]


def test_readme_example():
    text = "call me on nine one two 555 0100 or sampleuser (at) gmail (dot) com"
    f = tc.find(text)
    assert (f[0].label, f[0].value, f[0].confidence) == ("phone", "9125550100", tc.Confidence.HIGH)
    assert f[0].has_reason("mixed_digits_and_words")
    assert text[f[0].span.start : f[0].span.end] == "nine one two 555 0100"
    assert (f[1].label, f[1].value) == ("email", "sampleuser@gmail.com")
    assert f[0].kind is tc.Kind.CONTACT
    found_ = tc.find("加我微信 abc_123")
    assert (found_[0].label, found_[0].value) == ("wechat", "abc_123")
    assert tc.find("order 4471902288317 ships on 2026-12-11 for $1,299.00") == []


@pytest.mark.parametrize(
    "text, value, confidence",
    [
        ("+1 (912) 555-0100", "+19125550100", "high"),
        ("912 555 0100", "9125550100", "medium"),
        ("9125550100", "9125550100", "low"),
        ("call me on 912 555 0100", "9125550100", "high"),
        ("8 (912) 555-01-07", "89125550107", "high"),
        ("nine one two five five five oh one hundred", "9125550100", "high"),
        ("٩١٢ ٥٥٥ ٠١٠٠", "9125550100", "medium"),
        ("9️⃣1️⃣2️⃣5️⃣5️⃣5️⃣0️⃣1️⃣0️⃣0️⃣", "9125550100", "high"),
    ],
)
def test_phones(text, value, confidence):
    (f,) = tc.find(text)
    assert (f.label, f.value, f.confidence.value) == ("phone", value, confidence)
    assert f.span.slice(text) is not None


def test_emails_and_apps():
    assert found("sampleuser at gmail dot com") == [("email", "sampleuser@gmail.com")]
    assert found("sampleuser [at] gmail [dot] com") == [("email", "sampleuser@gmail.com")]
    assert found("my tg is @name") == [("telegram", "name")]
    assert found("add me on whatsapp") == [("whatsapp", "")]
    assert found("wa.me/19125550100") == [("whatsapp", "19125550100")]
    assert found("look up @quiet_harbor_demo") == [("handle", "quiet_harbor_demo")]
    assert found("see you at the dot com party at nine") == []


def test_spans_count_code_points():
    text = "😀😀 call me: +1 912 555 0100"
    (f,) = tc.find(text)
    assert text[f.span.start : f.span.end] == "+1 912 555 0100"
    assert f.span.byte_start == len("😀😀 call me: ".encode())
    assert f.span.utf16_start == len("😀😀 call me: ".encode("utf-16-le")) // 2
    assert f.to_dict()["span"] == {"start": f.span.byte_start, "end": f.span.byte_end}


def test_findings_sorted_and_never_overlap():
    text = "wa: +1 912 555 0100, mail sampleuser@gmail.com, tg @demo_92, call 912-555-0177"
    out = tc.find(text)
    assert [f.span.start for f in out] == sorted(f.span.start for f in out)
    for a, b in zip(out, out[1:]):
        assert a.span.end <= b.span.start


def test_options():
    text = "sampleuser@example.org or +1 912 555 0100"
    out = tc.find_with(text, tc.Options(emails=False, min_confidence=tc.Confidence.MEDIUM))
    assert [f.value for f in out] == ["+19125550100"]
    assert found("wa: +1 912 555 0100", messengers=False) == [("phone", "+19125550100")]
    assert found("@demo_92", handles=False) == []
    assert tc.Options(min_confidence="high").min_confidence is tc.Confidence.HIGH
    with pytest.raises(dataclasses.FrozenInstanceError):
        tc.Options().phones = False  # type: ignore[misc]


def test_allow_list():
    options = tc.Options(
        allow=tc.AllowList(
            phones=["+1 800 555 0199"],
            emails=["help@example.com"],
            handles=["@example_support"],
            domains=["example.com"],
        )
    )
    text = "Call 1-800-555-0199, write to billing@example.com or t.me/example_support"
    assert tc.find(text) != []
    assert tc.find_with(text, options) == []
    assert isinstance(options.allow.handles, tuple)
    assert tc.find_with("mail a@sub.example.com or b@notexample.org", options)[0].value == "b@notexample.org"
    assert tc.AllowList(handles="solo").handles == ("solo",)


def test_labels():
    labels = tc.labels()
    assert labels[:3] == ["phone", "email", "handle"]
    assert "whatsapp" in labels and len(labels) == 11


def test_type_error():
    with pytest.raises(TypeError):
        tc.find(b"bytes")  # type: ignore[arg-type]


def test_unicode_version():
    assert tc.UNICODE_VERSION == "17.0.0"


def test_rule_files_load():
    from targa_contacts._rules import _data_files

    files = _data_files()
    assert any(name == "languages/zh.json" for name, _ in files)
    assert len(Rules.load(files).labels) == 8


APPS = json.dumps({"version": 1, "apps": [{"label": "x", "names": ["x"]}]})


@pytest.mark.parametrize(
    "name, text",
    [
        ("apps.json", '{"version": 2, "apps": []}'),
        ("apps.json", '{"version": 1, "apps": [{"label": "phone", "names": ["x"]}]}'),
        ("apps.json", '{"version": 1, "apps": [{"names": ["x"]}]}'),
        ("other.json", '{"version": 1}'),
        ("languages/xx.json", '{"version": 1, "digit": {"one": "1"}}'),
        ("languages/xx.json", '{"version": 1, "digits": {"one": "x"}}'),
        ("languages/xx.json", '{"version": 1, "tens": {"twenty": "20"}}'),
        ("languages/xx.json", '{"version": 1, "invitations": ["add me"]}'),
        ("languages/xx.json", '{"version": 1, "invitations": ["{app}"]}'),
        ("languages/xx.json", '{"version": 1, "phone_cues": [""]}'),
        ("languages/xx.json", '{"version": 1, "phone_cues": "call"}'),
        ("languages/xx.json", "{"),
    ],
)
def test_bad_rule_files_are_refused(name, text):
    files = [(name, text)] if name == "apps.json" else [("apps.json", APPS), (name, text)]
    with pytest.raises(RuleError):
        Rules.load(files)


def test_rule_file_minimum():
    with pytest.raises(RuleError):
        Rules.load([])
    assert Rules.load([("apps.json", APPS)]).labels == ["x"]
