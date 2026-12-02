from skyfield.searchlib import find_minima

from ...cache import get_ephemeris, get_timescale
from ...utils import planetary
from ..utils import _refine_conjunction


def find_conjunctions(
    observer,
    p1_name,
    p2_name,
    start_date,
    end_date,
    threshold_degrees=None,
):
    ts = get_timescale()
    t0 = ts.utc(start_date)
    t1 = ts.utc(end_date)

    p1 = planetary.get_skyfield_obj(p1_name)
    p2 = planetary.get_skyfield_obj(p2_name)

    # Optimization: Stage 1 Geocentric Search for Non-Lunar Conjunction Minima.
    # Evaluating topocentric observer state (observer.at(t)) in Skyfield over step grids
    # forces expensive topocentric frame rotations, GAST, and iau2000a nutation angle
    # calculations on every time step.
    # For non-lunar bodies, topocentric parallax is < 0.0025° (a few arcseconds).
    # Performing step-searching geocentrically (earth.at(t)) bypasses topocentric frame
    # transformation overhead during candidate minima identification. Full topocentric
    # observer state (observer.at(t)) and high-precision .apparent() separation
    # calculations are applied in _refine_conjunction once candidate minima are identified.
    has_moon = "moon" in [p1_name.lower(), p2_name.lower()]
    center = observer if has_moon else get_ephemeris()["earth"]

    def separation(t):
        obs_at_t = center.at(t)
        p1_obs = obs_at_t.observe(p1)
        p2_obs = obs_at_t.observe(p2)
        return p1_obs.separation_from(p2_obs).degrees

    # Dynamically adjust step size based on moving bodies
    # Moon moves ~13 deg/day, Mercury ~1.3 deg/day
    if "moon" in [p1_name.lower(), p2_name.lower()]:
        step = 0.05  # ~1.2 hours
    elif any(p in [p1_name.lower(), p2_name.lower()] for p in ["mercury", "venus"]):
        step = 0.2  # ~4.8 hours
    else:
        step = 0.5  # ~12 hours

    setattr(separation, "step_days", step)

    times, separations = find_minima(t0, t1, separation)

    events = []
    for t, s in zip(times, separations):
        if threshold_degrees is None or s < threshold_degrees:
            # Refine conjunction time and separation
            refined_t, refined_s = _refine_conjunction(observer, p1, p2, t)
            events.append(
                {
                    "date": refined_t.utc_datetime(),
                    "separation_degrees": float(refined_s),
                }
            )

    return events
