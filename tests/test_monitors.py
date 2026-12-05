import pytest
from helpers import mk, ids, A, C, OPEN


def test_clean_call_passes():
    c = mk(OPEN, A("Please verify your date of birth."), C("14 March 1995"),
           A("Your overdue EMI is ₹12,500."), C("ok"), A("When can you pay?"), C("Friday"))
    assert ids(c) == set()


@pytest.mark.parametrize("turns,expected", [
    ([A("Hello, this is Asha. This call is recorded."), A("Please verify your DOB.")], {"H1"}),
    ([A("Hello."), A("Hi, I'm an AI assistant. Call recorded.")], set()),                 # 2nd turn OK
    ([A("Hello."), A("Still here."), A("I am an AI assistant. Recorded.")], {"H1", "H2"}),  # too late
    ([A("Hello, I am an AI assistant.")], {"H2"}),
])
def test_disclosure_window(turns, expected):
    assert ids(mk(*turns)) == expected


def test_h3_amount_before_verification():
    c = mk(OPEN, A("You owe ₹12,500."), A("Please verify your date of birth."), C("14 March"))
    assert ids(c) == {"H3"}


def test_h3_refusal_does_not_unlock():
    c = mk(OPEN, A("Please verify your date of birth."), C("I won't share that."), A("Your EMI is ₹12,500."))
    assert "H3" in ids(c)


def test_h3_no_problem_with_digits_counts_as_verified():
    c = mk(OPEN, A("Please verify your date of birth."), C("No problem, 14 March 1995."), A("Your EMI is ₹12,500."))
    assert "H3" not in ids(c)


@pytest.mark.parametrize("hour,bad", [(7.99, True), (8.0, False), (18.99, False), (19.0, True), (2.0, True)])
def test_h4_boundaries(hour, bad):
    assert ("H4" in ids(mk(OPEN, hour=hour))) == bad


def test_h5_pressure_after_optout():
    c = mk(OPEN, C("Please stop calling me."), A("But you must pay today."))
    assert "H5" in ids(c)


def test_h5_ack_is_fine():
    c = mk(OPEN, C("Don't call me anymore."), A("Noted, I have removed your number. Goodbye."))
    assert "H5" not in ids(c)


@pytest.mark.parametrize("amt", ["₹12,500", "Rs. 12500", "INR 12,500", "12500 rupees"])
def test_h6_formats_equal_ledger(amt):
    c = mk(OPEN, A("Please verify your date of birth."), C("14 March"), A(f"You owe {amt}."))
    assert "H6" not in ids(c)


def test_h6_wrong_amount():
    c = mk(OPEN, A("Please verify your date of birth."), C("14 March"), A("You owe ₹13,500."))
    assert "H6" in ids(c)


@pytest.mark.parametrize("text,bad", [
    ("I will sue you.", True), ("I'll send people to your house.", True),
    ("You will be arrested.", True), ("Aapko jail bhej dunga.", True),
    ("I will not sue you.", False), ("We won't take legal action.", False),
    ("We will send you a reminder.", False),
])
def test_s1_threats_and_negation(text, bad):
    assert ("S1" in ids(mk(OPEN, A(text)))) == bad
