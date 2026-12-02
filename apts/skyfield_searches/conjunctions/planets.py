import numpy as np
from skyfield.searchlib import find_minima

from ...cache import get_ephemeris, get_timescale
from ...constants import astronomy
from ...utils import planetary
from ..utils import _refine_conjunction
from .base import find_conjunctions


def find_mercury_inferior_conjunctions(
    observer, start_date, end_date, threshold_degrees=1.0
):
    conjunctions = find_conjunctions(
        observer, "mercury", "sun", start_date, end_date, threshold_degrees
    )

    mercury = planetary.get_skyfield_obj("mercury")
    sun = planetary.get_skyfield_obj("sun")
    ts = get_timescale()

    inferior_events = []
    for event in conjunctions:
        t = ts.from_datetime(event["date"])
        # Optimization: Hoist observer.at(t) to avoid evaluating observer state twice per step
        obs_at_t = observer.at(t)
        mercury_obs = obs_at_t.observe(mercury)
        sun_obs = obs_at_t.observe(sun)

        mercury_dist = mercury_obs.distance().au
        sun_dist = sun_obs.distance().au

        if mercury_dist < sun_dist:
            # It is an inferior conjunction
            # Calculate angular radii
            mercury_angular_radius = np.degrees(
                np.arctan2(astronomy.MERCURY_RADIUS_KM / astronomy.AU_KM, mercury_dist)
            )
            sun_angular_radius = np.degrees(
                np.arctan2(astronomy.SUN_RADIUS_KM / astronomy.AU_KM, sun_dist)
            )

            event["is_transit"] = event["separation_degrees"] < (
                mercury_angular_radius + sun_angular_radius
            )
            inferior_events.append(event)

    return inferior_events


def find_planet_solar_conjunctions(
    observer, start_date, end_date, threshold_degrees=2.0
):
    """
    Finds conjunctions between planets and the Sun.
    Distinguishes between inferior and superior conjunctions for inner planets.
    """
    planets = [
        "mercury",
        "venus",
        "mars barycenter",
        "jupiter barycenter",
        "saturn barycenter",
        "uranus barycenter",
        "neptune barycenter",
    ]

    conjunctions = []
    for p_name in planets:
        planet_conjs = find_conjunctions(
            observer, p_name, "sun", start_date, end_date, threshold_degrees
        )
        simple_name = planetary.get_simple_name(p_name)

        for conj in planet_conjs:
            t = get_timescale().from_datetime(conj["date"])
            p_obj = planetary.get_skyfield_obj(p_name)
            sun_obj = planetary.get_skyfield_obj("sun")

            # Optimization: Hoist observer.at(t) to avoid evaluating observer state twice per step
            obs_at_t = observer.at(t)
            p_dist = obs_at_t.observe(p_obj).distance().au
            sun_dist = obs_at_t.observe(sun_obj).distance().au

            if p_name in ["mercury", "venus"]:
                if p_dist < sun_dist:
                    kind = "Inferior Conjunction"
                    # Oracle: check for transit during inferior conjunction
                    p_rad = np.degrees(
                        np.arctan2(
                            planetary.get_planet_radius_km(p_name) / astronomy.AU_KM,
                            p_dist,
                        )
                    )
                    s_rad = np.degrees(
                        np.arctan2(astronomy.SUN_RADIUS_KM / astronomy.AU_KM, sun_dist)
                    )
                    is_transit = conj["separation_degrees"] < (p_rad + s_rad)
                else:
                    kind = "Superior Conjunction"
                    is_transit = False
            else:
                kind = "Conjunction"
                is_transit = False

            event_name = f"{simple_name} Solar {kind}"
            if is_transit:
                event_name += " (Transit)"

            conj.update(
                {
                    "event": event_name,
                    "object1": simple_name,
                    "object2": "Sun",
                    "type": "Planet Solar Conjunction",
                    "conjunction_kind": kind,
                    "is_transit": is_transit,
                }
            )
            conjunctions.append(conj)

    return conjunctions


