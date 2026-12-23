import json
import tomllib
from pathlib import Path

import pytest

from wakegate.security.audit import AuditLog

ROOT = Path(__file__).parent.parent


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def raw():
    return tomllib.loads((ROOT / "config.example.toml").read_text("utf-8"))


@pytest.fixture
def audit(tmp_path):
    with AuditLog(tmp_path / "logs" / "audit.jsonl") as log:
        yield log


@pytest.fixture
def audit_entries(tmp_path, audit):
    def read():
        text = (tmp_path / "logs" / "audit.jsonl").read_text("utf-8")
        return [json.loads(line) for line in text.splitlines()]

    return read
