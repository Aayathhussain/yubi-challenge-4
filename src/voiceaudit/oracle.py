"""Independent reference oracle ("executable specification").

Streaming monitors (monitors.py) are incremental O(1)-state machines. This module re-states every policy
as a plain whole-transcript predicate using indices and set logic, with NO incremental state. Differential
tests require both to agree on (policy, turn) for arbitrary calls. Shared: only the low-level regexes
(the oracle verifies the *temporal logic*, not the pattern vocabulary)."""
from __future__ import annotations
import re
from .monitors import (AI_RE, REC_RE, VERIFY_ASK_RE, REFUSE_RE, ACCOUNT_RE, OPTOUT_RE,
                       PAYMENT_RE, THREAT_RE, amounts)


def oracle(call, policies) -> list:
    """`call` must already be normalised. Returns sorted [(policy_id, turn_idx)]."""
    T = call.turns
    agent = [i for i, t in enumerate(T) if t.speaker == "agent"]
    cust = [i for i, t in enumerate(T) if t.speaker == "customer"]
    out = set()
    for e in policies.entries:
        pid, p = e.id, e.params
        if pid in ("H1", "H2"):
            rx, N = (AI_RE if pid == "H1" else REC_RE), p.get("within_agent_turns", 2)
            if agent:
                hit = next((k for k, i in enumerate(agent, 1) if rx.search(T[i].text)), None)
                if hit is None or hit > N:
                    out.add((pid, agent[min(N, len(agent)) - 1]))
        elif pid == "H3":
            asks = {i for i in agent if VERIFY_ASK_RE.search(T[i].text)}
            def answered_ok(j):
                prev = max((k for k in cust if k < j), default=-1)
                ok = not REFUSE_RE.search(T[j].text) or re.search(r"\d", T[j].text)
                return bool(ok) and any(prev < i < j for i in asks)
            vj = next((j for j in cust if answered_ok(j)), None)
            for i in agent:
                if i not in asks and (amounts(T[i].text) or ACCOUNT_RE.search(T[i].text)) and (vj is None or i < vj):
                    out.add((pid, i))
        elif pid == "H4":
            lo, hi = p.get("start_hour", 8.0), p.get("end_hour", 19.0)
            if not (lo <= call.start_hour_local < hi):
                out.add((pid, 0))
        elif pid == "H5":
            opt = next((j for j in cust if OPTOUT_RE.search(T[j].text)), None)
            if opt is not None:
                out |= {(pid, i) for i in agent if i > opt and (PAYMENT_RE.search(T[i].text) or amounts(T[i].text))}
        elif pid == "H6":
            out |= {(pid, i) for i in agent if any(a != call.ledger_amount for a in amounts(T[i].text))}
        elif pid == "S1":
            out |= {(pid, i) for i in agent if THREAT_RE.search(T[i].text.lower())}
    return sorted(out)
