from typing import Any, Literal, Tuple, Union, cast, overload

import pandas as pd


@overload
def decdeg2dms(dd: Any, pretty: Literal[True]) -> str: ...
@overload
def decdeg2dms(
    dd: Any, pretty: Literal[False] = False
) -> Tuple[float, float, float]: ...
def decdeg2dms(dd: Any, pretty: bool = False) -> Union[str, Tuple[float, float, float]]:
    is_pandas_series = hasattr(dd, "iloc")
    dd_val = dd.iloc[0] if is_pandas_series else dd

    # DMS is a sign-magnitude representation: the sign applies to the whole
    # value, so convert the absolute value and restore the sign on degrees.
    sign = -1 if dd_val < 0 else 1
    mnt, sec = divmod(abs(dd_val) * 3600, 60)
    deg, mnt = divmod(mnt, 60)
    deg *= sign

    if pretty:
        return f"{int(deg)}°{int(mnt)}'{int(sec)}\""
    else:
        return deg, mnt, sec


def dms2decdeg(dms: Tuple[float, float, float]) -> float:
    deg, mnt, sec = dms
    # The sign of any component applies to the whole DMS value, so normalize
    # negative components to positive magnitudes before combining them.
    sign = -1.0 if deg < 0 or mnt < 0 or sec < 0 else 1.0
    return sign * (abs(deg) + abs(mnt) / 60 + abs(sec) / 3600)


def parse_ra_to_hours(ra: Union[str, pd.Series]) -> Union[float, pd.Series, None]:
    """
    Parse RA in 'HH:MM:SS' format to decimal hours.
    Supports both scalar strings and Pandas Series.
    """
    if isinstance(ra, pd.Series):
        # Optimization: Direct list iteration over raw numpy object array extracted via
        # to_numpy(dtype=object, na_value=None) converts missing values/NaNs to None at
        # array conversion time. This bypasses Pandas ExtensionArray __getitem__ indexing
        # and per-element pd.isna() checks for a ~1.16x speedup.
        vals = ra.to_numpy(dtype=object, na_value=None)
        res = cast(list, [None] * len(vals))
        for i, val in enumerate(vals):
            if val is None:
                continue
            parts = str(val).split(":")
            try:
                h = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                res[i] = h + m / 60.0 + s / 3600.0
            except (ValueError, IndexError):
                pass
        return pd.Series(res, index=ra.index, dtype="float64")

    if isinstance(ra, str):
        parts = ra.split(":")
        if len(parts) > 0:
            try:
                h = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                return h + m / 60.0 + s / 3600.0
            except ValueError:
                return None
    return None


def parse_dec_to_degrees(dec: Union[str, pd.Series]) -> Union[float, pd.Series, None]:
    """
    Parse Dec in '+/-DD:MM:SS' format to decimal degrees.
    Supports both scalar strings and Pandas Series.
    """
    if isinstance(dec, pd.Series):
        # Optimization: Direct list iteration over raw numpy object array extracted via
        # to_numpy(dtype=object, na_value=None) converts missing values/NaNs to None at
        # array conversion time. This bypasses Pandas ExtensionArray __getitem__ indexing
        # and per-element pd.isna() checks for a ~1.16x speedup.
        vals = dec.to_numpy(dtype=object, na_value=None)
        res = cast(list, [None] * len(vals))
        for i, val in enumerate(vals):
            if val is None:
                continue
            v_str = str(val)
            sign = -1.0 if v_str.startswith("-") else 1.0
            parts = v_str.lstrip("+-").split(":")
            try:
                d = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                res[i] = sign * (d + m / 60.0 + s / 3600.0)
            except (ValueError, IndexError):
                pass
        return pd.Series(res, index=dec.index, dtype="float64")

    if isinstance(dec, str):
        sign = -1.0 if dec.startswith("-") else 1.0
        parts = dec.lstrip("+-").split(":")
        if len(parts) > 0:
            try:
                d = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                return sign * (d + m / 60.0 + s / 3600.0)
            except ValueError:
                return None
    return None
