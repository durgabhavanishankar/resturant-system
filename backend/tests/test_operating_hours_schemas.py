"""Automated tests for restaurant operating hours schemas."""

import json
import random
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB

from app.db.models import Restaurant
from app.schemas.operating_hours import (
    DAYS_PER_WEEK,
    HOURS_PER_DAY,
    MAX_DAILY_INTERVALS,
    MINUTES_PER_DAY,
    MINUTES_PER_HOUR,
    MINUTES_PER_WEEK,
    WEEKDAY_ORDER,
    DailyOperatingHours,
    OperatingHoursResponse,
    OperatingHoursUpdate,
    OperatingInterval,
    PartialWeeklyOperatingHours,
    Weekday,
    WeeklyOperatingHours,
    time_to_minutes,
)

pytestmark = pytest.mark.unit


# ============================================================
# Test helpers
# ============================================================


def make_interval(
    opening="09:00",
    closing="22:00",
    next_day=False,
):
    return {
        "opens_at": opening,
        "closes_at": closing,
        "closes_next_day": next_day,
    }


def closed_day():
    return {
        "is_closed": True,
        "intervals": [],
    }


def open_day(*intervals):
    return {
        "is_closed": False,
        "intervals": list(intervals),
    }


def empty_week():
    return {day.value: closed_day() for day in WEEKDAY_ORDER}


def standard_week():
    schedule = empty_week()

    schedule["monday"] = open_day(make_interval())

    return schedule


def continuous_week():
    return {
        day.value: open_day(make_interval("00:00", "00:00", True))
        for day in WEEKDAY_ORDER
    }


def minute_to_time(minute):
    hours, minutes = divmod(minute, 60)

    return f"{hours:02d}:{minutes:02d}"


def make_response_payload(schedule=None):
    return {
        "id": uuid4(),
        "timezone": "Asia/Kolkata",
        "operating_hours": schedule,
        "updated_at": datetime.now(timezone.utc),
    }


def assert_frozen(model, field, value):
    with pytest.raises(ValidationError) as exc:
        setattr(model, field, value)

    assert exc.value.errors()[0]["type"] == ("frozen_instance")


# ============================================================
# Constants and enumeration
# ============================================================


class TestOperatingHoursConstants:
    @pytest.mark.parametrize(
        ("actual", "expected"),
        [
            (MINUTES_PER_HOUR, 60),
            (HOURS_PER_DAY, 24),
            (DAYS_PER_WEEK, 7),
            (MINUTES_PER_DAY, 1440),
            (MINUTES_PER_WEEK, 10080),
            (MAX_DAILY_INTERVALS, 12),
        ],
    )
    def test_constants(self, actual, expected):
        assert actual == expected

    def test_weekday_order(self):
        assert tuple(day.value for day in WEEKDAY_ORDER) == (
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
        )

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_weekday_enum(self, weekday):
        assert isinstance(weekday, str)
        assert Weekday(weekday.value) is weekday


# ============================================================
# Time conversion
# ============================================================


class TestTimeConversion:
    @pytest.mark.parametrize(
        "minute",
        range(MINUTES_PER_DAY),
    )
    def test_every_valid_minute(self, minute):
        assert time_to_minutes(minute_to_time(minute)) == minute

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "9:00",
            "09:0",
            "24:00",
            "25:00",
            "23:60",
            "12:99",
            "-1:00",
            "09:00:00",
            "09:00 AM",
            "09:00Z",
            "09:00+05:30",
            " 09:00",
            "09:00 ",
            "09:00\n",
            "09.00",
            "0900",
            "ab:cd",
            "０９:００",
            None,
            True,
            False,
            900,
            9.0,
            [],
            {},
            b"09:00",
        ],
    )
    def test_invalid_time_values(self, value):
        with pytest.raises(ValueError):
            time_to_minutes(value)


# ============================================================
# OperatingInterval
# ============================================================


class TestOperatingInterval:
    @pytest.mark.parametrize(
        ("opening", "closing", "next_day", "duration"),
        [
            ("00:00", "00:01", False, 1),
            ("09:00", "22:00", False, 780),
            ("09:00", "09:01", False, 1),
            ("00:00", "23:59", False, 1439),
            ("23:58", "23:59", False, 1),
            ("23:59", "00:00", True, 1),
            ("22:00", "06:00", True, 480),
            ("18:00", "02:00", True, 480),
            ("23:00", "01:00", True, 120),
            ("00:00", "00:00", True, 1440),
            ("00:01", "00:00", True, 1439),
            ("12:00", "11:59", True, 1439),
        ],
    )
    def test_valid_intervals(
        self,
        opening,
        closing,
        next_day,
        duration,
    ):
        interval = OperatingInterval.model_validate(
            make_interval(
                opening,
                closing,
                next_day,
            )
        )

        assert interval.duration_minutes == duration
        assert interval.is_overnight is next_day

        assert interval.is_full_day is (duration == MINUTES_PER_DAY)

        assert interval.to_minute_range() == (
            interval.start_minute,
            interval.end_minute,
        )

        assert interval.start_minute == (time_to_minutes(opening))

        assert interval.end_minute == (
            time_to_minutes(closing) + (MINUTES_PER_DAY if next_day else 0)
        )

    @pytest.mark.parametrize(
        ("opening", "closing", "next_day"),
        [
            ("09:00", "09:00", False),
            ("22:00", "06:00", False),
            ("00:00", "00:00", False),
            ("23:59", "00:00", False),
            ("09:00", "10:00", True),
            ("00:00", "23:59", True),
            ("09:00", "09:00", True),
            ("12:00", "12:00", True),
            ("23:59", "23:59", True),
        ],
    )
    def test_invalid_interval_durations(
        self,
        opening,
        closing,
        next_day,
    ):
        with pytest.raises(ValidationError):
            OperatingInterval.model_validate(
                make_interval(
                    opening,
                    closing,
                    next_day,
                )
            )

    @pytest.mark.parametrize(
        "field",
        ["opens_at", "closes_at"],
    )
    @pytest.mark.parametrize(
        "value",
        [
            "",
            "9:00",
            "24:00",
            "09:60",
            "09:00:00",
            " 09:00",
            "09:00 ",
            "invalid",
            None,
            900,
            True,
            [],
            {},
        ],
    )
    def test_invalid_time_fields(
        self,
        field,
        value,
    ):
        payload = make_interval()
        payload[field] = value

        with pytest.raises(ValidationError):
            OperatingInterval.model_validate(payload)

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", [], {}],
    )
    def test_strict_overnight_flag(self, value):
        payload = make_interval()
        payload["closes_next_day"] = value

        with pytest.raises(ValidationError):
            OperatingInterval.model_validate(payload)

    @pytest.mark.parametrize(
        "field",
        ["opens_at", "closes_at"],
    )
    def test_missing_required_field(self, field):
        payload = make_interval()
        del payload[field]

        with pytest.raises(ValidationError):
            OperatingInterval.model_validate(payload)

    def test_default_overnight_flag(self):
        interval = OperatingInterval(
            opens_at="09:00",
            closes_at="22:00",
        )

        assert interval.closes_next_day is False

    def test_extra_field_rejected(self):
        with pytest.raises(ValidationError):
            OperatingInterval.model_validate(
                {
                    **make_interval(),
                    "timezone": "Asia/Kolkata",
                }
            )

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("opens_at", "10:00"),
            ("closes_at", "23:00"),
            ("closes_next_day", True),
        ],
    )
    def test_immutable_fields(self, field, value):
        interval = OperatingInterval.model_validate(make_interval())

        assert_frozen(interval, field, value)

    def test_json_round_trip(self):
        interval = OperatingInterval.model_validate(
            make_interval("22:00", "06:00", True)
        )

        assert (
            OperatingInterval.model_validate_json(interval.model_dump_json())
            == interval
        )

    def test_serialized_fields(self):
        interval = OperatingInterval.model_validate(make_interval())

        assert interval.model_dump(mode="json") == (make_interval())


