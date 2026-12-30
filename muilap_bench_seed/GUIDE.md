# MUILAP Guard: models, datasets and web app

Checked 30 December 2026. Model lists change often, so confirm on the model page.

## Run
```
pip install -r requirements.txt
export NVIDIA_API_KEY=your_key      # Windows PowerShell: $env:NVIDIA_API_KEY="your_key"
uvicorn app:app --reload            # open http://127.0.0.1:8000
```
Only the two Nemotron buttons need a key (free at https://build.nvidia.com).

## Which NVIDIA model
| Job | Model | Why |
|---|---|---|
| Main drafting model | [nemotron-3-ultra-550b-a55b](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) | Largest Nemotron 3, free endpoint. My first choice to try |
| Fast comparison | [nemotron-3.5-lightning-30b-a3b](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b) | Smaller and built for speed |
| Name/PHI detection | [gliner-pii](https://huggingface.co/nvidia/gliner-pii) | Run locally, before any text leaves your machine |

"Best" is not proven for your task: no medical benchmark was compared. Decide from your own results.
Nemotron 3 Super is reported as retired from the free endpoints (19 October 2026).
gliner-pii is listed as English. Test French and Arabic separately and do not assume it works.

## Datasets
| Dataset | URL | Use | Limit |
|---|---|---|---|
| Nemotron-PII (synthetic) | https://huggingface.co/datasets/nvidia/nemotron-pii | PHI recall | gliner-pii was trained on it, so scores on it flatter that model |
| MIMIC-IV demo (100 patients) | https://physionet.org/content/mimic-iv-demo/2.2/ | Real lab and prescription timelines for freeze rates | Real de-identified data, no free-text notes |
| MIMIC-IV demo on FHIR | https://physionet.org/content/mimic-iv-fhir-demo/2.1.0/ | Test a hospital-style data format | Same 100-patient source |
| Synthea (generator) | https://github.com/synthetichealth/synthea | Unlimited synthetic patients | US disease patterns |

Read each licence. Send only synthetic data to hosted APIs. These datasets are not yet loaded by the app.

## From theory to app
| Theory | Code | Button |
|---|---|---|
| Permit, envelope, ALLOW/HOLD/FREEZE | `gate.py` | Gate scenarios |
| Theorem 1: an allowed order still passes the rule | `random_oracle` | Random cases (target: 0 unsafe allows) |
| Counterfactual dependency testing | `counterfactual` | Dependency test (should report `weight_kg`) |
| Model is untrusted, rules decide | `llm` | Nemotron buttons |

Not built: PHI detection and vault, identity release, recall service, database transactions,
claim groups, two verifiers, login, audit chain.

## Two gaps found in the TypeScript gate (fixed in gate.py)
1. A value with no limit (for example weight) was not checked at all. The formal model says it must not change.
2. A result filed late but dated before the permit time was ignored.

Port both fixes to `lib/gate.ts`. Also lock record versions in one database transaction.

## Next experiments
1. Replay MIMIC demo eGFR or creatinine timelines and count freezes and holds.
2. Label PHI in synthetic French and Arabic notes and measure recall.
3. Let someone else write the test cases, with pass limits fixed first.
