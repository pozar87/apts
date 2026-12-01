from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pint import Quantity

from ..utils import OpticsUtils
from ..calculations import geometric as optics_utils


class GeometricMixIn:
    if TYPE_CHECKING:
        telescope: Any
        barlows: list[Any]
        output: Any
        filters: list[Any]
        _cache: dict[str, Any]

    def zoom(self) -> "Quantity":
        if "zoom" not in self._cache:
            self._cache["zoom"] = OpticsUtils.compute_zoom(
                self.telescope, self.barlows, self.output
            )
        return self._cache["zoom"]

    def effective_barlow(self) -> float:
        if "effective_barlow" not in self._cache:
            self._cache["effective_barlow"] = float(
                optics_utils.barlows_multiplications(self.barlows)
            )
        return self._cache["effective_barlow"]

    def _has_rectangular_fov(self) -> bool:
        """Cameras/smart telescopes report distinct H/V/diagonal fields of view."""
        from ...opticalequipment.camera import Camera
        from ...opticalequipment.smart_telescope import SmartTelescope

        return isinstance(self.output, (Camera, SmartTelescope))

    def fov(self) -> "Quantity":
        # For every output type ``field_of_view`` is defined in terms of
        # ``field_of_view_height`` (cameras/smart telescopes delegate directly,
        # other outputs default height back to ``field_of_view``). Delegating
        # here lets both accessors share a single cached value.
        return self.fov_height()

    def fov_width(self) -> "Quantity":
        if "fov_width" not in self._cache:
            if self._has_rectangular_fov():
                self._cache["fov_width"] = self.output.field_of_view_width(
                    self.telescope, self.zoom(), self.effective_barlow()
                )
            else:
                # Eyepieces, binoculars and naked eye use one value for all axes.
                self._cache["fov_width"] = self.fov()
        return self._cache["fov_width"]

    def fov_height(self) -> "Quantity":
        if "fov_height" not in self._cache:
            self._cache["fov_height"] = self.output.field_of_view_height(
                self.telescope, self.zoom(), self.effective_barlow()
            )
        return self._cache["fov_height"]

    def fov_diagonal(self) -> "Quantity":
        if "fov_diagonal" not in self._cache:
            if self._has_rectangular_fov():
                self._cache["fov_diagonal"] = self.output.field_of_view_diagonal(
                    self.telescope, self.zoom(), self.effective_barlow()
                )
            else:
                self._cache["fov_diagonal"] = self.fov()
        return self._cache["fov_diagonal"]

    def is_magnification_useful(self) -> bool:
        """
        Checks if the current magnification is within the theoretical useful range
        of the telescope. For non-visual outputs (cameras), it returns True.
        """
        if "is_magnification_useful" not in self._cache:
            self._cache["is_magnification_useful"] = (
                optics_utils.calculate_is_magnification_useful(
                    self.telescope, self.output, self.zoom()
                )
            )
        return self._cache["is_magnification_useful"]

    def brightness(self) -> "Quantity":
        if "brightness" not in self._cache:
            self._cache["brightness"] = optics_utils.calculate_brightness(
                self.telescope, self.output, self.zoom(), self.filters
            )
        return self._cache["brightness"]

    def exit_pupil(self) -> "Quantity":
        if "exit_pupil" not in self._cache:
            self._cache["exit_pupil"] = optics_utils.calculate_exit_pupil(
                self.telescope, self.zoom()
            )
        return self._cache["exit_pupil"]
