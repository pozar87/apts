import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Optional, Union

from apts.events.calculations.event import (
    CATEGORY_RULES,
    DirectionData,
    _build_event_title,
    _extract_coordinates,
    _extract_event_objects,
    _format_angular_separation,
    _parse_event_datetime,
    build_event_description,
    get_direction_data,
    get_event_category,
    get_sky_brightness,
    get_step_by_step_guide,
    parse_event_datetime,
    resolve_direction_data,
    resolve_horizon_and_chart_metadata,
    resolve_topocentric_state,
)

if TYPE_CHECKING:
    from apts.place import Place
    from matplotlib.figure import Figure

logger = logging.getLogger(__name__)
utc = timezone.utc

__all__ = [
    "CATEGORY_RULES",
    "DirectionData",
    "Event",
    "EventExportData",
    "build_event_description",
    "get_direction_data",
    "get_event_category",
    "get_sky_brightness",
    "get_step_by_step_guide",
    "parse_event_datetime",
    "resolve_topocentric_state",
    "resolve_horizon_and_chart_metadata",
    "resolve_direction_data",
]


def _to_utc_datetime(value: Any) -> datetime | None:
    """Coerces a datetime-like value into an aware UTC datetime, or None."""
    if value is None:
        return None
    if hasattr(value, "utc_datetime"):
        value = value.utc_datetime()
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=utc)
    return value.astimezone(utc)


def _coerce_int(value: Any) -> int | None:
    """Returns ``int(value)`` or None for missing/non-numeric values."""
    if value is None:
        return None
    try:
        if isinstance(value, float) and math.isnan(value):
            return None
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _resolve_sun_altitude(place: Optional["Place"], dt_utc: datetime) -> float | None:
    """Topocentric Sun altitude in degrees at ``dt_utc``, or None."""
    if place is None or not hasattr(place, "get_altitude"):
        return None
    try:
        t_sf = place.ts.utc(
            dt_utc.year,
            dt_utc.month,
            dt_utc.day,
            dt_utc.hour,
            dt_utc.minute,
            dt_utc.second,
        )
        altitude = float(place.get_altitude(place.sun, t_sf))
    except (ValueError, KeyError, AttributeError, TypeError):
        return None
    return None if math.isnan(altitude) else altitude


@dataclass
class EventExportData:
    """DTO matching the Stargazer Earth JSON schema specification."""
    category: str
    title: str
    datetime_utc: str
    best_viewing_time_local: str
    location_name: str
    description: str
    angular_separation: str | None
    direction: DirectionData
    step_by_step_guide: list[str]
    sky_brightness: str = "NIGHT_DARK"
    is_below_horizon: bool = False
    chart_datetime_utc: str | None = None
    chart_time_note: str | None = None
    target_altitude_deg: float | None = None
    event_type: str | None = None
    rarity: int | None = None
    duration: int | None = None
    is_daytime: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {
            "category": self.category,
            "title": self.title,
            "datetime_utc": self.datetime_utc,
            "best_viewing_time_local": self.best_viewing_time_local,
            "location_name": self.location_name,
            "description": self.description,
            "angular_separation": self.angular_separation,
            "direction": self.direction.to_dict() if isinstance(self.direction, DirectionData) else self.direction,
            "step_by_step_guide": self.step_by_step_guide,
            "sky_brightness": self.sky_brightness,
        }
        if self.is_below_horizon:
            d["is_below_horizon"] = self.is_below_horizon
        if self.chart_datetime_utc:
            d["chart_datetime_utc"] = self.chart_datetime_utc
        if self.chart_time_note:
            d["chart_time_note"] = self.chart_time_note
        if self.target_altitude_deg is not None:
            d["target_altitude_deg"] = round(float(self.target_altitude_deg), 1)
        if self.event_type:
            d["event_type"] = self.event_type
        if self.rarity is not None:
            d["rarity"] = self.rarity
        if self.duration is not None:
            d["duration"] = self.duration
        if self.is_daytime is not None:
            d["is_daytime"] = self.is_daytime
        return d


