# MUILAP Guard theory-to-platform traceability

This document was written after re-reading `MUILAP_Guard_report_v4.docx` and comparing the formal specification with the executable prototype. It separates implemented evidence from remaining research/production gaps.

## Implemented in the prototype

| Report concept | Implementation | Evidence/test |
|---|---|---|
| Untrusted LLM and notes | `app/llm.py`; model output is only parsed as an untrusted draft | Console model selector; model comparison benchmark |
| Pseudonymisation before drafting | `app/core/vault.py` exact synthetic identifiers plus structured patterns | Console shows pseudonymised note and detections |
| Encrypted identity mapping | AES-256-GCM envelope encryption in `app/core/crypto.py` and `core/vault.py` | Vault release checks in generated advice response |
| Advice Safety Receipt | Ed25519-signed body with user, request, patient, answer hash, policy/rule versions, dependencies, snapshot fingerprint, nonce, expiry, model, vault and signer identifiers | Generated artifact visible in console |
| One-time vault release | `services.generate_advice` verifies signature, answer binding, patient, record version, freshness and mapping inside one transaction, then marks receipt used | Vault release checks; audit event `advice_released` |
| Order-Bound Permit | Ed25519-signed permit binds patient, record baseline version, canonical order, envelope, rates, fixed hash, history hash, expiry and parent receipt digest | Generated artifact visible in console |
| Canonical order equality | Canonical JSON comparison in `app/core/gate.py` | Altered order returns HOLD |
| Worst-corner soundness test | Monotone rule direction and worst-corner evaluation at issuance | Random oracle target: zero unsafe allows |
| Envelope membership | Signed min/max limits checked at order time | Boundary scenarios and MIMIC replay |
| Rate-of-change limit | Successive measurement-time rate with minimum time step | Fast-fall scenarios and real replay freezes |
| Fixed-data fingerprint | HMAC fingerprint of allergies, medicines, diagnoses and weight fixture | New allergy scenarios |
| Reading-history fingerprint | Measurement and filing times are fingerprinted; late-filed old measurements freeze | Late-result scenarios |
| Coverage/fail-closed rule | Unlisted reading types and future timestamps freeze | Scenario matrix |
| Patient, policy and rule binding | Signed patient reference plus policy/rule version check at gate | Wrong-patient and rule-version scenarios |
| ALLOW/HOLD/FREEZE semantics | `evaluate_gate`; freeze precedes hold; missing data/errors freeze | Scenario matrix and console |
| Atomic single use | `BEGIN IMMEDIATE` SQLite transaction around decision, order insert and permit consumption | Concurrency benchmark: exactly one ALLOW |
| Linked recall | Manual/data-triggered recall withdraws receipt and linked permit; acknowledgement logged | Console recall panel and audit events |
| Audit chain | Numbered hash chain over canonical event payloads | Audit endpoint and tamper simulation |
| Real-data validation | Public MIMIC-IV demo, serum creatinine item 50912, measurement/filing times, age/sex from patients, CKD-EPI 2021 eGFR, real metformin prescriptions | `ResultsBenchmarks/latest.json` and `metformin_cases_latest.csv` |
| Real rule source | openFDA metformin label evidence for eGFR-below-30 contraindication | `app/rule_sources.py`, Data/result excerpts |
| Baselines | noGate, anyChangeBlocks, rerunRulesAtSigning, MUILAP envelope gate | `ResultsBenchmarks` charts and JSON |
| Reproducible reporting | Fixed seed, raw counts, machine-readable JSON/CSV, SVG charts | `prototype/ResultsBenchmarks/` |

## Important interpretation boundaries

1. The real dataset, real prescriptions, measurement/filing times, eGFR equation and metformin eGFR-30 label threshold are real.
2. The check offset, permit expiry, envelope upper bound and rate limit are still prototype assumptions. They are explicitly labeled in the output and require clinician-approved sources before any clinical claim.
3. MIMIC-IV demo has no allergy table. Allergy protection is demonstrated only in controlled fixtures, not validated on MIMIC.
4. The model is not part of real-order validation because the order already exists and the gate is model-independent. Hosted model tests use only a synthetic pseudonymised fixture.
5. Zero unsafe allows in these tests does not prove clinical safety. It shows implementation fidelity on the tested cases.

## Remaining gaps before any production or clinical claim

| Gap | Current status |
|---|---|
| PHI detector recall/precision | Only a transparent demonstration detector is implemented; no validated French/Arabic detector benchmark |
| Key management | Process-local demo keys; no KMS/HSM, rotation or separate key service |
| Audit anchoring | Hash chain exists, but no externally signed/anchored chain head |
| Access control | Intentionally absent for the local no-login prototype; production requires strong identity and patient-level authorization |
| Dependency gateway completeness | Basic declared/captured dependency list; no complete query-log proof and no empty-query instrumentation |
| Selective rechecking | Described but not implemented as a full service |
| Claim groups and two independent verifiers | Version-2 proposals, not implemented |
| Clinical validation | None. Requires independent cases, clinician-approved rules/limits, governance and predefined pass thresholds |
| Distributed atomicity | SQLite demonstrates the atomic property locally; hospital systems need equivalent transaction integration |
| Downtime procedure | Fail-closed behavior exists in code paths, but no operational hospital downtime procedure |

## Match with the report's validation matrix

| Matrix family | Prototype coverage |
|---|---|
| Order binding | Implemented: altered dose/order tests |
| Envelope boundary | Implemented: below/inside/outside scenarios |
| Rate of change | Implemented: synthetic and real replay rate tests |
| Record freshness | Implemented: fixed fingerprint and record-versioned vault release |
| Late data | Implemented: measured-before/filed-after freeze |
| Dependency coverage | Partially implemented: unlisted reading freeze and counterfactual fixture |
| Receipt security | Implemented: forge, alter, replay, expire, revoke |
| Concurrency | Implemented locally with SQLite writer transaction |
| Fail-closed | Implemented for missing/malformed/error paths in gate |
| Recall | Implemented: create/withdraw/acknowledge |
| Privacy | Partially implemented: demo pseudonymisation, no measured detector recall |
| Audit | Implemented: hash-chain tamper simulation; external anchor missing |
| Injection | Minimal demonstration only: marker check in untrusted draft |
| Performance | Implemented: median/p95 gate latency in benchmarks |