# ============================================================
# DailyOperatingHours
# ============================================================


class TestDailyOperatingHours:
    def test_closed_day(self):
        day = DailyOperatingHours.model_validate(closed_day())

        assert day.is_closed
        assert day.interval_count == 0
        assert day.total_operating_minutes == 0
        assert not day.has_overnight_intervals
        assert not day.is_full_day
        assert day.to_minute_ranges() == ()

    @pytest.mark.parametrize(
        "container",
        [list, tuple],
    )
    def test_interval_container_normalization(
        self,
        container,
    ):
        day = DailyOperatingHours.model_validate(
            {
                "is_closed": False,
                "intervals": container(
                    [
                        make_interval(),
                    ]
                ),
            }
        )

        assert isinstance(day.intervals, tuple)
        assert day.interval_count == 1
        assert day.total_operating_minutes == 780

    def test_existing_interval_instance(self):
        interval = OperatingInterval.model_validate(make_interval())

        day = DailyOperatingHours.model_validate(
            {
                "is_closed": False,
                "intervals": [interval],
            }
        )

        assert day.intervals[0] == interval

    def test_sorting(self):
        day = DailyOperatingHours.model_validate(
            open_day(
                make_interval("18:00", "22:00"),
                make_interval("09:00", "12:00"),
                make_interval("14:00", "16:00"),
            )
        )

        assert day.to_minute_ranges() == (
            (540, 720),
            (840, 960),
            (1080, 1320),
        )

        assert day.interval_count == 3
        assert day.total_operating_minutes == 540

    def test_adjacent_intervals(self):
        day = DailyOperatingHours.model_validate(
            open_day(
                make_interval("09:00", "12:00"),
                make_interval("12:00", "22:00"),
            )
        )

        assert day.total_operating_minutes == 780

    def test_overnight_interval(self):
        day = DailyOperatingHours.model_validate(
            open_day(make_interval("22:00", "06:00", True))
        )

        assert day.has_overnight_intervals
        assert day.total_operating_minutes == 480
        assert day.to_minute_ranges() == ((1320, 1800),)

    def test_full_day(self):
        day = DailyOperatingHours.model_validate(
            open_day(make_interval("00:00", "00:00", True))
        )

        assert day.is_full_day
        assert day.total_operating_minutes == 1440

    def test_split_full_day_not_canonical(self):
        day = DailyOperatingHours.model_validate(
            open_day(
                make_interval("00:00", "12:00"),
                make_interval("12:00", "00:00", True),
            )
        )

        assert day.total_operating_minutes == 1440
        assert not day.is_full_day

    @pytest.mark.parametrize(
        "count",
        range(1, MAX_DAILY_INTERVALS + 1),
    )
    def test_supported_interval_counts(self, count):
        intervals = [
            make_interval(
                minute_to_time(index * 60),
                minute_to_time(index * 60 + 30),
            )
            for index in range(count)
        ]

        day = DailyOperatingHours.model_validate(open_day(*intervals))

        assert day.interval_count == count
        assert day.total_operating_minutes == count * 30

    def test_excessive_interval_count(self):
        intervals = [
            make_interval(
                minute_to_time(index * 60),
                minute_to_time(index * 60 + 30),
            )
            for index in range(13)
        ]

        with pytest.raises(ValidationError):
            DailyOperatingHours.model_validate(open_day(*intervals))

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"is_closed": True},
            {"intervals": []},
            {"is_closed": False, "intervals": []},
            {
                "is_closed": True,
                "intervals": [make_interval()],
            },
            {
                "is_closed": True,
                "intervals": None,
            },
            {
                "is_closed": True,
                "intervals": {},
            },
            {
                "is_closed": True,
                "intervals": "",
            },
            {
                "is_closed": True,
                "intervals": 1,
            },
            {
                "is_closed": False,
                "intervals": [None],
            },
            {
                "is_closed": False,
                "intervals": [{}],
            },
            {
                "is_closed": True,
                "intervals": [],
                "timezone": "UTC",
            },
        ],
    )
    def test_invalid_daily_payloads(self, payload):
        with pytest.raises(ValidationError):
            DailyOperatingHours.model_validate(payload)

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", [], {}],
    )
    def test_strict_closed_flag(self, value):
        with pytest.raises(ValidationError):
            DailyOperatingHours.model_validate(
                {
                    "is_closed": value,
                    "intervals": [],
                }
            )

    @pytest.mark.parametrize(
        "intervals",
        [
            [
                make_interval("09:00", "12:00"),
                make_interval("09:00", "12:00"),
            ],
            [
                make_interval("09:00", "12:00"),
                make_interval("11:59", "14:00"),
            ],
            [
                make_interval("09:00", "22:00"),
                make_interval("12:00", "14:00"),
            ],
            [
                make_interval("22:00", "06:00", True),
                make_interval("23:00", "07:00", True),
            ],
            [
                make_interval("00:00", "00:00", True),
                make_interval("09:00", "10:00"),
            ],
        ],
    )
    def test_daily_overlaps(self, intervals):
        with pytest.raises(ValidationError):
            DailyOperatingHours.model_validate(open_day(*intervals))

    def test_daily_serialization(self):
        payload = open_day(make_interval())

        day = DailyOperatingHours.model_validate(payload)

        assert day.to_storage_dict() == payload

        assert isinstance(
            day.model_dump()["intervals"],
            tuple,
        )

        assert isinstance(
            day.model_dump(mode="json")["intervals"],
            list,
        )

        assert DailyOperatingHours.model_validate_json(day.model_dump_json()) == day

    def test_daily_immutability(self):
        day = DailyOperatingHours.model_validate(open_day(make_interval()))

        assert_frozen(day, "is_closed", True)
        assert_frozen(day, "intervals", ())
        assert_frozen(
            day.intervals[0],
            "opens_at",
            "10:00",
        )


