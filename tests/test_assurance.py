"""Continuous assurance: canary sweeps must contain a silently broken monitor.

Invariant under test: a PASS is final only if the sweeps before and after its epoch were clean, so the number of
violating calls wrongly cleared as PASS is zero whenever at least one sweep falls inside the fault window."""
import random
import urllib.error
import pytest
from helpers import POL
from voiceaudit.assurance import FAULTS, build_bank, faulty_registry, run_assured, sweep
from voiceaudit.monitors import REGISTRY

BANK = build_bank()
MISSING = ("h1_blind", "h5_deaf", "s1_mute")  # faults that make the auditor wave violations through


def test_bank_is_sound_on_healthy_monitors():
    for n in range(12):
        assert sweep(BANK, POL, REGISTRY, n) == (True, [])


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_every_fault_is_caught_by_the_first_sweep(fault):
    for n in range(6):
        ok, failing = sweep(BANK, POL, faulty_registry(fault), n)
        assert not ok and failing == [FAULTS[fault][0]]


def test_healthy_day_commits_everything():
    r = run_assured(POL, n=1500, sweep_every=100)
    assert r.demoted == 0 and r.detected_at is None and r.committed_wrong_clear == 0
    assert all(e.status == "committed" for e in r.epochs)
    assert r.committed_pass + r.flagged_released == 1500


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_broken_monitor_never_leaks_a_wrong_pass(fault):
    r = run_assured(POL, n=3000, fault=fault, fault_at=1000, sweep_every=200)
    assert r.committed_wrong_clear == 0
    assert r.detected_at is not None and r.detected_at - 1000 <= 200  # blast radius is one epoch
    if fault in MISSING:
        assert r.naive_wrong_clear > 0  # without canaries the same fault silently clears violations


def test_commit_requires_clean_sweeps_on_both_sides():
    r = run_assured(POL, n=3000, fault="h5_deaf", fault_at=900, fault_until=1900, sweep_every=250)
    for i, e in enumerate(r.epochs):
        if e.status == "committed":
            assert e.sweep_ok and (i == 0 or r.epochs[i - 1].sweep_ok)
    assert r.epochs[-1].status == "committed"  # healthy again: assurance resumes on its own


def test_held_back_verdicts_are_all_reaudited():
    r = run_assured(POL, n=3000, fault="h1_blind", fault_at=900, fault_until=1900, sweep_every=250)
    assert r.demoted > 0 and r.recovered == r.demoted


def test_random_scenarios_hold_the_invariant():
    rng = random.Random(2026)
    for _ in range(12):
        n, every = 2000, rng.choice([50, 100, 250, 500])
        fault = rng.choice(sorted(FAULTS))
        at = rng.randrange(0, n - 100)
        until = rng.choice([None, at + rng.randrange(1, 700)])
        end = n if until is None else min(until, n)
        covered = any(at + 1 <= s <= end for s in list(range(every, n + 1, every)) + [n])
        r = run_assured(POL, n=n, fault=fault, fault_at=at, fault_until=until, sweep_every=every, seed=rng.randrange(10**6))
        if covered:
            assert r.committed_wrong_clear == 0, (fault, at, until, every)


def test_known_gap_fault_hidden_between_two_sweeps():
    """Pinned limitation: a fault that starts and ends between two sweeps is invisible to canaries."""
    r = run_assured(POL, n=3000, fault="h1_blind", fault_at=1010, fault_until=1190, sweep_every=250)
    assert r.detected_at is None
    assert r.committed_wrong_clear == r.naive_wrong_clear > 0


def test_bad_arguments_rejected():
    with pytest.raises(ValueError):
        run_assured(POL, n=100, fault="nope", fault_at=1)
    with pytest.raises(ValueError):
        run_assured(POL, n=100, sweep_every=2)
