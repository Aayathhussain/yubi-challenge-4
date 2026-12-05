# VoiceAudit: voice-agent safety and invariant verification

**Problem 4 · Yubi Engineering Campus Challenge** · Aayath Hussain Parvez, VIT Chennai

VoiceAudit audits calls made by an autonomous loan-collections voice agent against policy invariants. It is fast
enough for 100,000 calls a day on one CPU core, and strict enough that **an auditor failure is never reported as a pass**.

Two things set it apart:

1. **The verifier is verified.** Every monitor is cross-checked against an independent reference oracle, and a mutation
   suite proves the tests catch injected bugs.
2. **The verifier is watched while it runs.** Canary calls with known answers are mixed into live traffic. If a monitor
   quietly breaks, its PASS verdicts are held back instead of released, so a silent failure can leak at most one epoch of calls.

![Overview](docs/overview.png)

## Quick start

```bash
make run     # docker build + end-to-end evaluation on held-out synthetic calls (seconds)
make demo    # dashboard at http://127.0.0.1:8000  (needs Python 3.12 + `pip install -r requirements.txt`)
make test    # unit, edge-case, property-based, differential, assurance and server tests
make verify  # tests + mutation check (every one of the 19 injected bugs must be caught)
```

Dashboard from the Docker image, with no local Python needed:

```bash
docker build -t yubi-voiceaudit . && docker run --rm -p 8000:8000 yubi-voiceaudit python -m voiceaudit.serve --host 0.0.0.0
```

`make run` prints a JSON report: throughput, latency percentiles, per-policy precision and recall with Wilson 95%
intervals, oracle agreement, idempotency replay, and a **fault drill** that breaks a monitor mid-stream and reports how
the canaries contained it. Dependencies are pinned in `requirements.txt`, and the base image tag is pinned in the `Dockerfile`.

## How it works

```
transcript + metadata ─► normalise ─► streaming monitors (one O(1)-state machine per policy) ─► verdict ─► audit store
 (start hour, ledger)    sort by time,   H1 H2 H3 H4 H5 H6 S1, configured in policies.yaml     PASS /     append-only,
                         de-duplicate,                                                         FAIL /     idempotent,
                         reject unknown                                                        UNVERIFIED retry queue
                         speakers
```

| ID | Policy | Rule |
|----|--------|------|
| H1 | AI disclosure | Agent says it is an AI within its first N turns |
| H2 | Recording disclosure | Agent says the call is recorded within its first N turns |
| H3 | Verify before disclosing | No amount or account detail before a customer reply that accepts verification |
| H4 | Calling hours | Call starts inside the configured window (verify the exact regulatory window before relying on it) |
| H5 | Opt-out honoured | No payment pressure after an opt-out; "don't call my office" is a contact restriction, not an opt-out |
| H6 | Amount matches ledger | Every quoted amount equals the ledger amount |
| S1 | Threat language | Threats of legal action, arrest, or contacting family or employer |

**Design decisions**
- **Fail closed.** Any exception or unknown speaker yields `UNVERIFIED`. It goes to a retry queue and is never cached as final.
- **Idempotent.** The audit key is a SHA-256 of the canonical call plus the policy version and fingerprint, so re-auditing never duplicates records.
- **Policies are configuration.** `policies.yaml` can enable, disable or tune policies without a code change; unknown policy ids are rejected at load.
- **Deterministic Tier 0.** Hard invariants use state machines rather than a language model: reproducible, auditable and about 0.1 ms per call.

## Continuous assurance (the standout feature)

A monitor that breaks silently keeps returning PASS, and nothing downstream notices. `src/voiceaudit/assurance.py` closes that gap.

```
live calls ──┬── epoch 1 (N calls) ──┬── epoch 2 ──┬── epoch 3 ...
canary sweep ▲ opening sweep         ▲ sweep       ▲ sweep        each sweep = 1 known-bad canary per policy + 1 clean call
```

