from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

from .models import Booking

BOOKING_DAYS = 14
START_STEP = timedelta(minutes=10)


def longest_schedule_interval_minutes():
    intervals = (
        datetime.combine(date.min, closes_at) - datetime.combine(date.min, opens_at)
        for day in settings.CALL_SCHEDULE.values()
        for opens_at, closes_at in day
    )
    return max(intervals, default=timedelta()) // timedelta(minutes=1)


def available_days(duration_minutes, now):
    zone = ZoneInfo(settings.CALENDAR_TIME_ZONE)
    today = now.astimezone(zone).date()
    duration = timedelta(minutes=duration_minutes)
    period_end = datetime.combine(today + timedelta(days=BOOKING_DAYS), time.min, zone)
    bookings = list(
        Booking.objects.filter(starts_at__lt=period_end, ends_at__gt=now).values_list(
            "starts_at", "ends_at"
        )
    )
    days = []

    for offset in range(BOOKING_DAYS):
        day = today + timedelta(days=offset)
        starts = {
            start
            for start in scheduled_starts(day, duration, zone)
            if start > now
            and not any(
                occupied_start < start + duration and start < occupied_end
                for occupied_start, occupied_end in bookings
            )
        }
        if starts:
            days.append({"date": day, "startTimes": sorted(starts)})

    return days


def is_scheduled_start(start, duration, now):
    zone = ZoneInfo(settings.CALENDAR_TIME_ZONE)
    today = now.astimezone(zone).date()
    try:
        day = start.astimezone(zone).date()
    except OverflowError:
        return False

    return 0 <= (day - today).days < BOOKING_DAYS and start in scheduled_starts(
        day, duration, zone
    )


def scheduled_starts(day, duration, zone):
    for opens_at, closes_at in settings.CALL_SCHEDULE.get(day.weekday(), ()):
        start = datetime.combine(day, opens_at, zone).astimezone(UTC)
        close = datetime.combine(day, closes_at, zone).astimezone(UTC)
        while start + duration <= close:
            yield start
            start += START_STEP
