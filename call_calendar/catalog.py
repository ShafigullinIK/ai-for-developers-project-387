import re

from django.conf import settings

from .models import CALL_TYPE_ID_MAX_LENGTH, CallType

CALL_TYPE_IDENTIFIER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def call_type_catalog():
    configured = settings.CALL_TYPES
    stored = (
        CallType.objects.exclude(identifier__in=configured)
        .order_by("pk")
        .values("identifier", "name", "description", "duration_minutes")
    )
    return {
        **configured,
        **{call_type["identifier"]: call_type for call_type in stored},
    }


def find_call_type(identifier):
    configured = settings.CALL_TYPES.get(identifier)
    if configured is not None or not valid_call_type_identifier(identifier):
        return configured

    return (
        CallType.objects.filter(identifier=identifier)
        .values("name", "duration_minutes")
        .first()
    )


def valid_call_type_identifier(identifier):
    return (
        isinstance(identifier, str)
        and len(identifier) <= CALL_TYPE_ID_MAX_LENGTH
        and CALL_TYPE_IDENTIFIER.fullmatch(identifier) is not None
    )
