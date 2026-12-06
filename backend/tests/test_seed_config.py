"""Seed script refuses a missing, weak or published demo password (no DB needed)."""

import pytest

from app.scripts.seed_demo import DemoSeedConfigError, require_demo_password


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "is not set"),
        ("", "is not set"),
        ("   ", "is not set"),
        ("PlaceMeDemo!2026", "published placeholder"),
        ("CHANGE_ME_local_demo_password", "published placeholder"),
        ("Short1a", "at least 12"),
        ("alllowercase123456", "too weak"),
    ],
)
def test_demo_password_is_required_and_not_a_placeholder(
    monkeypatch: pytest.MonkeyPatch, value: str | None, message: str
) -> None:
    if value is None:
        monkeypatch.delenv("DEMO_SEED_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("DEMO_SEED_PASSWORD", value)
    with pytest.raises(DemoSeedConfigError, match=message) as caught:
        require_demo_password()
    if value and value.strip():
        assert value not in str(caught.value)  # never echoes the configured value


def test_strong_demo_password_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_SEED_PASSWORD", "Local-Demo-Pass-42x")
    assert require_demo_password() == "Local-Demo-Pass-42x"


def test_seed_source_has_no_hardcoded_password() -> None:
    from pathlib import Path

    import app.scripts.seed_demo as seed

    assert "PlaceMeDemo" not in Path(seed.__file__).read_text()
