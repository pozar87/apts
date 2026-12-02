import unittest
from datetime import datetime
from typing import Any, cast
from unittest.mock import MagicMock, patch

# We need the real classes to use them with isinstance in OpticsUtils.expand
from apts.opticalequipment.barlow import Barlow
from apts.opticalequipment.binoculars import Binoculars
from apts.opticalequipment.camera import Camera
from apts.opticalequipment.diagonal import Diagonal
from apts.opticalequipment.eyepiece import Eyepiece
from apts.opticalequipment.filter import Filter
from apts.opticalequipment.telescope import Telescope
from apts.optics import OpticalPath, OpticsUtils
from apts.units import get_unit_registry


class TestOptics(unittest.TestCase):
    def test_expand_binoculars(self):
        binos = MagicMock(spec=Binoculars)
        path = [binos]
        telescope, barlows, diagonals, filters, others, output = OpticsUtils.expand(
            path
        )
        self.assertEqual(telescope, binos)
        self.assertEqual(barlows, [])
        self.assertEqual(diagonals, [])
        self.assertEqual(filters, [])
        self.assertEqual(others, [])
        self.assertEqual(output, binos)

    def test_expand_telescope(self):
        t = MagicMock(spec=Telescope)
        b = MagicMock(spec=Barlow)
        d = MagicMock(spec=Diagonal)
        f = MagicMock(spec=Filter)
        e = MagicMock(spec=Eyepiece)

        path = [t, b, d, f, e]
        telescope, barlows, diagonals, filters, others, output = OpticsUtils.expand(
            path
        )

        self.assertEqual(telescope, t)
        self.assertEqual(barlows, [b])
        self.assertEqual(diagonals, [d])
        self.assertEqual(filters, [f])
        self.assertEqual(others, [])
        self.assertEqual(output, e)

    def test_barlows_multiplications(self):
        b1 = MagicMock()
        b1.magnification = 2
        b2 = MagicMock()
        b2.magnification = 3

        self.assertEqual(OpticsUtils.barlows_multiplications([b1, b2]), 6)
        self.assertEqual(OpticsUtils.barlows_multiplications([]), 1)

    def test_optical_path_zoom_binos(self):
        binos = MagicMock(spec=Binoculars)
        binos.magnification = 10
        path = OpticalPath(binos, [], [], [], [], binos)

        zoom = path.zoom()
        self.assertEqual(cast(Any, zoom).magnitude, 10)

    def test_optical_path_elements(self) -> None:
        t = MagicMock()
        e = MagicMock()
        b = MagicMock()
        path = OpticalPath(t, [b], [], [], [], e)

        elements = path.elements()
        self.assertEqual(elements, frozenset({t, e, b}))

    def test_optical_path_component_list(self) -> None:
        t = MagicMock(spec=Telescope)
        e = MagicMock(spec=Eyepiece)
        b = MagicMock(spec=Barlow)
        d = MagicMock(spec=Diagonal)
        f = MagicMock(spec=Filter)

        # Order: Telescope, Barlows, Diagonals, Filters, Others, Output
        path = OpticalPath(t, [b], [d], [f], [], e)

        components = path.component_list()
        self.assertEqual(components, [t, b, d, f, e])

    def test_optical_path_component_list_binos(self) -> None:
        binos = MagicMock(spec=Binoculars)
        path = OpticalPath(binos, [], [], [], [], binos)

        components = path.component_list()
        self.assertEqual(components, [binos])

    def test_get_image_orientation_binos(self) -> None:
        binos = MagicMock(spec=Binoculars)
        path = OpticalPath(binos, [], [], [], [], binos)
        self.assertEqual(path.get_image_orientation(), (False, False))

    def test_get_image_orientation_telescope(self):
        t = MagicMock(spec=Telescope)
        e = MagicMock()

        # Default telescope (inverted)
        path = OpticalPath(t, [], [], [], [], e)
        self.assertEqual(path.get_image_orientation(), (True, True))

        # With standard diagonal (vertical flip)
        d = MagicMock(spec=Diagonal)
        d.is_erecting = False
        path_d = OpticalPath(t, [], [d], [], [], e)
        # (True, True) + vertical flip -> (True, False)
        self.assertEqual(path_d.get_image_orientation(), (True, False))

        # With erecting diagonal (horizontal and vertical flip)
        de = MagicMock(spec=Diagonal)
        de.is_erecting = True
        path_de = OpticalPath(t, [], [de], [], [], e)
        # (True, True) + (True, True) -> (False, False)
        self.assertEqual(path_de.get_image_orientation(), (False, False))

    def test_npf_rule(self):
        t = MagicMock(spec=Telescope)
        t.focal_length = 400 * get_unit_registry().mm
        t.focal_ratio.return_value = 5.6 * get_unit_registry().dimensionless

        c = MagicMock(spec=Camera)
        c.pixel_size.return_value = 3.76 * get_unit_registry().micrometer

        path = OpticalPath(t, [], [], [], [], c)

        # Complete NPF (default)
        # NPF = (16.9*5.6 + 0.10*400 + 13.7*3.76) / 400
        # NPF = (94.64 + 40.0 + 51.512) / 400 = 186.152 / 400 = 0.46538
        npf = path.npf_rule()
        self.assertAlmostEqual(cast(Any, npf).magnitude, 0.46538, places=5)
        self.assertEqual(cast(Any, npf).units, get_unit_registry().second)

        # With declination 60 degrees (cos(60) = 0.5)
        # NPF = 0.46538 / 0.5 = 0.93076
        npf_60 = path.npf_rule(declination=60)
        self.assertAlmostEqual(cast(Any, npf_60).magnitude, 0.93076, places=5)

    def test_npf_rule_simplified(self):
        t = MagicMock(spec=Telescope)
        t.focal_length = 400 * get_unit_registry().mm
        t.focal_ratio.return_value = 5.6 * get_unit_registry().dimensionless

        c = MagicMock(spec=Camera)
        c.pixel_size.return_value = 3.76 * get_unit_registry().micrometer

        path = OpticalPath(t, [], [], [], [], c)

        # Simplified NPF
        # NPF = (35*5.6 + 30*3.76) / 400 = (196 + 112.8) / 400 = 308.8 / 400 = 0.772
        npf = path.npf_rule(simplified=True)
        self.assertAlmostEqual(cast(Any, npf).magnitude, 0.772, places=3)
        self.assertEqual(cast(Any, npf).units, get_unit_registry().second)

        # With declination 60 degrees
        npf_60 = path.npf_rule(declination=60, simplified=True)
        self.assertAlmostEqual(cast(Any, npf_60).magnitude, 1.544, places=3)

    def test_rule_of_500(self):
        t = MagicMock(spec=Telescope)
        t.focal_length = 50 * get_unit_registry().mm

        c = MagicMock(spec=Camera)
        # APS-C Nikon: 23.5 x 15.7 -> diag ~ 28.26mm
        # crop_factor = 43.27 / 28.26 ~ 1.53
        c.sensor_width = 23.5 * get_unit_registry().mm
        c.sensor_height = 15.7 * get_unit_registry().mm

        path = OpticalPath(t, [], [], [], [], c)

        # 500 / (50 * 1.53) = 500 / 76.5 ~ 6.536
        r500 = path.rule_of_500()

        diagonal = (23.5**2 + 15.7**2) ** 0.5
        crop_factor = 43.27 / diagonal
        expected = 500 / (50 * crop_factor)

        self.assertAlmostEqual(cast(Any, r500).magnitude, expected, places=3)
        self.assertEqual(cast(Any, r500).units, get_unit_registry().second)

    def test_optical_path_fov_methods(self):
        t = MagicMock(spec=Telescope)
        t.focal_length = 1000 * get_unit_registry().mm

        c = MagicMock(spec=Camera)
        c.sensor_width = 36 * get_unit_registry().mm
        c.sensor_height = 24 * get_unit_registry().mm

        # Mock field_of_view_width etc. since we are testing OpticalPath's delegation
        c.field_of_view_width.return_value = 2.0 * get_unit_registry().deg
        c.field_of_view_height.return_value = 1.0 * get_unit_registry().deg
        c.field_of_view_diagonal.return_value = 2.2 * get_unit_registry().deg

        path = OpticalPath(t, [], [], [], [], c)

        self.assertEqual(cast(Any, path.fov_width()).magnitude, 2.0)
        self.assertEqual(cast(Any, path.fov_height()).magnitude, 1.0)
        self.assertEqual(cast(Any, path.fov_diagonal()).magnitude, 2.2)

        # Verify calls
        c.field_of_view_width.assert_called_once()
        c.field_of_view_height.assert_called_once()
        c.field_of_view_diagonal.assert_called_once()

    def test_atmospheric_dispersion(self):
        t = MagicMock(spec=Telescope)
        path = OpticalPath(t, [], [], [], [], MagicMock())

        # At zenith (90 degrees), dispersion should be 0
        disp_90 = path.atmospheric_dispersion(90)
        self.assertEqual(cast(Any, disp_90).magnitude, 0.0)

        # At 45 degrees, tan(z) = 1.
        # Manual calculation for 400nm and 700nm gives ~1.437 arcseconds
        disp_45 = path.atmospheric_dispersion(45)
        self.assertAlmostEqual(cast(Any, disp_45).magnitude, 1.437, places=3)
        self.assertEqual(cast(Any, disp_45).units, get_unit_registry().arcsecond)

        # At 30 degrees, tan(z) = sqrt(3) ~ 1.732.
        # 1.4368 * 1.732 ~ 2.4886
        disp_30 = path.atmospheric_dispersion(30)
        self.assertAlmostEqual(cast(Any, disp_30).magnitude, 2.489, places=3)

    def test_sampling(self):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)

        # Rayleigh limit = 1.22 * 550nm / 100mm = 6.71e-6 rad = 1.38 arcsec
        t.rayleigh_limit.return_value = 1.38 * get_unit_registry().arcsecond

        path = OpticalPath(t, [], [], [], [], c)

        # Case 1: Under-sampled (ratio < 1.0)
        # scale = 2.0, r_limit = max(seeing=1.5, rayleigh=1.38) = 1.5
        # ratio = 1.5 / 2.0 = 0.75
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 2.0
            path.pixel_scale = MagicMock(return_value=mock_scale)
            self.assertEqual(path.sampling(seeing=1.5), "Under-sampled")

        # Case 2: Well-sampled (1.0 <= ratio <= 3.0)
        # scale = 1.0, r_limit = 1.5
        # ratio = 1.5 / 1.0 = 1.5
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 1.0
            path.pixel_scale = MagicMock(return_value=mock_scale)
            self.assertEqual(path.sampling(seeing=1.5), "Well-sampled")

        # Case 3: Over-sampled (ratio > 3.0)
        # scale = 0.4, r_limit = 1.5
        # ratio = 1.5 / 0.4 = 3.75
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 0.4
            path.pixel_scale = MagicMock(return_value=mock_scale)
            self.assertEqual(path.sampling(seeing=1.5), "Over-sampled")

        # Case 4: Zero pixel scale (robustness check)
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 0.0
            path.pixel_scale = MagicMock(return_value=mock_scale)
            self.assertIsNone(path.sampling(seeing=1.5))

    def test_sampling_status(self):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)
        path = OpticalPath(t, [], [], [], [], c)
        path.sampling = MagicMock(return_value="Well-sampled")

        self.assertEqual(path.sampling_status(seeing=2.0), "Well-sampled")
        path.sampling.assert_called_with(2.0)

    def test_ideal_planetary_focal_ratio(self):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)

        path = OpticalPath(t, [], [], [], [], c)

        # Pixel size 3.76um, k=5.0 -> 18.8
        with MagicMock() as mock_p_size:
            mock_p_size.to.return_value.magnitude = 3.76
            c.pixel_size.return_value = mock_p_size
            self.assertAlmostEqual(
                cast(float, path.ideal_planetary_focal_ratio(k=5.0)), 18.8
            )

        # Missing pixel size (robustness check)
        c.pixel_size.return_value = None
        self.assertIsNone(path.ideal_planetary_focal_ratio())

    def test_required_subs_for_snr(self):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)
        path = OpticalPath(t, [], [], [], [], c)

        # Mock object_flux and sky_flux
        # If signal s=10, background b=5, read noise squared r=4
        # target_snr = 5
        # n_required = 5^2 * (10 + 5 + 4) / 10^2 = 25 * 19 / 100 = 4.75 -> ceil -> 5
        path.object_flux = MagicMock(return_value=1.0)  # e-/s
        path.sky_flux = MagicMock(return_value=0.5)  # e-/s/pixel
        c.read_noise = 2.0  # e- (r = 4)

        exposure_time = 10.0
        # s = 1.0 * 10.0 = 10.0
        # b = 0.5 * 10.0 * 1 = 5.0 (n_pix=1)
        # r = 2.0^2 * 1 = 4.0 (n_pix=1)

        n_subs = path.required_subs_for_snr(
            target_snr=5.0,
            magnitude=10.0,
            sqm=21.0,
            exposure_time=exposure_time,
            n_pix=1,
        )

        self.assertEqual(n_subs, 5.0)

    @patch("apts.utils.planetary.get_planet_angular_diameter")
    def test_planetary_size_in_pixels(self, mock_diameter):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)
        path = OpticalPath(t, [], [], [], [], c)

        # Mock pixel scale to be 1.0 arcsec/pixel
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 1.0
            path.pixel_scale = MagicMock(return_value=mock_scale)

            # Mock angular diameter to be 45.0 arcseconds (Jupiter)
            mock_diameter.return_value = 45.0

            size = path.planetary_size_in_pixels("jupiter", datetime(2025, 1, 1))
            self.assertEqual(size, 45.0)

    @patch("apts.utils.planetary.get_saturn_ring_details")
    def test_saturn_ring_size_in_pixels(self, mock_details):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)
        path = OpticalPath(t, [], [], [], [], c)

        # Mock pixel scale to be 0.5 arcsec/pixel
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 0.5
            path.pixel_scale = MagicMock(return_value=mock_scale)

            # Mock ring details
            mock_details.return_value = {
                "major_axis_arcsec": 40.0,
                "minor_axis_arcsec": 15.0,
            }

            ring_size = path.saturn_ring_size_in_pixels(datetime(2025, 1, 1))
            assert ring_size is not None
            major, minor = ring_size
            # 40.0 / 0.5 = 80.0
            # 15.0 / 0.5 = 30.0
            self.assertEqual(major, 80.0)
            self.assertEqual(minor, 30.0)

    def test_estimated_star_trailing(self):
        t = MagicMock(spec=Telescope)
        c = MagicMock(spec=Camera)
        path = OpticalPath(t, [], [], [], [], c)

        # Mock pixel scale to be 1.0 arcsec/pixel
        with MagicMock() as mock_scale:
            mock_scale.magnitude = 1.0
            path.pixel_scale = MagicMock(return_value=mock_scale)

            # exposure_time = 10s, declination = 0
            # trailing = (15.041 * 10 * cos(0)) / 1.0 = 150.41
            trailing = path.estimated_star_trailing(10.0, 0.0)
            assert trailing is not None
            self.assertAlmostEqual(trailing, 150.41, places=2)

            # exposure_time = 10s, declination = 60 (cos(60)=0.5)
            # trailing = (15.041 * 10 * 0.5) / 1.0 = 75.205
            trailing_60 = path.estimated_star_trailing(10.0, 60.0)
            assert trailing_60 is not None
            self.assertAlmostEqual(trailing_60, 75.205, places=3)


if __name__ == "__main__":
    unittest.main()