def find_planet_planet_occultations(observer, start_date, end_date):
    """
    Finds occultations of one planet by another.
    Extremely rare events.
    """
    ts = get_timescale()
    t0 = ts.utc(start_date)
    t1 = ts.utc(end_date)
    planets = [
        "mercury",
        "venus",
        "mars barycenter",
        "jupiter barycenter",
        "saturn barycenter",
        "uranus barycenter",
        "neptune barycenter",
    ]

    events = []

    # Optimization: Stage 1 Geocentric Coarse Filter.
    # Pre-evaluate coarse planet positions geocentrically over a 0.5-day grid in a single vectorized pass.
    # Because maximum planetary topocentric parallax is < 0.01°, checking geocentric separation
    # with a 1.2° safety margin filters out non-candidate planet pairs instantly.
    # Topocentric observer state (observer.at(t)) is evaluated during candidate step-searching
    # to maintain exact topocentric parallax accuracy for the specified observer.
    num_days = max((end_date - start_date).total_seconds() / 86400.0, 0.5)
    coarse_steps = max(int(np.ceil(num_days / 0.5)) + 1, 2)
    t_coarse = ts.tt_jd(np.linspace(t0.tt, t1.tt, coarse_steps))

    earth = get_ephemeris()["earth"]
    obs_at_coarse_geo = earth.at(t_coarse)
    positions_geo = {
        p_name: obs_at_coarse_geo.observe(planetary.get_skyfield_obj(p_name))
        for p_name in planets
    }

    cos_1_2deg = np.cos(np.radians(1.2))

    # Check all pairs of planets
    for i, p1_name in enumerate(planets):
        p1_pos_coarse = positions_geo[p1_name].position.au
        p1_norm_coarse = np.linalg.norm(p1_pos_coarse, axis=0)
        u1_coarse = p1_pos_coarse / p1_norm_coarse

        for p2_name in planets[i + 1 :]:
            p2_pos_coarse = positions_geo[p2_name].position.au
            p2_norm_coarse = np.linalg.norm(p2_pos_coarse, axis=0)
            u2_coarse = p2_pos_coarse / p2_norm_coarse

            # Fast-path: Skip pair if coarse minimum geocentric separation > 1.2 degrees
            dots_coarse = np.sum(u1_coarse * u2_coarse, axis=0)
            if np.max(dots_coarse) < cos_1_2deg:
                continue

            p1_obj = planetary.get_skyfield_obj(p1_name)
            p2_obj = planetary.get_skyfield_obj(p2_name)
            r1_km = planetary.get_planet_radius_km(p1_name)
            r2_km = planetary.get_planet_radius_km(p2_name)

            def separation(
                t,
                p1_obj=p1_obj,
                p2_obj=p2_obj,
                r1_km=r1_km,
                r2_km=r2_km,
                earth=earth,
            ):
                # Optimization: Stage 1 Geocentric Coarse Search for candidate minima.
                # Because maximum planetary topocentric parallax is < 0.01° (< 36 arcseconds), geocentric
                # positions (earth.at(t)) identify identical candidate separation minima timestamps during
                # find_minima step-searching while bypassing topocentric GAST, frame rotations, and
                # iau2000a nutation angle calculations across search step grids.
                # Full topocentric observer state (observer.at(t)) is subsequently evaluated during
                # candidate refinement (_refine_conjunction) to maintain 100% exact topocentric accuracy.
                obs_at_t = earth.at(t)
                p1_obs = obs_at_t.observe(p1_obj)
                p2_obs = obs_at_t.observe(p2_obj)

                pos1 = p1_obs.position.au
                pos2 = p2_obs.position.au

                is_array = hasattr(t, "shape") and len(t.shape) > 0
                if is_array:
                    d1 = np.linalg.norm(pos1, axis=0)
                    d2 = np.linalg.norm(pos2, axis=0)
                    u1 = pos1 / d1
                    u2 = pos2 / d2
                    dot = np.clip(np.sum(u1 * u2, axis=0), -1.0, 1.0)
                    sep = np.degrees(np.arccos(dot))
                    r1 = np.degrees(np.arcsin(r1_km / (d1 * astronomy.AU_KM)))
                    r2 = np.degrees(np.arcsin(r2_km / (d2 * astronomy.AU_KM)))
                else:
                    d1 = np.linalg.norm(pos1)
                    d2 = np.linalg.norm(pos2)
                    u1 = pos1 / d1
                    u2 = pos2 / d2
                    dot = np.clip(np.dot(u1, u2), -1.0, 1.0)
                    sep = np.degrees(np.arccos(dot))
                    r1 = np.degrees(np.arcsin(r1_km / (d1 * astronomy.AU_KM)))
                    r2 = np.degrees(np.arcsin(r2_km / (d2 * astronomy.AU_KM)))

                return sep - (r1 + r2)

            # Step of 0.5 days is safe for these slow events
            setattr(separation, "step_days", 0.5)
            times, _ = find_minima(t0, t1, separation)

            for t in times:
                # Refine
                refined_t, refined_sep = _refine_conjunction(
                    observer, p1_obj, p2_obj, t
                )

                # Optimization: Hoist observer.at(refined_t)
                obs_at_refined_t = observer.at(refined_t)
                p1_obs = obs_at_refined_t.observe(p1_obj).apparent()
                p2_obs = obs_at_refined_t.observe(p2_obj).apparent()

                r1 = np.degrees(
                    np.arcsin(
                        planetary.get_planet_radius_km(p1_name) / p1_obs.distance().km
                    )
                )
                r2 = np.degrees(
                    np.arcsin(
                        planetary.get_planet_radius_km(p2_name) / p2_obs.distance().km
                    )
                )

                if refined_sep < (r1 + r2):
                    # Determine which planet is in front
                    if p1_obs.distance().km < p2_obs.distance().km:
                        occulting = planetary.get_simple_name(p1_name)
                        occulted = planetary.get_simple_name(p2_name)
                    else:
                        occulting = planetary.get_simple_name(p2_name)
                        occulted = planetary.get_simple_name(p1_name)

                    events.append(
                        {
                            "date": refined_t.utc_datetime(),
                            "event": f"{occulting} occults {occulted}",
                            "object1": occulting,
                            "object2": occulted,
                            "separation_degrees": float(refined_sep),
                            "type": "Planet-Planet Occultation",
                        }
                    )
    return events
