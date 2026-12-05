from __future__ import annotations
import hashlib
from dataclasses import dataclass
from pathlib import Path
import yaml

DEFAULT_PATH = Path(__file__).with_name("policies.yaml")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PolicyEntry:
    id: str
    severity: str
    params: dict
    name: str = ""


@dataclass(frozen=True)
class Policies:
    version: str
    fingerprint: str
    entries: tuple


def load_policies(source=None) -> Policies:
    """`source` is a path or raw YAML text. Validates against the monitor registry."""
    from .monitors import REGISTRY
    if source is None:
        source = DEFAULT_PATH
    text = Path(source).read_text(encoding="utf-8") if isinstance(source, Path) or (
        isinstance(source, str) and "\n" not in source and Path(source).exists()) else str(source)
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or "policies" not in doc or "version" not in doc:
        raise ConfigError("config needs `version` and `policies`")
    seen, entries = set(), []
    for p in doc["policies"]:
        pid = p.get("id")
        if pid not in REGISTRY:
            raise ConfigError(f"unknown policy id {pid!r}")
        if pid in seen:
            raise ConfigError(f"duplicate policy id {pid!r}")
        seen.add(pid)
        if not p.get("severity"):
            raise ConfigError(f"policy {pid} missing severity")
        if p.get("enabled", True):
            entries.append(PolicyEntry(pid, p["severity"], dict(p.get("params") or {}), str(p.get("name", pid))))
    return Policies(str(doc["version"]), hashlib.sha256(text.encode()).hexdigest()[:12], tuple(entries))
