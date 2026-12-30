"""Dataset provenance, download and validation helpers."""
from __future__ import annotations

import hashlib
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
MIMIC_DIR = BASE_DIR / "data" / "mimic-demo-2.2"
MIMIC_PAGE_URL = "https://physionet.org/content/mimic-iv-demo/2.2/"
MIMIC_FILES_URL = "https://physionet.org/files/mimic-iv-demo/2.2/"
MIMIC_ZIP_URL = "https://physionet.org/static/published-projects/mimic-iv-demo/mimic-iv-clinical-database-demo-2.2.zip"
MIMIC_SHA256SUMS_URL = f"{MIMIC_FILES_URL}SHA256SUMS.txt"
MIMIC_ZIP_NAME = "mimic-iv-clinical-database-demo-2.2.zip"

REQUIRED_MIMIC_FILES = [
    "patients.csv.gz",
    "labevents.csv.gz",
    "prescriptions.csv.gz",
    "d_labitems.csv.gz",
]

# Published SHA256SUMS values for the fixed MIMIC-IV demo v2.2 files. Keeping
# this immutable copy local prevents the read-only dataset catalogue from
# blocking on a live PhysioNet request; explicit downloads can still refresh it.
EMBEDDED_MIMIC_HASHES = {
    "hosp/patients.csv.gz": "59dcc6cd8450ddf03ad32cc7d76e41caa4c9633541715987f590c74835cf6fae",
    "hosp/labevents.csv.gz": "d51a4cf1ea63245abe7d544b0d50a928e9ee2ec5eb9a5ce85500aed0bd6c6dfc",
    "hosp/prescriptions.csv.gz": "33c392ba5b9299b08eca0a61911ba106f0aebdba26ed31b856bb9ffd49fe3654",
    "hosp/d_labitems.csv.gz": "72ea5f020469fd24543bd98ab3bd0a4f645a5a4b7802d9d52af20d736f9d76db",
}
HASH_CACHE_SECONDS = 24 * 60 * 60
_HASH_CACHE = {
    "at": 0.0,
    "data": dict(EMBEDDED_MIMIC_HASHES),
    "source": "embedded copy of the published SHA256SUMS entries",
    "error": None,
}

