import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from call_calendar.models import Booking


@pytest.fixture
def owner_calendar(settings, monkeypatch):
    settings.CALENDAR_TIME_ZONE = "Asia/Almaty"
    settings.CALL_TYPES = {
        "short": {
            "name": "Короткий звонок",
            "description": "Короткая встреча",
            "duration_minutes": 40,
        },
        "hour": {
            "name": "Часовой звонок",
            "description": "Длительная встреча",
            "duration_minutes": 60,
        },
    }
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 6, 1, 5, tzinfo=UTC))


def save_booking(call_type_id, start, end, *, name="Анна", email="anna@example.com"):
    Booking.objects.create(
        call_type_id=call_type_id,
        starts_at=datetime.fromisoformat(start),
        ends_at=datetime.fromisoformat(end),
        guest_name=name,
        guest_email=email,
    )


@pytest.mark.django_db
def test_owner_sees_upcoming_bookings_in_start_order(client, owner_calendar):
    save_booking("short", "2026-06-22T05:00:00Z", "2026-06-22T05:30:00Z")
    save_booking(
        "hour",
        "2026-06-01T05:30:00Z",
        "2026-06-01T06:30:00Z",
        name="Михаил",
        email="mikhail@example.com",
    )
    save_booking("short", "2026-06-01T05:00:00Z", "2026-06-01T05:30:00Z")

    response = client.get("/api/bookings/upcoming")

    assert response.status_code == 200
    assert response.json() == {
        "timeZone": "Asia/Almaty",
        "bookings": [
            {
                "startsAt": "2026-06-01T05:00:00Z",
                "endsAt": "2026-06-01T05:30:00Z",
                "callType": {"id": "short", "name": "Короткий звонок"},
                "guestName": "Анна",
                "guestEmail": "anna@example.com",
            },
            {
                "startsAt": "2026-06-01T05:30:00Z",
                "endsAt": "2026-06-01T06:30:00Z",
                "callType": {"id": "hour", "name": "Часовой звонок"},
                "guestName": "Михаил",
                "guestEmail": "mikhail@example.com",
            },
            {
                "startsAt": "2026-06-22T05:00:00Z",
                "endsAt": "2026-06-22T05:30:00Z",
                "callType": {"id": "short", "name": "Короткий звонок"},
                "guestName": "Анна",
                "guestEmail": "anna@example.com",
            },
        ],
    }


@pytest.mark.django_db
def test_owner_sees_legacy_bookings_with_missing_contact_details(
    client, owner_calendar
):
    save_booking("short", "2026-06-01T05:00:00Z", "2026-06-01T05:30:00Z", name="")
    save_booking("hour", "2026-06-01T05:30:00Z", "2026-06-01T06:30:00Z", email="")

    response = client.get("/api/bookings/upcoming")

    assert response.status_code == 200
    assert [
        (booking["guestName"], booking["guestEmail"])
        for booking in response.json()["bookings"]
    ] == [(None, "anna@example.com"), ("Анна", None)]


@pytest.mark.django_db
def test_owner_sees_saved_booking_for_a_removed_call_type(client, owner_calendar):
    save_booking("removed", "2026-06-01T05:00:00Z", "2026-06-01T05:25:00Z")

    response = client.get("/api/bookings/upcoming")

    assert response.status_code == 200
    assert response.json()["bookings"] == [
        {
            "startsAt": "2026-06-01T05:00:00Z",
            "endsAt": "2026-06-01T05:25:00Z",
            "callType": {"id": "removed", "name": None},
            "guestName": "Анна",
            "guestEmail": "anna@example.com",
        }
    ]


@pytest.mark.django_db
def test_owner_sees_no_upcoming_bookings_if_the_only_meeting_has_started(
    client, owner_calendar
):
    save_booking("short", "2026-06-01T04:45:00Z", "2026-06-01T05:15:00Z")

    response = client.get("/api/bookings/upcoming")

    assert response.status_code == 200
    assert response.json() == {"timeZone": "Asia/Almaty", "bookings": []}


@contextmanager
def owner_page(scenario):
    evidence = os.getenv("PLAYWRIGHT_EVIDENCE_DIR")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(timezone_id="UTC")
        if evidence:
            page.context.tracing.start(screenshots=True, snapshots=True)
        try:
            yield page
        finally:
            if evidence:
                path = Path(evidence) / scenario
                page.context.tracing.stop(path=path.with_suffix(".zip"))
                page.screenshot(path=path.with_suffix(".png"), full_page=True)
            browser.close()


def test_owner_can_open_the_upcoming_bookings_list_without_signing_in(
    live_server, owner_calendar
):
    save_booking(
        "removed",
        "2026-06-02T19:30:00Z",
        "2026-06-02T20:00:00Z",
        name="",
        email="guest@example.com",
    )
    save_booking(
        "hour",
        "2026-06-01T05:30:00Z",
        "2026-06-01T06:30:00Z",
        name="Михаил",
        email="",
    )
    save_booking("short", "2026-06-01T05:00:00Z", "2026-06-01T05:30:00Z")

    all_bookings = [
        ("1 июня 2026 г. · 10:00–10:30 · Короткий звонок · Анна · anna@example.com"),
        ("1 июня 2026 г. · 10:30–11:30 · Часовой звонок · Михаил · Email не указан"),
        ("3 июня 2026 г. · 00:30–01:00 · removed · Имя не указано · guest@example.com"),
    ]

    with owner_page("bookings") as page:
        requests = []
        page.on("request", requests.append)
        navigation = page.goto(f"{live_server.url}/owner/bookings/")

        assert navigation.status == 200
        expect(
            page.get_by_text("Время календаря — Asia/Almaty", exact=True)
        ).to_be_visible()
        date = page.get_by_label("Дата встречи", exact=True)
        reset = page.get_by_role("button", name="Сбросить")
        bookings = page.get_by_role("listitem")
        status = page.get_by_role("status")
        expect(date).to_have_value("")
        expect(reset).to_be_visible()
        expect(bookings).to_have_text(all_bookings)

        date.fill("2026-06-01")
        expect(bookings).to_have_text(all_bookings[:2])

        date.fill("2026-06-02")
        expect(status).to_have_text("На выбранную дату встреч нет")
        expect(page.get_by_role("list")).to_be_hidden()
        expect(bookings).to_have_count(0)

        date.fill("2026-06-03")
        expect(status).to_have_text("")
        expect(bookings).to_have_text([all_bookings[2]])

        date.fill("")
        expect(date).to_have_value("")
        expect(bookings).to_have_text(all_bookings)

        date.fill("2026-06-01")
        expect(bookings).to_have_text(all_bookings[:2])
        reset.click()
        expect(date).to_have_value("")
        expect(bookings).to_have_text(all_bookings)

        assert [
            (request.method, request.url)
            for request in requests
            if "/api/bookings/upcoming" in request.url
        ] == [("GET", f"{live_server.url}/api/bookings/upcoming")]


def test_owner_is_told_when_there_are_no_upcoming_bookings(live_server, owner_calendar):
    with owner_page("empty") as page:
        page.goto(f"{live_server.url}/owner/bookings/")

        expect(page.get_by_role("status")).to_have_text("Предстоящих встреч пока нет")
        expect(
            page.get_by_text("Время календаря — Asia/Almaty", exact=True)
        ).to_be_visible()
        expect(page.get_by_role("list")).to_be_hidden()
