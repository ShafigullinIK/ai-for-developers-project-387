from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time
from threading import Barrier

import pytest
from django.db import connection, transaction
from django.test import Client
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from call_calendar.models import Booking

BOOKING = {
    "callTypeId": "short",
    "startsAt": "2026-06-01T04:25:00Z",
    "name": "  Анна Смирнова  ",
    "email": "  anna@example.com  ",
}


@pytest.fixture
def booking_calendar(settings, monkeypatch):
    settings.CALENDAR_TIME_ZONE = "Asia/Almaty"
    settings.CALL_TYPES = {
        "short": {"name": "Короткий звонок", "duration_minutes": 30},
        "hour": {"name": "Часовой звонок", "duration_minutes": 60},
    }
    settings.CALL_SCHEDULE = {0: [(time(9, 5), time(11, 5))]}
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )


@pytest.mark.django_db
def test_guest_can_save_a_booking_and_get_confirmation(client, booking_calendar):
    response = client.post(
        "/api/bookings",
        {**BOOKING, "durationMinutes": 5, "endsAt": "2026-06-01T04:30:00Z"},
        content_type="application/json",
    )

    assert response.status_code == 201
    assert response.json() == {
        "callType": {
            "id": "short",
            "name": "Короткий звонок",
            "durationMinutes": 30,
        },
        "startsAt": "2026-06-01T04:25:00Z",
        "endsAt": "2026-06-01T04:55:00Z",
        "timeZone": "Asia/Almaty",
    }
    booking = Booking.objects.get()
    assert booking.call_type_id == "short"
    assert booking.starts_at == datetime(2026, 6, 1, 4, 25, tzinfo=UTC)
    assert booking.ends_at == datetime(2026, 6, 1, 4, 55, tzinfo=UTC)
    assert booking.guest_name == "Анна Смирнова"
    assert booking.guest_email == "anna@example.com"


@pytest.mark.django_db
def test_booking_preserves_the_configured_id_and_accepts_a_utc_offset(
    client, booking_calendar, settings
):
    call_types = settings.CALL_TYPES
    settings.CALL_TYPES = {**call_types, " short": call_types["hour"]}

    response = client.post(
        "/api/bookings",
        {**BOOKING, "callTypeId": " short", "startsAt": "2026-06-01T09:25:00+05:00"},
        content_type="application/json",
    )

    assert response.status_code == 201
    assert response.json()["callType"]["id"] == " short"
    assert response.json()["endsAt"] == "2026-06-01T05:25:00Z"
    assert Booking.objects.get().call_type_id == " short"


@pytest.mark.django_db
def test_an_available_start_can_be_booked_without_rounding(
    client, booking_calendar, settings
):
    settings.CALL_SCHEDULE = {0: [(time(9, 5, microsecond=1), time(11, 5))]}
    availability = client.get("/api/availability", {"callTypeId": "short"})

    start = availability.json()["days"][0]["startTimes"][0]
    assert start == "2026-06-01T04:15:00.000001Z"
    response = client.post(
        "/api/bookings", {**BOOKING, "startsAt": start}, content_type="application/json"
    )

    assert response.status_code == 201
    assert response.json()["startsAt"] == start
    assert response.json()["endsAt"] == "2026-06-01T04:45:00.000001Z"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "   "),
        ("name", 123),
        ("name", "я" * 151),
        ("email", "invalid-email"),
        ("email", "a" * 64 + "@" + ".".join(["b" * 63] * 3) + ".com"),
        ("callTypeId", "unknown"),
        ("startsAt", "2026-06-01T04:25:00"),
        ("startsAt", "20260601T042500+0000"),
        ("startsAt", "2026-06-01T04:25:00.0000001Z"),
        ("startsAt", "2026-06-01T04:25:00+00:60"),
        ("startsAt", "2026-06-01T04:30:00Z"),  # Outside the ten-minute grid.
        ("startsAt", "2026-06-01T05:45:00Z"),  # The call ends after closing.
        ("startsAt", "2026-06-02T04:25:00Z"),  # The calendar is closed on Tuesday.
        ("startsAt", "2026-06-15T04:25:00Z"),  # Day after the booking period.
    ],
)
def test_invalid_booking_fields_do_not_save_a_booking(
    client, booking_calendar, field, value
):
    response = client.post(
        "/api/bookings", {**BOOKING, field: value}, content_type="application/json"
    )

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_fields"
    assert field in response.json()["errors"]
    assert not Booking.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("start", ["2026-06-01T04:05:00Z", "2026-06-01T04:15:00Z"])
