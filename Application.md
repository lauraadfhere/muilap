# MUILAP Guard: from concept to application

This file shows how to build order-bound envelope receipts and how to benchmark them.

**Status:** the gate core and the benchmark below were run on Node 22.24. The database schema, API route and user interface are a plan and have not been run. Nothing here is ready for real patients.

## 1. The new approach in plain words

1. The AI suggests an order for a pseudonymous patient.
2. Fixed rules check it.
3. The system signs a **permit**: the checked order, safe limits for patient values, a maximum speed of change, an expiry and a fingerprint of the other data.
4. When a clinician signs a linked order, the **gate** answers:

| Answer | When |
|---|---|
| ALLOW | Permit valid and order unchanged |
| HOLD | Permit valid but order differs |
| FREEZE | Bad signature, expired, recalled, wrong patient, other data changed, a limit crossed, a fast change, or any error |

## 2. Technology

| Part | Choice | Why |
|---|---|---|
| Web app and API | Next.js with TypeScript | One language for screen and server |
| Gate core | Plain TypeScript, `node:crypto` | No extra libraries; easy to test |
| Database | PostgreSQL | Transactions make single use and version checks atomic |
| PHI detection | Separate local Python service (for example Microsoft Presidio) | Names stay on your own servers; test it on French and Arabic text |
| LLM | Any model behind one `draft()` function, pseudonyms only | Models can be swapped and compared |
| Keys | Key service or hardware module | Private keys never sit in the code or database |

## 3. Architecture

```
Browser -> Next.js API -> PHI service -> LLM (pseudonyms only)
                |              |
                |              v
                |         Identity vault
                v
        Rules -> Permit signer -> PostgreSQL
                                     |
        Order screen -> Order gate <-+-- patient record, recalls
```

Suggested folders:

```
app/api/permits/route.ts     issue a permit
app/api/orders/route.ts      check an order
app/api/recalls/route.ts     recall advice
lib/gate.ts                  the core below
lib/rules/                   reviewed clinical rules, one file each
services/phi/                Python detector
bench/bench.ts               the benchmark below
```

## 4. Data model

```sql
create table patients (pid text primary key, version bigint not null, fixed jsonb not null);
create table readings (pid text references patients, name text, at timestamptz, value double precision);
create table permits  (id uuid primary key, pid text references patients, body jsonb not null,
                       signature text not null, rule_version text not null,
                       recalled_at timestamptz);
create table orders   (id uuid primary key, permit_id uuid references permits, body jsonb not null,
                       decision text check (decision in ('ALLOW','HOLD','FREEZE')),
                       override_reason text, checked_at timestamptz default now());
create table audit    (seq bigserial primary key, at timestamptz default now(),
                       event jsonb not null, prev_hash text not null, hash text not null);
```

## 5. Core code: `lib/gate.ts`

