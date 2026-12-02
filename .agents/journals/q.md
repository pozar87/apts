# Q's Journal - Critical Quality Learnings

- Always run `pyright` and `ruff` before submitting.
- Ensure high test coverage for core modules.
- Fix unused variables and other linting issues promptly.
- `apts/utils/coordinates.py` and `apts/utils/math.py` were untested critical paths
  (49% / 19%). New unit tests in `tests/unit/test_coordinates_utils.py` and
  `tests/unit/test_math_utils.py` bring them to 97% / 95%.
- `decdeg2dms` / `dms2decdeg` used floor-based divmod on negative values, turning
  -1.5° into -2°30' and `dms2decdeg((-1, 30, 0))` into -0.5. DMS is sign-magnitude:
  convert the absolute value, apply the sign to the whole tuple, and restore it on
  the result. Always round-trip negative coordinates in tests.
- `find_extrema` only reports interior extrema (np.diff ignores the interval
  boundaries); tests must not expect extrema at t0/t1.
- `ruff format --check .` currently fails on many pre-existing files. Format only
  the files you touch instead of reformatting the whole repository.
- Zed's pyright still analyzes open files under `tests/` even though `pyproject.toml`
  excludes `tests/**`. To reproduce its diagnostics, run pyright with a temporary
  config whose `include` lists the test file(s); the default `pyright` run cannot.
- Keep unions out of arithmetic: `float()`-coerce `Decimal | float` components
  before combining them, and use `@overload` for parsers that accept either `str`
  or `pd.Series` so tests get precise return types (`float | None` vs `pd.Series`).
