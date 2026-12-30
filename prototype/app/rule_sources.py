"""Public drug-label rule evidence retrieval."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_PATH = BASE_DIR / "data" / "openfda_metformin_label.json"
OPENFDA_URL = "https://api.fda.gov/drug/label.json?search=" + urllib.parse.quote('openfda.generic_name:"METFORMIN"') + "&limit=1"


def fetch_metformin_label_evidence(refresh: bool = False) -> dict[str, Any]:
    """Fetch or read cached openFDA evidence for the prototype metformin rule."""
    if CACHE_PATH.exists() and not refresh:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(OPENFDA_URL, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    result = data["results"][0]
    openfda = result.get("openfda", {})
    payload = {
        "source": "openFDA drug label API",
        "query_url": OPENFDA_URL,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "brand_name": (openfda.get("brand_name") or [None])[0],
        "generic_name": (openfda.get("generic_name") or [None])[0],
        "manufacturer": (openfda.get("manufacturer_name") or [None])[0],
        "effective_time": result.get("effective_time"),
        "contraindications_excerpt": (result.get("contraindications") or [""])[0][:1800],
        "dosage_excerpt": (result.get("dosage_and_administration") or [""])[0][:1800],
        "rule_extract": "Severe renal impairment: eGFR below 30 mL/min/1.73 m2 is contraindicated.",
        "review_warning": "This extracted rule still requires clinician review and a versioned label snapshot before any non-demo use.",
    }
    CACHE_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def metformin_label_evidence() -> dict[str, Any]:
    try:
        return fetch_metformin_label_evidence()
    except Exception as exc:
        return {
            "source": "openFDA drug label API",
            "query_url": OPENFDA_URL,
            "error": f"{type(exc).__name__}: {exc}",
            "rule_extract": "Severe renal impairment: eGFR below 30 mL/min/1.73 m2 is contraindicated.",
            "review_warning": "Live retrieval failed; use a reviewed label snapshot before any non-demo use.",
        }
