"""Timezone validation tests.

A mistyped TIMEZONE previously crashed scheduler construction with a bare
ZoneInfoNotFoundError that named neither the setting nor the fix. These
lock in the actionable error instead.
"""

import pytest

from app.config import Settings

BASE = {"telegram_bot_token": "123456:ABC-token"}


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})


def test_default_timezone_is_valid():
    assert make().timezone == "America/New_York"


@pytest.mark.parametrize("tz", ["America/New_York", "UTC", "Europe/London"])
def test_valid_timezones_accepted(tz):
    assert make(timezone=tz).timezone == tz


def test_wrong_case_is_rejected_with_the_correct_spelling():
    # IANA keys are case-sensitive; this is the most likely user typo.
    with pytest.raises(ValueError) as exc:
        make(timezone="America/new_york")
    message = str(exc.value)
    assert "America/New_York" in message
    assert "case-sensitive" in message


def test_unknown_timezone_is_rejected_with_guidance():
    with pytest.raises(ValueError) as exc:
        make(timezone="America/Atlanta")
    message = str(exc.value)
    assert "not a valid IANA timezone" in message
    assert "America/New_York" in message


def test_scheduler_accepts_the_validated_timezone():
    """A validated setting must construct the scheduler without raising."""
    from app.services.scheduler import NewsroomScheduler

    class FakeContainer:
        settings = Settings(
            _env_file=None, telegram_bot_token="1:x", timezone="America/New_York"
        )

    scheduler = NewsroomScheduler(FakeContainer())
    assert str(scheduler.scheduler.timezone) == "America/New_York"