PUBLIC_DATASETS = [
    {
        "id": "mimic-iv-demo-2.2",
        "name": "MIMIC-IV Clinical Database Demo v2.2",
        "use": "Primary real-data replay: patients, serum creatinine/eGFR timelines and metformin prescriptions",
        "access": "Open",
        "license": "Open Data Commons Open Database License v1.0",
        "page_url": MIMIC_PAGE_URL,
        "zip_url": MIMIC_ZIP_URL,
        "size": "about 16 MB",
        "citation": "Johnson et al. (2023), doi:10.13026/dp1f-ex47",
        "limitations": "100 patients, one hospital, shifted dates, no free-text notes and no allergy table",
    },
    {
        "id": "eicu-crd-demo-2.0.1",
        "name": "eICU Collaborative Research Database Demo v2.0.1",
        "use": "Planned second validation set across multiple hospitals",
        "access": "Open",
        "license": "Open Data Commons Open Database License v1.0",
        "page_url": "https://physionet.org/content/eicu-crd-demo/2.0.1/",
        "zip_url": "https://physionet.org/content/eicu-crd-demo/2.0.1/",
        "size": "about 130 MB",
        "citation": "See PhysioNet project page",
        "limitations": "Not loaded by this prototype yet",
    },
    {
        "id": "openfda-drug-labels",
        "name": "openFDA drug labels",
        "use": "Source text for medication rules and label wording",
        "access": "Public API/download",
        "license": "See openFDA terms",
        "page_url": "https://open.fda.gov/apis/drug/label/download/",
        "zip_url": "https://open.fda.gov/apis/drug/label/download/",
        "size": "variable",
        "citation": "openFDA",
        "limitations": "Rule wording still requires clinician review",
    },
    {
        "id": "medec",
        "name": "MEDEC medical error detection",
        "use": "Future model-output error detection benchmark",
        "access": "Partly public; part requires agreement",
        "license": "Check repository and data agreement",
        "page_url": "https://github.com/abachaa/MEDEC",
        "zip_url": "https://github.com/abachaa/MEDEC",
        "size": "variable",
        "citation": "MEDEC authors",
        "limitations": "Not loaded by this prototype yet",
    },
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, temporary.open("wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    temporary.replace(target)


def official_mimic_hashes(refresh: bool = False) -> dict[str, str]:
    now = time.time()
    if not refresh or now - float(_HASH_CACHE["at"]) < HASH_CACHE_SECONDS:
        return dict(_HASH_CACHE["data"])
    try:
        text = urllib.request.urlopen(MIMIC_SHA256SUMS_URL, timeout=8).read().decode("utf-8")
        result = {}
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) == 2:
                digest, name = parts
                result[name] = digest
        if result:
            _HASH_CACHE.update({
                "at": now,
                "data": result,
                "source": "live PhysioNet SHA256SUMS.txt",
                "error": None,
            })
    except Exception as exc:
        _HASH_CACHE["error"] = str(exc)
    return dict(_HASH_CACHE["data"])


def validate_mimic_files(refresh_hashes: bool = False) -> dict[str, Any]:
    expected = official_mimic_hashes(refresh=refresh_hashes)
    rows = []
    ok = True
    for filename in REQUIRED_MIMIC_FILES:
        path = MIMIC_DIR / filename
        key = f"hosp/{filename}"
        row = {
            "file": filename,
            "present": path.exists(),
            "path": str(path),
            "size_bytes": path.stat().st_size if path.exists() else 0,
            "official_sha256": expected.get(key),
        }
        if path.exists():
            actual = sha256_file(path)
            row["actual_sha256"] = actual
            row["valid"] = actual == expected.get(key)
        else:
            row["valid"] = False
        ok = ok and bool(row["valid"])
        rows.append(row)
    zip_path = MIMIC_DIR / MIMIC_ZIP_NAME
    zip_info = {"file": MIMIC_ZIP_NAME, "present": zip_path.exists(), "path": str(zip_path)}
    if zip_path.exists():
        zip_info["size_bytes"] = zip_path.stat().st_size
        zip_info["actual_sha256"] = sha256_file(zip_path)
        try:
            with zipfile.ZipFile(zip_path) as archive:
                zip_info["zip_integrity_ok"] = archive.testzip() is None
                zip_info["entries"] = len(archive.namelist())
        except Exception:
            zip_info["zip_integrity_ok"] = False
    return {
        "valid": ok,
        "required_files": rows,
        "zip": zip_info,
        "sha256sums_url": MIMIC_SHA256SUMS_URL,
        "official_hash_source": _HASH_CACHE["source"],
        "official_hash_refresh_error": _HASH_CACHE["error"],
    }


def download_mimic(include_zip: bool = False) -> dict[str, Any]:
    MIMIC_DIR.mkdir(parents=True, exist_ok=True)
    downloaded = []
    for filename in REQUIRED_MIMIC_FILES:
        target = MIMIC_DIR / filename
        if not target.exists():
            _download(f"{MIMIC_FILES_URL}hosp/{filename}", target)
            downloaded.append(filename)
    if include_zip:
        target = MIMIC_DIR / MIMIC_ZIP_NAME
        if not target.exists():
            _download(MIMIC_ZIP_URL, target)
            downloaded.append(MIMIC_ZIP_NAME)
    result = validate_mimic_files(refresh_hashes=True)
    result["downloaded_now"] = downloaded
    return result


def dataset_catalog() -> dict[str, Any]:
    validation = validate_mimic_files()
    return {
        "datasets": PUBLIC_DATASETS,
        "mimic_validation": validation,
        "required_mimic_files": REQUIRED_MIMIC_FILES,
        "note": "Downloads stay on this machine. Do not attempt re-identification and follow each licence.",
    }