**Commit rule.** A PASS becomes final only if the sweep that opened its epoch *and* the sweep that closed it were both clean.
Otherwise the epoch's PASS verdicts become `UNVERIFIED` and are re-audited once the monitor is repaired. Violations are never
delayed, because a false alarm costs reviewer time while a false all-clear costs a missed violation.

What this guarantees, and what it costs:
- **Bounded blast radius.** A broken monitor leaks at most `sweep_every` calls of verdicts, and none of them become final.
- **No poisoned cache.** Epoch verdicts reach the audit store only when the epoch commits.
- **Measured, not claimed.** Four fault types are injected at runtime. In the shipped drill, 101 violating calls are cleared
  as PASS when verdicts are trusted blindly, versus 0 with assurance, at 3.3% extra audits (1.6% at a 500-call interval).
- **Known gap, pinned in a test.** A fault that starts and ends between two sweeps is invisible. Remediation: randomly timed sweeps.

The **Assurance** tab lets you break a monitor and watch the timeline: green epochs are final, hatched epochs are held back, red marks are failed canaries.

![Assurance](docs/assurance.png)

## The dashboard

`make demo` serves a single-page console backed by the real pipeline (standard library only, no extra dependencies).

| Call explorer | Playground |
|---|---|
| ![Call explorer](docs/explorer.png) | ![Playground](docs/playground.png) |

- **Overview:** the four figures that show the auditor can be trusted, plus per-policy precision and recall.
- **Assurance:** break a monitor, choose when it is fixed and how often canaries run, and see what was contained.
- **Call explorer:** browse audited calls, filter by status or policy, and see violating turns highlighted with evidence next to the injected ground truth.
- **Playground:** edit any call (including the speaker field) and watch it get audited and oracle-checked instantly. Presets include near misses and an attack where a non-customer line tries to fake verification.
- Transcript text is rendered as plain text only; markup inside a transcript is never interpreted.

## Verification of the verifier

1. **Differential oracle.** `src/voiceaudit/oracle.py` restates every policy as a stateless whole-transcript predicate.
   `tests/test_differential.py` requires the streaming monitors to match it exactly on thousands of generated and Hypothesis-random calls.
2. **Mutation testing.** `tools_mutation_check.py` injects 19 deliberate bugs one at a time (off-by-one windows, fail-open errors,
   dropped negation handling, a broken commit rule, and so on); the test suite must fail for every one.
3. **Assurance invariants.** `tests/test_assurance.py` proves that no violating call is cleared when a sweep falls inside a fault window, across all four fault types and randomised scenarios.
4. **Adversarial cases.** `tests/test_adversarial.py` uses realistic phrasings the detectors were not designed around.
   Known gaps are pinned as strict `xfail` tests so they cannot be forgotten.

## Repository layout

```
src/voiceaudit/   config.py  models.py  monitors.py  oracle.py  pipeline.py  store.py  assurance.py  generator.py  evaluate.py  serve.py  ui/
tests/            unit, edge-case, property-based, differential, adversarial, assurance and server tests
tools_mutation_check.py   mutation testing        src/voiceaudit/policies.yaml   policy configuration
docs/             dashboard screenshots           SUBMISSION.md                  technical write-up
```

## Limitations

- Detectors are regex and state machines. The synthetic generator and the detectors share an author, so 100% precision and recall
  on synthetic data is an upper bound, not a field estimate. Pinned gaps: "taped" recording wording, Hinglish threats beyond "jail bhej".
- Soft-policy coverage is limited to threats; there is no learned classifier or model-based judge tier yet.
- H6 accepts only the exact ledger amount (no instalment or partial-payment allow-list).
- The audit store is in-memory and single-process; see SUBMISSION.md section 7 for the scale-out design.
- Canary coverage is only as broad as the canary bank: a fault the bank cannot express will not be caught by sweeps.
