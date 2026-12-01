# Oracle Journal

Predictive-analysis notes for APTS event timing and accuracy.

## 2026-12-01 — Star meridian transits ignored precession/nutation

**Target:** `apts/objects/calculations/almanac.py`
(`calculate_transit`, `calculate_altitude_at_transit`).

**Finding**

The star fast path compared `Star.ra.hours` (catalog epoch, normally J2000)
directly against `t0.gmst` and returned a transit derived from that angle. This
skips precession, nutation and aberration, and uses mean instead of apparent
sidereal time.

Measured against Skyfield's full-precision
`almanac.meridian_transits` (which evaluates the apparent position):

| Star | Date | Old error | Notes |
|---|---|---|---|
| Sirius (J2000) | 2025-03-01 | −68 s | Precession in RA ≈ 1.3 s/yr |
| Polaris (J2000) | 2025-03-28 | ≈ −32 min | RA precession amplified by `1/cos δ` near the pole |

The altitude helper also used the J2000 declination in
`90° − |lat − dec|`, giving Sirius a +1.7′ altitude error by 2025 and ignoring
topocentric apparent position.

**Fix**

- When an ephemeris is available, evaluate `earth.at(t).observe(star).apparent()`
  and use apparent-of-date RA with **GAST**, then run one refinement pass.
- Use the observer's apparent altitude at transit when an observer object is
  available.
- Keep the previous GMST/J2000 formula only as a fallback when `eph is None`
  (this preserves the existing unit-test contract).
- Preserve the existing transit-selection semantics (transit on the UTC day of
  the query, shifted forward when it is more than 12 h old).

**Same bug in the high-volume catalog path**

`apts/utils/astronomy/calculations.py::vectorized_geometric_compute` is used by
`Stars`, `Messier` and `NGC` (the `is_star_catalog = True` classes). It computed
transits as `(J2000_RA - lon) % 24` against `t0.gmst`, so every catalog transit
was ~68 s early in 2025 (far more near the pole), and altitudes used J2000
declinations (~1.7' low).

Fix:

- Added `_precess_j2000_coordinates`, which applies Skyfield's
  precession+nutation matrix (`Time.M`, ICRS → true equator/equinox of date) to
  all objects in a single vectorized matrix multiply.
- `vectorized_geometric_compute(..., j2000=True)` precesses before use and
  discards precomputed J2000 direction cosines.
- Switched the transit solver from GMST to **GAST**.
- `Objects._vectorized_geometric_compute` passes `j2000=True` for every
  subclass: star-catalog coordinates are J2000, while solar-system
  `ra_hours`/`dec_degrees` come from `Skyfield`'s default `radec()` epoch
  (ICRS/J2000), so both need the same single precession application. This is
  not double-precession—the stored solar coordinates are not of-date.
- Cost: NGC full-catalog compute stayed at ~0.024 s (13969 rows); overhead is
  sub-millisecond.

Measured after the fix (Skyfield apparent transit as reference):

| Object | Transit error | Altitude error |
|---|---|---|
| Sirius | < 0.1 s | — |
| M1 | 0.7 s | < 0.01' |
| M31 | 0.8 s | 0.02' |
| M45 | 0.6 s | 0.01' |
| M42 | 0.9 s | 0.16' |
| Jupiter (SolarObjects) | 4.3 s (was ~87 s) | — |
| Polaris (catalog path) | ~44 s residual | — |

**Known limits**

- `_precess_j2000_coordinates` applies precession+nutation but not annual
  aberration. For ordinary stars this is ~1.3 s; near the pole it remains tens
  of seconds (Polaris ~44 s in the catalog path). The scalar `calculate_transit`
  uses full `.apparent()` and is accurate to ~1 s there.
- `vectorized_geometric_imaging_duration`, the ecliptic-latitude mask, and
  visibility gating still consume J2000 coordinates directly.

**Verification**

- New regression tests cross-check Sirius and Polaris transits against
  `almanac.meridian_transits`: sub-second (Sirius) and < 5 s (Polaris).
- New altitude test confirms the returned value is the apparent altitude and a
  local maximum.
- New vectorized-catalog test cross-checks a `j2000=True` transit and altitude,
  plus a near-pole (`Time.M` vs astrometric-of-date) coordinate test.
- `pytest tests` → 1489 passed (42 subtests).
- `ruff check .` → clean. `pyright` on the changed source files reports only a
  pre-existing `DatetimeIndex.to_pydatetime` typing error in
  `calculations.py` (whole-package pyright still reports 291 pre-existing
  errors elsewhere).
- Fresh reviewer sub-agent verdict: **ACCEPT** (blocking: none).

**Follow-ups / ideas**

- `find_culminations` and `find_object_culminations` use astrometric RA
  (`observe(...).radec(epoch="date")`). Adding aberration would move times by
  ~1 s for ordinary stars and much more near the pole; evaluate against
  Horizons before changing.
- Consider using the same apparent-position helper for the fixed-object
  culmination altitude (`90 − |lat − dec|` at mid-interval).