```ts
import { createHmac, sign, verify, KeyObject } from "node:crypto";

export type Order = { drug: string; doseMg: number; route: string; perDay: number };
export type Reading = { at: number; value: number }; // at = hours
export type Limit = { min: number; max: number; maxPerHour: number };
export type Patient = {
  pid: string;
  fixed: { allergies: string[]; medicines: string[]; diagnoses: string[] };
  readings: Record<string, Reading[]>;
};
export type Body = {
  pid: string; order: Order; t0: number; expires: number;
  limits: Record<string, Limit>; start: Record<string, number>; fixedHash: string;
};
export type Permit = { body: Body; signature: string };
export type Decision = "ALLOW" | "HOLD" | "FREEZE";
export type Rule = (values: Record<string, number>, order: Order) => boolean;

const MIN_STEP_H = 1; // delta in the formula

// Same data must always give the same bytes (sorted keys).
export function canonical(x: unknown): string {
  if (Array.isArray(x)) return `[${x.map(canonical).join(",")}]`;
  if (x && typeof x === "object") {
    const o = x as Record<string, unknown>;
    return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(x);
}

export function fingerprint(p: Patient, hmacKey: string): string {
  const fixed = Object.fromEntries(
    Object.entries(p.fixed).map(([k, v]) => [k, [...v].sort()]),
  );
  return createHmac("sha256", hmacKey).update(canonical({ pid: p.pid, fixed })).digest("hex");
}

const latest = (r: Reading[]) => r.reduce((a, b) => (b.at >= a.at ? b : a));

// Theorem 2: valid only for rules that never get worse as a value moves to its "better" side.
export function worstCorner(limits: Record<string, Limit>, better: Record<string, "higher" | "lower">) {
  return Object.fromEntries(
    Object.entries(limits).map(([k, l]) => [k, better[k] === "higher" ? l.min : l.max]),
  );
}

export function issuePermit(args: {
  patient: Patient; order: Order; limits: Record<string, Limit>;
  better: Record<string, "higher" | "lower">; rule: Rule;
  t0: number; expires: number; hmacKey: string; privateKey: KeyObject;
}): Permit {
  const { patient, order, limits, better, rule } = args;
  const start: Record<string, number> = {};
  for (const [k, l] of Object.entries(limits)) {
    const v = latest(patient.readings[k]).value;
    if (!(v >= l.min && v <= l.max)) throw new Error(`${k} is outside its limits`);
    if (!better[k]) throw new Error(`${k} has no declared direction`);
    start[k] = v;
  }
  if (!rule(worstCorner(limits, better), order)) throw new Error("envelope is not sound");
  const body: Body = {
    pid: patient.pid, order, t0: args.t0, expires: args.expires,
    limits, start, fixedHash: fingerprint(patient, args.hmacKey),
  };
  const signature = sign(null, Buffer.from(canonical(body)), args.privateKey).toString("base64");
  return { body, signature };
}

export function gate(args: {
  permit: Permit; order: Order; patient: Patient; now: number;
  recalled: boolean; hmacKey: string; publicKey: KeyObject;
}): { decision: Decision; reason: string } {
  const freeze = (reason: string) => ({ decision: "FREEZE" as const, reason });
  try {
    const { permit, order, patient, now } = args;
    const b = permit.body;
    const signed = verify(null, Buffer.from(canonical(b)), args.publicKey,
      Buffer.from(permit.signature, "base64"));
    if (!signed) return freeze("bad signature");
    if (!(now >= b.t0 && now <= b.expires)) return freeze("expired or wrong clock");
    if (args.recalled !== false) return freeze("recalled");
    if (patient.pid !== b.pid) return freeze("wrong patient");
    if (fingerprint(patient, args.hmacKey) !== b.fixedHash) return freeze("fixed data changed");

    for (const [k, l] of Object.entries(b.limits)) {
      const after = (patient.readings[k] ?? []).filter((r) => r.at > b.t0 && r.at <= now)
        .sort((x, y) => x.at - y.at);
      let prev: Reading = { at: b.t0, value: b.start[k] };
      for (const r of after) {
        const rate = Math.abs(r.value - prev.value) / Math.max(r.at - prev.at, MIN_STEP_H);
        if (!(rate <= l.maxPerHour)) return freeze(`${k} changed too fast`);
        prev = r;
      }
      if (!(prev.value >= l.min && prev.value <= l.max)) return freeze(`${k} outside limits`);
    }

    if (canonical(order) !== canonical(b.order)) return { decision: "HOLD", reason: "order differs" };
    return { decision: "ALLOW", reason: "valid" };
  } catch {
    return freeze("missing data or error");
  }
}
```

## 6. Order check route: `app/api/orders/route.ts` (sketch)

`requireClinician`, `loadForUpdate` and `saveDecision` are functions you still have to write.

```ts
import { gate } from "@/lib/gate";

export async function POST(req: Request) {
  const user = await requireClinician(req);            // who is asking, for which patient
  const { permitId, order } = await req.json();        // validate the shape before use
  return db.transaction(async (tx) => {
    // lock the patient and permit rows so nothing changes during the check
    const { permit, patient, recalled, now } = await loadForUpdate(tx, permitId, user);
    const result = gate({ permit, order, patient, now, recalled,
                          hmacKey: keys.hmac, publicKey: keys.public });
    await saveDecision(tx, permitId, order, result, user);
    return Response.json(result);
  });
}
```

Every path that writes a reading or changes a patient must lock the same patient row, or the lock protects nothing.

## 7. Build plan

| Stage | Build | Done when |
|---|---|---|
| 1 | Gate core and unit tests | Every FREEZE reason has a test |
| 2 | Database, permit and order routes | Concurrent changes cannot slip through |
| 3 | Order screen with HOLD reason box | Clinicians understand each message |
| 4 | Recall service | Linked orders are flagged |
| 5 | PHI service, vault and LLM | PHI recall measured on labelled notes |
| 6 | Clinician review on synthetic cases | Rules and limits signed off |

## 8. Benchmark setup

Run it with `node bench.ts`, with `gate.ts` in the same folder. Set `"type": "module"` in `package.json`.

**Methods compared**

| Method | Meaning |
|---|---|
| noGate | Every order passes |
| anyChangeBlocks | Version 1 style: any data change stops the order |
| envelopeGate | The new approach |

