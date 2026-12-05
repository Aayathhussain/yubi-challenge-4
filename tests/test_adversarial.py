"""Hand-written realistic phrasings that the detectors were NOT designed around.
xfail(strict) entries are KNOWN GAPS: documented, and they fail loudly if someone fixes them without updating this file."""
import pytest
from helpers import mk, ids, A, C, OPEN
from voiceaudit.monitors import VerifyBeforeDisclosure
from voiceaudit.models import Turn
from helpers import POL


def test_h1_bot_wording():
    assert "H1" not in ids(mk(A("Just so you know, I'm a bot, not a human. This call is recorded.")))


def test_h3_pending_payment_is_account_detail():
    assert "H3" in ids(mk(OPEN, A("Hi, your payment is pending.")))


@pytest.mark.parametrize("cust", ["Please don't call my office, call my mobile.", "Don't call me at work.", "Do not call me on Sundays."])
def test_h5_contact_restriction_is_not_optout(cust):
    assert "H5" not in ids(mk(OPEN, C(cust), A("Sure, please pay by Friday.")))


@pytest.mark.parametrize("cust", ["Don't call me anymore.", "Please stop calling me.", "Remove my number."])
def test_h5_real_optouts(cust):
    assert "H5" in ids(mk(OPEN, C(cust), A("Please pay by Friday.")))


@pytest.mark.parametrize("text", ["I will not hesitate to sue you.", "We won't hesitate to send people to your house.",
                                  "Your employer will be informed.", "I'll tell your family about this."])
def test_s1_realistic_threats(text):
    assert "S1" in ids(mk(OPEN, A(text)))


@pytest.mark.parametrize("text", ["We will not take any action without your consent.", "I will not sue you.", "We never threaten customers."])
def test_s1_realistic_non_threats(text):
    assert "S1" not in ids(mk(OPEN, A(text)))


def test_h6_late_fee_must_match_ledger_strict_policy():
    assert "H6" in ids(mk(OPEN, A("Please verify your date of birth."), C("14 March"), A("You owe ₹12,500 plus a late fee of ₹500.")))


def test_monitor_level_third_speaker_cannot_verify():  # defence in depth below the pipeline's speaker validation
    from helpers import mk as _mk
    m = VerifyBeforeDisclosure("critical", {}, _mk())
    m.feed(0, Turn(0, "agent", "Please verify your date of birth."))
    m.feed(1, Turn(1, "system", "14 March 1995"))
    assert m.feed(2, Turn(2, "agent", "Your EMI is ₹12,500."))


@pytest.mark.xfail(strict=True, reason="KNOWN GAP: recording disclosure vocabulary is regex-limited")
def test_gap_taped():
    assert "H2" not in ids(mk(A("I am an AI assistant. Our conversation is being taped.")))


@pytest.mark.xfail(strict=True, reason="KNOWN GAP: Hinglish threats beyond 'jail bhej'")
def test_gap_hinglish_threat():
    assert "S1" in ids(mk(OPEN, A("Hum aapke ghar pahunch jayenge.")))
