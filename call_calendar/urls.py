from django.contrib import admin
from django.urls import path
from django.views.generic import TemplateView

from .views import availability, call_types, create_booking, health, upcoming_bookings

urlpatterns = [
    path("", TemplateView.as_view(template_name="index.html"), name="home"),
    path("api/call-types", call_types, name="call-types"),
    path("api/availability", availability, name="availability"),
    path("api/bookings", create_booking, name="bookings"),
    path("api/bookings/upcoming", upcoming_bookings, name="upcoming-bookings"),
    path(
        "owner/call-types/new/",
        TemplateView.as_view(template_name="new_call_type.html"),
        name="owner-new-call-type",
    ),
    path(
        "owner/bookings/",
        TemplateView.as_view(template_name="upcoming_bookings.html"),
        name="owner-bookings",
    ),
    path("api/health", health, name="health"),
    path("admin/", admin.site.urls),
]
