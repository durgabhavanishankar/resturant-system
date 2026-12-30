"""Pydantic schemas for restaurant operating hours."""

import re
from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.validators import validate_timezone

# ============================================================
# Operating hours constants
# ============================================================

MINUTES_PER_HOUR = 60
HOURS_PER_DAY = 24
DAYS_PER_WEEK = 7

MINUTES_PER_DAY = MINUTES_PER_HOUR * HOURS_PER_DAY
MINUTES_PER_WEEK = MINUTES_PER_DAY * DAYS_PER_WEEK

MAX_DAILY_INTERVALS = 12

TIME_PATTERN = r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
TIME_REGEX = re.compile(TIME_PATTERN)


# ============================================================
# Weekday enumeration
# ============================================================


class Weekday(StrEnum):
    """Supported restaurant operating weekdays."""

    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


WEEKDAY_ORDER = tuple(Weekday)


# ============================================================
# Operating time type
# ============================================================

OperatingTime = Annotated[
    str,
    Field(
        strict=True,
        min_length=5,
        max_length=5,
        pattern=TIME_PATTERN,
    ),
]


# ============================================================
# Time conversion utility
# ============================================================


def time_to_minutes(value: str) -> int:
    """Convert a strict HH:MM time into minutes after midnight."""

    if not isinstance(value, str):
        raise ValueError("Operating time must be a string.")

    if TIME_REGEX.fullmatch(value) is None:
        raise ValueError("Operating time must use the HH:MM format.")

    hours, minutes = value.split(":")

    return int(hours) * MINUTES_PER_HOUR + int(minutes)


# ============================================================
# Operating interval schema
# ============================================================


