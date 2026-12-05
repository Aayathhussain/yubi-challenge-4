"""One-command demo: generate held-out calls, audit them, report metrics + latency."""
from __future__ import annotations
import json
import math
import platform
import statistics
import sys
import time
from .config import load_policies
from .generator import IDS, generate
from .oracle import oracle
from .pipeline import audit_call, normalise
from .store import AuditStore


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def score(calls, verdicts):
    out = {}
    for pid in IDS:
        tp = fp = fn = 0
        for c, v in zip(calls, verdicts):
            pred = pid in {x.policy_id for x in v.violations}
            gold = pid in c.labels
            tp += pred and gold
            fp += pred and not gold
            fn += (not pred) and gold
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / (tp + fn) if tp + fn else 1.0
        out[pid] = dict(tp=tp, fp=fp, fn=fn, precision=round(prec, 4), recall=round(rec, 4),
                        recall_ci95=[round(x, 4) for x in wilson(tp, tp + fn)],
                        precision_ci95=[round(x, 4) for x in wilson(tp, tp + fp)])
    return out


def run(n=2000, seed=1234, pool="heldout"):
    """Audit n generated calls; returns (report, calls, verdicts, policies)."""
    pol = load_policies()
    calls = generate(n, seed, pool)
    store, lat, verdicts = AuditStore(), [], []
    t0 = time.perf_counter()
    for c in calls:
        s = time.perf_counter()
        verdicts.append(audit_call(c, pol, store))
        lat.append((time.perf_counter() - s) * 1000)
    wall = time.perf_counter() - t0
    new = sum(store.record(v) for v in verdicts)  # replay: must add nothing (idempotent)
    agree = sum(sorted((x.policy_id, x.turn_idx) for x in v.violations) == oracle(normalise(c), pol)
                for c, v in zip(calls, verdicts))
    report = dict(
        env=dict(python=platform.python_version(), machine=platform.machine(), n_calls=n, seed=seed, pool=pool,
                 policy_version=pol.version),
        throughput_calls_per_s=round(n / wall, 1),
        tier0_latency_ms=dict(p50=round(pct(lat, .5), 3), p95=round(pct(lat, .95), 3), p99=round(pct(lat, .99), 3),
                              mean=round(statistics.mean(lat), 3)),
        status_counts={s: sum(v.status == s for v in verdicts) for s in ("PASS", "FAIL", "UNVERIFIED")},
        replay_new_records=new,
        oracle_agreement=f"{agree}/{n}",
        per_policy=score(calls, verdicts),
    )
    return report, calls, verdicts, pol


def assurance_demo(pol, n=6000):
    """Fault drill: a monitor breaks mid-stream; canaries must contain the damage."""
    from .assurance import run_assured
    d = run_assured(pol, n=n, fault="h1_blind", fault_at=n * 7 // 20, fault_until=n * 2 // 3).asdict()
    d.pop("epochs")
    return d


def main(n=2000, seed=1234, pool="heldout"):
    report, _, _, pol = run(n, seed, pool)
    report["assurance_fault_drill"] = assurance_demo(pol)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:2]))