def test_booking_cannot_start_at_or_before_the_current_time(
    client, booking_calendar, start
):
    response = client.post(
        "/api/bookings", {**BOOKING, "startsAt": start}, content_type="application/json"
    )

    assert response.status_code == 400
    assert response.json()["code"] == "start_in_past"
    assert not Booking.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("second_start", "expected_statuses"),
    [
        ("2026-06-01T04:35:00Z", [201, 409]),
        ("2026-06-01T04:55:00Z", [201, 201]),
    ],
)
def test_parallel_booking_requests_share_one_calendar(
    booking_calendar, second_start, expected_statuses
):
    ready = Barrier(2)

    def book(payload):
        try:
            with transaction.atomic():
                backend_pid = connection.connection.info.backend_pid
                ready.wait(timeout=10)
                response = Client().post(
                    "/api/bookings", payload, content_type="application/json"
                )
            return backend_pid, response.status_code, response.json()
        finally:
            connection.close()

    second = {
        **BOOKING,
        "callTypeId": "hour",
        "startsAt": second_start,
        "name": "Михаил",
        "email": "mikhail@example.com",
    }
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(book, [BOOKING, second]))

    assert len({pid for pid, _, _ in results}) == 2
    assert sorted(status for _, status, _ in results) == expected_statuses
    assert Booking.objects.count() == expected_statuses.count(201)
    for _, status, payload in results:
        if status == 409:
            assert payload["message"] == "Это время уже заняли. Выберите другое."


def test_guest_can_review_and_confirm_a_booking_in_the_browser(
    live_server, booking_calendar
):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server.url)
        page.get_by_label("Тип звонка", exact=True).select_option("short")
        page.get_by_label("Дата", exact=True).select_option("2026-06-01")
        page.get_by_label("Время начала", exact=True).select_option(
            "2026-06-01T04:25:00Z"
        )

        details = "Короткий звонок · пн, 1 июня · 09:25 · 30 мин · Asia/Almaty"
        expect(page.get_by_text(details, exact=True)).to_be_visible()
        page.get_by_label("Имя", exact=True).fill("   ")
        page.get_by_label("Email", exact=True).fill("anna@example.com")
        page.get_by_role("button", name="Забронировать").click()
        expect(page.get_by_role("status")).to_have_text(
            "Введите имя длиной до 150 символов."
        )

        page.get_by_label("Имя", exact=True).fill("Анна")
        page.get_by_role("button", name="Забронировать").click()

        confirmation = page.get_by_role("region", name="Бронирование подтверждено")
        expect(confirmation).to_be_visible()
        expect(confirmation).to_contain_text(
            "Короткий звонок · пн, 1 июня · 09:25–09:55"
        )
        expect(confirmation).to_contain_text("30 мин · Asia/Almaty")
        browser.close()

    assert Booking.objects.get().guest_email == "anna@example.com"


@pytest.fixture
def filled_booking_page(live_server, booking_calendar):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server.url)
        choose_booking_time(page, call_type="short", starts_at=BOOKING["startsAt"])
        page.get_by_label("Имя", exact=True).fill("Анна Смирнова")
        page.get_by_label("Email", exact=True).fill("anna@example.com")
        yield page
        browser.close()


def choose_booking_time(page, *, call_type, starts_at):
    date = starts_at.partition("T")[0]
    page.get_by_label("Тип звонка", exact=True).select_option(call_type)
    page.get_by_label("Дата", exact=True).select_option(date)
    page.get_by_label("Время начала", exact=True).select_option(starts_at)


def book_as_another_guest(page, *, call_type="short", starts_at=BOOKING["startsAt"]):
    other_guest = page.context.browser.new_page()
    try:
        other_guest.goto(page.url)
        choose_booking_time(other_guest, call_type=call_type, starts_at=starts_at)
        other_guest.get_by_label("Имя", exact=True).fill("Михаил")
        other_guest.get_by_label("Email", exact=True).fill("mikhail@example.com")
        other_guest.get_by_role("button", name="Забронировать").click()
        expect(
            other_guest.get_by_role("region", name="Бронирование подтверждено")
        ).to_be_visible()
    finally:
        other_guest.close()


def expect_preserved_contact_details(page, *, guest_name="Анна Смирнова"):
    expect(page.get_by_label("Имя", exact=True)).to_have_value(guest_name)
    expect(page.get_by_label("Email", exact=True)).to_have_value("anna@example.com")


def test_guest_can_book_another_time_on_the_same_date_after_a_conflict(
    filled_booking_page,
):
    book_as_another_guest(filled_booking_page)

    filled_booking_page.get_by_role("button", name="Забронировать").click()

    expect(filled_booking_page.get_by_role("status")).to_have_text(
        "Это время уже заняли. Выберите другое."
    )
    expect(filled_booking_page.get_by_label("Тип звонка", exact=True)).to_have_value(
        "short"
    )
    expect(filled_booking_page.get_by_label("Дата", exact=True)).to_have_value(
        "2026-06-01"
    )
    start_time = filled_booking_page.get_by_label("Время начала", exact=True)
    expect(start_time).to_have_value("")
    expect(start_time.get_by_role("option", name="09:25")).to_have_count(0)

    start_time.select_option("2026-06-01T04:55:00Z")
    expect_preserved_contact_details(filled_booking_page)
    filled_booking_page.get_by_role("button", name="Забронировать").click()

    confirmation = filled_booking_page.get_by_role(
        "region", name="Бронирование подтверждено"
    )
    expect(confirmation).to_be_visible()
    expect(confirmation).to_contain_text("Короткий звонок · пн, 1 июня · 09:55")


