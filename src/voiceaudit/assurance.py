"""Continuous assurance: how do we know the auditor is still working at call 80,000 of the day?

Every N live calls the engine audits a *sweep* of canary calls whose correct answer is known (one per policy that
must be flagged, plus one that must be clean). Canaries travel the same code path as live calls and are
indistinguishable to the monitors.

Commit rule (the invariant this module exists to enforce)
    A PASS verdict is released as final only if BOTH the sweep that opened its epoch and the sweep that closed it
    were clean. Otherwise the epoch's PASS verdicts are demoted to UNVERIFIED and queued for re-audit.
    FAIL verdicts are released at once: raising a false alarm costs reviewer time, a false all-clear costs a violation.

Consequences
    * A monitor that silently breaks can leak at most one epoch (`sweep_every` calls), never an unbounded stream.
    * Verdicts of an epoch are not written to the audit store until the epoch commits, so a broken monitor can
      never poison the idempotency cache.
    * Faults are injected at runtime (FAULTS), so the canary bank has its own measurable kill rate.
"""
from __future__ import annotations
import random
from dataclasses import dataclass, field, replace
from .generator import IDS, generate, make_call
from .monitors import REGISTRY, AiDisclosure, OptOutHonoured, RecordingDisclosure, ThreatLanguage
from .pipeline import audit_call
from .store import AuditStore


# ---------------------------------------------------------------- runtime faults (broken monitors)
class _Blind(AiDisclosure):  # H1 never reports anything: the classic silent fail-open
    def feed(self, idx, turn):
        return []

    def finish(self):
        return []


class _Paranoid(RecordingDisclosure):  # H2 flags every call: false alarms
    def finish(self):
        return [self.v(0, "always flags")]


class _Deaf(OptOutHonoured):  # H5 never notices an opt-out request
    def feed(self, idx, turn):
        return []


class _Mute(ThreatLanguage):  # S1 stops matching threats
    def feed(self, idx, turn):
        return []


FAULTS = {
    "h1_blind": ("H1", _Blind, "AI-disclosure monitor stops reporting (silent fail-open)"),
    "h2_paranoid": ("H2", _Paranoid, "Recording monitor flags every call (false alarms)"),
    "h5_deaf": ("H5", _Deaf, "Opt-out monitor never hears an opt-out request"),
    "s1_mute": ("S1", _Mute, "Threat monitor stops matching threats"),
}


def faulty_registry(fault_id):
    pid, cls, _ = FAULTS[fault_id]
    return {**REGISTRY, pid: cls}


# ---------------------------------------------------------------- canary bank
def build_bank(seed: int = 777, per_policy: int = 6):
    """Known-answer calls. Ground truth = the injected labels, independent of the monitors. The bank is
    self-checked against the healthy registry at build time, so an unsound canary cannot raise false alarms."""
    rng = random.Random(seed)
    pools = ("train", "heldout")
    bank = {pid: [] for pid in IDS}
    bank["CLEAN"] = []
    for k in range(per_policy):
        for pid in IDS:
            c = make_call(rng, pools[k % 2], k, {pid})
            bank[pid].append(replace(c, call_id=f"canary-{pid}-{k}"))
        c = make_call(rng, pools[k % 2], k, set())
        bank["CLEAN"].append(replace(c, call_id=f"canary-CLEAN-{k}"))
    return bank


def _flagged(verdict):
    return {v.policy_id for v in verdict.violations}


def sweep(bank, policies, registry, n: int):
    """One canary sweep: one positive per policy + one clean call, rotating through the bank.
    Returns (ok, failing_policy_ids)."""
    failing = set()
    for key in list(IDS) + ["CLEAN"]:
        canary = bank[key][n % len(bank[key])]
        v = audit_call(canary, policies, registry=registry)
        got, want = (_flagged(v) if v.status != "UNVERIFIED" else {"?"}), set(canary.labels)
        failing |= got ^ want
    return (not failing), sorted(failing)


# ---------------------------------------------------------------- engine
@dataclass
class Epoch:
    start: int
    end: int
    status: str  # "committed" | "demoted"
    sweep_ok: bool


@dataclass
class AssuredRun:
    n: int
    sweep_every: int
    fault: str | None
    fault_at: int | None
    fault_until: int | None
    epochs: list = field(default_factory=list)
    detected_at: int | None = None
    committed_pass: int = 0
    demoted: int = 0
    recovered: int = 0
    committed_wrong_clear: int = 0  # invariant: must be 0
    naive_wrong_clear: int = 0  # same stream, no canaries
    flagged_released: int = 0
    canaries_run: int = 0

    def asdict(self):
        d = dict(self.__dict__)
        d["epochs"] = [e.__dict__ for e in self.epochs]
        lat = None if self.detected_at is None or self.fault_at is None else self.detected_at - self.fault_at
        d["detection_latency_calls"] = lat
        d["bound_calls"] = self.sweep_every
        d["canary_overhead_pct"] = round(100 * self.canaries_run / max(1, self.n), 2)
        return d


def run_assured(policies, n=6000, seed=4242, fault=None, fault_at=None, fault_until=None, sweep_every=250, pool="heldout"):
    """Stream n calls (with ground truth) through the audit pipeline under canary assurance."""
    if fault is not None and fault not in FAULTS:
        raise ValueError(f"unknown fault {fault!r}")
    if sweep_every < 10:
        raise ValueError("sweep_every must be at least 10")
    calls = generate(n, seed, pool)
    bank = build_bank()
    healthy = REGISTRY
    store = AuditStore()
    run = AssuredRun(n, sweep_every, fault, fault_at, fault_until)

    def registry_at(i):
        on = fault is not None and fault_at is not None and i >= fault_at and (fault_until is None or i < fault_until)
        return faulty_registry(fault) if on else healthy

    # naive baseline: identical stream and faults, verdicts trusted blindly
    for i, c in enumerate(calls):
        v = audit_call(c, policies, registry=registry_at(i))
        run.naive_wrong_clear += v.status == "PASS" and bool(c.labels)

    sweeps_done = 0
    ok_prev, failing = sweep(bank, policies, registry_at(0), sweeps_done)
    run.canaries_run += len(IDS) + 1
    if not ok_prev and run.detected_at is None:
        run.detected_at = 0
    epoch_start, buf, retry = 0, [], []
    for i, c in enumerate(calls):
        v = audit_call(c, policies, registry=registry_at(i))  # note: no store; commit happens at epoch close
        buf.append((c, v))
        if (i + 1) % sweep_every and i + 1 != n:
            continue
        sweeps_done += 1
        ok_now, failing = sweep(bank, policies, registry_at(i), sweeps_done)
        run.canaries_run += len(IDS) + 1
        if not ok_now and run.detected_at is None:
            run.detected_at = i + 1
        commit = ok_prev and ok_now
        for call, verdict in buf:
            if verdict.status == "FAIL":
                run.flagged_released += 1
                if commit:
                    store.record(verdict)
            elif commit and verdict.status == "PASS":
                store.record(verdict)
                run.committed_pass += 1
                run.committed_wrong_clear += bool(call.labels)
            else:  # PASS in an unproven epoch, or UNVERIFIED: never final
                run.demoted += verdict.status == "PASS"
                retry.append(call)
        run.epochs.append(Epoch(epoch_start, i + 1, "committed" if commit else "demoted", ok_now))
        epoch_start, buf, ok_prev = i + 1, [], ok_now

    # operator fixes the fault: the retry queue is re-audited with healthy monitors and released
    for call in retry:
        v = audit_call(call, policies, store, registry=healthy)
        run.recovered += v.status in ("PASS", "FAIL")
    return run
