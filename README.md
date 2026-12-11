# targa-contacts

[![Tests](https://github.com/targaxyz/targa-contacts-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-contacts-py/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/targaxyz/targa-contacts-py)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Find attempts to move a conversation off your platform: phone numbers, emails and messenger handles, including the ones written to get past a filter, in Python.

Most romance, investment and job scams start the same way: "let's talk
somewhere else". The contact is rarely written plainly. It comes as "nine 1
two 555 0100", "sampleuser at gmail dot com", "add me on whatsapp", "v信 abc123".
This package reads a message and returns every contact in it with a label,
the contact in plain form, where it sits, how sure it is and why.

It works on plain strings and assumes no platform: chat apps, dating apps,
job boards, marketplaces, comment sections. Honest text is full of numbers
(prices, dates, order numbers), so it is built first of all to stay quiet on
those.

It is a port of the Rust crate
[targa-contacts](https://github.com/targaxyz/targa-contacts-rs): the same rule
files, and the same findings for the same text, down to the byte offsets in
the JSON (checked on 4,934 inputs).

## Install

```sh
pip install targa-contacts
```

Python 3.10 or later, pure Python. One dependency:
[targa-finding](https://github.com/targaxyz/targa-finding-py), the result
type shared by the Targa tools.

## Example

```python
import targa_contacts as tc

text = "call me on nine one two 555 0100 or sampleuser (at) gmail (dot) com"
found = tc.find(text)

found[0].label, found[0].value      # ('phone', '9125550100')
found[0].confidence                 # Confidence.HIGH
found[0].has_reason("mixed_digits_and_words")       # True
text[found[0].span.start:found[0].span.end]         # 'nine one two 555 0100'

found[1].label, found[1].value      # ('email', 'sampleuser@gmail.com')

# An app name and its handle are one finding, labelled with the app.
f = tc.find("加我微信 abc_123")[0]
f.label, f.value                    # ('wechat', 'abc_123')

# Honest numbers are left alone.
tc.find("order 4471902288317 ships on 2026-12-11 for $1,299.00")   # []

found[0].to_dict()   # the same JSON as the Rust crate
```

## What it finds

`find(text)` returns a list of `Finding` sorted by position, never
overlapping. `Finding`, `Kind`, `Confidence`, `Span` and `Reason` come from
targa-finding and are re-exported here. Every finding has
`kind == Kind.CONTACT` and:

| Field | Meaning |
|---|---|
| `label` | What it is: one of the labels below. |
| `value` | The contact in plain form: a phone number as digits, with a leading "+" when one was written; an email in lower case; a handle without "@"; empty for an invitation that gives no handle. |
| `span` | Where it is in the text you passed: `text[span.start:span.end]` is what was written (code points; `byte_start`/`byte_end` and `utf16_start`/`utf16_end` count UTF-8 bytes and UTF-16 units). |
| `confidence` | `LOW`, `MEDIUM` or `HIGH`: see [Confidence](#confidence). |
| `reasons` | Why: stable codes with one plain sentence each. |

| `label` | What is found |
|---|---|
| `phone` | A phone number in digits ("+1 (912) 555-0100", "912.555.0100"), in words ("nine one two five five five oh one hundred", "double five", "triple 0"), mixed ("nine 1 two 555 0100") or separated digit by digit ("5 5 5 - 0 1 0 0"). Digits of any script (fullwidth, Arabic-Indic and every other Unicode decimal digit), keycap emoji and circled digits. Number words in English, Spanish, Portuguese, Russian and Chinese (一二三, 零 〇, 幺). |
| `email` | An email, plain or disguised: "sampleuser at gmail dot com", "sampleuser(at)gmail(dot)com", "sampleuser [at] gmail [dot] com", "sampleuser @ gmail . com", "s a m p l e @ gmail . com", arroba / punto / ponto, собака / точка, 艾特 / 点. |
| `whatsapp` `telegram` `signal` `wechat` `line` `instagram` `snapchat` `kik` | The app named with a handle or number ("my tg is @name", "wa: +1 912 555 0100", "微信 abc123", "912 555 0100 is my whatsapp"), an invitation ("add me on whatsapp", "加我微信", "напиши в вацап"), or the app's own link (`wa.me/…`, `t.me/…`, `signal.me/#p/…`, `line.me/ti/p/…`, `instagram.com/…`, `snapchat.com/add/…`, `kik.me/…`, `tg://resolve?domain=…`). Names include the slang and short forms people use: wa, tg, ig, insta, snap, sc, wx, vx, v信, 威信, тг, телега, ватсап, zap, wasap. |
| `handle` | An @handle with no app named. |

When an app name stands next to a number or handle there is one finding,
labelled with the app, not two. `labels()` lists the labels.

Reason codes:

| Code | Meaning |
|---|---|
| `plain_number` | Written in a common phone number format. |
| `international_prefix` | Starts with a plus sign and a country code. |
| `bare_digits` | A run of digits as long as a phone number, with nothing else to go on. |
| `digits_as_words` | The digits are written as words. |
| `mixed_digits_and_words` | Digits and number words are mixed. |
| `spaced_digits` | The digits are separated one by one. |
| `emoji_digits` | The digits are keycap emoji or styled characters. |
| `unicode_digits` | The digits are not the ASCII ones. |
| `plain_email` | An email address written plainly. |
| `spelled_out_email` | The @ or a dot is written as a word or in brackets. |
| `spaced_email` | The @ or a dot is set apart with spaces. |
| `spaced_letters` | The letters are spaced out one by one. |
| `app_named` | A messaging app is named next to it. |
| `app_link` | A link in the app's own form. |
| `invitation_phrase` | A phrase asking to call, write or add stands next to it. |
| `at_handle` | A handle that starts with @. |

Codes do not change between releases; the sentences may.

## Options

```python
import targa_contacts as tc

options = tc.Options(
    handles=False,                          # do not report bare @handles
    min_confidence=tc.Confidence.MEDIUM,    # leave out the unsure ones
    allow=tc.AllowList(
        phones=["+1 800 555 0199"],
        emails=["help@example.com"],
        handles=["@example_support"],
        domains=["example.com"],
    ),
)
tc.find_with("Questions? Call 1-800-555-0199 or write to billing@example.com", options)   # []
```

`Options` and `AllowList` are frozen dataclasses.

| Option | Default | Meaning |
|---|---|---|
| `phones` | `True` | Report phone numbers. |
| `emails` | `True` | Report emails. |
| `messengers` | `True` | Report app names, invitations and app links. When off, a number next to an app name is still a `phone`. |
| `handles` | `True` | Report @handles that name no app. |
| `min_confidence` | `LOW` | Leave out findings below this. |
| `allow` | empty | Your platform's own contacts, never reported. |

The allow list: `phones` in any format (only digits are compared, and a
number matches with or without its country code when seven or more digits
agree from the end); `emails` and `handles` without regard to case, handles
with or without "@" and under every app; `domains` allow every email at the
domain and its subdomains.

## Confidence

| Level | When | What to do with it |
|---|---|---|
| `HIGH` | Honest text almost never looks like this: a number of phone length written with words or digit by digit, an international or bracketed format, a disguised email with a known ending, an app name with a handle or number, an app link. | Safe to act on automatically: hide, hold, warn. |
| `MEDIUM` | Likely a contact, but honest text can look like it: a national number in groups with spaces, a seven-digit local number, an invitation that names an app and gives no handle, an @handle after "find me". | Count it as a signal, or send it to review. |
| `LOW` | Possible: a bare run of ten digits, an @mention, "word at word dot com" with an unknown domain. | Use only together with other signals. |

A phrase such as "call me" or "my number is" next to a number lifts it one
level. A word such as "order", "tracking" or "invoice" before it, or a unit
or currency after it, lowers or removes it. Dates, times, decimals, IP
addresses, numbers with thousands separators, ISBNs, counting ("1 2 3 4 5",
"ten nine eight…") and digits glued to letters ("abc123", "v2") are not
reported at all.

Measured on the corpora in `tests/data/` (from [targa-testdata](https://github.com/targaxyz/targa-testdata), the same files the Rust crate replays;
the Python figures are the same as the Rust ones, finding for finding):

| Corpus | Lines | Result |
|---|---|---|
| `innocents.json`: honest messages full of numbers, dates, "at", "dot" and app names | 394 | 0 findings at medium or high, 2 at low |
| `positives.json`: messages that share a contact, with the expected label and value | 371 (378 contacts) | 100% found, 96.8% at medium or high |
| `innocents_2.json` | 276 | 0 findings at medium or high, 0 at low |
| `positives_2.json` | 232 (234 contacts) | 95.3% found, 94.4% at medium or high |

The rules were tuned on the first pair, so its figures say that nothing
regressed, not how the package does on new text. The second pair was written
afterwards by someone who had not seen the rules: its first run found 83.3%
of the contacts with no false alarm, and the misses it showed were then fixed
where a general rule could do it. Expect something between the two on text
of your own.

## Limits

- **A contact split across messages.** It reads one string at a time.
- **Homophones and filler.** "for" for 4, "ate" for 8, and words between the
  groups ("area code 617 then triple five then…") end the number.
- **Disguised app names.** "w h a t s a p p", "sn@p", a link spelled out as
  "t dot me slash name". Look-alike letters (Cyrillic "а" in a Latin word)
  are not undone either; run
  [targa-unmask](https://github.com/targaxyz/targa-unmask-py) first if you
  need that, and note that spans then refer to the unmasked text.
- **Names that are ordinary words.** "signal" and "line" count as apps only
  with an invitation ("text me on signal") or a marked handle ("line id:
  name"). "hit my line 912 555 0100" is a `phone`.
- **A plain word as a handle.** "snap: anna" and "kik me anna" are found at
  medium confidence; "my telegram is down" is told apart by word lists, which
  cannot be complete.
- **Images, QR codes, voice.** Text only.
- **Other languages.** Number words, "at"/"dot" words and invitations exist
  for English, Spanish, Portuguese, Russian and Chinese. Digits, plain
  emails, app names and links work in any language.
- **Numbers are not validated.** There is no per-country numbering plan: the
  value is the digits as written. A placeholder such as "123-456-7890" is
  reported; a bare "1234567890" or digits that count up one by one are not.
- **Compound number words** in Spanish and Portuguese beyond tens
  ("seiscientos cincuenta y cinco") give the wrong digits.
- **Wrong label.** "whatsapp is down, call 912 555 0100" is reported as
  `whatsapp` with that number: the number is right, the app is a guess.
- **Honest text that looks like a contact.** Ten spaced digits that are not
  a phone number (digits of pi) come out as `HIGH`. A ten-digit order number
  with no word such as "order" near it comes out as `LOW`.
- **Emails in honest text are still emails.** "write to support@example.com"
  is reported; put your own addresses and domains in the allow list.
- **Input length.** There is no cap: the scanners are written by hand, use
  no regular expressions and read each token a bounded number of times, so
  the time grows in step with the length of the text. Pure Python is slower
  than the Rust crate: about 300,000 characters a second on ordinary
  messages, and 25,000 or more on inputs built to be slow
  (`tests/test_pathological.py`). Cut very long text before you pass it if
  that matters to you.
- **Never raises** on any `str`, including lone surrogates; anything else
  raises `TypeError`.

## Data files

The rules are data. They live under `src/targa_contacts/data/`, are the
same files as the Rust crate's `data/`, and are checked when first loaded:
a mistake raises an error that names the file. **Adding a language or an app
needs no Python**: add or edit a file, add a line to a corpus in targa-testdata (copied to `tests/data/`),
run `pytest`.

Phrases are matched word by word, whole words only, without regard to case;
Chinese is matched character by character. Write accented and unaccented
spellings both ("dieciséis", "dieciseis"). Every file has `"version": 1`.

**`data/languages/<code>.json`**, one per language (every key is optional;
`common.json` holds what is the same everywhere):

| Key | Holds | Example |
|---|---|---|
| `digits` | Number words and their digits. | `"seven": "7", "twelve": "12"` |
| `weak_digits` | Number words that are also ordinary words; they count only inside a number. | `"oh": "0", "um": "1"` |
| `tens` | Words for 20 to 90, with their first digit; a unit may follow. | `"twenty": "2"` |
| `hundreds` | One-word hundreds, with their first digit. | `"novecientos": "9"` |
| `hundred_words` | The word that follows a digit to make a hundred. | `"hundred"` |
| `multipliers` | Words that repeat the next digit. | `"double": "2"` |
| `connectors` | The word between tens and unit. | `"y"` in "treinta y cuatro" |
| `plus` | Words for "+". | `"plus"`, `"más"` |
| `at_strong`, `dot_strong` | Words for "@" and "." that mean nothing else. | `"arroba"` |
| `at_weak`, `dot_weak` | Words for "@" and "." that are also ordinary words; they need a known mail provider or other support. | `"at"`, `"dot"`, `"собака"` |
| `symbols` | Spoken symbols inside an email name. | `"underscore": "_"` |
| `stop_locals` | Words that stand before "at" in ordinary sentences and are never an email name. | `"look"`, `"work"` |
| `phone_cues` | Phrases that announce a phone number. | `"call me"`, `"手机号"` |
| `email_cues` | Words that announce an email. | `"correo"` |
| `contact_cues` | Phrases that announce a handle. | `"find me"`, `"加我"` |
| `not_phone_before` | Words that make the number after them something else. | `"order"`, `"pedido"`, `"订单号"` |
| `not_phone_after` | Units after a number. | `"dollars"`, `"рублей"`, `"元"` |
| `invitations` | Invitation phrases, with `{app}` where the app name stands, or `{verb}` where the name is used as a verb. | `"add me on {app}"`, `"加我{app}"`, `"{verb} me"` |
| `soft_invitations` | The same, for phrases that count only at the end of a clause. | `"do you have {app}"` |
| `closers` | Words that may follow a soft invitation. | `"please"`, `"too"` |
| `handle_words` | Words skipped between an app name and its handle. | `"id"`, `"username"`, `"号"` |
| `copulas` | Words and symbols that introduce the handle. | `"is"`, `"es"`, `"是"`, `":"` |
| `joiners` | Words between a handle or number and the app name after it. | `"on"` in "@name on telegram" |
| `not_handles` | Words that follow an app name in ordinary sentences and are never a handle. | `"down"`, `"private"` |

**`data/apps.json`**, one entry per app:

```json
{
  "label": "snapchat",
  "names": ["snapchat", "snap chat", "снэпчат"],
  "abbreviations": ["sc"],
  "common_words": ["snap"],
  "verbs": ["snap", "snapchat"],
  "links": [{ "prefix": "snapchat.com/add/" }]
}
```

`label` becomes the finding's label. `names` mean the app and nothing else.
`abbreviations` are short codes; next to a number they need a number that
stands well on its own. `common_words` are names that are also ordinary
words; they need an invitation or a marked handle. `verbs` lists the names
that fit `{verb}`. A link has a `prefix` (the fixed start of the link; the
handle or number follows), an optional `param` (the query parameter that
holds it, as in `api.whatsapp.com/send?phone=…`) and an optional `ignore`
list of path words that are not handles (`instagram.com/p/…` is a post).

**`data/email.json`**: `tlds` (endings accepted after a written dot when the
"@" is a word), `spoken_tlds` (endings accepted after a spoken, bracketed or
spaced dot; leave out endings that are ordinary words, such as "it" and
"me") and `providers` (first labels of well-known mail hosts).

**The corpora** under `tests/data/` (synced from targa-testdata with its `tools/sync.py`) are JSON arrays. A positive line is
`{"text", "lang", "trick", "expect": [{"label", "value"}]}`; an innocent line
is `{"text", "lang", "why"}`. When you add a rule, add lines of both kinds.

`src/targa_contacts/_unicode.json` holds the Unicode Alphabetic property
and lower-case mappings, **Unicode 17.0.0**, as the Rust standard library
reads them, so that text splits into words the same way as in Rust on every
Python version. © Unicode, Inc., used under the Unicode License v3
([LICENSE-UNICODE](LICENSE-UNICODE)).

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
.venv/bin/pytest tests/test_corpus.py -s    # the rates
```

`tests/parity.json` holds the Rust crate's output for every input it lists;
`tests/test_parity.py` checks that this package gives the same.

## Licence

MIT, see [LICENSE](LICENSE). Unicode data under the Unicode License v3, see
[LICENSE-UNICODE](LICENSE-UNICODE).

Built and used by [Targa](https://targa.dev)
