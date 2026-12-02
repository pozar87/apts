from typing import Sequence, cast

import numpy as np
import pandas as pd

from ..catalogs import Catalogs
from ..catalogs.ngc import get_ngc_raw
from ..catalogs.ngc import normalize_name as internal_normalize_name
from ..constants import ObjectTableLabels
from .base import Objects
from .utils import filter_technical_columns


def _object_array(values: Sequence[object]) -> np.ndarray:
    """Return an object ndarray that keeps arbitrary Python objects intact.

    Assigning a plain list/Series of Pint quantities through ``DataFrame.loc``
    makes Pandas attempt a float coercion for every element before falling back
    to object dtype. Building the object array first avoids that failed
    coercion (and its per-quantity ``__float__`` calls). We fill it
    element-by-element because broadcasting a Quantity ndarray into an object
    array (``arr[:] = quantities``) would strip the units.
    """
    result = np.empty(len(values), dtype=object)
    for i, value in enumerate(values):
        result[i] = value
    return result


class NGC(Objects):
    is_star_catalog = True

    def __init__(self, place, catalogs: Catalogs, calculation_date=None):
        super(NGC, self).__init__(place, calculation_date=calculation_date)
        # Use the raw catalog: Catalogs.NGC exposes the cleaned view without
        # the technical columns (ra_hours, *_norm, sin_dec, ...) needed here.
        self.objects = get_ngc_raw().copy()  # type: ignore
        self.objects[ObjectTableLabels.TRANSIT] = None
        self.objects[ObjectTableLabels.RISING] = None
        self.objects[ObjectTableLabels.SETTING] = None
        self.objects[ObjectTableLabels.ALTITUDE] = None
        self.calculation_date = (
            calculation_date  # Store calculation_date for lazy computation
        )

    def get_visible(
        self,
        conditions,
        start,
        stop,
        hours_margin=0,
        sort_by=ObjectTableLabels.TRANSIT,
        star_magnitude_limit=None,
        limiting_magnitude=None,
        clean=True,
        exclude_messier=True,
        **kwargs,
    ) -> pd.DataFrame:
        # Override get_visible to lazily restore skyfield objects and Pint units
        # ONLY for the final set of visible objects.
        # This is a major performance win for NGC as it avoids creating
        # thousands of Pint/Skyfield objects for candidates that are below the horizon.

        # 1. Ensure skyfield_object column exists in master catalog
        if "skyfield_object" not in self.objects.columns:
            self.objects["skyfield_object"] = None

        # 2. Call super().get_visible with clean=False to perform vectorized visibility calculations
        # NGC uses is_star_catalog=True and ra_hours/dec_degrees columns,
        # so super().get_visible() does NOT need skyfield_objects yet.
        visible = super().get_visible(
            conditions,
            start,
            stop,
            hours_margin=hours_margin,
            sort_by=sort_by,
            star_magnitude_limit=star_magnitude_limit,
            limiting_magnitude=limiting_magnitude,
            clean=False,
            **kwargs,
        )

        if visible.empty:
            return filter_technical_columns(visible) if clean else visible

        # 3. Apply exclude_messier filter to visible objects
        if exclude_messier and "M" in visible.columns:
            visible = visible[visible["M"].isna()]

        if visible.empty:
            return filter_technical_columns(visible) if clean else visible  # type: ignore[return-value]

        # 4. Defer restoration of skyfield_objects and Pint units to visible subset
        from skyfield.api import Star

        from ..units import get_unit_registry

        ureg = get_unit_registry()

        # Identify which visible objects still need restoration (missing Skyfield object
        # or Pint Quantity magnitude). We use the master catalog (self.objects) as the
        # source of truth for existing restorations.
        # Optimization: select the visible rows once and use a vectorized null check,
        # instead of two scalar ``.at`` lookups per visible object.
        visible_index = visible.index
        skyfield_objects = self.objects.loc[visible_index, "skyfield_object"]
        magnitudes = self.objects.loc[visible_index, "Magnitude"]
        needs_restoration = pd.isnull(skyfield_objects).to_numpy() | np.array(
            [not hasattr(m, "magnitude") for m in magnitudes.to_numpy()]
        )
        indices_needing_restoration = cast(pd.Index, visible_index[needs_restoration])

        if len(indices_needing_restoration) > 0:
            # Vectorized Skyfield Star restoration
            # Since NGC catalog has fixed RA/Dec, we can use them directly
            ras = self.objects.loc[indices_needing_restoration, "ra_hours"].values
            decs = self.objects.loc[indices_needing_restoration, "dec_degrees"].values
            sky_objs = [
                Star(ra_hours=r, dec_degrees=d) if pd.notna(r) and pd.notna(d) else None
                for r, d in zip(ras, decs)
            ]
            self.objects.loc[indices_needing_restoration, "skyfield_object"] = (
                _object_array(sky_objs)
            )

            # Vectorized Pint Magnitude restoration
            mags_q = list(
                self.objects.loc[indices_needing_restoration, "Magnitude_float"].values
                * ureg.mag
            )
            self.objects.loc[indices_needing_restoration, "Magnitude"] = _object_array(
                mags_q
            )

            # Vectorized Pint Size restoration
            # Extract plain floats first to handle both raw floats and already-restored Quantities
            sizes_major_raw = self.objects.loc[
                indices_needing_restoration, ObjectTableLabels.SIZE_MAJOR
            ].values
            if hasattr(sizes_major_raw, "dtype") and sizes_major_raw.dtype == object:
                # Object array likely contains Quantities; extract magnitudes
                sizes_major_floats = np.array(
                    [getattr(v, "magnitude", v) for v in sizes_major_raw], dtype=float
                )
            else:
                sizes_major_floats = np.atleast_1d(sizes_major_raw)
            sizes_major_q = list(sizes_major_floats * ureg.arcminute)

            sizes_minor_raw = self.objects.loc[
                indices_needing_restoration, ObjectTableLabels.SIZE_MINOR
            ].values
            if hasattr(sizes_minor_raw, "dtype") and sizes_minor_raw.dtype == object:
                sizes_minor_floats = np.array(
                    [getattr(v, "magnitude", v) for v in sizes_minor_raw], dtype=float
                )
            else:
                sizes_minor_floats = np.atleast_1d(sizes_minor_raw)
            sizes_minor_q = list(sizes_minor_floats * ureg.arcminute)
            self.objects.loc[
                indices_needing_restoration, ObjectTableLabels.SIZE_MAJOR
            ] = _object_array(sizes_major_q)
            self.objects.loc[
                indices_needing_restoration, ObjectTableLabels.SIZE_MINOR
            ] = _object_array(sizes_minor_q)

            # Refresh the 'visible' slice with restored objects for returning to the caller.
            # Optimization: pass object ndarrays instead of Series/lists so Pandas does not
            # try to coerce each Pint quantity or Skyfield object while assigning.
            restored_cols = [
                "skyfield_object",
                ObjectTableLabels.MAGNITUDE,
                ObjectTableLabels.SIZE_MAJOR,
                ObjectTableLabels.SIZE_MINOR,
            ]
            for col in restored_cols:
                visible.loc[indices_needing_restoration, col] = self.objects.loc[
                    indices_needing_restoration, col
                ].to_numpy(dtype=object)

        if clean:
            visible = filter_technical_columns(cast(pd.DataFrame, visible))

        return visible  # type: ignore[return-value]

    def get_skyfield_object(self, obj):
        # Handle lazy skyfield_object restoration
        # Case 1: DataFrame passed for vectorized Star creation
        if isinstance(obj, pd.DataFrame):
            from skyfield.api import Star

            return Star(
                ra_hours=obj["ra_hours"].to_numpy(),
                dec_degrees=obj["dec_degrees"].to_numpy(),
            )

        # Case 2: Individual object (Series, dict, or namedtuple)
        sky_obj = getattr(
            obj,
            "skyfield_object",
            obj.get("skyfield_object") if isinstance(obj, dict) else None,
        )
        if sky_obj is not None and pd.notna(sky_obj):
            return sky_obj

        # Reconstruct if missing (lazy loading or unpickled)
        ra = getattr(
            obj, "ra_hours", obj.get("ra_hours") if isinstance(obj, dict) else None
        )
        dec = getattr(
            obj,
            "dec_degrees",
            obj.get("dec_degrees") if isinstance(obj, dict) else None,
        )

        if ra is not None and dec is not None:
            return self.fixed_body(ra, dec)

        return None

    @staticmethod
    def normalize_name(n):
        """
        Normalize NGC/IC names to a standard format (e.g., 'NGC 224' -> 'NGC0224').
        """
        return internal_normalize_name(n)

    def find_by_name(self, name):
        """
        Finds a NGC object by its name (e.g., "NGC 224" or "IC 71").
        """
        norm_name = self.normalize_name(name)

        if self.objects.empty:
            return None

        mask = pd.Series(False, index=self.objects.index)

        # Optimization: use pre-calculated normalized columns if available
        if "NGC_norm" in self.objects.columns:
            mask |= self.objects["NGC_norm"] == norm_name
        elif ObjectTableLabels.NGC in self.objects.columns:
            mask |= (
                self.normalize_name(self.objects[ObjectTableLabels.NGC]) == norm_name
            )

        if "Name_norm" in self.objects.columns:
            mask |= self.objects["Name_norm"] == norm_name
        elif ObjectTableLabels.NAME in self.objects.columns:
            mask |= (
                self.normalize_name(self.objects[ObjectTableLabels.NAME]) == norm_name
            )

        if "IC_norm" in self.objects.columns:
            mask |= self.objects["IC_norm"] == norm_name
        elif ObjectTableLabels.IC in self.objects.columns:
            mask |= self.normalize_name(self.objects[ObjectTableLabels.IC]) == norm_name

        result = self.objects[mask]
        if not result.empty:
            return self.get_skyfield_object(result.iloc[0])
        return None
