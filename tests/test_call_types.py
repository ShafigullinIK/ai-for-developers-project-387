from datetime import UTC, datetime, time, timedelta

import pytest
from django.test import Client
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from call_calendar.models import Booking

DESIGN_REVIEW = {
    "id": "design-review",
    "name": "Разбор дизайна",
    "description": "Обсудим макет",
    "durationMinutes": 25,
}


def post_call_type(client, **fields):
    return client.post(
        "/api/call-types",
        {**DESIGN_REVIEW, **fields},
        content_type="application/json",
    )


@pytest.mark.django_db
def test_guest_catalog_returns_descriptions_in_order(client):
    response = client.get("/api/call-types")

    assert response.status_code == 200
    assert response.json() == {
        "timeZone": "Asia/Almaty",
        "callTypes": [
            {
                "id": "short",
                "name": "Короткий звонок",
                "description": "Короткое обсуждение одного вопроса.",
                "durationMinutes": 30,
            },
            {
                "id": "hour",
                "name": "Часовой звонок",
                "description": "Подробное обсуждение нескольких вопросов.",
                "durationMinutes": 60,
            },
        ],
    }


def test_guest_can_compare_and_choose_each_call_type(live_server, monkeypatch):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server.url)
        call_types = page.get_by_role("list", name="Доступные типы звонков")
        entries = call_types.get_by_role("listitem")
        expected = [
            "Короткий звонок · 30 мин Короткое обсуждение одного вопроса.",
            "Часовой звонок · 60 мин Подробное обсуждение нескольких вопросов.",
        ]

        expect(entries).to_have_text(expected, use_inner_text=True)
        page.reload()
        expect(entries).to_have_text(expected, use_inner_text=True)

        call_type = page.get_by_label("Тип звонка", exact=True)
        date = page.get_by_label("Дата", exact=True)
        start_time = page.get_by_label("Время начала", exact=True)
        for call_type_id, start in (
            ("short", "2026-06-01T12:30:00Z"),
            ("hour", "2026-06-01T12:00:00Z"),
        ):
            call_type.select_option(call_type_id)
            date.select_option("2026-06-01")
            start_time.select_option(start)
            expect(start_time).to_have_value(start)

        browser.close()


def test_guest_can_choose_by_description_when_call_type_labels_collide(
    live_server, client, monkeypatch
):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )
    choices = [
        ("landing-page", "Обсудим главную страницу"),
        ("mobile-app", "Обсудим приложение"),
    ]
    for identifier, description in choices:
        assert (
            post_call_type(client, id=identifier, description=description).status_code
            == 201
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(live_server.url)
        catalog = page.get_by_role("list", name="Доступные типы звонков")
        select = page.get_by_role("combobox", name="Тип звонка", exact=True)

        for identifier, description in choices:
            label = f"Разбор дизайна · 25 мин ({identifier})"
            entry = catalog.get_by_role("listitem").filter(has_text=description)
            expect(entry.get_by_text(label, exact=True)).to_be_visible()
            expect(select.get_by_role("option", name=label, exact=True)).to_have_count(
                1
            )
            with page.expect_response("**/api/availability?*") as availability:
                select.select_option(label=label)
            assert availability.value.status == 200
            assert availability.value.request.url == (
                f"{live_server.url}/api/availability?callTypeId={identifier}"
            )

        browser.close()


@pytest.mark.django_db
def test_owner_created_type_is_appended_to_the_guest_catalog(client):
    original = client.get("/api/call-types").json()
    response = post_call_type(
        client, name="  Разбор дизайна  ", description="  Обсудим макет  "
    )

    assert response.status_code == 201
    assert response.json() == DESIGN_REVIEW
    catalog = client.get("/api/call-types")
    assert catalog.status_code == 200
    assert catalog.json() == {
        "timeZone": "Asia/Almaty",
        "callTypes": [*original["callTypes"], DESIGN_REVIEW],
    }


@pytest.mark.django_db
def test_creating_a_call_type_requires_the_matching_csrf_cookie_and_header():
    client = Client(enforce_csrf_checks=True)
    form = client.get("/owner/call-types/new/")
    assert form.status_code == 200
    headers = {"X-CSRFToken": form.cookies["csrftoken"].value}
    request = {
        "path": "/api/call-types",
        "data": DESIGN_REVIEW,
        "content_type": "application/json",
    }

    for response in (
        Client(enforce_csrf_checks=True).post(**request, headers=headers),
        client.post(**request),
    ):
        assert response.status_code == 403
        assert response.headers["Content-Type"].split(";", 1)[0] == "text/html"

    created = client.post(**request, headers=headers)
    assert created.status_code == 201
    assert created.json() == DESIGN_REVIEW


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", ""),
        ("id", "Design-review"),
        ("id", "-design"),
        ("id", "design--review"),
        ("id", "design-"),
        ("id", "a" * 65),
        ("name", "   "),
        ("name", "я" * 151),
        ("description", "   "),
        ("description", "я" * 1001),
        ("durationMinutes", 0),
        ("durationMinutes", 25.5),
        ("durationMinutes", "25"),
        ("durationMinutes", True),
        ("durationMinutes", 541),
    ],
)
def test_invalid_call_type_field_leaves_catalog_unchanged(client, field, value):
    original = client.get("/api/call-types").json()

    response = post_call_type(client, **{field: value})

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {field}
    assert client.get("/api/call-types").json() == original


