import asyncio
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from django.utils import timezone
from playwright.async_api import async_playwright
from playwright.async_api import expect as async_expect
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


def test_owner_sees_overnight_booking_only_on_its_start_day(
    live_server, owner_calendar
):
    save_booking(
        "short",
        "2026-06-01T18:50:00Z",
        "2026-06-01T19:10:00Z",
    )
    overnight_booking = (
        "1 июня 2026 г., 23:50 – 2 июня 2026 г., 00:10 · "
        "Короткий звонок · Анна · anna@example.com"
    )

    with owner_page("overnight") as page:
        page.goto(f"{live_server.url}/owner/bookings/")

        date = page.get_by_label("Дата встречи", exact=True)
        status = page.get_by_role("status")
        bookings = page.get_by_role("listitem")
        expect(bookings).to_have_text([overnight_booking])

        date.fill("2026-06-01")
        expect(status).to_have_text("")
        expect(bookings).to_have_text([overnight_booking])

        date.fill("2026-06-02")
        expect(status).to_have_text("На выбранную дату встреч нет")
        expect(page.get_by_role("list")).to_be_hidden()
        expect(bookings).to_have_count(0)

        date.fill("")
        expect(bookings).to_have_text([overnight_booking])


@pytest.mark.django_db
def test_owner_cannot_filter_upcoming_bookings_while_they_are_loading(
    live_server, owner_calendar
):
    save_booking("short", "2026-06-01T05:00:00Z", "2026-06-01T05:30:00Z")
    all_bookings = [
        "1 июня 2026 г. · 10:00–10:30 · Короткий звонок · Анна · anna@example.com"
    ]

    asyncio.run(_check_delayed_upcoming_bookings(live_server.url, all_bookings))


async def _check_delayed_upcoming_bookings(url, all_bookings):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(timezone_id="UTC")
        request_started = asyncio.Event()
        release_response = asyncio.Event()

        async def hold_response(route):
            request_started.set()
            await release_response.wait()
            await route.continue_()

        await page.route("**/api/bookings/upcoming", hold_response)
        try:
            await page.goto(f"{url}/owner/bookings/")
            await asyncio.wait_for(request_started.wait(), timeout=5)

            status = page.get_by_role("status")
            date = page.get_by_label("Дата встречи", exact=True)
            reset = page.get_by_role("button", name="Сбросить")
            await async_expect(status).to_have_text("Загружаем предстоящие встречи…")
            await async_expect(date).to_be_disabled()
            await async_expect(reset).to_be_disabled()

            release_response.set()
            await async_expect(date).to_be_enabled()
            await async_expect(reset).to_be_enabled()
            await async_expect(date).to_have_value("")
            await async_expect(page.get_by_role("listitem")).to_have_text(all_bookings)
        finally:
            release_response.set()
            await browser.close()


def test_owner_is_told_when_upcoming_bookings_fail_to_load(live_server, owner_calendar):
    def fail_request(route):
        route.fulfill(
            status=500,
            content_type="application/json",
            body='{"message": "Внутренняя ошибка."}',
        )

    with owner_page("error") as page:
        page.route("**/api/bookings/upcoming", fail_request)
        page.goto(f"{live_server.url}/owner/bookings/")

        expect(page.get_by_role("status")).to_have_text(
            "Не удалось загрузить предстоящие встречи."
        )
        expect(page.get_by_label("Дата встречи", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="Сбросить")).to_be_disabled()
        expect(page.get_by_role("list")).to_be_hidden()


def test_owner_is_told_when_there_are_no_upcoming_bookings(live_server, owner_calendar):
    with owner_page("empty") as page:
        page.goto(f"{live_server.url}/owner/bookings/")

        expect(page.get_by_role("status")).to_have_text("Предстоящих встреч пока нет")
        expect(
            page.get_by_text("Время календаря — Asia/Almaty", exact=True)
        ).to_be_visible()
        expect(page.get_by_role("list")).to_be_hidden()
