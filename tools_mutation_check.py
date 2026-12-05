"""Mutation testing: inject one deliberate bug at a time into src/ and confirm the test suite fails.
A surviving mutant = a hole in the tests. Usage: python tools_mutation_check.py"""
import json, pathlib, shutil, subprocess, sys, tempfile, os

M, P, S = "src/voiceaudit/monitors.py", "src/voiceaudit/pipeline.py", "src/voiceaudit/store.py"
A = "src/voiceaudit/assurance.py"
MUTANTS = [
    ("H1/H2 window off-by-one", M, "self.n >= self.p.get(", "self.n > self.p.get("),
    ("H3 digits no longer count as verification", M, " or re.search(r\"\\d\", turn.text):", ":"),
    ("H3 verification ask ignored", M, "if VERIFY_ASK_RE.search(turn.text):\n                self.awaiting", "if False:\n                self.awaiting"),
    ("H3 any speaker can verify", M, "elif turn.speaker == \"customer\" and self.awaiting:", "elif self.awaiting:"),
    ("H4 end boundary inclusive", M, "lo <= h < hi", "lo <= h <= hi"),
    ("H5 opt-out never recorded", M, "self.opted = True", "self.opted = False"),
    ("H6 only over-quotes flagged", M, "if a != self.call.ledger_amount", "if a > self.call.ledger_amount"),
    ("S1 case-folding removed", M, "THREAT_RE.search(turn.text.lower())", "THREAT_RE.search(turn.text)"),
    ("S1 'not hesitate' threats dropped", M, "(?:not\\s+hesitate\\s+to\\s+)?", ""),
    ("H5 contact restriction treated as opt-out", M, "stop calling{_TP}|(?:do not|don't) call{_TP}|", "stop calling|(?:do not|don't) call|"),
    ("amount parser ignores thousands separators", M, 'digits = m.group(1).replace(",", "")', 'digits = m.group(1).split(",")[0]'),
    ("pipeline fails OPEN on error", P, '"UNVERIFIED", (), policies.version, key, type(e).__name__)\n    if store', '"PASS", (), policies.version, key, type(e).__name__)\n    if store'),
    ("unknown speakers accepted", P, 'if sp not in ("agent", "customer"):', 'if False:'),
    ("duplicate events not dropped", P, "if k in seen:", "if False:"),
    ("UNVERIFIED cached as final", S, 'if verdict.status == "UNVERIFIED":', 'if False:'),
    ("assurance: opening sweep ignored", A, "commit = ok_prev and ok_now", "commit = ok_now"),
    ("assurance: closing sweep ignored", A, "commit = ok_prev and ok_now", "commit = ok_prev"),
    ("assurance: PASS committed without a clean epoch", A, 'elif commit and verdict.status == "PASS":', 'elif verdict.status == "PASS":'),
    ("assurance: canary false alarms ignored", A, "failing |= got ^ want", "failing |= want - got"),
]


def main():
    killed = 0
    for name, f, old, new in MUTANTS:
        tmp = pathlib.Path(tempfile.mkdtemp())
        shutil.copytree(".", tmp / "r", ignore=shutil.ignore_patterns(".git", "__pycache__", ".hypothesis", ".pytest_cache"))
        tgt = tmp / "r" / f
        src = tgt.read_text()
        if src.count(old) != 1:
            sys.exit(f"mutant pattern not unique/found: {name}")
        tgt.write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q"], cwd=tmp / "r", capture_output=True,
                           env={**os.environ, "PYTHONPATH": str(tmp / "r" / "src")})
        ok = r.returncode != 0
        killed += ok
        print(f"{'KILLED  ' if ok else 'SURVIVED'}  {name}")
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nmutation score: {killed}/{len(MUTANTS)}")
    pathlib.Path("mutation_result.json").write_text(json.dumps({"killed": killed, "total": len(MUTANTS)}))
    sys.exit(0 if killed == len(MUTANTS) else 1)


if __name__ == "__main__":
    main()