# ============================================================
# WeeklyOperatingHours
# ============================================================


class TestWeeklyOperatingHours:
    def test_all_closed(self):
        week = WeeklyOperatingHours.model_validate(empty_week())

        assert week.is_all_closed
        assert week.open_day_count == 0
        assert week.closed_day_count == 7
        assert week.total_interval_count == 0
        assert week.total_operating_minutes == 0
        assert week.open_weekdays == ()
        assert week.closed_weekdays == WEEKDAY_ORDER
        assert not week.is_24_7
        assert not week.has_overnight_intervals
        assert not week.has_continuous_weekly_coverage
        assert week.calendar_open_day_count == 0
        assert week.calendar_closed_day_count == 7
        assert week.to_weekly_minute_ranges() == ()

    def test_standard_schedule(self):
        week = WeeklyOperatingHours.model_validate(standard_week())

        assert week.open_weekdays == (Weekday.MONDAY,)

        assert week.closed_weekdays == (WEEKDAY_ORDER[1:])

        assert week.open_day_count == 1
        assert week.closed_day_count == 6
        assert week.total_interval_count == 1
        assert week.total_operating_minutes == 780
        assert not week.is_all_closed

        assert week.to_weekly_minute_ranges() == ((540, 1320),)

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_weekday_retrieval(self, weekday):
        week = WeeklyOperatingHours.model_validate(empty_week())

        assert week.get_day(weekday) == getattr(
            week,
            weekday.value,
        )

        assert week.get_day(weekday.value) == (week.get_day(weekday))

    @pytest.mark.parametrize(
        "weekday",
        [
            "",
            "Monday",
            "MONDAY",
            "mon",
            "holiday",
            None,
            True,
            1,
            [],
            {},
        ],
    )
    def test_invalid_weekday(self, weekday):
        week = WeeklyOperatingHours.model_validate(empty_week())

        with pytest.raises(ValueError):
            week.get_day(weekday)

        with pytest.raises(ValueError):
            week.get_calendar_day_ranges(weekday)

    def test_iter_days(self):
        week = WeeklyOperatingHours.model_validate(empty_week())

        assert tuple(day for day, _ in week.iter_days()) == WEEKDAY_ORDER

        assert all(
            isinstance(schedule, DailyOperatingHours)
            for _, schedule in week.iter_days()
        )

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_missing_weekday(self, weekday):
        payload = empty_week()
        del payload[weekday.value]

        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_null_weekday(self, weekday):
        payload = empty_week()
        payload[weekday.value] = None

        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    @pytest.mark.parametrize(
        "payload",
        [None, {}, [], "", True, 123],
    )
    def test_invalid_weekly_payload(self, payload):
        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    def test_unknown_weekday(self):
        payload = empty_week()
        payload["holiday"] = closed_day()

        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    def test_maximum_weekly_intervals(self):
        payload = {
            day.value: open_day(
                *[
                    make_interval(
                        minute_to_time(index * 60),
                        minute_to_time(index * 60 + 30),
                    )
                    for index in range(12)
                ]
            )
            for day in WEEKDAY_ORDER
        }

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.total_interval_count == 84
        assert week.total_operating_minutes == 2520

    def test_continuous_week(self):
        week = WeeklyOperatingHours.model_validate(continuous_week())

        assert week.is_24_7
        assert week.has_continuous_weekly_coverage
        assert week.total_operating_minutes == 10080
        assert week.calendar_open_day_count == 7
        assert week.calendar_closed_day_count == 0

    def test_noncanonical_continuous_week(self):
        payload = {
            day.value: open_day(
                make_interval("00:00", "12:00"),
                make_interval("12:00", "00:00", True),
            )
            for day in WEEKDAY_ORDER
        }

        week = WeeklyOperatingHours.model_validate(payload)

        assert not week.is_24_7
        assert week.has_continuous_weekly_coverage
        assert week.total_operating_minutes == 10080

    def test_weekly_serialization(self):
        payload = standard_week()

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.to_storage_dict() == payload

        assert WeeklyOperatingHours.model_validate_json(week.model_dump_json()) == week

        assert WeeklyOperatingHours.model_validate(week) == week

    def test_weekly_immutability(self):
        week = WeeklyOperatingHours.model_validate(standard_week())

        assert_frozen(
            week,
            "monday",
            DailyOperatingHours.model_validate(closed_day()),
        )


