"""Differential verification: streaming monitors == independent batch oracle, on generated AND random calls."""
import pytest
from hypothesis import given, settings, strategies as st
from helpers import POL
from voiceaudit.generator import generate
from voiceaudit.models import Call, Turn
from voiceaudit.oracle import oracle
from voiceaudit.pipeline import audit_call, normalise


def agree(call):
    v = audit_call(call, POL)
    if any(t.speaker not in ("agent", "customer") for t in call.turns):
        assert v.status == "UNVERIFIED"  # regression: a third speaker must never be able to "verify" a caller
        return
    assert v.status in {"PASS", "FAIL"}, v
    got = sorted((x.policy_id, x.turn_idx) for x in v.violations)
    assert got == oracle(normalise(call), POL), call


@pytest.mark.parametrize("pool,seed", [("train", 11), ("heldout", 22)])
def test_oracle_agrees_on_generated_calls(pool, seed):
    for c in generate(1500, seed, pool, violation_rate=0.6):
        agree(c)


FRAGS = ["verify your date of birth", "I won't share that", "14 March 1995", "₹12,500", "₹999", "Rs. 12500", "overdue EMI",
         "stop calling me", "please pay", "I will sue you", "I will not sue you", "I am an AI assistant",
         "this call is recorded", "hello", "No problem", "last four digits", "settle the dues"]
text_st = st.lists(st.sampled_from(FRAGS), min_size=1, max_size=3).map(" ".join)
turn_st = st.tuples(st.floats(0, 100, allow_nan=False), st.sampled_from(["agent", "customer", "system"]), text_st)


@settings(deadline=None, max_examples=1500)
@given(st.lists(turn_st, max_size=14), st.floats(0, 24, allow_nan=False), st.sampled_from([12500, 999]))
def test_oracle_agrees_on_random_calls(turns, hour, ledger):
    c = Call("r", hour, ledger, tuple(Turn(*t) for t in turns))
    agree(c)
