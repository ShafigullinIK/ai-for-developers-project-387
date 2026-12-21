import json
import re
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import OperationalError, connection
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .availability import (
    available_days,
    is_scheduled_start,
    longest_schedule_interval_minutes,
)
from .catalog import call_type_catalog, find_call_type, valid_call_type_identifier
from .models import (
    CALL_TYPE_DESCRIPTION_MAX_LENGTH,
    CALL_TYPE_ID_MAX_LENGTH,
    CALL_TYPE_NAME_MAX_LENGTH,
    GUEST_EMAIL_MAX_LENGTH,
    GUEST_NAME_MAX_LENGTH,
    Booking,
    CallType,
)

# Allow fractional seconds only when they are exactly representable in PostgreSQL.
RFC3339_DATE_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6}0*)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except OperationalError:
        return JsonResponse({"status": "unavailable"}, status=503)

    return JsonResponse({"status": "ok"})


@require_http_methods(["GET", "POST"])
@never_cache
def call_types(request):
    if request.method == "POST":
        return create_call_type(request)

    return JsonResponse(
        {
            "timeZone": settings.CALENDAR_TIME_ZONE,
            "callTypes": [
                catalog_call_type(identifier, call_type)
                for identifier, call_type in call_type_catalog().items()
            ],
        }
    )


def create_call_type(request):
    try:
        payload = json.loads(request.body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        return JsonResponse({"message": "Отправьте данные типа звонка."}, status=400)

    identifier = text_field(payload, "id")
    name = text_field(payload, "name").strip()
    description = text_field(payload, "description").strip()
    duration_minutes = payload.get("durationMinutes")

    errors = {}
    if not valid_call_type_identifier(identifier):
        errors["id"] = (
            f"Введите от 1 до {CALL_TYPE_ID_MAX_LENGTH} строчных латинских букв и цифр "
            "с одиночными дефисами между группами."
        )
    if not 1 <= len(name) <= CALL_TYPE_NAME_MAX_LENGTH:
        errors["name"] = (
            f"Введите название длиной до {CALL_TYPE_NAME_MAX_LENGTH} символов."
        )
    if not 1 <= len(description) <= CALL_TYPE_DESCRIPTION_MAX_LENGTH:
        errors["description"] = (
            f"Введите описание длиной до {CALL_TYPE_DESCRIPTION_MAX_LENGTH} символов."
        )
    if type(duration_minutes) is not int or duration_minutes < 1:
        errors["durationMinutes"] = "Введите целое число минут от 1."
    elif duration_minutes > longest_schedule_interval_minutes():
        errors["durationMinutes"] = "Звонок такой длительности не помещается в график."
    if errors:
        return JsonResponse(
            {"message": "Проверьте данные типа звонка.", "errors": errors}, status=400
        )

    details = {
        "name": name,
        "description": description,
        "duration_minutes": duration_minutes,
    }
    created = False
    if identifier not in settings.CALL_TYPES:
        _, created = CallType.objects.get_or_create(
            identifier=identifier, defaults=details
        )
    if not created:
        message = "Этот идентификатор уже занят"
        return JsonResponse({"message": message, "errors": {"id": message}}, status=409)
    return JsonResponse(catalog_call_type(identifier, details), status=201)


def catalog_call_type(identifier, call_type):
    return {
        **call_type_details(identifier, call_type),
        "description": call_type.get("description", ""),
    }


@require_GET
def availability(request):
    call_type = find_call_type(request.GET.get("callTypeId"))
    if call_type is None:
        return JsonResponse({"message": "Неизвестный тип звонка."}, status=404)

    days = available_days(call_type["duration_minutes"], timezone.now())
    for day in days:
        day["startTimes"] = [utc_timestamp(start) for start in day["startTimes"]]
    return JsonResponse({"days": days})


@require_POST
def create_booking(request):
    try:
        payload = json.loads(request.body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        return JsonResponse(
            {"code": "invalid_request", "message": "Отправьте данные бронирования."},
            status=400,
        )

    call_type_id = text_field(payload, "callTypeId")
    call_type = find_call_type(call_type_id)
    starts_at = parse_start(text_field(payload, "startsAt"))
    name = text_field(payload, "name").strip()
    email = text_field(payload, "email").strip()

    errors = {}
    if call_type is None or len(call_type_id) > CALL_TYPE_ID_MAX_LENGTH:
        errors["callTypeId"] = "Выберите тип звонка."
    if starts_at is None:
        errors["startsAt"] = "Выберите время начала звонка."
    if not name or len(name) > GUEST_NAME_MAX_LENGTH:
        errors["name"] = f"Введите имя длиной до {GUEST_NAME_MAX_LENGTH} символов."
    try:
        validate_email(email)
    except ValidationError:
        errors["email"] = "Введите корректный email."
    if len(email) > GUEST_EMAIL_MAX_LENGTH:
        errors["email"] = f"Введите email длиной до {GUEST_EMAIL_MAX_LENGTH} символов."
    now = timezone.now()
    if starts_at is not None and starts_at <= now:
        expired_start = {
            "code": "start_in_past",
            "message": "Это время уже прошло. Выберите другое.",
        }
        if errors:
            expired_start["errors"] = errors
        return JsonResponse(expired_start, status=400)
    if errors:
        return invalid_fields(errors)

    duration = timedelta(minutes=call_type["duration_minutes"])
    if not is_scheduled_start(starts_at, duration, now):
        return invalid_fields({"startsAt": "Это время недоступно. Выберите другое."})

    ends_at = starts_at + duration
    if not Booking.create_if_available(
        call_type_id=call_type_id,
        starts_at=starts_at,
        ends_at=ends_at,
        guest_name=name,
        guest_email=email,
    ):
        return JsonResponse(
            {"message": "Это время уже заняли. Выберите другое."},
            status=409,
        )

    return JsonResponse(
        {
            "callType": call_type_details(call_type_id, call_type),
            "startsAt": utc_timestamp(starts_at),
            "endsAt": utc_timestamp(ends_at),
            "timeZone": settings.CALENDAR_TIME_ZONE,
        },
        status=201,
    )


def invalid_fields(errors):
    return JsonResponse(
        {
            "code": "invalid_fields",
            "message": "Проверьте данные бронирования.",
            "errors": errors,
        },
        status=400,
    )


def call_type_details(call_type_id, call_type):
    return {
        "id": call_type_id,
        "name": call_type["name"],
        "durationMinutes": call_type["duration_minutes"],
    }


def text_field(payload, field):
    value = payload.get(field)
    if not isinstance(value, str) or "\0" in value:
        return ""
    try:
        value.encode()
    except UnicodeEncodeError:
        return ""
    return value


def parse_start(value):
    if not RFC3339_DATE_TIME.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value.upper()).astimezone(UTC)
    except OverflowError, ValueError:
        return None


def utc_timestamp(value):
    return value.isoformat().removesuffix("+00:00") + "Z"


@require_GET
@never_cache
def upcoming_bookings(request):
    now = timezone.now()
    catalog = call_type_catalog()
    upcoming = Booking.objects.filter(starts_at__gte=now).order_by("starts_at")
    bookings = []
    for booking in upcoming:
        bookings.append(
            {
                "startsAt": utc_timestamp(booking.starts_at),
                "endsAt": utc_timestamp(booking.ends_at),
                "callType": {
                    "id": booking.call_type_id,
                    "name": catalog.get(booking.call_type_id, {}).get("name"),
                },
                "guestName": booking.guest_name or None,
                "guestEmail": booking.guest_email or None,
            }
        )

    return JsonResponse({"timeZone": settings.CALENDAR_TIME_ZONE, "bookings": bookings})
