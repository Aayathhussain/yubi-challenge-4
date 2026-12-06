# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Aayath Hussain Parvez

**Institution & Roll Identifier:** Vellore Institute of Technology Chennai | 23BCE5093

**GitHub Repository Link:** https://github.com/Aayathhussain/yubi-challenge-4

**Target Commit Hash:** 13da1dd65cae88ef90af05d9c2186183ec1e53b1

## 1. Problem Definition
Collections voice agents make about 100k calls a day. Each must be audited against policy, and the auditor itself must be trustworthy: a missed violation, or an auditor that fails silently and keeps returning PASS, is worse than a slow audit. Scope: a loan-collections agent, six hard invariants, one soft policy.

## 2. Solution Approach with use case
1. A transcript plus metadata (start time, ledger amount) arrives and is normalised (time-ordered, de-duplicated).
2. Config-defined monitors stream over it once and emit `(policy, turn, evidence)`.
3. A verdict (`PASS` / `FAIL` / `UNVERIFIED`) results. FAILs are reported at once; PASSes become final only after canary assurance.

**Trade-offs.** Deterministic state machines (auditable, fast) over a model-based judge (non-deterministic, costly). Policies live in YAML, changeable without a deploy. Clearances wait up to one epoch so a silent failure cannot release wrong PASSes.

## 3. User Interface
`make demo` serves a console backed by the real pipeline: **Overview** (trust evidence, per-policy precision/recall), **Assurance** (break a monitor and watch final versus held-back verdicts on a timeline), **Call explorer** (violating turns beside injected ground truth) and **Playground** (edit a call, see it audited instantly).

## 4. System Architecture & Technical Approach
Each policy is a monitor with O(1) state per call: H1/H2 disclosure within N agent turns; H3 no account detail before accepted verification; H4 start hour in a configurable window (regulatory window to be verified); H5 no payment pressure after an opt-out; H6 quoted amounts equal the ledger; S1 threat patterns. Python 3.12, stdlib plus PyYAML. Store key: SHA-256(canonical call + policy fingerprint), so audits are idempotent.

**The verifier is verified.** `oracle.py` restates each policy as a stateless whole-transcript predicate; differential tests (generated plus Hypothesis-random calls) require exact agreement on (policy, turn). `tools_mutation_check.py` injects 19 deliberate bugs and confirms the suite fails for each.

**The verifier is watched.** `assurance.py` audits a canary sweep (one known-bad call per policy plus one clean call) every N live calls through the same code path. A PASS is final only if the sweeps opening and closing its epoch were both clean; otherwise it becomes `UNVERIFIED` and is re-audited after repair. Epoch verdicts reach the store only on commit, so a broken monitor cannot poison the idempotency cache.

## 5. Invariants, Concurrency & Edge Conditions
- Fail closed: any exception or unknown speaker gives `UNVERIFIED`, never cached as final.
- Idempotent audits; shuffled or duplicated events give identical verdicts.
- Bounded blast radius: no violating call is finalised as PASS if a sweep falls inside the fault window, for all four fault types and randomised scenarios.
- Tests cover boundaries, negation ("will not sue"), opt-out versus contact restriction, amount formats, malformed calls, a third-speaker verification attack, held-out phrasings and API validation.
- Known gaps pinned in tests: "taped", Hinglish threats, a fault that starts and ends between two sweeps.

## 6. Empirical Benchmarks
Environment: AMD64 Windows laptop, Python 3.11.8 (Docker image: 3.12.3), single core, `PYTHONHASHSEED=0` not set locally, 5,000 synthetic held-out calls (seed 1234, phrasing disjoint from development).
- About 5,400 calls/s; latency p50/p95/p99 = 0.15/0.30/0.55 ms; oracle agreement 5,000/5,000; mutation score 19/19.
- Precision and recall 1.0, an upper bound only: generator and detectors share an author.
- Fault drill (6,000 calls, H1 monitor silently blind from call 2,100, sweep every 250): caught at call 2,250; wrongly cleared PASSes 101 without assurance versus 0 with it; 1,332 held-back verdicts all re-audited; overhead 3.3%. At 20,000 calls, sweeps every 500: 348 versus 0, overhead 1.6%.

## 7. Trade-Off Analysis & Scalability Limits
Regex vocabulary buys speed and determinism but limits recall on novel phrasing. Assurance trades delayed clearance (up to one epoch) and 1.6–3.3% extra audits for bounded risk. At 10× volume CPU is not the limit; the bottlenecks would be ingestion, the in-memory store and any model tier. Remediation: partition by call-id behind a queue (Kafka/SQS) with stateless workers running their own sweeps; a durable store keyed by the same hash; randomly timed sweeps to close the between-sweeps gap; a distilled classifier for soft policies.

## 8. AI Assistance Audit Log
Tool: Claude (Anthropic), used for code and tests. I added code and functionalities, set the scope and reviewed and ran everything.

Flaw found: the AI's H3 monitor treated any non-agent turn as the customer, so a `system` line could "verify" the caller. My differential oracle exposed it on its first run. Fix: reject unknown speakers in `normalise` (fail closed), add explicit speaker checks in the monitor, and add a regression test.