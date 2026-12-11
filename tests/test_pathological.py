"""Inputs built to make a careless scanner slow. Every scanner reads each
token a bounded number of times, so the time grows in step with the length.
The pieces are those of the Rust crate's test; the sizes are smaller because
pure Python is slower, and the limits leave room for a slow machine."""

import time

import pytest

import targa_contacts as tc

SIZE = 20_000
LIMIT = 3.0

PIECES = [
    "1", "1 ", "12 ", "1-", "1.", "1,", "1, ", "1/", "(1)", "(1) ", "+1", "+1 ", "+", "(", ")", "-", ".", " ", "\n",
    "@", "@a", "a@", "a.", "a.a@", "a@a.", "a@a.a", "a @ a . a ", "a_", "/", ":", "１", "1️⃣", "​",
    "at ", "dot ", "at dot ", "a at a dot ", "(at)", "(at", "[dot]", "arroba ", "punto ", "собака ", "点", "艾特",
    "one ", "oh ", "o ", "um ", "double ", "double one ", "twenty ", "twenty-", "hundred ", "nine hundred ", "plus ",
    "plus one ", "一", "加", "加一", "девятьсот ", "treinta y ", "wa ", "wa: ", "wa @", "whatsapp ", "whats app ",
    "add me on ", "add me on whatsapp ", "kik me ", "is ", "id ", "id: ", "my ", "on ", "微信", "加我微信", "v信",
    "t.me/", "t.me/a ", "wa.me/1", "https://", "https://t.me/", "api.whatsapp.com/send?",
    "api.whatsapp.com/send?a=1&", "www.", "call ", "call me ", "order ", "nine 1 two 555 0100 ",
    "9 1 2 5 5 5 0 1 0 0 ", "sampleuser at gmail dot com ", "wa: +1 912 555 0100 ", "@a_b on telegram ",
    "912 555 0100 is my whatsapp ", "a.b-c_d@", "1 one (2) two +3 ",
]  # fmt: skip


def fill(piece, size):
    return piece * (size // len(piece) + 1)


def took(text):
    start = time.perf_counter()
    tc.find(text)
    return time.perf_counter() - start


@pytest.mark.parametrize("piece", PIECES)
def test_long_inputs_finish_fast(piece):
    text = fill(piece, SIZE)
    start = time.perf_counter()
    found = tc.find(text)
    assert time.perf_counter() - start < LIMIT
    assert len(found) <= len(text)
    for f in found:
        assert f.span.slice(text) is not None


def test_time_grows_in_step_with_length():
    tc.find("warm up")
    for piece in ["加我微信", "1 ", "a@a.a", "nine 1 two 555 0100 ", "add me on whatsapp ", "wa @"]:
        small = min(took(fill(piece, SIZE)) for _ in range(3))
        large = min(took(fill(piece, SIZE * 4)) for _ in range(3))
        # Linear is 4 times; quadratic would be 16. Short runs are noisy, so
        # only a clear break of the bound fails.
        assert large < small * 10 + 0.25, (piece, small, large)


@pytest.mark.parametrize("c", ["a", "1", "一", ".", "@", "я", "１", "٣"])
def test_one_long_token_of_each_kind(c):
    assert took(c * SIZE * 5) < LIMIT


def test_odd_strings_never_raise():
    for text in ["", "\ud800", "a\udfff@example.com", "\x00" * 50, "\U0010ffff" * 10, "́" * 100, "@" + "_" * 100]:
        tc.find(text)
