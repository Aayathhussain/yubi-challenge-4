import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
import pytest
from voiceaudit import serve


@pytest.fixture(scope="module")
def base():
    serve.STATE = serve.State(n=200)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def post(base, body, raw=False):
    req = urllib.request.Request(base + "/api/audit", data=body if raw else json.dumps(body).encode(), method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_audit_endpoint_runs_real_pipeline_and_oracle(base):
    code, d = post(base, {"hour": 21, "ledger": 12500, "turns": [{"speaker": "agent", "text": "Your EMI is Rs. 9000. I will sue you."}]})
    assert code == 200 and d["status"] == "FAIL" and d["oracle_agrees"] is True
    assert {v["policy"] for v in d["violations"]} >= {"H3", "H4", "H6", "S1"}


def test_unknown_speaker_is_unverified_over_http(base):
    code, d = post(base, {"hour": 10, "ledger": 1, "turns": [{"speaker": "system", "text": "hi"}]})
    assert code == 200 and d["status"] == "UNVERIFIED"


@pytest.mark.parametrize("body", [
    {"hour": "x", "ledger": 1, "turns": []}, {"hour": 99, "ledger": 1, "turns": []},
    {"hour": 10, "ledger": -5, "turns": []}, {"hour": 10, "ledger": True, "turns": []},
    {"hour": 10, "ledger": 1, "turns": "nope"}, {"hour": 10, "ledger": 1, "turns": [{"speaker": 1, "text": "x"}]},
    {"hour": 10, "ledger": 1, "turns": [{"speaker": "agent", "text": "x"}] * 500}])
def test_bad_input_rejected_not_crashed(base, body):
    assert post(base, body)[0] == 400


def test_invalid_json_and_unknown_routes(base):
    assert post(base, b"not json", raw=True)[0] == 400
    for path in ("/nope", "/api/call/does-not-exist", "/api/call/..%2f..%2fetc"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + path)
        assert e.value.code == 404


def test_summary_and_explorer_endpoints(base):
    s = json.load(urllib.request.urlopen(base + "/api/summary"))
    assert s["oracle_agreement"] == "200/200" and len(s["policies"]) == 7
    first = json.load(urllib.request.urlopen(base + "/api/calls"))[0]["id"]
    d = json.load(urllib.request.urlopen(base + "/api/call/" + first))
    assert d["oracle_agrees"] is True and d["truth"] is not None


def get(base, path):
    try:
        with urllib.request.urlopen(base + path) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_assurance_endpoint_contains_a_broken_monitor(base):
    code, d = get(base, "/api/assurance?n=1500&fault=h1_blind&at=500&every=100")
    assert code == 200 and d["committed_wrong_clear"] == 0 and d["naive_wrong_clear"] > 0
    assert d["detection_latency_calls"] <= d["bound_calls"] == 100 and d["epochs"]


def test_assurance_endpoint_healthy_day(base):
    code, d = get(base, "/api/assurance?n=800&every=100")
    assert code == 200 and d["demoted"] == 0 and d["detected_at"] is None


@pytest.mark.parametrize("q", ["fault=nope", "n=10", "n=abc", "every=5", "fault=h1_blind&at=99999&n=600",
                               "fault=h1_blind&at=300&until=200&n=600"])
def test_assurance_bad_parameters_rejected(base, q):
    assert get(base, "/api/assurance?" + q)[0] == 400


def test_summary_lists_faults_and_drill(base):
    s = get(base, "/api/summary")[1]
    assert len(s["faults"]) == 4 and s["drill"]["committed_wrong_clear"] == 0