@pytest.mark.django_db
@pytest.mark.parametrize("identifier", ["short", "hour", "design-review"])
def test_occupied_call_type_id_does_not_overwrite_the_catalog(client, identifier):
    if identifier == "design-review":
        assert post_call_type(client).status_code == 201
    original = client.get("/api/call-types").json()

    response = post_call_type(client, id=identifier, name="Другое название")

    assert response.status_code == 409
    assert response.json()["errors"] == {"id": "Этот идентификатор уже занят"}
    assert client.get("/api/call-types").json() == original


@pytest.mark.django_db
def test_guest_can_book_a_created_type_on_the_shared_calendar(client, monkeypatch):
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )
    assert post_call_type(client).status_code == 201
    guest = {"name": "Анна", "email": "anna@example.com"}
    previous = client.post(
        "/api/bookings",
        {**guest, "callTypeId": "hour", "startsAt": "2026-06-02T04:40:00Z"},
        content_type="application/json",
    )
    assert previous.status_code == 201

    availability = client.get("/api/availability", {"callTypeId": "design-review"})
    assert availability.status_code == 200
    day = next(
        day for day in availability.json()["days"] if day["date"] == "2026-06-02"
    )
    assert day["startTimes"][:2] == ["2026-06-02T04:00:00Z", "2026-06-02T04:10:00Z"]
    assert "2026-06-02T04:20:00Z" not in day["startTimes"]
    assert "2026-06-02T05:40:00Z" in day["startTimes"]

    booked = client.post(
        "/api/bookings",
        {**guest, "callTypeId": "design-review", "startsAt": day["startTimes"][0]},
        content_type="application/json",
    )
    assert booked.status_code == 201
    assert booked.json() == {
        "callType": {
            "id": "design-review",
            "name": "Разбор дизайна",
            "durationMinutes": 25,
        },
        "startsAt": "2026-06-02T04:00:00Z",
        "endsAt": "2026-06-02T04:25:00Z",
        "timeZone": "Asia/Almaty",
    }

    overlap = client.post(
        "/api/bookings",
        {**guest, "callTypeId": "short", "startsAt": "2026-06-02T04:10:00Z"},
        content_type="application/json",
    )
    assert overlap.status_code == 409

    upcoming = client.get("/api/bookings/upcoming")
    assert upcoming.status_code == 200
    assert upcoming.json()["bookings"][0] == {
        "startsAt": "2026-06-02T04:00:00Z",
        "endsAt": "2026-06-02T04:25:00Z",
        "callType": {"id": "design-review", "name": "Разбор дизайна"},
        "guestName": "Анна",
        "guestEmail": "anna@example.com",
    }


@pytest.mark.django_db
def test_owner_can_use_the_full_schedule_interval_even_when_all_dates_are_booked(
    client, monkeypatch
):
    monday_open = datetime(2026, 6, 1, 4, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: monday_open - timedelta(hours=1))
    Booking.objects.bulk_create(
        [
            Booking(
                call_type_id="short",
                starts_at=monday_open + timedelta(days=offset),
                ends_at=monday_open + timedelta(days=offset, hours=9),
            )
            for offset in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11)
        ]
    )
    assert client.get("/api/availability", {"callTypeId": "short"}).json() == {
        "days": []
    }

    longest = post_call_type(client, durationMinutes=540)
    assert longest.status_code == 201
    assert longest.json() == {**DESIGN_REVIEW, "durationMinutes": 540}
    shortest = post_call_type(client, id="a" * 64, durationMinutes=1)
    assert shortest.status_code == 201
    assert shortest.json() == {**DESIGN_REVIEW, "id": "a" * 64, "durationMinutes": 1}

    catalog = client.get("/api/call-types").json()
    too_long = post_call_type(client, id="too-long", durationMinutes=541)
    assert too_long.status_code == 400
    assert too_long.json()["errors"] == {
        "durationMinutes": "Звонок такой длительности не помещается в график."
    }
    assert catalog["callTypes"][-2:] == [longest.json(), shortest.json()]
    assert client.get("/api/call-types").json() == catalog


