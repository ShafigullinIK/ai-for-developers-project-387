from django.conf import settings
from django.contrib import admin
from django.db.models import OuterRef, Subquery

from .catalog import valid_call_type_identifier
from .models import Booking, CallType


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "call_type_name",
        "starts_at",
        "ends_at",
        "guest_name",
        "guest_email",
    )
    ordering = ("-starts_at",)
    date_hierarchy = "starts_at"
    search_fields = ("guest_email__iexact",)
    search_help_text = "Введите email гостя целиком."
    readonly_fields = ("call_type_name",)
    fields = (
        "call_type_name",
        "call_type_id",
        "starts_at",
        "ends_at",
        "guest_name",
        "guest_email",
    )

    def get_queryset(self, request):
        stored_type = CallType.objects.filter(identifier=OuterRef("call_type_id"))
        return (
            super()
            .get_queryset(request)
            .annotate(stored_call_type_name=Subquery(stored_type.values("name")[:1]))
        )

    @admin.display(description="Тип звонка")
    def call_type_name(self, booking):
        if booking is None:
            return None
        identifier = booking.call_type_id
        configured = settings.CALL_TYPES.get(identifier)
        if configured is not None:
            return configured["name"]
        stored_name = getattr(booking, "stored_call_type_name", None)
        if stored_name is not None and valid_call_type_identifier(identifier):
            return stored_name
        return identifier

    def changelist_view(self, request, extra_context=None):
        context = {
            "subtitle": f"Часовой пояс календаря — {settings.CALENDAR_TIME_ZONE}",
            **(extra_context or {}),
        }
        return super().changelist_view(request, extra_context=context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        context = {
            "subtitle": f"Часовой пояс календаря — {settings.CALENDAR_TIME_ZONE}",
            **(extra_context or {}),
        }
        return super().change_view(request, object_id, form_url, context)