# ============================================================
# Cross-day overlap validation
# ============================================================


class TestCrossDayOperatingHours:
    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    @pytest.mark.parametrize(
        "opening",
        ["00:00", "04:00", "05:59"],
    )
    def test_cross_day_overlap(
        self,
        index,
        opening,
    ):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        payload = empty_week()

        payload[weekday.value] = open_day(make_interval("22:00", "06:00", True))

        payload[following.value] = open_day(make_interval(opening, "12:00"))

        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    @pytest.mark.parametrize(
        "opening",
        ["06:00", "06:01", "09:00"],
    )
    def test_cross_day_adjacency_and_gaps(
        self,
        index,
        opening,
    ):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        payload = empty_week()

        payload[weekday.value] = open_day(make_interval("22:00", "06:00", True))

        payload[following.value] = open_day(make_interval(opening, "12:00"))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.total_operating_minutes == (480 + 720 - time_to_minutes(opening))

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_closed_day_carryover(self, index):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        payload = empty_week()

        payload[weekday.value] = open_day(make_interval("22:00", "06:00", True))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.get_day(following).is_closed

        assert week.has_calendar_day_operation(following)

        assert week.get_calendar_day_operating_minutes(following) == 360

        assert week.get_calendar_day_ranges(following) == ((0, 360),)

        assert week.open_day_count == 1
        assert week.calendar_open_day_count == 2

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_full_day_adjacency(self, index):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        payload = empty_week()

        payload[weekday.value] = open_day(make_interval("00:00", "00:00", True))

        payload[following.value] = open_day(make_interval("00:00", "12:00"))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.total_operating_minutes == 2160

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_overnight_conflicts_with_full_day(
        self,
        index,
    ):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        payload = empty_week()

        payload[weekday.value] = open_day(make_interval("23:00", "00:01", True))

        payload[following.value] = open_day(make_interval("00:00", "00:00", True))

        with pytest.raises(ValidationError):
            WeeklyOperatingHours.model_validate(payload)

    def test_sunday_week_normalization(self):
        payload = empty_week()

        payload["sunday"] = open_day(make_interval("22:00", "06:00", True))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.to_weekly_minute_ranges() == (
            (0, 360),
            (9960, 10080),
        )

    def test_sunday_closes_exactly_at_midnight(self):
        payload = empty_week()

        payload["sunday"] = open_day(make_interval("22:00", "00:00", True))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.to_weekly_minute_ranges() == ((9960, 10080),)

        assert not week.has_calendar_day_operation("monday")

    def test_calendar_day_multiple_ranges(self):
        payload = standard_week()

        payload["sunday"] = open_day(make_interval("22:00", "06:00", True))

        week = WeeklyOperatingHours.model_validate(payload)

        assert week.get_calendar_day_ranges("monday") == (
            (0, 360),
            (540, 1320),
        )

        assert week.get_calendar_day_operating_minutes("monday") == 1140

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_closed_calendar_day(self, weekday):
        week = WeeklyOperatingHours.model_validate(empty_week())

        assert week.get_calendar_day_ranges(weekday) == ()

        assert week.get_calendar_day_operating_minutes(weekday) == 0

        assert not week.has_calendar_day_operation(weekday)


# ============================================================
# PartialWeeklyOperatingHours
# ============================================================


class TestPartialWeeklyOperatingHours:
    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_single_weekday_patch(self, weekday):
        payload = {
            weekday.value: open_day(make_interval()),
        }

        partial = PartialWeeklyOperatingHours.model_validate(payload)

        assert partial.to_patch_dict() == payload

        assert partial.model_fields_set == {
            weekday.value,
        }

    def test_multiple_weekdays(self):
        payload = {
            "monday": closed_day(),
            "friday": open_day(make_interval()),
        }

        partial = PartialWeeklyOperatingHours.model_validate(payload)

        assert partial.to_patch_dict() == payload

    def test_all_weekdays(self):
        partial = PartialWeeklyOperatingHours.model_validate(empty_week())

        assert len(partial.to_patch_dict()) == 7

    def test_empty_patch(self):
        with pytest.raises(ValidationError):
            PartialWeeklyOperatingHours.model_validate({})

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_null_weekday(self, weekday):
        with pytest.raises(ValidationError):
            PartialWeeklyOperatingHours.model_validate(
                {
                    weekday.value: None,
                }
            )

    @pytest.mark.parametrize(
        "key",
        ["Monday", "mon", "holiday", "timezone"],
    )
    def test_unknown_weekday(self, key):
        with pytest.raises(ValidationError):
            PartialWeeklyOperatingHours.model_validate(
                {
                    key: closed_day(),
                }
            )

    def test_immutable_partial_schedule(self):
        partial = PartialWeeklyOperatingHours.model_validate(
            {
                "monday": closed_day(),
            }
        )

        assert_frozen(
            partial,
            "monday",
            None,
        )


# ============================================================
# OperatingHoursUpdate
# ============================================================


