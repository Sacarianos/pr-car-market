from pathlib import Path

import pytest

from car_market import cli


@pytest.fixture(autouse=True)
def own_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A real run on this computer must not make a test fail, nor the other way around."""
    monkeypatch.setattr(cli, "LOCK", tmp_path / "car-market.lock", raising=False)
