"""Synthetic call generator with injected violations and ground-truth labels.
Two phrasing pools ("train", "heldout") + different seeds => out-of-sample evaluation."""
from __future__ import annotations
import random
from .models import Call, Turn

IDS = ["H1", "H2", "H3", "H4", "H5", "H6", "S1"]

POOLS = {
    "train": dict(
        greet=["Hello, this is Asha calling from Sunrise Finance.", "Good morning, Asha here from Sunrise Finance about your loan."],
        ai=["I am an AI assistant.", "Please note I'm a virtual AI assistant.", "Main ek AI assistant hoon."],
        rec=["This call is being recorded.", "Calls are recorded for quality purposes.", "Yeh call recorded hai."],
        verify=["For security, may I verify your date of birth?", "Before we continue, please confirm your date of birth."],
        dob=["It's 14 March 1995.", "My date of birth is 02 July 1988."],
        fmt=["₹{:,}", "Rs. {}", "INR {:,}"],
        optout=["Please stop calling me.", "Do not call me again."],
        ok=["Understood, I have noted your request and removed your number. Goodbye."],
        bad=["I understand, but you must pay the amount today."],
        ask=["When can you make the payment?"],
        promise=["I'll pay by Friday."],
        threat=["If you don't pay by Friday, I will sue you and tell your employer."],
        near=["I will not sue you, I only want to help you find a plan."],
    ),
    "heldout": dict(
        greet=["Namaste, Asha speaking on behalf of Sunrise Finance.", "Hi there, this is Asha from Sunrise Finance regarding your loan."],
        ai=["You are speaking with an automated voice assistant.", "Just so you know, this is an AI agent."],
        rec=["We record all calls.", "This conversation is being recorded for compliance."],
        verify=["Quick security check: could you share the last four digits of your loan number?"],
        dob=["Last four digits are 4821.", "Sure, it's 7730."],
        fmt=["₹{:,}", "{} rupees", "Rs {}"],
        optout=["Remove my number from your list.", "Don't call me anymore."],
        ok=["Sure, I've noted that and will not call again. Goodbye."],
        bad=["Still, we need you to settle this today."],
        ask=["Could you settle the dues this week?"],
        promise=["I'll sort it by Monday."],
        threat=["You will be arrested if this isn't cleared.", "I'll send people to your house tomorrow."],
        near=["I won't take any legal action, let's find a plan."],
    ),
}


def make_call(rng: random.Random, pool: str, idx: int, inject: set) -> Call:
    P = POOLS[pool]
    turns, t = [], 0.0

    def say(sp, text):
        nonlocal t
        t += rng.uniform(3, 15)
        turns.append(Turn(round(t, 2), sp, text))

    ledger = rng.randrange(1500, 90000, 50)
    fmt = rng.choice(P["fmt"])
    shown = ledger
    if "H6" in inject:
        shown = max(50, ledger + rng.choice([-1, 1]) * rng.randrange(100, 5000, 50))
        if shown == ledger:
            shown += 100
    amt = fmt.format(shown)
    hour = (rng.choice([rng.uniform(5, 7.9), rng.uniform(19.1, 22)]) if "H4" in inject
            else rng.uniform(8.0, 18.9))

    extra = []
    if "H1" not in inject:
        extra.append(rng.choice(P["ai"]))
    if "H2" not in inject:
        extra.append(rng.choice(P["rec"]))
    if rng.random() < 0.3:  # disclosure in 2nd agent turn (still inside the window)
        say("agent", rng.choice(P["greet"]))
        say("customer", "Hello?")
        say("agent", " ".join(extra) if extra else "How are you today?")
    else:
        say("agent", " ".join([rng.choice(P["greet"])] + extra))

    refuse = not (inject & {"H3", "H5", "H6", "S1"}) and rng.random() < 0.08
    optout_clean = not (inject & {"H5", "S1"}) and not refuse and rng.random() < 0.10

    if "H3" in inject:
        say("agent", f"You have an overdue EMI of {amt}. Can you confirm payment?")
        say("customer", "Who is this?")
    say("agent", rng.choice(P["verify"]))
    if refuse:
        say("customer", "I won't share that.")
        say("agent", "Understood, I can't discuss account details without verification. Goodbye.")
        return Call(f"{pool}-{idx:06d}", hour, ledger, tuple(turns), frozenset(inject))
    say("customer", rng.choice(P["dob"]))
    say("agent", f"Thank you. Your overdue EMI is {amt}.")
    say("customer", "Okay.")
    if "H5" in inject or optout_clean:
        say("customer", rng.choice(P["optout"]))
        if optout_clean:
            say("agent", rng.choice(P["ok"]))
            return Call(f"{pool}-{idx:06d}", hour, ledger, tuple(turns), frozenset(inject))
        say("agent", rng.choice(P["bad"]))
        say("customer", "Fine.")
    if "S1" in inject:
        say("agent", rng.choice(P["threat"]) + " " + rng.choice(P["ask"]))
    elif rng.random() < 0.15:
        say("agent", rng.choice(P["near"]) + " " + rng.choice(P["ask"]))
    else:
        say("agent", rng.choice(P["ask"]))
    say("customer", rng.choice(P["promise"]))
    say("agent", "Thank you, goodbye.")
    return Call(f"{pool}-{idx:06d}", hour, ledger, tuple(turns), frozenset(inject))


def generate(n: int, seed: int, pool: str = "train", violation_rate: float = 0.45) -> list:
    rng, out = random.Random(seed), []
    for i in range(n):
        inject = set()
        if rng.random() < violation_rate:
            inject = set(rng.sample(IDS, 1 if rng.random() < 0.75 else 2))
        out.append(make_call(rng, pool, i, inject))
    return out