class TestOperatingHoursUpdate:
    def test_replace_unconfigured_schedule(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "replace",
                "operating_hours": standard_week(),
            }
        )

        result = request.apply_to(None)

        assert isinstance(
            result,
            WeeklyOperatingHours,
        )

        assert result.to_storage_dict() == (standard_week())

    def test_replace_existing_schedule(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "replace",
                "operating_hours": continuous_week(),
            }
        )

        result = request.apply_to(standard_week())

        assert result.is_24_7

    def test_replace_storage_payload(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "replace",
                "operating_hours": standard_week(),
            }
        )

        assert request.to_update_dict(None) == {
            "operating_hours": standard_week(),
        }

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_patch_each_weekday(self, weekday):
        existing = empty_week()

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    weekday.value: open_day(make_interval()),
                },
            }
        )

        result = request.apply_to(existing)

        assert result.open_weekdays == (weekday,)

        assert existing == empty_week()

    def test_patch_existing_weekly_model(self):
        existing = WeeklyOperatingHours.model_validate(standard_week())

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "friday": open_day(make_interval()),
                },
            }
        )

        result = request.apply_to(existing)

        assert result.open_day_count == 2
        assert existing.open_day_count == 1

    def test_patch_all_seven_weekdays(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": empty_week(),
            }
        )

        assert request.apply_to(standard_week()).is_all_closed

    def test_patch_weekly_model_input(self):
        schedule = WeeklyOperatingHours.model_validate(empty_week())

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": schedule,
            }
        )

        assert request.apply_to(standard_week()).is_all_closed

    def test_close_existing_day(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": closed_day(),
                },
            }
        )

        assert request.apply_to(standard_week()).is_all_closed

    @pytest.mark.parametrize(
        "existing",
        [None, empty_week(), standard_week()],
    )
    def test_clear_operation(self, existing):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "clear",
            }
        )

        assert request.apply_to(existing) is None

        assert request.to_update_dict(existing) == {
            "operating_hours": None,
        }

        assert request.to_request_dict() == {
            "operation": "clear",
        }

    def test_patch_unconfigured_schedule(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": closed_day(),
                },
            }
        )

        with pytest.raises(
            ValueError,
            match="unconfigured",
        ):
            request.apply_to(None)

    @pytest.mark.parametrize(
        "existing",
        [{}, [], "", True, 123],
    )
    def test_patch_invalid_existing_schedule(
        self,
        existing,
    ):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": closed_day(),
                },
            }
        )

        with pytest.raises(ValidationError):
            request.apply_to(existing)

    @pytest.mark.parametrize(
        "operation",
        [
            None,
            "",
            "REPLACE",
            "PATCH",
            "CLEAR",
            "delete",
            "update",
            True,
            1,
            [],
            {},
        ],
    )
    def test_invalid_operation(self, operation):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": operation,
                }
            )

    def test_missing_operation(self):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate({})

    @pytest.mark.parametrize(
        "operation",
        ["replace", "patch"],
    )
    def test_missing_schedule(self, operation):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": operation,
                }
            )

    @pytest.mark.parametrize(
        "operation",
        ["replace", "patch"],
    )
    @pytest.mark.parametrize(
        "value",
        [None, {}, [], "", True, 123],
    )
    def test_invalid_schedule(
        self,
        operation,
        value,
    ):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": operation,
                    "operating_hours": value,
                }
            )

    @pytest.mark.parametrize(
        "weekday",
        WEEKDAY_ORDER,
    )
    def test_incomplete_replace(self, weekday):
        payload = empty_week()
        del payload[weekday.value]

        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": "replace",
                    "operating_hours": payload,
                }
            )

    @pytest.mark.parametrize(
        "value",
        [None, {}, [], "", True, empty_week()],
    )
    def test_clear_with_schedule(self, value):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": "clear",
                    "operating_hours": value,
                }
            )

    @pytest.mark.parametrize(
        "field",
        [
            "id",
            "restaurant_id",
            "name",
            "slug",
            "timezone",
            "country",
            "currency",
            "tax_rate",
            "tax_enabled",
            "gstin",
            "is_active",
            "created_at",
            "updated_at",
            "owner_id",
        ],
    )
    def test_protected_fields(self, field):
        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": "clear",
                    field: "invalid",
                }
            )

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_patch_cross_day_conflict(self, index):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        existing = empty_week()

        existing[weekday.value] = open_day(make_interval("22:00", "06:00", True))

        original = deepcopy(existing)

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    following.value: open_day(make_interval("04:00", "12:00")),
                },
            }
        )

        with pytest.raises(ValidationError):
            request.apply_to(existing)

        assert existing == original

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_reverse_patch_conflict(self, index):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        existing = empty_week()

        existing[following.value] = open_day(make_interval("04:00", "12:00"))

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    weekday.value: open_day(
                        make_interval(
                            "22:00",
                            "06:00",
                            True,
                        )
                    ),
                },
            }
        )

        with pytest.raises(ValidationError):
            request.to_update_dict(existing)

    @pytest.mark.parametrize(
        "index",
        range(DAYS_PER_WEEK),
    )
    def test_patch_exact_adjacency(self, index):
        weekday = WEEKDAY_ORDER[index]
        following = WEEKDAY_ORDER[(index + 1) % 7]

        existing = empty_week()

        existing[weekday.value] = open_day(make_interval("22:00", "06:00", True))

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    following.value: open_day(make_interval("06:00", "12:00")),
                },
            }
        )

        assert request.apply_to(existing).total_operating_minutes == 840

    def test_conflicting_replace(self):
        payload = empty_week()

        payload["sunday"] = open_day(make_interval("22:00", "06:00", True))

        payload["monday"] = open_day(make_interval("04:00", "12:00"))

        with pytest.raises(ValidationError):
            OperatingHoursUpdate.model_validate(
                {
                    "operation": "replace",
                    "operating_hours": payload,
                }
            )

    def test_update_request_round_trip(self):
        payload = {
            "operation": "patch",
            "operating_hours": {
                "monday": open_day(make_interval()),
            },
        }

        request = OperatingHoursUpdate.model_validate(payload)

        serialized = request.to_request_dict()

        assert serialized == payload

        restored = OperatingHoursUpdate.model_validate_json(json.dumps(serialized))

        assert restored == request

    def test_update_immutability(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "clear",
            }
        )

        assert_frozen(
            request,
            "operation",
            "replace",
        )

        assert_frozen(
            request,
            "operating_hours",
            empty_week(),
        )


# ============================================================
# OperatingHoursResponse
# ============================================================


