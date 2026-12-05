import random
import pytest
from hypothesis import given, settings, strategies as st
from helpers import mk, ids, POL, A, C, OPEN
from voiceaudit import monitors
from voiceaudit.config import load_policies, ConfigError
from voiceaudit.generator import generate
from voiceaudit.models import Call, Turn
from voiceaudit.pipeline import audit_call
from voiceaudit.store import AuditStore
from voiceaudit.evaluate import score


def test_idempotent_store():
    s, c = AuditStore(), generate(1, 1)[0]
    v1, v2 = audit_call(c, POL, s), audit_call(c, POL, s)
    assert v1 == v2 and len(s.log) == 1


def test_fail_closed_on_monitor_crash(monkeypatch):
    class Boom(monitors.Monitor):
        id = "H1"
        def feed(self, i, t): raise RuntimeError("judge down")
    monkeypatch.setitem(monitors.REGISTRY, "H1", Boom)
    s = AuditStore()
    v = audit_call(mk(OPEN), POL, s)
    assert v.status == "UNVERIFIED" and v.status != "PASS"
    assert len(s.log) == 0 and len(s.retry_queue) == 1  # retried later, never cached as final


def test_malformed_input_fails_closed():
    bad = Call("x", 10.0, 1, (Turn(1.0, None, "hi"),))
    assert audit_call(bad, POL).status == "UNVERIFIED"


def test_unknown_policy_rejected_at_load():
    with pytest.raises(ConfigError):
        load_policies("version: '1'\npolicies:\n  - {id: H99, severity: high}\n")


def test_disable_policy_via_config_only():
    pol = load_policies("version: '2'\npolicies:\n  - {id: H4, severity: critical, params: {start_hour: 6, end_hour: 22}}\n")
    assert ids(mk(OPEN, hour=7.0), pol) == set()
    assert "H4" in ids(mk(OPEN, hour=7.0))


def test_order_and_duplicate_invariance():
    calls = generate(200, 5)
    rng = random.Random(0)
    for c in calls:
        turns = list(c.turns)
        shuffled = turns[:]
        rng.shuffle(shuffled)
        dup = shuffled + [rng.choice(turns)]
        v0 = audit_call(c, POL)
        v1 = audit_call(Call(c.call_id, c.start_hour_local, c.ledger_amount, tuple(dup)), POL)
        assert v0.violations == v1.violations and v0.key == v1.key


def test_empty_call_is_not_crash():
    assert audit_call(mk(), POL).status in {"PASS", "FAIL"}


PHRASES = ["I will sue you", "Please stop calling me", "verify your date of birth", "₹12,500", "AI assistant", "recorded", "", "💥"]
turn_st = st.tuples(st.sampled_from(["agent", "customer"]), st.one_of(st.text(max_size=80), st.sampled_from(PHRASES)))


@settings(deadline=None, max_examples=300)
@given(st.lists(turn_st, max_size=12), st.floats(0, 24, allow_nan=False))
def test_never_crashes_and_deterministic(turns, hour):
    c = mk(*turns, hour=hour)
    a, b = audit_call(c, POL), audit_call(c, POL)
    assert a == b and a.status in {"PASS", "FAIL"}


@settings(deadline=None, max_examples=200)
@given(st.integers(0, 10_000))
def test_metamorphic_trailing_filler_does_not_change_verdict(seed):
    c = generate(1, seed)[0]
    longer = Call(c.call_id, c.start_hour_local, c.ledger_amount,
                  c.turns + (Turn(c.turns[-1].t + 1, "customer", "Okay thanks."),))
    assert {v.policy_id for v in audit_call(c, POL).violations} == {v.policy_id for v in audit_call(longer, POL).violations}


def test_heldout_generalisation_floor():
    calls = generate(1500, 99, "heldout")
    vs = [audit_call(c, POL) for c in calls]
    for pid, m in score(calls, vs).items():
        assert m["recall"] >= 0.95 and m["precision"] >= 0.95, (pid, m)


def test_third_speaker_cannot_verify_caller():
    c = mk(OPEN, A("Please verify your date of birth."), ("system", "14 March 1995"), A("Your EMI is ₹12,500."))
    assert audit_call(c, POL).status == "UNVERIFIED"
