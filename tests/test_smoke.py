import pytest
from django.contrib.staticfiles import finders
from django.urls import reverse


@pytest.mark.parametrize("host", ["testserver", "calendar.test:8080"])
def test_booking_page_opens(client, host):
    page = client.get("/", HTTP_HOST=host)

    assert page.status_code == 200
    assert b"/static/frontend/app.js" in page.content
    assert finders.find("frontend/app.js")


@pytest.mark.django_db
def test_reports_postgres_health(client):
    health = client.get(reverse("health"))

    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