def test_owner_can_correct_call_type_errors_and_save_without_signing_in(live_server):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        response = page.goto(f"{live_server.url}/owner/call-types/new/")
        assert response.status == 200

        identifier = page.get_by_label("Идентификатор", exact=True)
        name = page.get_by_label("Название", exact=True)
        description = page.get_by_label("Описание", exact=True)
        duration = page.get_by_label("Длительность в минутах", exact=True)
        submit = page.get_by_role("button", name="Создать тип звонка")

        identifier.fill("short")
        name.fill(DESIGN_REVIEW["name"])
        description.fill(DESIGN_REVIEW["description"])
        duration.fill("541")
        submit.click()

        expect(duration).to_have_accessible_description(
            "Звонок такой длительности не помещается в график."
        )
        expect(identifier).to_have_value("short")
        expect(name).to_have_value(DESIGN_REVIEW["name"])
        expect(description).to_have_value(DESIGN_REVIEW["description"])
        expect(duration).to_have_value("541")

        duration.fill("25")
        submit.click()
        expect(identifier).to_have_accessible_description(
            "Этот идентификатор уже занят"
        )
        expect(identifier).to_have_value("short")
        expect(name).to_have_value(DESIGN_REVIEW["name"])
        expect(description).to_have_value(DESIGN_REVIEW["description"])
        expect(duration).to_have_value("25")

        identifier.fill(DESIGN_REVIEW["id"])
        with page.expect_response(f"{live_server.url}/api/call-types") as created:
            submit.click()

        assert created.value.status == 201
        assert created.value.request.post_data_json == DESIGN_REVIEW
        expect(page.get_by_role("heading", name="Тип звонка создан")).to_be_visible()
        expect(
            page.get_by_role("link", name="Открыть страницу записи")
        ).to_have_attribute("href", "/")
        browser.close()


def test_owner_sees_the_guest_booking_for_the_type_they_created(
    live_server, monkeypatch, settings
):
    settings.CALENDAR_TIME_ZONE = "Asia/Almaty"
    settings.CALL_SCHEDULE = {1: [(time(9), time(18))]}
    monkeypatch.setattr(
        timezone, "now", lambda: datetime(2026, 6, 1, 4, 15, tzinfo=UTC)
    )
    call_name = DESIGN_REVIEW["name"]
    call_description = DESIGN_REVIEW["description"]
    call_label = f"{call_name} · 25 мин"
    guest_name = "Анна Смирнова"
    guest_email = "anna@example.com"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(timezone_id="UTC")
        page.goto(f"{live_server.url}/owner/call-types/new/")
        page.get_by_label("Идентификатор", exact=True).fill(DESIGN_REVIEW["id"])
        page.get_by_label("Название", exact=True).fill(call_name)
        page.get_by_label("Описание", exact=True).fill(call_description)
        page.get_by_label("Длительность в минутах", exact=True).fill("25")
        page.get_by_role("button", name="Создать тип звонка").click()

        expect(page.get_by_role("heading", name="Тип звонка создан")).to_be_visible()
        page.get_by_role("link", name="Открыть страницу записи").click()
        expect(page).to_have_url(f"{live_server.url}/")

        catalog = page.get_by_role("list", name="Доступные типы звонков")
        call_type = catalog.get_by_role("listitem").filter(has_text=call_name)
        expect(call_type.get_by_text(call_label, exact=True)).to_be_visible()
        expect(call_type.get_by_text(call_description, exact=True)).to_be_visible()
        page.get_by_label("Тип звонка", exact=True).select_option(label=call_label)
        page.get_by_label("Дата", exact=True).select_option(label="вт, 2 июня")
        page.get_by_label("Время начала", exact=True).select_option(label="09:00")
        page.get_by_label("Имя", exact=True).fill(guest_name)
        page.get_by_label("Email", exact=True).fill(guest_email)
        page.get_by_role("button", name="Забронировать").click()

        confirmation = page.get_by_role("region", name="Бронирование подтверждено")
        expect(confirmation).to_be_visible()
        expect(confirmation).to_contain_text(f"{call_name} · вт, 2 июня · 09:00–09:25")

        page.goto(f"{live_server.url}/owner/bookings/")
        zone = page.get_by_text("Время календаря — Asia/Almaty", exact=True)
        bookings = page.get_by_role("list")
        expect(zone).to_be_visible()
        expect(bookings.get_by_role("listitem")).to_have_text(
            [
                f"2 июня 2026 г. · 09:00–09:25 · {call_name} · "
                f"{guest_name} · {guest_email}"
            ]
        )
        zone_bounds = zone.bounding_box()
        list_bounds = bookings.bounding_box()
        assert zone_bounds is not None and list_bounds is not None
        assert zone_bounds["y"] + zone_bounds["height"] <= list_bounds["y"]
        browser.close()
