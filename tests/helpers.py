from voiceaudit.models import Call, Turn
from voiceaudit.config import load_policies
from voiceaudit.pipeline import audit_call

POL = load_policies()


def mk(*turns, hour=10.0, ledger=12500, cid="c"):
    return Call(cid, hour, ledger, tuple(Turn(float(i), s, t) for i, (s, t) in enumerate(turns)))


def ids(call, pol=POL):
    return {v.policy_id for v in audit_call(call, pol).violations}


A = lambda t: ("agent", t)
C = lambda t: ("customer", t)
OPEN = A("Hello, I am an AI assistant. This call is recorded.")