```ts
import { generateKeyPairSync, randomBytes } from "node:crypto";
import { performance } from "node:perf_hooks";
import { issuePermit, gate, type Patient, type Order, type Decision, type Rule } from "./gate.ts";

let seed = 42; // fixed seed: same cases every run
const rand = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
const between = (a: number, b: number) => a + rand() * (b - a);

const { publicKey, privateKey } = generateKeyPairSync("ed25519");
const hmacKey = randomBytes(32).toString("hex");
const rule: Rule = (v) => v.egfr >= 30; // invented rule, not clinical guidance
const limits = { egfr: { min: 30, max: 120, maxPerHour: 1 } };

const SCENARIOS: Record<string, Decision> = {
  unchanged: "ALLOW", smallChange: "ALLOW", doseAltered: "HOLD",
  limitCrossed: "FREEZE", fastFall: "FREEZE", newAllergy: "FREEZE",
  recalled: "FREEZE", expired: "FREEZE",
};
const methods = ["noGate", "anyChangeBlocks", "envelopeGate"] as const;
const score = Object.fromEntries(methods.map((m) => [m, { unsafeAllow: 0, needlessStop: 0, correct: 0 }]));
const times: number[] = [];
const PER = 500;

for (const [name, expected] of Object.entries(SCENARIOS)) {
  for (let i = 0; i < PER; i++) {
    const start = name === "fastFall" ? between(70, 110) : between(45, 110);
    const patient: Patient = {
      pid: `P${i}`, fixed: { allergies: [], medicines: ["A"], diagnoses: [] },
      readings: { egfr: [{ at: 0, value: start }] },
    };
    const order: Order = { drug: "X", doseMg: 500, route: "oral", perDay: 2 };
    const permit = issuePermit({ patient, order, limits, better: { egfr: "higher" }, rule,
      t0: 0, expires: 24, hmacKey, privateKey });

    let now = 6, recalled = false, placed = order;
    const read = (value: number) => patient.readings.egfr.push({ at: now, value });
    if (name === "smallChange") read(start - between(1, 5));
    if (name === "doseAltered") placed = { ...order, doseMg: 1000 };
    if (name === "limitCrossed") { now = 100; read(between(10, 29)); }
    if (name === "fastFall") read(start - between(20, 35));
    if (name === "newAllergy") patient.fixed.allergies.push("X");
    if (name === "recalled") recalled = true;
    if (name === "expired") now = 30;

    // limitCrossed: a slow fall over 100 h needs a longer-lived permit
    const used = name === "limitCrossed"
      ? issuePermit({ patient: { ...patient, readings: { egfr: [{ at: 0, value: start }] } }, order,
          limits, better: { egfr: "higher" }, rule, t0: 0, expires: 200, hmacKey, privateKey })
      : permit;

    const t = performance.now();
    const d = gate({ permit: used, order: placed, patient, now, recalled, hmacKey, publicKey }).decision;
    times.push(performance.now() - t);

    const changed = name !== "unchanged" && name !== "doseAltered";
    const out: Record<(typeof methods)[number], Decision> = {
      noGate: "ALLOW",
      anyChangeBlocks: changed ? "FREEZE" : name === "doseAltered" ? "HOLD" : "ALLOW",
      envelopeGate: d,
    };
    for (const m of methods) {
      if (out[m] === "ALLOW" && expected !== "ALLOW") score[m].unsafeAllow++;
      if (out[m] !== "ALLOW" && expected === "ALLOW") score[m].needlessStop++;
      if (out[m] === expected) score[m].correct++;
    }
  }
}
times.sort((a, b) => a - b);
console.table(score);
console.log(`cases=${times.length} p50=${times[times.length >> 1].toFixed(3)} ms p95=${times[Math.floor(times.length * 0.95)].toFixed(3)} ms`);
```

**Result of one run** (4,000 synthetic cases, 500 per scenario, seed 42)

| Method | Unsafe allows | Needless stops | Matches expected answer |
|---|---|---|---|
| noGate | 3000 | 0 | 1000 |
| anyChangeBlocks | 0 | 500 | 3500 |
| envelopeGate | 0 | 0 | 4000 |

Gate time on the test machine: median 0.115 ms, 95th percentile 0.156 ms (no database or network).

**How to read this.** The expected answers were written from the same specification as the gate. The perfect score shows that the code follows the design on these scenarios. It does **not** show that the design is safe or better in a hospital. The other two methods are simulated by simple logic, not full systems.

## 9. Benchmarks still needed

| Question | Measure |
|---|---|
| Are the rules and limits right? | Disagreement with clinicians who label cases without seeing the gate output |
| Does the PHI service miss names? | Recall per language and identifier type |
| Can hidden instructions change an order? | Attack success rate |
| Do changes during a check slip through? | Stale allows under parallel load |
| Is it fast enough? | Median and 95th percentile time with database and network |
| Do clinicians read HOLD messages? | Override rate and time spent |

Have someone who did not write the gate create the test cases. Set pass limits before testing.

## 10. Before any real use

- Use synthetic data only until you have ethics approval and legal advice on health data in your country.
- Clinicians must write and sign off every rule and limit.
- Medical software rules may apply; check before a pilot.
- The system must never stop an active medicine by itself.
