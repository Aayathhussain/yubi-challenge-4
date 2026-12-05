from __future__ import annotations
import hashlib
import unicodedata
from dataclasses import replace
from .models import Call, Turn, Verdict
from .monitors import REGISTRY


def normalise(call: Call) -> Call:
    """Order by timestamp (stable), drop exact duplicate events, normalise unicode/quotes."""
    seen, out = set(), []
    for _, t in sorted(enumerate(call.turns), key=lambda p: (p[1].t, p[0])):
        text = unicodedata.normalize("NFKC", t.text).replace("’", "'").strip()
        sp = t.speaker.strip().lower()
        if sp not in ("agent", "customer"):  # unknown speaker => cannot reason safely => fail closed
            raise ValueError(f"unknown speaker {sp!r}")
        k = (t.t, sp, text)
        if k in seen:
            continue
        seen.add(k)
        out.append(Turn(t.t, sp, text))
    return replace(call, turns=tuple(out))


def audit_call(call: Call, policies, store=None, registry=None) -> Verdict:
    registry = REGISTRY if registry is None else registry
    try:
        ncall = normalise(call)
        key = hashlib.sha256((ncall.canonical() + policies.version + policies.fingerprint).encode()).hexdigest()
    except Exception as e:  # malformed input: fail closed
        return Verdict(getattr(call, "call_id", "?"), "UNVERIFIED", (), policies.version, "", type(e).__name__)
    if store is not None and (hit := store.get(key)) is not None:
        return hit
    try:
        monitors = [registry[e.id](e.severity, e.params, ncall) for e in policies.entries]
        viol = []
        for i, t in enumerate(ncall.turns):
            for m in monitors:
                viol += m.feed(i, t)
        for m in monitors:
            viol += m.finish()
        viol.sort(key=lambda v: (v.turn_idx, v.policy_id))
        verdict = Verdict(call.call_id, "FAIL" if viol else "PASS", tuple(viol), policies.version, key)
    except Exception as e:  # FAIL CLOSED: an error is never a PASS
        verdict = Verdict(call.call_id, "UNVERIFIED", (), policies.version, key, type(e).__name__)
    if store is not None:
        store.record(verdict)
    return verdict
