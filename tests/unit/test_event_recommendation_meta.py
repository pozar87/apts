from datetime import datetime, timezone

from apts.events import Event


def _event(**kwargs):
    defaults = dict(
        category="CONJUNCTION",
        title="Conjunction of Moon and Venus",
        datetime_utc=datetime(2026, 9, 8, 22, 0, tzinfo=timezone.utc),
        best_viewing_time_local="22:00",
        location_name="Warsaw",
        objects=["Moon", "Venus"],
    )
    defaults.update(kwargs)
    return Event(**defaults)


def test_dto_exposes_event_type_rarity_duration():
    event = _event(extra_data={"type": "CONJUNCTIONS", "rarity": 4, "duration": 7200})

    d = event.to_dict()

    assert d["event_type"] == "CONJUNCTIONS"
    assert d["rarity"] == 4
    assert d["duration"] == 7200


def test_dto_omits_unknown_metadata():
    d = _event().to_dict()

    assert "event_type" not in d
    assert "rarity" not in d
    assert "duration" not in d
    assert "is_daytime" not in d


def test_from_dict_extracts_metadata():
    event = Event.from_dict(
        {
            "event": "Conjunction",
            "type": "CONJUNCTIONS",
            "date": "2026-09-08T22:00:00Z",
            "rarity": 3,
            "duration": 3600,
            "object1": "Moon",
            "object2": "Venus",
        }
    )

    assert event.event_type == "CONJUNCTIONS"
    assert event.rarity == 3
    assert event.duration == 3600
    assert event.to_dict()["rarity"] == 3


def test_from_dict_ignores_nan_metadata():
    event = Event.from_dict(
        {
            "event": "Conjunction",
            "type": "CONJUNCTIONS",
            "date": "2026-09-08T22:00:00Z",
            "rarity": float("nan"),
            "duration": float("nan"),
        }
    )

    assert event.rarity is None
    assert event.duration is None


def test_overlaps_window_instantaneous():
    event = _event()
    start = datetime(2026, 9, 8, 21, 0, tzinfo=timezone.utc)
    end = datetime(2026, 9, 8, 23, 0, tzinfo=timezone.utc)

    assert event.overlaps_window(start, end) is True
    assert event.overlaps_window(end, start) is True
    assert (
        event.overlaps_window(
            datetime(2026, 9, 8, 23, 1, tzinfo=timezone.utc),
            datetime(2026, 9, 9, 1, 0, tzinfo=timezone.utc),
        )
        is False
    )


def test_overlaps_window_with_duration():
    # 22:00-24:00 UTC
    event = _event(extra_data={"duration": 7200})

    assert (
        event.overlaps_window(
            datetime(2026, 9, 8, 23, 30, tzinfo=timezone.utc),
            datetime(2026, 9, 9, 1, 0, tzinfo=timezone.utc),
        )
        is True
    )
    assert (
        event.overlaps_window(
            datetime(2026, 9, 9, 0, 1, tzinfo=timezone.utc),
            datetime(2026, 9, 9, 2, 0, tzinfo=timezone.utc),
        )
        is False
    )


def test_overlaps_window_accepts_naive_datetimes():
    event = _event()

    assert (
        event.overlaps_window(datetime(2026, 9, 8, 21, 0), datetime(2026, 9, 8, 23, 0))
        is True
    )


def test_overlaps_window_accepts_skyfield_time():
    event = _event()

    class _FakeTime:
        def __init__(self, moment):
            self._moment = moment

        def utc_datetime(self):
            return self._moment

    start = _FakeTime(datetime(2026, 9, 8, 21, 0, tzinfo=timezone.utc))
    end = _FakeTime(datetime(2026, 9, 8, 23, 0, tzinfo=timezone.utc))

    assert event.overlaps_window(start, end) is True


def test_is_daytime_with_precomputed_sun_altitude():
    assert _event(extra_data={"sun_altitude": 20.0}).is_daytime is True
    assert _event(extra_data={"sun_altitude": -10.0}).is_daytime is False


def test_is_daytime_without_data_is_none():
    assert _event().is_daytime is None


def test_is_daytime_from_place():
    class _FakeTs:
        def utc(self, *args):
            return args

    class _FakePlace:
        def __init__(self, altitude):
            self.ts = _FakeTs()
            self.sun = "Sun"
            self.moon = "Moon"
            self._altitude = altitude

        def get_altitude(self, obj, when):
            return self._altitude

    daytime = _event(place=_FakePlace(25.0), azimuth_deg=180.0, altitude_deg=30.0)
    assert daytime.is_daytime is True

    night = _event(place=_FakePlace(-15.0), azimuth_deg=180.0, altitude_deg=30.0)
    assert night.is_daytime is False


def test_is_daytime_serialized_when_known():
    d = _event(extra_data={"sun_altitude": 5.0}).to_dict()

    assert d["is_daytime"] is True
