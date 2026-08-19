from __future__ import annotations

import unittest
from typing import TYPE_CHECKING

import PIL.Image
import pytest

if TYPE_CHECKING:
    from PIL.Image import Image
    from configobj import ConfigObj

from loris import transforms
from loris.loris_exception import ConfigError
from loris.webapp import get_debug_config
from tests import loris_t


class ColorConversionMixin:
    """
    Adds a helper method for testing that a transformer can edit the
    embedded color profile on an image.
    """

    if TYPE_CHECKING:
        srgb_color_profile_fp: str

        def request_image_from_client(self, request_path: str) -> Image: ...

        def build_client_from_config(self, config: ConfigObj) -> None: ...

    def _assert_can_edit_embedded_color_profile(self, ident: str, transformer: str, debug_config: str = "kdu") -> None:
        request_path = f"/{ident}/full/full/0/default.jpg"

        image_orig = self.request_image_from_client(request_path)

        # Set up an instance of the client with color profile editing.
        # We need to disable caching so the new request doesn't pick up
        # the cached image.
        config = get_debug_config(debug_config)
        config["transforms"][transformer]["map_profile_to_srgb"] = True
        config["transforms"][transformer]["srgb_profile_fp"] = self.srgb_color_profile_fp
        config["loris.Loris"]["enable_caching"] = False
        self.build_client_from_config(config)

        image_converted = self.request_image_from_client(request_path)

        # Now check that the image pixels have been edited -- this means
        # that the color profile has changed.  Because image conversion
        # isn't stable across platforms, this is the best we can do for now.
        # TODO: Maybe try image hashing here?
        assert image_orig.histogram() != image_converted.histogram()


class _ResizingTestMixin:
    """
    Tests that image resizing works correctly.
    """

    if TYPE_CHECKING:
        ident: str

        def request_image_from_client(self, request_path: str) -> Image: ...

    def test_resizing_image_with_fixed_width(self) -> None:
        request_path = f"/{self.ident}/full/300,/0/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.width == 300

    def test_resizing_image_with_fixed_height(self) -> None:
        request_path = f"/{self.ident}/full/,300/0/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.height == 300

    def test_resizing_image_with_best_fit(self) -> None:
        request_path = f"/{self.ident}/full/300,300/0/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.width <= 300
        assert image.height <= 300

    def test_resizing_image_with_fixed_dimensions(self) -> None:
        request_path = f"/{self.ident}/full/420,180/0/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.width <= 420
        assert image.height <= 180


class ExampleTransformer(transforms._AbstractTransformer):
    pass


class TestAbstractTransformer:
    def test_missing_transform_raises_not_implemented_error(self) -> None:
        e = ExampleTransformer(
            config={
                "target_formats": [],
                "dither_bitonal_images": "",
            }
        )
        with pytest.raises(NotImplementedError) as err:
            e.transform(target_fp=None, image_request=None, image_info=None)  # type: ignore[arg-type]
        assert str(err.value) == "transform() not implemented for ExampleTransformer"

    @pytest.mark.parametrize(
        "config",
        [
            {"map_profile_to_srgb": True},
            {"map_profile_to_srgb": True, "srgb_profile_fp": ""},
            {"map_profile_to_srgb": True, "srgb_profile_fp": None},
        ],
    )
    def test_bad_srgb_profile_fp_is_configerror(self, config: dict) -> None:
        with pytest.raises(ConfigError) as err:
            ExampleTransformer(config=config)
        assert "you need to give the path to an sRGB color profile" in str(err.value)

    def test_missing_littlecms_with_srgb_conversion_is_configerror(self) -> None:
        try:
            transforms.abstract.has_imagecms = False
            with pytest.raises(ConfigError) as err:
                ExampleTransformer(config={"map_profile_to_srgb": True, "srgb_profile_fp": "/home/profiles/srgb.icc"})
        finally:
            transforms.abstract.has_imagecms = True
        assert "you need to install Pillow with LittleCMS support" in str(err.value)


class UnitTestKakaduJP2Transformer(unittest.TestCase):
    def test_init(self) -> None:
        config = {
            "kdu_expand": "",
            "num_threads": 4,
            "kdu_libs": "",
            "map_profile_to_srgb": False,
            "tmp_dp": "/tmp/loris/tmp",
            "srgb_profile_fp": "",
            "target_formats": [],
            "dither_bitonal_images": "",
        }
        kdu_transformer = transforms.KakaduJP2Transformer(config)
        assert kdu_transformer.transform_timeout == 120
        config["timeout"] = 100
        kdu_transformer = transforms.KakaduJP2Transformer(config)
        assert kdu_transformer.transform_timeout == 100


