from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.auth.models import Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from call_calendar.models import Booking, CallType


@pytest.fixture
def organizer(django_user_model):
    user = django_user_model.objects.create_user(username="organizer", is_staff=True)
    user.user_permissions.add(
        Permission.objects.get(
            content_type__app_label="call_calendar", codename="view_booking"
        )
    )
    return user


@pytest.mark.django_db
def test_organizer_can_find_a_booking_by_its_calendar_date_and_guest_email(
    client, organizer
):
    # Midnight on June 2 in Almaty still falls on June 1 in UTC.
    Booking.objects.create(
        call_type_id="short",
        starts_at=datetime(2026, 6, 1, 19, tzinfo=UTC),
        ends_at=datetime(2026, 6, 1, 19, 30, tzinfo=UTC),
        guest_name="Первый гость",
        guest_email="guest-one@example.com",
    )
    Booking.objects.create(
        call_type_id="short",
        starts_at=datetime(2026, 6, 1, 5, tzinfo=UTC),
        ends_at=datetime(2026, 6, 1, 5, 30, tzinfo=UTC),
        guest_name="Гость с другой даты",
        guest_email="guest-one@example.com",
    )
    Booking.objects.create(
        call_type_id="short",
        starts_at=datetime(2026, 6, 1, 19, 30, tzinfo=UTC),
        ends_at=datetime(2026, 6, 1, 20, tzinfo=UTC),
        guest_name="Другой гость",
        guest_email="someone@example.com",
    )
    client.force_login(organizer)

    response = client.get(
        reverse("admin:call_calendar_booking_changelist"),
        {
            "starts_at__year": 2026,
            "starts_at__month": 6,
            "starts_at__day": 2,
            "q": "guest-one@example.com",
        },
    )

    assertContains(response, "Первый гость")
    assertContains(response, "Короткий звонок")
    assertContains(response, "2 июня 2026 г. 0:00")
    assertContains(response, "2 июня 2026 г. 0:30")
    assertContains(response, "guest-one@example.com")
    assertContains(response, "Asia/Almaty")
    assertNotContains(response, "Гость с другой даты")
    assertNotContains(response, "Другой гость")


@pytest.mark.django_db
def test_organizer_can_open_a_booking_but_cannot_add_change_or_delete_it(
    client, organizer
):
    CallType.objects.create(
        identifier="consultation",
        name="Консультация",
        description="Короткая консультация по проекту.",
        duration_minutes=30,
    )
    booking = Booking.objects.create(
        call_type_id="consultation",
        starts_at=datetime(2026, 6, 2, 5, tzinfo=UTC),
        ends_at=datetime(2026, 6, 2, 5, 30, tzinfo=UTC),
        guest_name="Первый гость",
        guest_email="guest-one@example.com",
    )
    client.force_login(organizer)
    add_url = reverse("admin:call_calendar_booking_add")
    detail_url = reverse("admin:call_calendar_booking_change", args=[booking.pk])
    delete_url = reverse("admin:call_calendar_booking_delete", args=[booking.pk])

    detail = client.get(detail_url)

    assertContains(detail, "Консультация")
    assertContains(detail, "Первый гость")
    assertContains(detail, "2 июня 2026 г. 10:00")
    assertContains(detail, "2 июня 2026 г. 10:30")
    assertNotContains(detail, 'name="_save"')
    assert client.get(add_url).status_code == 403
    assert (
        client.post(detail_url, {"guest_name": "Изменённый гость"}).status_code == 403
    )
    assert client.get(delete_url).status_code == 403


@pytest.mark.django_db
def test_organizer_sees_call_type_names_without_a_query_per_booking(
    client, organizer, django_assert_max_num_queries
):
    for identifier, name in [
        ("consultation", "Консультация"),
        ("short", "Устаревшее название"),
    ]:
        CallType.objects.create(
            identifier=identifier,
            name=name,
            description="Описание звонка.",
            duration_minutes=30,
        )

    first_start = datetime(2026, 6, 2, 5, tzinfo=UTC)
    bookings = [
        Booking(
            call_type_id=identifier,
            starts_at=first_start + timedelta(minutes=30 * position),
            ends_at=first_start + timedelta(minutes=30 * (position + 1)),
            guest_name="Гость",
            guest_email="guest@example.com",
        )
        for position, identifier in enumerate(
            ["consultation", "short", "removed-type"] + ["consultation"] * 8
        )
    ]
    Booking.objects.bulk_create(bookings[:3])
    client.force_login(organizer)
    url = reverse("admin:call_calendar_booking_changelist")

    with CaptureQueriesContext(connection) as baseline:
        assertContains(client.get(url), "Консультация", count=1)

    Booking.objects.bulk_create(bookings[3:])
    with django_assert_max_num_queries(len(baseline)):
        response = client.get(url)

    assertContains(response, "Консультация", count=9)
    assertContains(response, "Короткий звонок", count=1)
    assertContains(response, "removed-type", count=1)
    assertNotContains(response, "Устаревшее название")