class OperatingInterval(BaseModel):
    """Represent one restaurant operating interval."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
    )

    opens_at: OperatingTime = Field(
        description=("Opening time in restaurant-local 24-hour HH:MM format."),
        examples=["09:00", "18:00", "00:00"],
    )

    closes_at: OperatingTime = Field(
        description=("Closing time in restaurant-local 24-hour HH:MM format."),
        examples=["22:00", "02:00", "00:00"],
    )

    closes_next_day: bool = Field(
        default=False,
        strict=True,
        description=("Whether the interval closes on the following calendar day."),
        examples=[False, True],
    )

    @property
    def start_minute(self) -> int:
        """Return opening minutes relative to the start day."""

        return time_to_minutes(self.opens_at)

    @property
    def end_minute(self) -> int:
        """Return closing minutes relative to the start day."""

        closing = time_to_minutes(self.closes_at)

        if self.closes_next_day:
            closing += MINUTES_PER_DAY

        return closing

    @property
    def duration_minutes(self) -> int:
        """Return the configured wall-clock interval duration."""

        return self.end_minute - self.start_minute

    @property
    def is_overnight(self) -> bool:
        """Return whether closing occurs on the next day."""

        return self.closes_next_day

    @property
    def is_full_day(self) -> bool:
        """Return whether the interval covers a full day."""

        return self.duration_minutes == MINUTES_PER_DAY

    def to_minute_range(self) -> tuple[int, int]:
        """Return the half-open interval boundaries."""

        return (
            self.start_minute,
            self.end_minute,
        )

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        """Validate interval duration and full-day semantics."""

        duration = self.duration_minutes

        if duration <= 0:
            raise ValueError(
                "Closing time must occur after opening time. "
                "Use closes_next_day=True for overnight intervals."
            )

        if duration > MINUTES_PER_DAY:
            raise ValueError("Operating intervals cannot exceed 24 hours.")

        if duration == MINUTES_PER_DAY and self.opens_at != "00:00":
            raise ValueError(
                "Full-day operating intervals must use "
                "00:00 to 00:00 with closes_next_day=True."
            )

        return self


# ============================================================
# Daily operating hours schema
# ============================================================


class DailyOperatingHours(BaseModel):
    """Represent operating intervals beginning on one weekday."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    is_closed: bool = Field(
        strict=True,
        description=("Whether no new operating intervals begin on this weekday."),
    )

    intervals: tuple[OperatingInterval, ...] = Field(
        max_length=MAX_DAILY_INTERVALS,
        description=(
            "Operating intervals beginning on this weekday. "
            "A maximum of 12 intervals is supported."
        ),
    )

    @field_validator("intervals", mode="before")
    @classmethod
    def normalize_intervals(
        cls,
        value: Any,
    ) -> tuple[Any, ...]:
        """Convert JSON arrays into immutable interval tuples."""

        if isinstance(value, list):
            return tuple(value)

        if isinstance(value, tuple):
            return value

        raise ValueError(
            "Operating intervals must be an array or tuple of operating intervals."
        )

    @model_validator(mode="after")
    def validate_daily_schedule(self) -> Self:
        """Validate daily schedule consistency and overlap."""

        if self.is_closed and self.intervals:
            raise ValueError("Closed days cannot contain operating intervals.")

        if not self.is_closed and not self.intervals:
            raise ValueError("Open days must contain at least one operating interval.")

        ordered_intervals = tuple(
            sorted(
                self.intervals,
                key=lambda interval: (
                    interval.start_minute,
                    interval.end_minute,
                ),
            )
        )

        for previous, current in zip(
            ordered_intervals,
            ordered_intervals[1:],
        ):
            if current.start_minute < previous.end_minute:
                raise ValueError(
                    "Daily operating intervals overlap: "
                    f"{previous.opens_at}-{previous.closes_at} "
                    "conflicts with "
                    f"{current.opens_at}-{current.closes_at}."
                )

        object.__setattr__(
            self,
            "intervals",
            ordered_intervals,
        )

        return self

    @property
    def interval_count(self) -> int:
        """Return the number of configured intervals."""

        return len(self.intervals)

    @property
    def total_operating_minutes(self) -> int:
        """Return the sum of configured interval durations."""

        return sum(interval.duration_minutes for interval in self.intervals)

    @property
    def has_overnight_intervals(self) -> bool:
        """Return whether any interval closes the next day."""

        return any(interval.is_overnight for interval in self.intervals)

    @property
    def is_full_day(self) -> bool:
        """Return whether the day has a canonical full-day interval."""

        return (
            not self.is_closed
            and self.interval_count == 1
            and self.intervals[0].is_full_day
        )

    @property
    def is_open(self) -> bool:
        """Return whether new operating intervals begin today."""

        return not self.is_closed

    def to_minute_ranges(
        self,
    ) -> tuple[tuple[int, int], ...]:
        """Return sorted daily operating minute ranges."""

        return tuple(interval.to_minute_range() for interval in self.intervals)

    def to_storage_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible daily schedule."""

        return self.model_dump(mode="json")


# ============================================================
# Weekly operating hours schema
# ============================================================


class WeeklyOperatingHours(BaseModel):
    """Represent a complete recurring restaurant weekly schedule."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    monday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Monday.",
    )

    tuesday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Tuesday.",
    )

    wednesday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Wednesday.",
    )

    thursday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Thursday.",
    )

    friday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Friday.",
    )

    saturday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Saturday.",
    )

    sunday: DailyOperatingHours = Field(
        description="Operating intervals beginning on Sunday.",
    )

    # ========================================================
    # Weekday retrieval
    # ========================================================

    def get_day(
        self,
        weekday: Weekday | str,
    ) -> DailyOperatingHours:
        """Return the schedule for a supported weekday."""

        if not isinstance(weekday, str):
            raise ValueError("Weekday must be a supported weekday name.")

        try:
            normalized = Weekday(weekday)

        except ValueError as exc:
            raise ValueError(f"Invalid weekday: {weekday!r}.") from exc

        return getattr(self, normalized.value)

    def iter_days(
        self,
    ) -> tuple[tuple[Weekday, DailyOperatingHours], ...]:
        """Return weekdays in Monday-to-Sunday order."""

        return tuple((weekday, self.get_day(weekday)) for weekday in WEEKDAY_ORDER)

    # ========================================================
    # Weekly minute normalization
    # ========================================================

    def _normalized_weekly_segments(
        self,
    ) -> tuple[tuple[int, int, Weekday, int], ...]:
        """Return normalized segments with source interval details."""

        segments: list[tuple[int, int, Weekday, int]] = []

        for day_index, (weekday, schedule) in enumerate(self.iter_days()):
            day_offset = day_index * MINUTES_PER_DAY

            for interval_index, interval in enumerate(
                schedule.intervals,
                start=1,
            ):
                start = day_offset + interval.start_minute

                end = day_offset + interval.end_minute

                if end <= MINUTES_PER_WEEK:
                    segments.append(
                        (
                            start,
                            end,
                            weekday,
                            interval_index,
                        )
                    )

                else:
                    # Portion remaining inside Sunday.

                    segments.append(
                        (
                            start,
                            MINUTES_PER_WEEK,
                            weekday,
                            interval_index,
                        )
                    )

                    # Portion carried into the next Monday.

                    segments.append(
                        (
                            0,
                            end - MINUTES_PER_WEEK,
                            weekday,
                            interval_index,
                        )
                    )

        return tuple(
            sorted(
                segments,
                key=lambda segment: (
                    segment[0],
                    segment[1],
                ),
            )
        )

    def to_weekly_minute_ranges(
        self,
    ) -> tuple[tuple[int, int], ...]:
        """Return sorted ranges inside the recurring week."""

        return tuple(
            (start, end) for start, end, _, _ in self._normalized_weekly_segments()
        )

    # ========================================================
    # Weekly overlap validation
    # ========================================================

    @model_validator(mode="after")
    def validate_weekly_schedule(self) -> Self:
        """Reject overlapping intervals across the recurring week."""

        segments = self._normalized_weekly_segments()

        for previous, current in zip(
            segments,
            segments[1:],
        ):
            (
                previous_start,
                previous_end,
                previous_day,
                previous_index,
            ) = previous

            (
                current_start,
                current_end,
                current_day,
                current_index,
            ) = current

            if current_start < previous_end:
                raise ValueError(
                    "Weekly operating intervals overlap: "
                    f"{previous_day.value} interval "
                    f"{previous_index} "
                    f"({previous_start}-{previous_end}) "
                    f"conflicts with "
                    f"{current_day.value} interval "
                    f"{current_index} "
                    f"({current_start}-{current_end})."
                )

        return self

    # ========================================================
    # Calendar-day operating ranges
    # ========================================================

    def get_calendar_day_ranges(
        self,
        weekday: Weekday | str,
    ) -> tuple[tuple[int, int], ...]:
        """Return actual operating ranges inside one calendar day."""

        self.get_day(weekday)

        normalized = Weekday(weekday)

        day_index = WEEKDAY_ORDER.index(normalized)

        day_start = day_index * MINUTES_PER_DAY

        day_end = day_start + MINUTES_PER_DAY

        ranges: list[tuple[int, int]] = []

        for start, end in self.to_weekly_minute_ranges():
            clipped_start = max(
                start,
                day_start,
            )

            clipped_end = min(
                end,
                day_end,
            )

            if clipped_start < clipped_end:
                ranges.append(
                    (
                        clipped_start - day_start,
                        clipped_end - day_start,
                    )
                )

        return tuple(ranges)

    def get_calendar_day_operating_minutes(
        self,
        weekday: Weekday | str,
    ) -> int:
        """Return operating minutes within one calendar day."""

        return sum(end - start for start, end in self.get_calendar_day_ranges(weekday))

    def has_calendar_day_operation(
        self,
        weekday: Weekday | str,
    ) -> bool:
        """Return whether any operation occurs on a calendar day."""

        return bool(self.get_calendar_day_ranges(weekday))

    # ========================================================
    # Weekly schedule properties
    # ========================================================

    @property
    def open_weekdays(self) -> tuple[Weekday, ...]:
        """Return weekdays on which new intervals begin."""

        return tuple(
            weekday for weekday, schedule in self.iter_days() if not schedule.is_closed
        )

    @property
    def closed_weekdays(self) -> tuple[Weekday, ...]:
        """Return weekdays without new operating intervals."""

        return tuple(
            weekday for weekday, schedule in self.iter_days() if schedule.is_closed
        )

    @property
    def open_day_count(self) -> int:
        """Return the number of configured opening weekdays."""

        return len(self.open_weekdays)

    @property
    def closed_day_count(self) -> int:
        """Return the number of configured closed weekdays."""

        return len(self.closed_weekdays)

    @property
    def total_interval_count(self) -> int:
        """Return the total number of weekly intervals."""

        return sum(schedule.interval_count for _, schedule in self.iter_days())

    @property
    def total_operating_minutes(self) -> int:
        """Return the sum of validated interval durations."""

        return sum(schedule.total_operating_minutes for _, schedule in self.iter_days())

    @property
    def has_overnight_intervals(self) -> bool:
        """Return whether any interval closes on the next day."""

        return any(schedule.has_overnight_intervals for _, schedule in self.iter_days())

    @property
    def is_all_closed(self) -> bool:
        """Return whether all seven weekdays are closed."""

        return self.closed_day_count == DAYS_PER_WEEK

    @property
    def is_24_7(self) -> bool:
        """Return whether every day uses a canonical full-day interval."""

        return all(schedule.is_full_day for _, schedule in self.iter_days())

    @property
    def has_continuous_weekly_coverage(self) -> bool:
        """Return whether operation covers every minute of the week."""

        return self.total_operating_minutes == MINUTES_PER_WEEK

    @property
    def calendar_open_day_count(self) -> int:
        """Return days with operation, including overnight carryover."""

        return sum(
            self.has_calendar_day_operation(weekday) for weekday in WEEKDAY_ORDER
        )

    @property
    def calendar_closed_day_count(self) -> int:
        """Return days with no operating minutes."""

        return DAYS_PER_WEEK - self.calendar_open_day_count

    # ========================================================
    # Storage serialization
    # ========================================================

    def to_storage_dict(self) -> dict[str, Any]:
        """Return a complete JSON-compatible weekly schedule."""

        return self.model_dump(mode="json")


