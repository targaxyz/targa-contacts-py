# Changelog

All notable changes to this package. Versions follow [semantic versioning](https://semver.org).

## 0.1.0 (2026-12-11)

- targa-contacts 0.1.0, a port of the Rust crate targa-contacts 0.1.0: `find()` and `find_with()` return every phone number, email and messenger handle or invitation in a text as a `targa_finding.Finding`, sorted and never overlapping
- Phone numbers in digits, in words, mixed or spaced digit by digit, with digits of any script, keycap emoji and circled digits; number words in English, Spanish, Portuguese, Russian and Chinese
- Emails, plain and disguised; messenger apps (WhatsApp, Telegram, Signal, WeChat, LINE, Instagram, Snapchat, Kik) by name, invitation phrase or link
- `Options` and `AllowList`; `labels()`
- The Rust crate's rule files, corpora and outputs: the same findings on 4,934 inputs, checked by `tests/test_parity.py`
