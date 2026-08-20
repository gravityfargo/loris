"""
Superclass for integration tests.
"""

from __future__ import annotations

import unittest
from io import BytesIO
from logging import getLogger
from pathlib import Path
from shutil import rmtree
from typing import TYPE_CHECKING

from PIL.Image import Image
from PIL.Image import open as open_image
from werkzeug.test import Client

if TYPE_CHECKING:
    from configobj import ConfigObj

from loris.webapp import Loris, get_debug_config

logger = getLogger(__name__)


class LorisTest(unittest.TestCase):
    def build_client_from_config(self, config: ConfigObj) -> None:
        self.app = Loris(config)
        self.client = Client(self.app)

    def setUp(self) -> None:
        self.URI_BASE = "http://localhost"

        # for SimpleHTTPResolver
        self.SRC_IMAGE_CACHE = "/tmp/loris/cache/src_images"

        # create an instance of the app here that we can use in tests
        # see http://werkzeug.pocoo.org/docs/test/
        config = get_debug_config("kdu")
        config["logging"]["log_level"] = "INFO"
        self.build_client_from_config(config)

        # constant info about test images.
        test_img_dir = Path(__file__).parent.resolve() / "img"
        test_img_dir2 = Path(__file__).parent.resolve() / "img2"
        test_json_dir = Path(__file__).parent.resolve() / "json"
        test_icc_dir = Path(__file__).parent.resolve() / "icc"
        self.test_img_dir = str(test_img_dir)
        self.test_img_dir2 = str(test_img_dir2)

        self.test_jp2_color_fp = str(test_img_dir / "01" / "02" / "0001.jp2")
        self.test_jp2_color_info_fp = str(test_json_dir / "01" / "02" / "0001.jp2" / "info.json")
        self.test_jp2_color_fmt = "jp2"
        self.test_jp2_color_id = "01%2F02%2F0001.jp2"
        self.test_jp2_color_uri = f"{self.URI_BASE}/{self.test_jp2_color_id}"
        self.test_jp2_color_dims = (5906, 7200)
        self.test_jp2_color_levels = 6
        self.test_jp2_color_tiles = [{"width": 256, "scaleFactors": [1, 2, 4, 8, 16, 32, 64]}]
        self.test_jp2_color_sizes = [
            {"height": 113, "width": 93},
            {"height": 225, "width": 185},
            {"height": 450, "width": 370},
            {"height": 900, "width": 739},
            {"height": 1800, "width": 1477},
            {"height": 3600, "width": 2953},
            {"height": 7200, "width": 5906},
        ]

        self.test_jp2_gray_fp = str(test_img_dir / "01" / "02" / "gray.jp2")
        self.test_jp2_gray_fmt = "jp2"
        self.test_jp2_gray_id = "01%2F02%2Fgray.jp2"
        self.test_jp2_gray_uri = f"{self.URI_BASE}/{self.test_jp2_gray_id}"
        self.test_jp2_gray_dims = (2477, 3200)  # w,h
        self.test_jp2_gray_sizes = [
            {"height": 50, "width": 39},
            {"height": 100, "width": 78},
            {"height": 200, "width": 155},
            {"height": 400, "width": 310},
            {"height": 800, "width": 620},
            {"height": 1600, "width": 1239},
            {"height": 3200, "width": 2477},
        ]
        self.test_jp2_gray_tiles = [{"width": 256, "scaleFactors": [1, 2, 4, 8, 16, 32, 64]}]

        self.test_jpeg_fp = str(test_img_dir / "01" / "03" / "0001.jpg")
        self.test_jpeg_fmt = "jpg"
        self.test_jpeg_id = "01%2F03%2F0001.jpg"
        self.test_jpeg_uri = f"{self.URI_BASE}/{self.test_jpeg_id}"
        self.test_jpeg_dims = (3600, 2987)  # w,h
        self.test_jpeg_sizes: list[dict] = []

        self.test_jpeg_grid_fp = str(test_img_dir / "black_white_grid.jpg")
        self.test_jpeg_grid_id = "black_white_grid.jpg"
        self.test_jpeg_grid_dims = (120, 120)

        self.test_tiff_fp = str(test_img_dir / "01" / "04" / "0001.tif")
        self.test_tiff_fmt = "tif"
        self.test_tiff_id = "01%2F04%2F0001.tif"
        self.test_tiff_uri = f"{self.URI_BASE}/{self.test_tiff_id}"
        self.test_tiff_dims = (839, 1080)
        self.test_tiff_sizes: list[dict] = []

        self.test_png_fp = str(test_img_dir / "henneken.png")
        self.test_png_fp2 = str(test_img_dir2 / "henneken.png")
        self.test_png_fmt = "png"
        self.test_png_id = "henneken.png"
        self.test_png_uri = f"{self.URI_BASE}/{self.test_png_id}"
        self.test_png_dims = (504, 360)  # w,h
        self.test_png_sizes: list[dict] = []

        self.test_altpng_id = "foo.png"
        self.test_altpng_fp = str(test_img_dir2 / "foo.png")

        self.test_jp2_with_embedded_profile_id = "47102787.jp2"
        self.test_jp2_with_embedded_profile_fp = str(test_img_dir / self.test_jp2_with_embedded_profile_id)
        self.test_jp2_embedded_profile_copy_fp = str(test_icc_dir / "profile.icc")
        self.test_jp2_with_embedded_profile_fmt = "jp2"
        self.test_jp2_with_embedded_profile_uri = f"{self.URI_BASE}/{self.test_jp2_with_embedded_profile_id}"

        # A copy of 47102787.jp2, with the embedded color profile converted
        # to sRGB and saved as JPG.
        self.test_jp2_with_embedded_profile_to_srgb_jpg_fp = str(test_img_dir / "47102787_to_srgb.jpg")

        self.test_jpeg_with_embedded_profile_id = "jpeg_with_p3_profile.jpg"
        self.test_jpeg_with_embedded_profile_fp = str(test_img_dir / self.test_jpeg_with_embedded_profile_id)

        # A JPEG with an embedded CMYK profile.  Public domain image downloaded
        # from https://commons.wikimedia.org/wiki/File:Frog_logo_CMYK.jpg
        self.test_jpeg_with_embedded_cmyk_profile_id = "jpeg_with_cmyk_profile.jpg"

        self.test_jp2_with_precincts_id = "sul_precincts.jp2"
        self.test_jp2_with_precincts_fp = str(test_img_dir / self.test_jp2_with_precincts_id)
        self.test_jp2_with_precincts_fmt = "jp2"
        self.test_jp2_with_precincts_uri = f"{self.URI_BASE}/{self.test_jp2_with_precincts_id}"
        self.test_jp2_with_precincts_sizes = [
            {"height": 93, "width": 71},
            {"height": 186, "width": 141},
            {"height": 372, "width": 281},
            {"height": 743, "width": 561},
            {"height": 1486, "width": 1122},
            {"height": 2972, "width": 2244},
            {"height": 5944, "width": 4488},
        ]
        self.test_jp2_with_precincts_tiles = [
            {"width": 128, "scaleFactors": [1, 2, 4, 8, 16]},
            {"width": 256, "scaleFactors": [32, 64]},
        ]

        # An ICC v2 sRGB color profile.
        # Downloaded from http://www.color.org/srgbprofiles.xalter
        self.srgb_color_profile_fp = str(test_icc_dir / "sRGB2014.icc")

    def tearDown(self) -> None:
        # empty the cache
        dps = (
            self.SRC_IMAGE_CACHE,
            self.app.app_configs["img.ImageCache"]["cache_dp"],
            self.app.app_configs["img_info.InfoCache"]["cache_dp"],
            self.app.tmp_dp,
            self.app.app_configs["transforms"]["jp2"]["tmp_dp"],
        )
        for dp in dps:
            if Path(dp).exists():
                for p in Path(dp).iterdir():
                    if p.is_dir():
                        rmtree(p)
                        logger.debug("Removed %s", p)
                    else:  # TODO: make sure this covers symlinks
                        p.unlink()
                        logger.debug("Removed %s", p)
        for dp in dps:
            Path(dp).mkdir(parents=True, exist_ok=True)

    def request_image_from_client(self, request_path: str) -> Image:
        resp = self.client.get(request_path)
        assert resp.status_code == 200

        image_bytes = BytesIO(resp.data)
        return open_image(image_bytes)
