from datetime import UTC, datetime, time

import pytest
from django.utils import timezone

from call_calendar.models import Booking


@pytest.fixture
def calendar(settings, monkeypatch):
    settings.CALENDAR_TIME_ZONE = "Asia/Almaty"
    settings.CALL_TYPES = {
        "short": {"name": "Короткий звонок", "duration_minutes": 30},
        "hour": {"name": "Часовой звонок", "duration_minutes": 60},
    }
    settings.CALL_SCHEDULE = {
        0: [(time(9, 5), time(10, 5)), (time(10, 15), time(11, 15))],
        1: [(time(9), time(11, 30))],
        5: [(time(9), time(10))],
        6: [(time(9), time(10))],
    }
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )


@pytest.mark.django_db
def test_available_starts_follow_the_booking_period_schedule_and_duration(
    client, calendar
):
    short = client.get("/api/availability", {"callTypeId": "short"})
    hour = client.get("/api/availability", {"callTypeId": "hour"})

    assert short.status_code == hour.status_code == 200
    short_days = short.json()["days"]
    assert [day["date"] for day in short_days] == [
        "2026-06-01",
        "2026-06-02",
        "2026-06-06",
        "2026-06-07",
        "2026-06-08",
        "2026-06-09",
        "2026-06-13",
        "2026-06-14",
    ]
    assert short_days[0]["startTimes"] == [
        "2026-06-01T04:25:00Z",
        "2026-06-01T04:35:00Z",
        "2026-06-01T05:15:00Z",
        "2026-06-01T05:25:00Z",
        "2026-06-01T05:35:00Z",
        "2026-06-01T05:45:00Z",
    ]
    assert hour.json()["days"][0] == {
        "date": "2026-06-01",
        "startTimes": ["2026-06-01T05:15:00Z"],
    }


@pytest.mark.django_db
def test_other_call_types_block_overlapping_time_but_leave_adjacent_starts(
    client, calendar
):
    Booking.objects.create(
        call_type_id="hour",
        starts_at=datetime(2026, 6, 2, 4, 40, tzinfo=UTC),
        ends_at=datetime(2026, 6, 2, 5, 40, tzinfo=UTC),
    )

    response = client.get("/api/availability", {"callTypeId": "short"})

    assert response.status_code == 200
    assert response.json()["days"][1] == {
        "date": "2026-06-02",
        "startTimes": [
            "2026-06-02T04:00:00Z",
            "2026-06-02T04:10:00Z",
            "2026-06-02T05:40:00Z",
            "2026-06-02T05:50:00Z",
            "2026-06-02T06:00:00Z",
        ],
    }


@pytest.mark.django_db
def test_booking_period_starts_on_the_calendar_date_when_utc_is_still_yesterday(
    client, calendar, monkeypatch
):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 5, 31, 20, tzinfo=UTC))

    response = client.get("/api/availability", {"callTypeId": "short"})

    assert response.status_code == 200
    days = response.json()["days"]
    assert days[0]["date"] == "2026-06-01"
    assert days[0]["startTimes"][0] == "2026-06-01T04:05:00Z"
    assert days[-1]["date"] == "2026-06-14"


@pytest.mark.django_db
def test_fully_booked_period_returns_a_successful_empty_result(
    client, calendar, settings
):
    settings.CALL_SCHEDULE = {0: [(time(9), time(10))]}
    for day in (1, 8):
        Booking.objects.create(
            call_type_id="hour",
            starts_at=datetime(2026, 6, day, 4, tzinfo=UTC),
            ends_at=datetime(2026, 6, day, 5, tzinfo=UTC),
        )

    response = client.get("/api/availability", {"callTypeId": "short"})

    assert response.status_code == 200
    assert response.json() == {"days": []}


@pytest.mark.django_db
def test_unknown_call_type_has_no_availability(client, calendar):
    response = client.get("/api/availability", {"callTypeId": "unknown"})

    assert response.status_code == 404
    assert response.json() == {"message": "Неизвестный тип звонка."}


@pytest.mark.django_db
def test_guest_can_request_availability_for_a_configured_type_id_with_a_slash(
    client, calendar, settings
):
    settings.CALL_TYPES = {
        "custom/short": {"name": "Короткий звонок", "duration_minutes": 30},
    }
    call_types = client.get("/api/call-types").json()["callTypes"]
    call_type_id = call_types[0]["id"]

    response = client.get("/api/availability", {"callTypeId": call_type_id})

    assert response.status_code == 200
    assert response.json()["days"][0]["startTimes"][0] == "2026-06-01T04:25:00Z"
