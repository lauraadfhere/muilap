# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Inferred after the structured setup question was interrupted and the user supplied further implementation direction: FastAPI + SQLite backend, plain HTML/CSS/JavaScript frontend. The user explicitly requested Python as the backend language and said not to use MySQL.

## Users

Primary user: a researcher or prototype evaluator exploring whether the MUILAP Guard order-bound envelope receipt mechanism behaves as specified. The user works with synthetic or public demonstration data, not real patients.

## Product Purpose

The prototype turns the MUILAP Guard report into an executable web application. It demonstrates pseudonymised model drafting, deterministic checks, signed advice receipts, order-bound permits, vault-mediated release, ALLOW/HOLD/FREEZE order decisions, recalls, audit evidence, and benchmark validation.

## Positioning

The language model is explicitly untrusted: it may draft advice, but fixed deterministic rules, signatures, fingerprints, envelope checks, atomic single-use state, and the order gate decide what can be released or committed.

## Operating Context

Local research prototype on synthetic data and the openly available MIMIC-IV demo where useful. It is not a medical device, not clinically validated, and must never be used for real patient care.

## Capabilities and Constraints

- Python backend; no MySQL.
- SQLite is acceptable for the local prototype provided order checking and permit consumption happen in one transaction.
- NVIDIA-hosted Nemotron models may draft synthetic advice, but the application must work without network access or a key through a deterministic local mock model.
- Public demonstration data may be used locally for benchmark generation. No real identifiers are sent to a hosted model.
- Invented drug names, rules, doses and limits are demonstration fixtures, not clinical guidance.
- The application must fail closed: malformed input, missing values, service errors, expired or tampered artifacts produce blocking decisions.

## Brand Commitments

Product name: MUILAP Guard. Visual direction requested by the user: an arXiv-like academic web interface, with the plain document-centered layout, black text, blue links, red accent, thin rules, and minimal decoration shown in the supplied screenshot.

## Evidence on Hand

- `MUILAP_Guard_report_v4.docx` and extracted text.
- `Application.md`, `GUIDE.md`, and `muilap_bench.zip` seed benchmark.
- `MUILAP_Guard_explained.md` from the user's Downloads folder.
- Openly available MIMIC-IV Clinical Database Demo v2.2 for local timeline replay benchmarks.
