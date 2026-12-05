"""Local dashboard server (stdlib only). Every number and verdict shown comes from the real pipeline.

    python -m voiceaudit.serve [--host 127.0.0.1] [--port 8000]
"""
from __future__ import annotations
import argparse
import json
import math
import pathlib
import re
import urllib.parse
import yaml
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .assurance import FAULTS, run_assured
from .config import DEFAULT_PATH
from .evaluate import assurance_demo, run
from .models import Call, Turn
from .oracle import oracle
from .pipeline import audit_call, normalise

UI = pathlib.Path(__file__).with_name("ui") / "index.html"
MUTATION = pathlib.Path(__file__).resolve().parents[2] / "mutation_result.json"
MAX_BODY, MAX_TURNS, MAX_TEXT = 200_000, 200, 2000


class State:
    def __init__(self, n=2000):
        self.report, self.calls, self.verdicts, self.pol = run(n)
        self.by_id = {c.call_id: (c, v) for c, v in zip(self.calls, self.verdicts)}
        doc = yaml.safe_load(DEFAULT_PATH.read_text(encoding="utf-8"))
        self.policies = [{"id": p["id"], "name": p.get("name", p["id"]), "severity": p["severity"],
                         "params": p.get("params") or {}} for p in doc["policies"]]
        self.mutation = json.loads(MUTATION.read_text()) if MUTATION.exists() else None
        self.drill = assurance_demo(self.pol, 4000)

    def summary(self):
        r = dict(self.report)
        r.update(policies=self.policies, mutation=self.mutation, listed=min(400, len(self.calls)), drill=self.drill,
                 faults=[{"id": k, "policy": v[0], "label": v[2]} for k, v in FAULTS.items()])
        return r

    def call_list(self):
        return [{"id": c.call_id, "status": v.status, "policies": sorted({x.policy_id for x in v.violations}),
                 "n": len(c.turns)} for c, v in list(zip(self.calls, self.verdicts))[:400]]

    def detail(self, cid):
        if cid not in self.by_id:
            return None
        c, v = self.by_id[cid]
        return render(c, v, truth=sorted(c.labels))


def render(call, verdict, truth=None):
    out = {"id": call.call_id, "status": verdict.status, "error": verdict.error, "hour": call.start_hour_local,
           "ledger": call.ledger_amount, "truth": truth, "turns": [], "violations": [], "oracle_agrees": None}
    if verdict.status == "UNVERIFIED":
        return out
    n = normalise(call)
    out["turns"] = [{"i": i, "t": t.t, "speaker": t.speaker, "text": t.text} for i, t in enumerate(n.turns)]
    out["violations"] = [{"policy": x.policy_id, "turn": x.turn_idx, "severity": x.severity, "evidence": x.evidence}
                         for x in verdict.violations]
    got = sorted((x.policy_id, x.turn_idx) for x in verdict.violations)
    out["oracle_agrees"] = got == oracle(n, STATE.pol)
    return out


def parse_assurance(query: str) -> dict:
    q = {k: v[-1] for k, v in urllib.parse.parse_qs(query).items()}

    def num(name, lo, hi, default):
        raw = q.get(name)
        if raw in (None, ""):
            return default
        try:
            val = int(raw)
        except ValueError:
            raise ValueError(f"`{name}` must be a whole number")
        if not lo <= val <= hi:
            raise ValueError(f"`{name}` must be between {lo} and {hi}")
        return val

    n = num("n", 500, 20000, 6000)
    fault = q.get("fault") or None
    if fault is not None and fault not in FAULTS:
        raise ValueError("unknown fault")
    at = num("at", 0, n, n // 3) if fault else None
    until = num("until", 0, n, 0) or None
    if fault and until is not None and until <= at:
        raise ValueError("`until` must be after `at`")
    return dict(n=n, fault=fault, fault_at=at, fault_until=until, sweep_every=num("every", 50, 2000, 250))


def parse_call(body: dict) -> Call:
    turns = body.get("turns")
    if not isinstance(turns, list) or len(turns) > MAX_TURNS:
        raise ValueError(f"`turns` must be a list of at most {MAX_TURNS}")
    hour, ledger = body.get("hour"), body.get("ledger")
    if isinstance(hour, bool) or not isinstance(hour, (int, float)) or not math.isfinite(hour) or not 0 <= hour <= 24:
        raise ValueError("`hour` must be a number between 0 and 24")
    if isinstance(ledger, bool) or not isinstance(ledger, int) or not 0 <= ledger <= 10**9:
        raise ValueError("`ledger` must be a whole number between 0 and 1,000,000,000")
    parsed = []
    for k, t in enumerate(turns):
        if not isinstance(t, dict) or not isinstance(t.get("speaker"), str) or not isinstance(t.get("text"), str):
            raise ValueError(f"turn {k} needs string `speaker` and `text`")
        parsed.append(Turn(float(k), t["speaker"], t["text"][:MAX_TEXT]))
    return Call("playground", float(hour), ledger, tuple(parsed))


STATE = None


class Handler(BaseHTTPRequestHandler):
    server_version = "VoiceAudit"

    def log_message(self, *a):
        pass

    def send(self, code, payload, ctype="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(200, UI.read_bytes(), "text/html")
        if path == "/api/summary":
            return self.send(200, STATE.summary())
        if path == "/api/calls":
            return self.send(200, STATE.call_list())
        if path == "/api/assurance":
            try:
                args = parse_assurance(self.path.partition("?")[2])
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, run_assured(STATE.pol, **args).asdict())
        m = re.fullmatch(r"/api/call/([\w-]+)", path)
        if m:
            d = STATE.detail(m.group(1))
            return self.send(200, d) if d else self.send(404, {"error": "unknown call"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/audit":
            return self.send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n > MAX_BODY:
                return self.send(413, {"error": "body too large"})
            call = parse_call(json.loads(self.rfile.read(n) or b"{}"))
        except (ValueError, json.JSONDecodeError) as e:
            return self.send(400, {"error": str(e)})
        self.send(200, render(call, audit_call(call, STATE.pol)))


def main():
    global STATE
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    STATE = State()
    print(f"Auditing complete. Dashboard: http://{a.host}:{a.port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