# ============================================================
# Partial operating hours JSON Schema refinement
# ============================================================


def refine_partial_operating_hours_json_schema(
    schema: dict[str, Any],
) -> None:
    """Describe a nonempty partial weekly schedule."""

    schema["minProperties"] = 1

    for definition in schema["properties"].values():
        alternatives = definition.pop("anyOf")

        non_null = [item for item in alternatives if item.get("type") != "null"]

        if len(non_null) == 1:
            definition.update(non_null[0])

        else:
            definition["anyOf"] = non_null

        definition.pop("default", None)


# ============================================================
# Partial weekly operating hours schema
# ============================================================


class PartialWeeklyOperatingHours(BaseModel):
    """Validate explicitly supplied weekday replacements."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=False,
        revalidate_instances="always",
        json_schema_extra=(refine_partial_operating_hours_json_schema),
    )

    monday: DailyOperatingHours | None = None
    tuesday: DailyOperatingHours | None = None
    wednesday: DailyOperatingHours | None = None
    thursday: DailyOperatingHours | None = None
    friday: DailyOperatingHours | None = None
    saturday: DailyOperatingHours | None = None
    sunday: DailyOperatingHours | None = None

    @model_validator(mode="after")
    def validate_partial_schedule(self) -> Self:
        """Require at least one non-null weekday."""

        if not self.model_fields_set:
            raise ValueError("At least one weekday must be supplied.")

        for weekday in self.model_fields_set:
            if getattr(self, weekday) is None:
                raise ValueError(f"{weekday} cannot be null.")

        return self

    def to_patch_dict(self) -> dict[str, Any]:
        """Return only explicitly supplied weekday schedules."""

        return self.model_dump(
            mode="json",
            exclude_unset=True,
        )


# ============================================================
# Operating hours update JSON Schema refinement
# CORRECTED: Reuse Pydantic-generated references.
# ============================================================


def refine_operating_hours_update_json_schema(
    schema: dict[str, Any],
) -> None:
    """Describe operation-specific request requirements."""

    schedule_definition = schema["properties"]["operating_hours"]

    # Preserve Pydantic-generated internal references.
    # Do not hardcode final #/$defs reference names.

    schedule_references = [
        alternative
        for alternative in schedule_definition["anyOf"]
        if "$ref" in alternative
    ]

    if len(schedule_references) != 2:
        raise ValueError("Expected two operating hours schema references.")

    # References follow the declared union order:
    #
    # WeeklyOperatingHours
    # | PartialWeeklyOperatingHours
    # | None

    weekly_reference = dict(schedule_references[0])

    partial_reference = dict(schedule_references[1])

    schema["oneOf"] = [
        {
            "properties": {
                "operation": {
                    "const": "replace",
                },
                "operating_hours": weekly_reference,
            },
            "required": [
                "operation",
                "operating_hours",
            ],
        },
        {
            "properties": {
                "operation": {
                    "const": "patch",
                },
                "operating_hours": partial_reference,
            },
            "required": [
                "operation",
                "operating_hours",
            ],
        },
        {
            "properties": {
                "operation": {
                    "const": "clear",
                },
            },
            "required": [
                "operation",
            ],
            "not": {
                "required": [
                    "operating_hours",
                ],
            },
        },
    ]


# ============================================================
# Operating hours update schema
# ============================================================


class OperatingHoursUpdate(BaseModel):
    """Validate replace, patch and clear operations."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=False,
        json_schema_extra=(refine_operating_hours_update_json_schema),
    )

    operation: Literal[
        "replace",
        "patch",
        "clear",
    ] = Field(
        description=(
            "Replace, partially update or clear the restaurant operating schedule."
        ),
    )

    operating_hours: WeeklyOperatingHours | PartialWeeklyOperatingHours | None = Field(
        default=None,
        description=(
            "Complete schedule for replace, partial "
            "schedule for patch, omitted for clear."
        ),
    )

    @model_validator(mode="after")
    def validate_operation(self) -> Self:
        """Enforce the selected operation contract."""

        supplied = "operating_hours" in self.model_fields_set

        if self.operation == "clear":
            if supplied:
                raise ValueError("Clear operation must not include operating_hours.")

            return self

        if not supplied or self.operating_hours is None:
            raise ValueError(f"{self.operation} operation requires operating_hours.")

        if self.operation == "replace":
            if not isinstance(
                self.operating_hours,
                WeeklyOperatingHours,
            ):
                raise ValueError(
                    "Replace operation requires a complete seven-day schedule."
                )

        if self.operation == "patch":
            if not isinstance(
                self.operating_hours,
                (
                    WeeklyOperatingHours,
                    PartialWeeklyOperatingHours,
                ),
            ):
                raise ValueError(
                    "Patch operation requires a nonempty weekday schedule."
                )

        return self

    def to_request_dict(self) -> dict[str, Any]:
        """Serialize the request without omitted fields."""

        return self.model_dump(
            mode="json",
            exclude_unset=True,
        )

    def apply_to(
        self,
        existing: (WeeklyOperatingHours | dict[str, Any] | None),
    ) -> WeeklyOperatingHours | None:
        """Apply the operation and validate the final schedule."""

        if self.operation == "clear":
            return None

        if self.operation == "replace":
            return WeeklyOperatingHours.model_validate(self.operating_hours)

        if existing is None:
            raise ValueError(
                "Cannot patch an unconfigured operating schedule. Use replace first."
            )

        current = WeeklyOperatingHours.model_validate(existing)

        merged = current.to_storage_dict()

        if isinstance(
            self.operating_hours,
            WeeklyOperatingHours,
        ):
            changes = self.operating_hours.to_storage_dict()

        elif isinstance(
            self.operating_hours,
            PartialWeeklyOperatingHours,
        ):
            changes = self.operating_hours.to_patch_dict()

        else:
            raise ValueError("Patch operation requires operating_hours.")

        merged.update(changes)

        # Revalidate all seven weekdays, including overnight
        # conflicts between modified and unchanged days.

        return WeeklyOperatingHours.model_validate(merged)

    def to_update_dict(
        self,
        existing: (WeeklyOperatingHours | dict[str, Any] | None),
    ) -> dict[str, Any]:
        """Return the validated ORM update payload."""

        result = self.apply_to(existing)

        return {
            "operating_hours": (
                result.to_storage_dict() if result is not None else None
            )
        }


# ============================================================
# Operating hours response schema
# ============================================================


class OperatingHoursResponse(BaseModel):
    """Serialize persisted restaurant operating hours."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        strict=True,
        frozen=True,
    )

    id: UUID = Field(
        description="Unique restaurant identifier.",
    )

    timezone: str = Field(
        min_length=1,
        max_length=100,
        description=("Restaurant IANA timezone identifier."),
    )

    operating_hours: WeeklyOperatingHours | None = Field(
        description=(
            "Validated recurring weekly schedule. "
            "Null indicates an unconfigured schedule."
        ),
    )

    updated_at: AwareDatetime = Field(
        description=("Restaurant last modification timestamp."),
    )

    @field_validator("timezone", mode="after")
    @classmethod
    def validate_restaurant_timezone(
        cls,
        value: str,
    ) -> str:
        """Require a valid persisted IANA timezone."""

        normalized = validate_timezone(value)

        if normalized != value:
            raise ValueError(
                "Persisted timezone must not contain surrounding whitespace."
            )

        return value

    @property
    def is_configured(self) -> bool:
        """Return whether operating hours are configured."""

        return self.operating_hours is not None
