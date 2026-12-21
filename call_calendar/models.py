from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    DateTimeRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.db import connection, models

CALL_TYPE_ID_MAX_LENGTH = 64
CALL_TYPE_NAME_MAX_LENGTH = 150
CALL_TYPE_DESCRIPTION_MAX_LENGTH = 1000
GUEST_NAME_MAX_LENGTH = 150
GUEST_EMAIL_MAX_LENGTH = 254
BOOKING_OVERLAP_CONSTRAINT = "booking_intervals_do_not_overlap"


class CallType(models.Model):
    identifier = models.CharField(max_length=CALL_TYPE_ID_MAX_LENGTH, unique=True)
    name = models.CharField(max_length=CALL_TYPE_NAME_MAX_LENGTH)
    description = models.CharField(max_length=CALL_TYPE_DESCRIPTION_MAX_LENGTH)
    duration_minutes = models.PositiveIntegerField()


class Booking(models.Model):
    call_type_id = models.CharField(
        "Идентификатор типа звонка", max_length=CALL_TYPE_ID_MAX_LENGTH
    )
    starts_at = models.DateTimeField("Начало")
    ends_at = models.DateTimeField("Окончание")
    guest_name = models.CharField("Имя гостя", max_length=GUEST_NAME_MAX_LENGTH)
    guest_email = models.EmailField("Email гостя", max_length=GUEST_EMAIL_MAX_LENGTH)

    class Meta:
        verbose_name = "бронирование"
        verbose_name_plural = "бронирования"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(starts_at__lt=models.F("ends_at")),
                name="booking_starts_before_it_ends",
            ),
            ExclusionConstraint(
                name=BOOKING_OVERLAP_CONSTRAINT,
                expressions=[
                    (
                        models.Func(
                            "starts_at",
                            "ends_at",
                            RangeBoundary(),
                            function="TSTZRANGE",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]

    @classmethod
    def create_if_available(
        cls, *, call_type_id, starts_at, ends_at, guest_name, guest_email
    ):
        table = connection.ops.quote_name(cls._meta.db_table)
        constraint = connection.ops.quote_name(BOOKING_OVERLAP_CONSTRAINT)
        with connection.cursor() as cursor:
            # The exclusion constraint arbitrates concurrent inserts on PostgreSQL.
            cursor.execute(
                f"""
                INSERT INTO {table}
                    (call_type_id, starts_at, ends_at, guest_name, guest_email)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT ON CONSTRAINT {constraint} DO NOTHING
                RETURNING id
                """,
                [call_type_id, starts_at, ends_at, guest_name, guest_email],
            )
            return cursor.fetchone() is not None