class TestKakaduJP2Transformer(loris_t.LorisTest, ColorConversionMixin, _ResizingTestMixin):
    def setUp(self) -> None:
        super().setUp()
        self.ident = self.test_jp2_color_id

    def test_allows_jp2_upsample(self) -> None:
        # Makes a request rather than building everything from scratch
        ident = self.test_jp2_color_id
        request_path = f"/{ident}/full/pct:110/0/default.jpg"
        image = self.request_image_from_client(request_path)

        expected_dims = tuple(int(d * 1.10) for d in self.test_jp2_color_dims)

        assert expected_dims == image.size

    def test_can_edit_embedded_color_profile(self) -> None:
        self._assert_can_edit_embedded_color_profile(
            ident=self.test_jp2_with_embedded_profile_id, transformer="jp2", debug_config="kdu"
        )

    def test_kdu_expand_error(self) -> None:
        config = get_debug_config("kdu")
        config["transforms"]["jp2"]["kdu_expand"] = "lorisrandomzzz/kdu_expand"
        config["transforms"]["jp2"]["timeout"] = 1
        self.build_client_from_config(config)
        ident = self.test_jp2_color_id
        request_path = f"/{ident}/full/full/0/default.jpg"
        response = self.client.get(request_path)
        assert response.status_code == 500
        assert "Server Side Error: error generating derivative image: see log (500)" in response.data.decode("utf8")


class TestOPJJP2Transformer(loris_t.LorisTest, ColorConversionMixin):
    def setUp(self) -> None:
        super().setUp()
        self.ident = self.test_jp2_color_id

    def test_can_edit_embedded_color_profile(self) -> None:
        # By default, LorisTest uses the Kakadu transformer.  Switch to the
        # OPENJPEG transformer before we get the reference image.
        config = get_debug_config("opj")
        self.build_client_from_config(config)

        self._assert_can_edit_embedded_color_profile(
            ident=self.test_jp2_with_embedded_profile_id, transformer="jp2", debug_config="opj"
        )

    def test_opj_decompress_error(self) -> None:
        config = get_debug_config("opj")
        config["transforms"]["jp2"]["opj_decompress"] = "lorisrandomzzz/opj_decompress"
        config["transforms"]["jp2"]["timeout"] = 1
        self.build_client_from_config(config)
        ident = self.test_jp2_color_id
        request_path = f"/{ident}/full/full/0/default.jpg"
        response = self.client.get(request_path)
        assert response.status_code == 500
        assert "Server Side Error: error generating derivative image: see log (500)" in response.data.decode("utf8")


