"""Order-bound envelope gate (Python port of lib/gate.ts, with fixes)."""
import base64, hashlib, hmac, json, secrets
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

KEY = secrets.token_bytes(32)          # demo only: real keys belong in a KMS/HSM
SIGNER = Ed25519PrivateKey.generate()
MIN_STEP_H = 1

def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def mac(x):
    return hmac.new(KEY, canon(x), hashlib.sha256).hexdigest()

def fixed_hash(p):
    return mac({"pid": p["pid"], "fixed": {k: sorted(v) for k, v in p["fixed"].items()}})

def history_hash(p, t0):
    return mac({k: sorted([r for r in v if r[0] <= t0]) for k, v in p["readings"].items()})

def rule(values, order):               # INVENTED rule, not clinical guidance
    return values["egfr"] >= 30 and order["dose_mg"] <= 500

def issue(p, order, limits, t0=0, expires=24):
    if set(p["readings"]) != set(limits):
        raise ValueError("every reading needs a limit")
    start = {k: max(p["readings"][k])[1] for k in limits}
    if any(not l["min"] <= start[k] <= l["max"] for k, l in limits.items()):
        raise ValueError("start value outside limits")
    if not rule({k: l["min"] for k, l in limits.items()}, order):   # worst corner
        raise ValueError("envelope is not sound")
    body = {"pid": p["pid"], "order": order, "t0": t0, "expires": expires, "limits": limits,
            "start": start, "fixed": fixed_hash(p), "history": history_hash(p, t0)}
    return {"body": body, "sig": base64.b64encode(SIGNER.sign(canon(body))).decode()}

def gate(permit, order, p, now, recalled=False):
    try:
        b = permit["body"]
        SIGNER.public_key().verify(base64.b64decode(permit["sig"]), canon(b))
        if not b["t0"] <= now <= b["expires"]: return "FREEZE", "expired or wrong clock"
        if recalled is not False: return "FREEZE", "recalled"
        if p["pid"] != b["pid"]: return "FREEZE", "wrong patient"
        if fixed_hash(p) != b["fixed"]: return "FREEZE", "fixed data changed"
        # FIX 1: a reading with no limit must not be ignored
        if set(p["readings"]) != set(b["limits"]): return "FREEZE", "unlisted value"
        # FIX 2: a late-filed result dated before t0 must not be ignored
        if history_hash(p, b["t0"]) != b["history"]: return "FREEZE", "history changed"
        for k, l in b["limits"].items():
            prev_t, prev_v = b["t0"], b["start"][k]
            for at, v in sorted(r for r in p["readings"][k] if r[0] > b["t0"]):
                if at > now: return "FREEZE", "future timestamp"
                if not abs(v - prev_v) / max(at - prev_t, MIN_STEP_H) <= l["max_per_hour"]:
                    return "FREEZE", f"{k} changed too fast"
                prev_t, prev_v = at, v
            if not l["min"] <= prev_v <= l["max"]: return "FREEZE", f"{k} outside limits"
        return ("ALLOW", "valid") if canon(order) == canon(b["order"]) else ("HOLD", "order differs")
    except Exception:
        return "FREEZE", "missing data or error"
