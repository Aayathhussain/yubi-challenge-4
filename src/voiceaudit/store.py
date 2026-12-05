from __future__ import annotations


class AuditStore:
    """Append-only, keyed by content hash + policy fingerprint => idempotent.
    UNVERIFIED verdicts go to a retry queue and are never served from cache."""

    def __init__(self):
        self._final: dict[str, object] = {}
        self.log: list = []
        self.retry_queue: list = []

    def get(self, key):
        return self._final.get(key)

    def record(self, verdict) -> bool:
        if verdict.status == "UNVERIFIED":
            self.retry_queue.append(verdict)
            return False
        if verdict.key in self._final:
            return False
        self._final[verdict.key] = verdict
        self.log.append(verdict)
        return True