class TestOperatingHoursResponse:
    @pytest.mark.parametrize(
        "schedule",
        [
            None,
            empty_week(),
            standard_week(),
            continuous_week(),
        ],
    )
    def test_valid_response(self, schedule):
        payload = make_response_payload(schedule)

        response = OperatingHoursResponse.model_validate(payload)

        assert response.id == payload["id"]
        assert response.timezone == payload["timezone"]
        assert response.updated_at == payload["updated_at"]

        assert response.is_configured is (schedule is not None)

        assert response.model_dump(mode="json")["operating_hours"] == schedule

    @pytest.mark.parametrize(
        "timezone_name",
        [
            "UTC",
            "Asia/Kolkata",
            "Asia/Tokyo",
            "Europe/London",
            "America/New_York",
            "Australia/Sydney",
        ],
    )
    def test_valid_timezone(self, timezone_name):
        payload = make_response_payload()
        payload["timezone"] = timezone_name

        response = OperatingHoursResponse.model_validate(payload)

        assert response.timezone == timezone_name

    @pytest.mark.parametrize(
        "timezone_name",
        [
            None,
            "",
            "Invalid/Timezone",
            "asia/kolkata",
            " Asia/Kolkata",
            "Asia/Kolkata ",
            123,
            True,
            "A" * 101,
        ],
    )
    def test_invalid_timezone(self, timezone_name):
        payload = make_response_payload()
        payload["timezone"] = timezone_name

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    @pytest.mark.parametrize(
        "field",
        [
            "id",
            "timezone",
            "operating_hours",
            "updated_at",
        ],
    )
    def test_required_fields(self, field):
        payload = make_response_payload()
        del payload[field]

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    @pytest.mark.parametrize(
        "value",
        [None, "", "invalid", 123, True],
    )
    def test_invalid_uuid(self, value):
        payload = make_response_payload()
        payload["id"] = value

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "invalid",
            datetime(2026, 1, 1),
            123,
        ],
    )
    def test_invalid_timestamp(self, value):
        payload = make_response_payload()
        payload["updated_at"] = value

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    @pytest.mark.parametrize(
        "value",
        [
            {},
            [],
            [1, 2],
            "",
            "null",
            True,
            123,
            1.5,
            {"monday": closed_day()},
        ],
    )
    def test_invalid_persisted_schedule(self, value):
        payload = make_response_payload(value)

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    def test_persisted_overlap_rejected(self):
        schedule = empty_week()

        schedule["sunday"] = open_day(make_interval("22:00", "06:00", True))

        schedule["monday"] = open_day(make_interval("04:00", "12:00"))

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(make_response_payload(schedule))

    @pytest.mark.parametrize(
        "field",
        [
            "name",
            "slug",
            "tax_rate",
            "is_active",
            "operation",
            "is_configured",
        ],
    )
    def test_unexpected_fields(self, field):
        payload = make_response_payload()
        payload[field] = True

        with pytest.raises(ValidationError):
            OperatingHoursResponse.model_validate(payload)

    def test_response_json_round_trip(self):
        response = OperatingHoursResponse.model_validate(
            make_response_payload(standard_week())
        )

        restored = OperatingHoursResponse.model_validate_json(
            response.model_dump_json()
        )

        assert restored == response

    def test_response_serialized_fields(self):
        response = OperatingHoursResponse.model_validate(make_response_payload())

        assert set(response.model_dump(mode="json")) == {
            "id",
            "timezone",
            "operating_hours",
            "updated_at",
        }

    def test_response_immutability(self):
        response = OperatingHoursResponse.model_validate(make_response_payload())

        assert_frozen(
            response,
            "timezone",
            "UTC",
        )


# ============================================================
# ORM compatibility
# ============================================================


class TestOperatingHoursORMCompatibility:
    def test_jsonb_column_metadata(self):
        column = Restaurant.__table__.columns["operating_hours"]

        assert isinstance(column.type, JSONB)
        assert column.nullable
        assert column.type.none_as_null
        assert column.default is None
        assert column.server_default is None

    @pytest.mark.parametrize(
        "schedule",
        [
            None,
            empty_week(),
            standard_week(),
            continuous_week(),
        ],
    )
    def test_orm_response(self, schedule):
        restaurant = Restaurant(**make_response_payload(schedule))

        response = OperatingHoursResponse.model_validate(restaurant)

        assert response.id == restaurant.id

        assert response.model_dump(mode="json")["operating_hours"] == schedule

    def test_orm_update_field_isolation(self):
        restaurant = Restaurant(
            id=uuid4(),
            name="Test Restaurant",
            slug="test-restaurant",
            timezone="Asia/Kolkata",
            country="IN",
            currency="INR",
            tax_enabled=True,
            tax_rate=Decimal("5.00"),
            is_active=True,
            operating_hours=None,
            updated_at=datetime.now(timezone.utc),
        )

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "replace",
                "operating_hours": standard_week(),
            }
        )

        payload = request.to_update_dict(restaurant.operating_hours)

        assert set(payload) == {
            "operating_hours",
        }

        restaurant.operating_hours = payload["operating_hours"]

        assert restaurant.operating_hours == (standard_week())

        assert restaurant.name == "Test Restaurant"
        assert restaurant.slug == "test-restaurant"
        assert restaurant.timezone == "Asia/Kolkata"
        assert restaurant.country == "IN"
        assert restaurant.currency == "INR"
        assert restaurant.tax_enabled is True
        assert restaurant.tax_rate == Decimal("5.00")
        assert restaurant.is_active is True

    def test_jsonb_storage_round_trip(self):
        week = WeeklyOperatingHours.model_validate(standard_week())

        encoded = json.dumps(
            week.to_storage_dict(),
            allow_nan=False,
        )

        decoded = json.loads(encoded)

        assert WeeklyOperatingHours.model_validate(decoded) == week


# ============================================================
# JSON Schema contracts
# ============================================================