class TestPILTransformer(loris_t.LorisTest, ColorConversionMixin, _ResizingTestMixin):
    def setUp(self) -> None:
        super().setUp()
        self.ident = self.test_jpeg_id

    def test_png_rotate_has_alpha_transparency(self) -> None:
        ident = "test.png"
        rotate = "45"
        request_path = f"/{ident}/full/full/{rotate}/default.png"
        image = self.request_image_from_client(request_path)

        alpha = self.get_alpha_channel(image)

        # Instantiate transparency as False
        transparency = False

        # Loop on the alpha channel and see if we have a value of
        # 0 which means there's a transparent pixel there
        if alpha is not None:
            for i in alpha:
                if i == 0:
                    transparency = True

        assert transparency

    def get_alpha_channel(self, image: Image) -> bytes | None:
        """Return the alpha channel as a sequence of values, or None if there is no alpha channel."""
        if "A" not in image.getbands():
            return None
        return image.getchannel("A").tobytes()

    def test_can_edit_embedded_color_profile(self) -> None:
        self._assert_can_edit_embedded_color_profile(ident=self.test_jpeg_with_embedded_profile_id, transformer="jpg")

    def test_editing_embedded_color_profile_failure_is_not_error(self) -> None:
        ident = self.test_jpeg_with_embedded_cmyk_profile_id
        request_path = f"/{ident}/full/full/0/default.jpg"

        image_orig = self.request_image_from_client(request_path)

        # Set up an instance of the client with color profile editing.
        # We need to disable caching so the new request doesn't pick up
        # the cached image.
        config = get_debug_config("kdu")
        config["transforms"]["jpg"]["map_profile_to_srgb"] = True
        config["transforms"]["jpg"]["srgb_profile_fp"] = self.srgb_color_profile_fp
        config["loris.Loris"]["enable_caching"] = False
        self.build_client_from_config(config)

        image_converted = self.request_image_from_client(request_path)

        # Now fetch the image, and check that it remains unmodified.
        assert image_orig.histogram() == image_converted.histogram()

    def test_cropping_image_top_left_corner(self) -> None:
        ident = self.test_jpeg_grid_id
        request_path = f"/{ident}/pct:0,0,45,45/full/0/default.jpg"
        image = self.request_image_from_client(request_path)

        # If we select just the top left-hand corner, we expect that all
        # the pixels will be black.
        assert image.getcolors() == [(2916, (0, 0, 0))]

    def test_cropping_image_top_right_corner(self) -> None:
        ident = self.test_jpeg_grid_id
        request_path = f"/{ident}/pct:55,0,50,50/full/0/default.jpg"
        image = self.request_image_from_client(request_path)

        # If we select just the top right-hand corner, we expect that all
        # the pixels will be white.  Note that we select slightly beyond
        # halfway to avoid getting JPEG artefacts mixed in here.
        assert image.getcolors() == [(3240, (255, 255, 255))]

    def test_rotation_and_mirroring(self) -> None:
        ident = self.test_jpeg_grid_id

        # If we request the image without rotation, we expect to see a
        # black pixel in the top left-hand corner.
        request_path = f"/{ident}/full/full/0/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.getpixel((0, 0)) == (0, 0, 0)

        # Now if we rotate the image through 90 degrees, we'll see a
        # white pixel.
        request_path = f"/{ident}/full/full/90/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.getpixel((0, 0)) == (255, 255, 255)

        # Rotation through 180 degrees gets us a red pixel
        request_path = f"/{ident}/full/full/180/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.getpixel((0, 0)) == (254, 0, 0)

        # Rotation through 180 degrees with mirroring gets us a white pixel
        request_path = f"/{ident}/full/full/!180/default.jpg"
        image = self.request_image_from_client(request_path)
        assert image.getpixel((0, 0)) == (255, 255, 255)

    def test_can_request_gif_format(self) -> None:
        ident = self.test_jpeg_id
        request_path = f"/{ident}/full/full/0/default.gif"
        image = self.request_image_from_client(request_path)
        assert image.format == "GIF"

    def test_can_request_webp_format(self) -> None:
        ident = self.test_jpeg_id
        request_path = f"/{ident}/full/full/0/default.webp"
        image = self.request_image_from_client(request_path)
        assert image.format == "WEBP"

    def test_can_request_tif_format(self) -> None:
        ident = self.test_jpeg_id
        request_path = f"/{ident}/full/full/0/default.tif"
        image = self.request_image_from_client(request_path)
        assert image.format == "TIFF"

    def test_convert_to_bitonal_with_rotation_is_mode_la(self) -> None:
        request_path = f"/{self.ident}/full/full/45/bitonal.png"
        image = self.request_image_from_client(request_path)
        assert image.mode == "LA"

    def test_convert_to_gray_with_rotation_is_mode_la(self) -> None:
        request_path = f"/{self.ident}/full/full/45/gray.png"
        image = self.request_image_from_client(request_path)
        assert image.mode == "LA"

    def test_convert_to_gray_with_no_alpha_is_mode_l(self) -> None:
        request_path = f"/{self.test_jpeg_id}/full/full/0/gray.jpg"
        image = self.request_image_from_client(request_path)
        assert image.mode == "L"

    def test_jpeg_encoded_tif_can_be_retrieved(self) -> None:
        # This checks an issue with Pillow where attempting to load
        # JPEG-compressed TIFFs.  The test file is taken from the test case
        # described in https://github.com/python-pillow/Pillow/issues/2926.
        #
        # See https://github.com/loris-imageserver/loris/issues/405
        request_path = "/ycbcr-jpeg.tiff/full/full/0/default.jpg"
        self.request_image_from_client(request_path)

    def test_can_transform_transparent_png_as_nontransparent_format(self) -> None:
        ident = "png_with_transparency.png"
        request_path = f"/{ident}/full/full/0/default.jpg"
        self.request_image_from_client(request_path)

    def test_respects_pil_max_image_pixels(self) -> None:
        default_max_pixels = PIL.Image.MAX_IMAGE_PIXELS
        try:
            config = get_debug_config("kdu")
            config["transforms"]["pil_max_image_pixels"] = 1
            self.build_client_from_config(config)
            request_path = f"/{self.ident}/full/300,300/0/default.jpg"
            with pytest.raises(PIL.Image.DecompressionBombError):
                self.request_image_from_client(request_path)
        finally:
            # Because we have to mutate a value in an external library
            # it must be reset at the end of this test
            PIL.Image.MAX_IMAGE_PIXELS = default_max_pixels
