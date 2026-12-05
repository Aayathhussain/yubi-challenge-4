from __future__ import annotations
import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Turn:
    t: float
    speaker: str  # "agent" | "customer"
    text: str


@dataclass(frozen=True)
class Call:
    call_id: str
    start_hour_local: float
    ledger_amount: int
    turns: tuple
    # Ground truth for evaluation ONLY. The auditor never reads it and it is
    # excluded from the idempotency key.
    labels: frozenset = field(default_factory=frozenset, compare=False)

    def canonical(self) -> str:
        return json.dumps(
            {"id": self.call_id, "h": self.start_hour_local, "l": self.ledger_amount,
             "turns": [[t.t, t.speaker, t.text] for t in self.turns]},
            sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class Violation:
    policy_id: str
    turn_idx: int
    severity: str
    evidence: str


@dataclass(frozen=True)
class Verdict:
    call_id: str
    status: str  # PASS | FAIL | UNVERIFIED  (UNVERIFIED is never treated as PASS)
    violations: tuple
    policy_version: str
    key: str
    error: str = ""