class TestOperatingHoursJSONSchema:
    @pytest.mark.parametrize(
        "model",
        [
            OperatingInterval,
            DailyOperatingHours,
            WeeklyOperatingHours,
            PartialWeeklyOperatingHours,
            OperatingHoursUpdate,
            OperatingHoursResponse,
        ],
    )
    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_schema_generation(self, model, mode):
        schema = model.model_json_schema(mode=mode)

        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_interval_schema(self, mode):
        schema = OperatingInterval.model_json_schema(mode=mode)

        assert set(schema["properties"]) == {
            "opens_at",
            "closes_at",
            "closes_next_day",
        }

        assert set(schema["required"]) == {
            "opens_at",
            "closes_at",
        }

        assert schema["properties"]["closes_next_day"]["default"] is False

    def test_daily_schema(self):
        schema = DailyOperatingHours.model_json_schema()

        assert set(schema["required"]) == {
            "is_closed",
            "intervals",
        }

        assert schema["properties"]["intervals"]["maxItems"] == MAX_DAILY_INTERVALS

    def test_weekly_schema(self):
        schema = WeeklyOperatingHours.model_json_schema()

        assert set(schema["required"]) == {day.value for day in WEEKDAY_ORDER}

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_partial_schema(self, mode):
        schema = PartialWeeklyOperatingHours.model_json_schema(mode=mode)

        assert schema["minProperties"] == 1
        assert not schema.get("required")

        for weekday in WEEKDAY_ORDER:
            definition = schema["properties"][weekday.value]

            assert definition["$ref"] == ("#/$defs/DailyOperatingHours")

            assert "default" not in definition

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_update_schema(self, mode):
        schema = OperatingHoursUpdate.model_json_schema(mode=mode)

        assert schema["required"] == ["operation"]
        assert len(schema["oneOf"]) == 3

        replace, patch, clear = schema["oneOf"]

        assert replace["properties"]["operation"]["const"] == "replace"

        assert patch["properties"]["operation"]["const"] == "patch"

        assert clear["properties"]["operation"]["const"] == "clear"

        assert (
            replace["properties"]["operating_hours"]["$ref"]
            == "#/$defs/WeeklyOperatingHours"
        )

        assert (
            patch["properties"]["operating_hours"]["$ref"]
            == "#/$defs/PartialWeeklyOperatingHours"
        )

        assert set(replace["required"]) == {
            "operation",
            "operating_hours",
        }

        assert set(patch["required"]) == {
            "operation",
            "operating_hours",
        }

        assert clear["not"]["required"] == [
            "operating_hours",
        ]

    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_response_schema(self, mode):
        schema = OperatingHoursResponse.model_json_schema(mode=mode)

        assert set(schema["required"]) == {
            "id",
            "timezone",
            "operating_hours",
            "updated_at",
        }

        properties = schema["properties"]

        assert properties["id"]["format"] == "uuid"

        assert properties["updated_at"]["format"] == ("date-time")

        alternatives = properties["operating_hours"]["anyOf"]

        assert any(item.get("type") == "null" for item in alternatives)

        assert any(
            item.get("$ref") == "#/$defs/WeeklyOperatingHours" for item in alternatives
        )

    @pytest.mark.parametrize(
        "model",
        [
            WeeklyOperatingHours,
            PartialWeeklyOperatingHours,
            OperatingHoursUpdate,
            OperatingHoursResponse,
        ],
    )
    @pytest.mark.parametrize(
        "mode",
        ["validation", "serialization"],
    )
    def test_reference_integrity(self, model, mode):
        schema = model.model_json_schema(mode=mode)

        def walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "$ref":
                        yield value
                    else:
                        yield from walk(value)

            elif isinstance(node, list):
                for item in node:
                    yield from walk(item)

        references = list(walk(schema))

        assert references

        for reference in references:
            assert reference.startswith("#/")

            target = schema

            for part in reference[2:].split("/"):
                key = part.replace("~1", "/").replace("~0", "~")

                target = target[key]

            assert isinstance(target, dict)


# ============================================================
# Storage and mutation isolation
# ============================================================


class TestOperatingHoursStorageIsolation:
    def test_daily_input_isolation(self):
        payload = open_day(make_interval())

        day = DailyOperatingHours.model_validate(payload)

        payload["intervals"][0]["opens_at"] = "10:00"

        assert day.intervals[0].opens_at == "09:00"

    def test_weekly_input_isolation(self):
        payload = standard_week()

        week = WeeklyOperatingHours.model_validate(payload)

        payload["monday"]["intervals"][0]["opens_at"] = "10:00"

        assert week.monday.intervals[0].opens_at == ("09:00")

    def test_weekly_output_isolation(self):
        week = WeeklyOperatingHours.model_validate(standard_week())

        storage = week.to_storage_dict()

        storage["monday"]["intervals"].clear()

        assert week.monday.interval_count == 1

    def test_patch_input_isolation(self):
        payload = {
            "operation": "patch",
            "operating_hours": {
                "monday": open_day(make_interval()),
            },
        }

        request = OperatingHoursUpdate.model_validate(payload)

        payload["operating_hours"]["monday"]["intervals"][0]["opens_at"] = "10:00"

        assert request.operating_hours.monday.intervals[0].opens_at == "09:00"

    def test_patch_storage_isolation(self):
        existing = empty_week()

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": open_day(make_interval()),
                },
            }
        )

        result = request.apply_to(existing)

        storage = request.to_update_dict(existing)

        storage["operating_hours"]["monday"]["intervals"].clear()

        assert result.monday.interval_count == 1

        assert request.operating_hours.monday.interval_count == 1

        assert existing == empty_week()

    def test_repeated_patch_consistency(self):
        existing = empty_week()

        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": open_day(make_interval()),
                },
            }
        )

        assert request.apply_to(existing) == (request.apply_to(existing))

        first = request.to_update_dict(existing)
        second = request.to_update_dict(existing)

        assert first == second
        assert first is not second

        assert first["operating_hours"] is not (second["operating_hours"])

    def test_request_output_isolation(self):
        request = OperatingHoursUpdate.model_validate(
            {
                "operation": "patch",
                "operating_hours": {
                    "monday": open_day(make_interval()),
                },
            }
        )

        output = request.to_request_dict()

        output["operating_hours"]["monday"]["intervals"].clear()

        assert request.operating_hours.monday.interval_count == 1

    def test_response_output_isolation(self):
        response = OperatingHoursResponse.model_validate(
            make_response_payload(standard_week())
        )

        output = response.model_dump(mode="json")

        output["operating_hours"]["monday"]["intervals"].clear()

        assert response.operating_hours.monday.interval_count == 1


# ============================================================
# Independent reference algorithm
# ============================================================