@pytest.mark.parametrize(
    "guest_name", ["Анна Смирнова", "   "], ids=["valid-name", "blank-name"]
)
def test_guest_can_choose_another_time_after_the_selected_start_passes(
    filled_booking_page, monkeypatch, guest_name
):
    filled_booking_page.get_by_label("Имя", exact=True).fill(guest_name)
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 35, tzinfo=UTC)
    )

    filled_booking_page.get_by_role("button", name="Забронировать").click()

    expect(filled_booking_page.get_by_role("status")).to_have_text(
        "Это время уже прошло. Выберите другое."
    )
    expect(filled_booking_page.get_by_label("Тип звонка", exact=True)).to_have_value(
        "short"
    )
    expect(filled_booking_page.get_by_label("Дата", exact=True)).to_have_value(
        "2026-06-01"
    )
    start_time = filled_booking_page.get_by_label("Время начала", exact=True)
    expect(start_time).to_be_enabled()
    expect(start_time).to_have_value("")
    expect(start_time.get_by_role("option", name="09:25")).to_have_count(0)
    expect(start_time.get_by_role("option", name="09:35")).to_have_count(0)

    start_time.select_option("2026-06-01T04:45:00Z")
    expect_preserved_contact_details(filled_booking_page, guest_name=guest_name)


def test_guest_can_choose_another_date_when_the_selected_date_fills_up(
    filled_booking_page,
):
    book_as_another_guest(filled_booking_page)
    book_as_another_guest(
        filled_booking_page, call_type="hour", starts_at="2026-06-01T04:55:00Z"
    )

    filled_booking_page.get_by_role("button", name="Забронировать").click()

    expect(filled_booking_page.get_by_role("status")).to_have_text(
        "Это время уже заняли. Выберите другое."
    )
    date = filled_booking_page.get_by_label("Дата", exact=True)
    start_time = filled_booking_page.get_by_label("Время начала", exact=True)
    expect(date).to_be_enabled()
    expect(date).to_have_value("")
    expect(date.locator('option[value="2026-06-01"]')).to_have_count(0)
    expect(start_time).to_be_disabled()

    date.select_option("2026-06-08")
    start_time.select_option("2026-06-08T04:05:00Z")
    expect(filled_booking_page.get_by_label("Тип звонка", exact=True)).to_have_value(
        "short"
    )
    expect_preserved_contact_details(filled_booking_page)


def test_guest_is_told_when_the_whole_period_fills_up(filled_booking_page):
    book_as_another_guest(filled_booking_page)
    for start in (
        "2026-06-01T04:55:00Z",
        "2026-06-08T04:05:00Z",
        "2026-06-08T05:05:00Z",
    ):
        book_as_another_guest(filled_booking_page, call_type="hour", starts_at=start)

    filled_booking_page.get_by_role("button", name="Забронировать").click()

    expect(filled_booking_page.get_by_role("status")).to_have_text(
        "Это время уже заняли. Выберите другое. "
        "На весь период записи свободного времени нет."
    )
    expect(filled_booking_page.get_by_label("Тип звонка", exact=True)).to_have_value(
        "short"
    )
    expect(filled_booking_page.get_by_label("Дата", exact=True)).to_be_disabled()
    expect(
        filled_booking_page.get_by_label("Время начала", exact=True)
    ).to_be_disabled()


def test_guest_can_retry_if_availability_fails_to_refresh_after_a_conflict(
    filled_booking_page,
):
    book_as_another_guest(filled_booking_page)
    filled_booking_page.route(
        "**/api/availability?*", lambda route: route.abort(), times=1
    )

    filled_booking_page.get_by_role("button", name="Забронировать").click()

    expect(filled_booking_page.get_by_role("status")).to_have_text(
        "Это время уже заняли. Выберите другое. Не удалось загрузить доступное время."
    )
    expect(filled_booking_page.get_by_label("Тип звонка", exact=True)).to_have_value(
        "short"
    )
    retry = filled_booking_page.get_by_role("button", name="Обновить доступное время")
    retry.click()

    start_time = filled_booking_page.get_by_label("Время начала", exact=True)
    start_time.select_option("2026-06-01T04:55:00Z")
    expect(retry).to_be_hidden()
    expect_preserved_contact_details(filled_booking_page)
