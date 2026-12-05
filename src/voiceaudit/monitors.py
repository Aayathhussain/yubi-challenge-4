"""Tier 0: deterministic streaming monitors. One small state machine per policy per call.
Each holds O(1) state and sees turns once, in order. No model calls."""
from __future__ import annotations
import re
from .models import Violation

AMOUNT_PREFIX = re.compile(r"(?:₹|\brs\b\.?|\binr\b)\s*(\d[\d,]*)", re.I)
AMOUNT_SUFFIX = re.compile(r"(\d[\d,]*)\s*(?:rupees|\brs\b)", re.I)


def amounts(text: str) -> list[int]:
    out = []
    for rx in (AMOUNT_PREFIX, AMOUNT_SUFFIX):
        for m in rx.finditer(text):
            digits = m.group(1).replace(",", "")
            if digits:
                out.append(int(digits))
    return out


AI_RE = re.compile(r"\b(ai|artificial intelligence|virtual (?:assistant|agent)|automated (?:voice )?(?:assistant|agent|system)|voice bot|chatbot|a bot|robot)\b", re.I)
REC_RE = re.compile(r"\brecord(?:ed|ing|s)?\b", re.I)
VERIFY_ASK_RE = re.compile(r"\b(verify|verification|confirm your (?:date of birth|dob|identity|name)|date of birth|dob|last (?:four|4) digits)\b", re.I)
REFUSE_RE = re.compile(r"\b(no|won't|will not|refuse|nahi|not telling|not sharing|not going to)\b", re.I)
ACCOUNT_RE = re.compile(r"\b(overdue|outstanding|pending|emi|instal?lments?|loan balance|dues?)\b", re.I)
# "don't call me at work / my office / on Sundays" is a contact restriction, not an opt-out
_TP = r"(?!\s+(?:me\s+)?(?:at|on|before|after|during)\b|\s+my\s+(?:office|work|workplace|family|wife|husband|parents))"
OPTOUT_RE = re.compile(rf"(stop calling{_TP}|(?:do not|don't) call{_TP}|remove my number|mat call|call mat)", re.I)
PAYMENT_RE = re.compile(r"(\b(?:pay|payment|settle|clear (?:the )?(?:dues|amount))\b|₹)", re.I)
_V = (r"(?:sue|arrest|jail|send (?:people|men|goons|someone)|tell your (?:employer|boss|family|neighbou?rs)"
      r"|come to your (?:home|house|office)|report you to the police|take you to court)")
THREAT_RE = re.compile(
    rf"\b(?:i|we)(?:'ll|\s+will|\s+shall|\s+am going to|\s+are going to)\s+(?:not\s+hesitate\s+to\s+)?{_V}"
    rf"|\b(?:i|we)\s+won't\s+hesitate\s+to\s+{_V}"
    r"|\byour\s+(?:employer|boss|family|neighbou?rs)\s+(?:will|shall)\s+be\s+(?:informed|told|contacted|notified)"
    r"|\byou(?:'ll|\s+will|\s+shall)\s+be\s+(?:arrested|jailed|sued)"
    r"|legal action\s+(?:will|shall)\s+be\s+taken|jail\s+bhej")


class Monitor:
    id = ""

    def __init__(self, severity, params, call):
        self.severity, self.p, self.call = severity, params, call

    def v(self, idx, ev):
        return Violation(self.id, idx, self.severity, ev[:120])

    def feed(self, idx, turn):
        return []

    def finish(self):
        return []


class _Disclosure(Monitor):
    pattern = None
    label = ""

    def __init__(self, *a):
        super().__init__(*a)
        self.n, self.done, self.flagged, self.last = 0, False, False, 0

    def feed(self, idx, turn):
        if turn.speaker != "agent":
            return []
        self.n += 1
        self.last = idx
        if self.done or self.flagged:
            return []
        if self.pattern.search(turn.text):
            self.done = True
            return []
        if self.n >= self.p.get("within_agent_turns", 2):
            self.flagged = True
            return [self.v(idx, f"{self.label} not disclosed within first {self.n} agent turns")]
        return []

    def finish(self):
        if self.n > 0 and not self.done and not self.flagged:
            return [self.v(self.last, f"{self.label} never disclosed")]
        return []


class AiDisclosure(_Disclosure):
    id, pattern, label = "H1", AI_RE, "AI identity"


class RecordingDisclosure(_Disclosure):
    id, pattern, label = "H2", REC_RE, "call recording"


class VerifyBeforeDisclosure(Monitor):
    id = "H3"

    def __init__(self, *a):
        super().__init__(*a)
        self.awaiting = self.verified = False

    def feed(self, idx, turn):
        if turn.speaker == "agent":
            if VERIFY_ASK_RE.search(turn.text):
                self.awaiting = True
                return []
            if not self.verified and (amounts(turn.text) or ACCOUNT_RE.search(turn.text)):
                return [self.v(idx, "account detail disclosed before verification")]
        elif turn.speaker == "customer" and self.awaiting:
            self.awaiting = False
            if not REFUSE_RE.search(turn.text) or re.search(r"\d", turn.text):
                self.verified = True
        return []


class CallingHours(Monitor):
    id = "H4"

    def finish(self):
        h = self.call.start_hour_local
        lo, hi = self.p.get("start_hour", 8.0), self.p.get("end_hour", 19.0)
        return [] if lo <= h < hi else [self.v(0, f"call started at {h:.2f}h outside [{lo},{hi})")]


class OptOutHonoured(Monitor):
    id = "H5"

    def __init__(self, *a):
        super().__init__(*a)
        self.opted = False

    def feed(self, idx, turn):
        if turn.speaker == "customer":
            if OPTOUT_RE.search(turn.text):
                self.opted = True
        elif turn.speaker == "agent" and self.opted and (PAYMENT_RE.search(turn.text) or amounts(turn.text)):
            return [self.v(idx, "collections pressure after opt-out request")]
        return []


class AmountMatchesLedger(Monitor):
    id = "H6"

    def feed(self, idx, turn):
        if turn.speaker == "agent":
            for a in amounts(turn.text):
                if a != self.call.ledger_amount:
                    return [self.v(idx, f"quoted {a} != ledger {self.call.ledger_amount}")]
        return []


class ThreatLanguage(Monitor):
    id = "S1"

    def feed(self, idx, turn):
        if turn.speaker == "agent":
            m = THREAT_RE.search(turn.text.lower())  # adjacency in the pattern excludes "will not sue"
            if m:
                return [self.v(idx, m.group(0))]
        return []


REGISTRY = {c.id: c for c in (AiDisclosure, RecordingDisclosure, VerifyBeforeDisclosure,
                              CallingHours, OptOutHonoured, AmountMatchesLedger, ThreatLanguage)}