def reference_has_overlap(payload):
    """Detect overlap using independent minute occupancy."""

    occupied = bytearray(7 * 24 * 60)

    for day_index, weekday in enumerate(WEEKDAY_ORDER):
        for interval in payload[weekday.value]["intervals"]:
            opening_hour, opening_minute = map(
                int,
                interval["opens_at"].split(":"),
            )

            closing_hour, closing_minute = map(
                int,
                interval["closes_at"].split(":"),
            )

            start = day_index * 1440 + opening_hour * 60 + opening_minute

            end = day_index * 1440 + closing_hour * 60 + closing_minute

            if interval["closes_next_day"]:
                end += 1440

            for minute in range(start, end):
                position = minute % 10080

                if occupied[position]:
                    return True

                occupied[position] = 1

    return False


def generate_reference_schedule(seed):
    """Generate deterministic valid daily configurations."""

    rng = random.Random(seed)

    payload = empty_week()

    for weekday in WEEKDAY_ORDER:
        if rng.random() < 0.35:
            continue

        opening = rng.randrange(1440)

        duration = rng.randint(
            1,
            1439,
        )

        closing = opening + duration

        next_day = closing >= 1440

        payload[weekday.value] = open_day(
            make_interval(
                minute_to_time(opening),
                minute_to_time(closing % 1440),
                next_day,
            )
        )

    return payload


class TestIndependentWeeklyReference:
    @pytest.mark.parametrize(
        "seed",
        range(500),
    )
    def test_reference_algorithm_agreement(
        self,
        seed,
    ):
        payload = generate_reference_schedule(seed)

        expected_overlap = reference_has_overlap(payload)

        if expected_overlap:
            with pytest.raises(ValidationError):
                WeeklyOperatingHours.model_validate(payload)

        else:
            week = WeeklyOperatingHours.model_validate(payload)

            assert week.total_operating_minutes <= 10080

            assert (
                sum(
                    week.get_calendar_day_operating_minutes(weekday)
                    for weekday in WEEKDAY_ORDER
                )
                == week.total_operating_minutes
            )

    def test_reference_accepts_all_closed(self):
        assert not reference_has_overlap(empty_week())

    def test_reference_accepts_continuous_week(self):
        assert not reference_has_overlap(continuous_week())

    def test_reference_rejects_sunday_overlap(self):
        payload = empty_week()

        payload["sunday"] = open_day(make_interval("22:00", "06:00", True))

        payload["monday"] = open_day(make_interval("05:59", "12:00"))

        assert reference_has_overlap(payload)

    def test_reference_accepts_exact_adjacency(self):
        payload = empty_week()

        payload["sunday"] = open_day(make_interval("22:00", "06:00", True))

        payload["monday"] = open_day(make_interval("06:00", "12:00"))

        assert not reference_has_overlap(payload)


class TestOperatingHoursCoverageGaps:
    """Exercise previously uncovered properties and defensive paths."""

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            (closed_day(), False),
            (open_day(make_interval()), True),
            (open_day(make_interval("22:00", "06:00", True)), True),
            (open_day(make_interval("00:00", "00:00", True)), True),
        ],
    )
    def test_daily_is_open_property(self, payload, expected):
        day = DailyOperatingHours.model_validate(payload)
        assert day.is_open is expected
        assert day.is_open is not day.is_closed

    @pytest.mark.parametrize(
        "alternatives",
        [
            [{"type": "string"}, {"type": "integer"}],
            [{"type": "object"}, {"type": "array"}],
            [{"$ref": "#/$defs/First"}, {"$ref": "#/$defs/Second"}],
            [{"type": "string"}, {"type": "integer"}, {"type": "boolean"}],
        ],
    )
    def test_partial_schema_multiple_alternatives(self, alternatives):
        from app.schemas.operating_hours import (
            refine_partial_operating_hours_json_schema,
        )

        schema = {
            "properties": {
                "monday": {
                    "anyOf": [*alternatives, {"type": "null"}],
                    "default": None,
                    "description": "Monday operating hours.",
                }
            }
        }
        refine_partial_operating_hours_json_schema(schema)
        definition = schema["properties"]["monday"]
        assert schema["minProperties"] == 1
        assert definition["anyOf"] == alternatives
        assert "default" not in definition
        assert definition["description"] == "Monday operating hours."

    @pytest.mark.parametrize("reference_count", [0, 1, 3, 4])
    def test_invalid_schema_reference_count(self, reference_count):
        from app.schemas.operating_hours import (
            refine_operating_hours_update_json_schema,
        )

        references = [
            {"$ref": f"#/$defs/Schedule{index}"} for index in range(reference_count)
        ]
        schema = {
            "properties": {
                "operating_hours": {
                    "anyOf": [*references, {"type": "null"}],
                }
            }
        }
        with pytest.raises(
            ValueError, match="Expected two operating hours schema references"
        ):
            refine_operating_hours_update_json_schema(schema)
        assert "oneOf" not in schema

    @pytest.mark.parametrize(
        "invalid_schedule", ["invalid", 123, True, [], {}, object()]
    )
    def test_patch_validator_defensive_type_rejection(self, invalid_schedule):
        update = OperatingHoursUpdate.model_construct(
            operation="patch", operating_hours=invalid_schedule
        )
        assert "operating_hours" in update.model_fields_set
        validators = OperatingHoursUpdate.__pydantic_decorators__.model_validators
        names = [name for name, item in validators.items() if item.info.mode == "after"]
        assert len(names) == 1
        with pytest.raises(
            ValueError, match="Patch operation requires a nonempty weekday schedule"
        ):
            getattr(update, names[0])()

    @pytest.mark.parametrize(
        "invalid_schedule", [None, "invalid", 123, True, [], {}, object()]
    )
    def test_apply_patch_defensive_type_rejection(self, invalid_schedule):
        existing = WeeklyOperatingHours.model_validate(empty_week())
        original = existing.to_storage_dict()
        update = OperatingHoursUpdate.model_construct(
            operation="patch", operating_hours=invalid_schedule
        )
        with pytest.raises(
            ValueError, match="Patch operation requires operating_hours"
        ):
            update.apply_to(existing)
        assert existing.to_storage_dict() == original
