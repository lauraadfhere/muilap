# MUILAP Guard prototype architecture

## Scope

This implementation is a research prototype for the report. It uses invented clinical rules and synthetic or public demonstration data. It is not medical software.

## Requested flow

```text
Clinician question
  -> access fixture
  -> pseudonymisation and encrypted vault mapping
  -> untrusted LLM draft (NVIDIA Nemotron or deterministic local mock)
  -> deterministic checks and invented rule engine
  -> signed advice safety receipt
  -> vault verification, freshness check, single-use release
  -> signed order-bound envelope permit
  -> clinician order form
  -> atomic SQLite transaction: verify permit + record + consume/allow or hold/freeze
  -> recall and append-only audit evidence
```

## Implemented theory mapping

| Report concept | Prototype implementation |
|---|---|
| Canonical order binding | Canonical JSON serialization and exact canonical comparison |
| Advice Safety Receipt | Ed25519-signed receipt body with answer hash, user, request, patient, policy, checks, fingerprints, nonce and expiry |
| Order-Bound Permit | Ed25519-signed permit body linked to parent receipt digest |
| Validity envelope | Per-value min/max limits and maximum rate per hour |
| Fixed-context fingerprint | HMAC-SHA256 over canonical fixed fields |
| Late-result detection | HMAC over readings measured at or before permit time; later-filed old readings change the fingerprint |
| Coverage | Unlisted reading types freeze the order |
| Worst-corner test | Monotone invented rules declare better directions and are tested at the worst corner |
| ALLOW/HOLD/FREEZE | Deterministic pure gate; freeze takes precedence over hold |
| Atomic single use | `BEGIN IMMEDIATE` SQLite transaction around gate evaluation, order insert and permit consumption |
| Identity vault | AES-GCM encrypted pseudonym mapping; release only after receipt verification and record freshness |
| Linked revocation | Recalling a receipt revokes permits that name it |
| Recall after display | Relevant record changes create recall alerts; acknowledgement is logged |
| Audit integrity | Sequential hash chain over canonical event bodies |
| Validation matrix | Scenario, oracle, counterfactual, concurrency and MIMIC-demo replay benchmarks |

## Trust boundary

The LLM and note text are untrusted. The signer, vault, rules, gate and database transaction logic are trusted prototype components. Demo keys are generated locally and are not production key management.