class Event:
    """
    Represents an astronomical event in apts, encapsulating both metadata and
    visualization capabilities for Stargazer integration.
    """

    def __init__(
        self,
        category: str,
        title: str,
        datetime_utc: datetime | str,
        best_viewing_time_local: str,
        location_name: str = "Observer Location",
        description: str = "",
        angular_separation: str | None = None,
        direction: DirectionData | dict[str, Any] | None = None,
        azimuth_deg: float | None = None,
        altitude_deg: float | None = None,
        step_by_step_guide: list[str] | None = None,
        objects: list[str] | None = None,
        place: Optional["Place"] = None,
        extra_data: dict[str, Any] | None = None,
    ):
        self.dt_utc, self.datetime_utc = parse_event_datetime(datetime_utc)
        self.category = category
        self.title = title
        self.best_viewing_time_local = best_viewing_time_local
        self.location_name = location_name
        self.objects = objects or []
        self.angular_separation = angular_separation
        self.place = place
        self.extra_data = extra_data or {}

        # Recommendation metadata carried by calculated event rows.
        event_type = self.extra_data.get("type") or self.extra_data.get("event_type")
        self.event_type = str(event_type) if event_type else None
        self.rarity = _coerce_int(self.extra_data.get("rarity"))
        self.duration = _coerce_int(self.extra_data.get("duration"))
        self._sun_altitude_deg: float | None = None
        raw_sun_altitude = self.extra_data.get("sun_altitude")
        if raw_sun_altitude is not None:
            try:
                self._sun_altitude_deg = float(raw_sun_altitude)
            except (TypeError, ValueError):
                self._sun_altitude_deg = None

        # Resolve topocentric position and sky brightness
        self.azimuth_deg, self.altitude_deg, self.sky_brightness = resolve_topocentric_state(
            place, self.dt_utc, self.objects, azimuth_deg, altitude_deg, self.extra_data
        )

        # Initialize horizon and chart metadata
        (
            self.is_below_horizon,
            self.chart_datetime_utc,
            self.chart_time_note,
            self.target_altitude_deg,
        ) = resolve_horizon_and_chart_metadata(self.altitude_deg, self.extra_data)

        # Resolve Direction
        self.direction = resolve_direction_data(direction, self.azimuth_deg)

        # Resolve Step-by-step guide
        self.step_by_step_guide = (
            step_by_step_guide
            if step_by_step_guide
            else get_step_by_step_guide(self.category, self.title, self.objects)
        )

        # Resolve Description
        self.description = (
            description
            if description
            else build_event_description(
                self.category,
                self.title,
                self.objects,
                self.datetime_utc,
                self.location_name,
                self.angular_separation,
            )
        )

    def to_export_data(self) -> EventExportData:
        return EventExportData(
            category=self.category,
            title=self.title,
            datetime_utc=self.datetime_utc,
            best_viewing_time_local=self.best_viewing_time_local,
            location_name=self.location_name,
            description=self.description,
            angular_separation=self.angular_separation,
            direction=self.direction,
            step_by_step_guide=self.step_by_step_guide,
            sky_brightness=getattr(self, "sky_brightness", "NIGHT_DARK"),
            is_below_horizon=getattr(self, "is_below_horizon", False),
            chart_datetime_utc=getattr(self, "chart_datetime_utc", None),
            chart_time_note=getattr(self, "chart_time_note", None),
            target_altitude_deg=getattr(self, "target_altitude_deg", self.altitude_deg),
            event_type=self.event_type,
            rarity=self.rarity,
            duration=self.duration,
            is_daytime=self.is_daytime,
        )

    def to_dict(self) -> dict[str, Any]:
        """Returns dictionary formatted strictly for Stargazer Earth DTO integration."""
        return self.to_export_data().to_dict()

    def to_json(self, indent: int = 2) -> str:
        """Returns JSON string matching the Stargazer schema."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @property
    def sun_altitude_deg(self) -> float | None:
        """Topocentric Sun altitude at the event time, computed lazily."""
        if self._sun_altitude_deg is None:
            self._sun_altitude_deg = _resolve_sun_altitude(self.place, self.dt_utc)
        return self._sun_altitude_deg

    @property
    def is_daytime(self) -> bool | None:
        """True when the Sun is above the horizon at the event time.

        Returns None when the Sun altitude is unknown (no place and no
        precomputed ``sun_altitude`` in the source data).
        """
        altitude = self.sun_altitude_deg
        if altitude is None:
            return None
        return altitude > 0.0

    def overlaps_window(self, start: Any, end: Any) -> bool:
        """True when the event's active interval overlaps ``[start, end]``.

        Events without a known duration are treated as instantaneous. Naive
        datetimes are interpreted as UTC, reversed bounds are normalized, and
        Skyfield ``Time`` objects are accepted via ``utc_datetime()``.
        """
        start_utc = _to_utc_datetime(start)
        end_utc = _to_utc_datetime(end)
        if start_utc is None or end_utc is None:
            return False
        if end_utc < start_utc:
            start_utc, end_utc = end_utc, start_utc

        event_start = self.dt_utc
        if self.duration and self.duration > 0:
            event_end = event_start + timedelta(seconds=self.duration)
        else:
            event_end = event_start
        return event_start <= end_utc and event_end >= start_utc

    def generate_finder_chart(
        self,
        format: str = "png",
        theme: str = "stargazer_dark",
        figsize: tuple = (10, 8),
        dpi: int = 150,
        **kwargs,
    ) -> Union[bytes, str, "Figure"]:
        """
        Generates a clean sky finder chart at the moment of the event.

        Returns:
            bytes for 'png', str for 'svg', or a matplotlib ``Figure`` when
            ``format`` is ``None``/``figure``.
        """
        from apts.visualization.finder_chart import generate_finder_chart

        return generate_finder_chart(
            self,
            format=format,
            theme=theme,
            figsize=figsize,
            dpi=dpi,
            **kwargs,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any], place: Optional["Place"] = None) -> "Event":
        """Instantiates an Event from a dictionary (e.g. calculated event record)."""
        event_name = data.get("event", data.get("title", "Astronomical Event"))
        event_type = data.get("type", "")
        category = data.get("category") or get_event_category(event_name, event_type)

        dt_utc = _parse_event_datetime(data)

        # Best viewing local time
        if place and hasattr(place, "local_timezone") and place.local_timezone:
            local_dt = dt_utc.astimezone(place.local_timezone)
        else:
            local_dt = dt_utc

        best_viewing_time_local = local_dt.strftime("%H:%M")
        location_name = getattr(place, "name", None) or data.get("location_name") or "Observer Location"

        objs = _extract_event_objects(data)
        title = _build_event_title(data, objs, category, str(event_name))
        angular_sep = _format_angular_separation(data)
        azimuth_deg, altitude_deg = _extract_coordinates(data)

        return cls(
            category=category,
            title=title,
            datetime_utc=dt_utc,
            best_viewing_time_local=best_viewing_time_local,
            location_name=location_name,
            description=data.get("description", ""),
            angular_separation=angular_sep,
            azimuth_deg=azimuth_deg,
            altitude_deg=altitude_deg,
            direction=data.get("direction"),
            step_by_step_guide=data.get("step_by_step_guide"),
            objects=objs,
            place=place,
            extra_data=data,
        )

    @classmethod
    def from_row(cls, row: Any, place: Optional["Place"] = None) -> "Event":
        """Instantiates an Event from a pandas Series or dict-like row."""
        if hasattr(row, "to_dict"):
            d = row.to_dict()
        else:
            d = dict(row)
        return cls.from_dict(d, place=place)
