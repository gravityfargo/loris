from __future__ import annotations

import contextlib
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis.strategies import text

from loris import img_info
from loris.loris_exception import IIIFSyntaxError, RequestError
from loris.parameters import (
    FULL_MODE,
    PCT_MODE,
    PIXEL_MODE,
    RegionParameter,
    RotationParameter,
    SizeParameter,
)
from tests import loris_t

if TYPE_CHECKING:
    from loris.img_info import ImageInfo


def build_image_info(width: int = 100, height: int = 100) -> ImageInfo:
    """Produces an ``ImageInfo`` object of the given dimensions."""
    info = img_info.ImageInfo()
    info.width = width
    info.height = height
    return info


class _ParameterTest(loris_t.LorisTest):
    def _get_info_long_y(self) -> ImageInfo:
        # jp2, y is long dimension
        fp = self.test_jp2_color_fp
        fmt = self.test_jp2_color_fmt
        return img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

    def _get_info_long_x(self) -> ImageInfo:
        # jpeg, x is long dimension
        fp = self.test_jpeg_fp
        fmt = self.test_jpeg_fmt
        return img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)


class TestRegionParameter(_ParameterTest):
    def test_populate_slots_from_pct(self) -> None:
        info = self._get_info_long_y()
        rp = RegionParameter("pct:25,25,50,50", info)
        assert rp.pixel_x == int(info.width * 0.25)
        assert rp.pixel_y == int(info.height * 0.25)
        assert rp.pixel_w == int(info.width * 0.5)
        assert rp.pixel_h == int(info.height * 0.5)
        assert rp.decimal_x == Decimal("0.25")
        assert rp.decimal_y == Decimal("0.25")
        assert rp.decimal_w == Decimal("0.50")
        assert rp.decimal_h == Decimal("0.50")

    def test_populate_slots_from_pixel(self) -> None:
        info = self._get_info_long_x()
        rp = RegionParameter("797,900,1594,1600", info)
        assert rp.pixel_x == 797
        assert rp.pixel_y == 900
        assert rp.pixel_w == 1594
        assert rp.pixel_h == 1600
        assert rp.decimal_x == rp.pixel_x / Decimal(str(info.width))
        assert rp.decimal_y == rp.pixel_y / Decimal(str(info.height))
        assert rp.decimal_w == rp.pixel_w / Decimal(str(info.width))
        assert rp.decimal_h == rp.pixel_h / Decimal(str(info.height))

    def test_square_mode_long_y(self) -> None:
        # 5906 x 7200
        info = self._get_info_long_y()
        rp = RegionParameter("square", info)
        assert rp.pixel_x == 0
        assert rp.pixel_y == 647
        assert rp.pixel_w == 5906
        assert rp.pixel_h == 5906

    def test_square_mode_long_x(self) -> None:
        # 3600 x 2987
        info = self._get_info_long_x()
        rp = RegionParameter("square", info)
        assert rp.pixel_x == 306
        assert rp.pixel_y == 0
        assert rp.pixel_w == 2987
        assert rp.pixel_h == 2987

    def test_recognise_full_mode_if_correct_dimensions(self) -> None:
        info = build_image_info(1500, 800)
        rp = RegionParameter("0,0,1500,800", info)
        assert rp.mode == FULL_MODE

    def test_anything_except_four_coordinates_is_error(self) -> None:
        info = build_image_info()
        with pytest.raises(IIIFSyntaxError):
            RegionParameter("pct:100", info)

    def test_percentage_greater_than_100_is_error(self) -> None:
        info = build_image_info()
        with pytest.raises(RequestError):
            RegionParameter("pct:150,150,150,150", info)

    def test_x_parameter_greater_than_width_is_error(self) -> None:
        info = build_image_info(width=100)
        with pytest.raises(RequestError):
            RegionParameter("200,0,100,100", info)

    def test_y_parameter_greater_than_height_is_error(self) -> None:
        info = build_image_info(height=100)
        with pytest.raises(RequestError):
            RegionParameter("0,200,100,100", info)

    def test_canonical_uri_value_oob_w_pixel(self) -> None:
        info = self._get_info_long_x()  # x is long dimension
        x = 200
        offset = 1
        oob_w = info.width - x + offset
        rp = RegionParameter(f"{x},13,{oob_w},17", info)
        expected_canonical = f"{x},13,{info.width - x},17"
        # Note that the below will need to be changed if decimal precision is
        # changed (currently 25 places)
        assert rp.decimal_w == Decimal("0.9444444444444444444444444")
        assert rp.canonical_uri_value == expected_canonical

    def test_canonical_uri_value_oob_w_pct(self) -> None:
        info = self._get_info_long_y()  # y is long dimension
        x = 20
        w = 81
        rp = RegionParameter(f"pct:{x},13,{w},27", info)
        assert rp.decimal_w == Decimal("0.8")
        expected_canonical = "1181,936,4725,1944"
        assert rp.canonical_uri_value == expected_canonical

    def test_canonical_uri_value_oob_y_pixel(self) -> None:
        info = self._get_info_long_y()  # y is long dimension
        y = 300
        offset = 1  # request would be this many pixels OOB
        oob_h = info.height - y + offset
        rp = RegionParameter(f"29,{y},31,{oob_h}", info)
        expected_canonical = f"29,{y},31,{info.height - y}"
        assert rp.canonical_uri_value == expected_canonical

    def test_canonical_uri_value_oob_y_pct(self) -> None:
        info = self._get_info_long_x()  # x is long dimension
        y = 28.3
        h = 72.2
        rp = RegionParameter(f"pct:13,{y:f},17,{h:f}", info)
        expected_canonical = "468,845,612,2142"
        assert rp.canonical_uri_value == expected_canonical

    def test_syntax_exceptions(self) -> None:
        info = self._get_info_long_y()
        with pytest.raises(IIIFSyntaxError):
            RegionParameter("n:1,2,3,4", info)
        with pytest.raises(IIIFSyntaxError):
            RegionParameter("1,2,3,q", info)
        with pytest.raises(IIIFSyntaxError):
            RegionParameter("1,2,3", info)
        with pytest.raises(IIIFSyntaxError):
            RegionParameter("something", info)

    def test_request_exceptions(self) -> None:
        info = self._get_info_long_y()
        with pytest.raises(RequestError):
            RegionParameter("1,2,0,3", info)
        with pytest.raises(RequestError):
            RegionParameter("1,2,3,0", info)
        with pytest.raises(RequestError):
            RegionParameter("pct:100,2,3,0", info)

    def test_str(self) -> None:
        info = self._get_info_long_y()
        rp1 = RegionParameter("full", info)
        assert str(rp1) == "full"

        rp2 = RegionParameter("125,15,120,140", info)
        assert str(rp2) == "125,15,120,140"

        rp3 = RegionParameter("pct:41.6,7.5,40,70", info)
        assert str(rp3) == "pct:41.6,7.5,40,70"

        rp4 = RegionParameter("125,15,200,200", info)
        assert str(rp4) == "125,15,200,200"

        rp5 = RegionParameter("pct:41.6,7.5,66.6,100", info)
        assert str(rp5) == "pct:41.6,7.5,66.6,100"


class TestSizeParameter(_ParameterTest):
    def test_exceptions(self) -> None:
        info = self._get_info_long_y()
        rp = RegionParameter("pct:25,25,75,75", info)
        with pytest.raises(IIIFSyntaxError):
            SizeParameter("!25,", rp)
        with pytest.raises(IIIFSyntaxError):
            SizeParameter("!25", rp)
        with pytest.raises(IIIFSyntaxError):
            SizeParameter("25", rp)

    def test_zero_or_negative_percentage_is_rejected(self) -> None:
        info = build_image_info(100, 100)
        rp = RegionParameter("full", info)
        with pytest.raises(RequestError):
            SizeParameter("pct:0", rp)

    def test_very_small_pixel_width_is_positive(self) -> None:
        info = build_image_info(width=1, height=100)
        rp = RegionParameter("full", info)
        sp = SizeParameter(",50", rp)
        assert sp.w == 1

    def test_very_small_pixel_height_is_positive(self) -> None:
        info = build_image_info(width=100, height=1)
        rp = RegionParameter("full", info)
        sp = SizeParameter("50,", rp)
        assert sp.h == 1

    def test_very_small_percentage_width_is_positive(self) -> None:
        info = build_image_info(width=1, height=100)
        rp = RegionParameter("full", info)
        sp = SizeParameter("pct:50", rp)
        assert sp.w == 1

    def test_decimal_percentage_is_allowed(self) -> None:
        info = build_image_info(width=400, height=200)
        rp = RegionParameter("full", info)
        sp = SizeParameter("pct:6.25", rp)
        assert sp.w == 25

    def test_negative_x_percentage_is_rejected(self) -> None:
        info = build_image_info()
        with pytest.raises(RequestError):
            RegionParameter("pct:-5,100,100,100", info)

    def test_negative_y_percentage_is_rejected(self) -> None:
        info = build_image_info()
        with pytest.raises(RequestError):
            RegionParameter("pct:100,-5,100,100", info)

    def test_str_representation(self) -> None:
        info = build_image_info()
        rp = RegionParameter("full", info)
        for uri_value in [
            "full",
            "pct:50",
            "50,",
            ",50",
            "!50,50",
        ]:
            sp = SizeParameter(uri_value, rp)
            assert str(sp) == uri_value

    def test_very_small_percentage_height_is_positive(self) -> None:
        info = build_image_info(width=100, height=1)
        rp = RegionParameter("full", info)
        sp = SizeParameter("pct:50", rp)
        assert sp.h == 1

    def test_populate_slots_from_full(self) -> None:
        # full
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter("full", rp)
        assert not sp.force_aspect
        assert sp.mode == FULL_MODE
        assert sp.canonical_uri_value == FULL_MODE

        rp = RegionParameter("256,256,256,256", info)
        sp = SizeParameter("full", rp)
        assert not sp.force_aspect
        assert sp.mode == FULL_MODE
        assert sp.canonical_uri_value == FULL_MODE

    def test_populate_slots_from_pct(self) -> None:
        # pct:n
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter("pct:25", rp)
        assert not sp.force_aspect
        assert sp.mode == PCT_MODE
        assert sp.canonical_uri_value == "1476,"

        rp = RegionParameter("256,256,256,256", info)
        sp = SizeParameter("pct:25", rp)
        assert not sp.force_aspect
        assert sp.mode == PCT_MODE
        assert sp.canonical_uri_value == "64,"

        rp = RegionParameter("pct:0,0,50,50", info)
        sp = SizeParameter("pct:25", rp)
        assert not sp.force_aspect
        assert sp.mode == PCT_MODE
        assert sp.canonical_uri_value == "738,"

    def test_populate_slots_from_w_only(self) -> None:
        # w,
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter("180,", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "180,"

        rp = RegionParameter("200,300,500,600", info)
        sp = SizeParameter("125,", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "125,"
        assert type(sp.w) is int
        assert sp.w == 125
        assert type(sp.h) is int
        assert sp.h == 150

    def test_tiny_image(self) -> None:
        info = self._get_info_long_x()
        rp = RegionParameter("full", info)
        sp = SizeParameter("1,", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "1,"
        assert sp.w == 1
        assert sp.h == 1

    def test_populate_slots_from_h_only(self) -> None:
        # ,h
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter(",90", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "73,"

        rp = RegionParameter("50,290,360,910", info)
        sp = SizeParameter(",275", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "108,"

    def test_populate_slots_from_wh(self) -> None:
        # w,h
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter("48,48", rp)
        assert sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "48,48"

        rp = RegionParameter("15,16,23,42", info)
        sp = SizeParameter("60,60", rp)  # upsample!
        assert sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "60,60"

    def test_populate_slots_from_bang_wh(self) -> None:
        # !w,h
        info = self._get_info_long_y()

        rp = RegionParameter("full", info)
        sp = SizeParameter("!120,140", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "114,"

        rp = RegionParameter("0,0,125,160", info)
        sp = SizeParameter(
            "!120,140",
            rp,
        )
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "109,"

        rp = RegionParameter("0,0,125,160", info)
        sp = SizeParameter("!130,140", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "109,"

        rp = RegionParameter("50,80,140,160", info)
        sp = SizeParameter("!130,180", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "130,"

        rp = RegionParameter("50,80,140,160", info)
        sp = SizeParameter("!145,165", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "144,"

        rp = RegionParameter("50,80,140,180", info)
        sp = SizeParameter("!145,185", rp)
        assert not sp.force_aspect
        assert sp.mode == PIXEL_MODE
        assert sp.canonical_uri_value == "143,"

    def test_zero_width_or_height_is_rejected(self) -> None:
        info = build_image_info()
        rp = RegionParameter("full", info)
        with pytest.raises(RequestError):
            SizeParameter("0,", rp)
        with pytest.raises(RequestError):
            SizeParameter(",0", rp)
        with pytest.raises(RequestError):
            SizeParameter("0,0", rp)

    @given(text(alphabet="0123456789.,!"))
    def test_parsing_parameter_either_passes_or_is_exception(self, uri_value: str) -> None:
        info = build_image_info()
        rp = RegionParameter("full", info)
        with contextlib.suppress(RequestError, IIIFSyntaxError):
            SizeParameter(uri_value, rp)


class TestRotationParameter(_ParameterTest):
    def test_exceptions(self) -> None:
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("a")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("361")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("-1")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("!-1")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("!361")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("-0.1")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("1.3.6")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter("!2.7.13")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter(".")
        with pytest.raises(IIIFSyntaxError):
            RotationParameter(".0.")

    @given(text(alphabet="0123456789.!"))
    def test_parsing_parameter_either_passes_or_is_syntaxexception(self, xs: str) -> None:
        with contextlib.suppress(IIIFSyntaxError):
            RotationParameter(xs)

    def test_uri_value(self) -> None:
        rp = RotationParameter("0")
        assert rp.rotation == "0"

        rp = RotationParameter("46")
        assert rp.rotation == "46"

        rp = RotationParameter("180")
        assert rp.rotation == "180"

    def test_mirroring(self) -> None:
        rp = RotationParameter("180")
        assert not rp.mirror

        rp = RotationParameter("!180")
        assert rp.mirror

    def test_c14n(self) -> None:
        rp = RotationParameter("42.10")
        assert rp.canonical_uri_value == "42.1"

        rp = RotationParameter("180.0")
        assert rp.canonical_uri_value == "180"

        rp = RotationParameter("!180.0")
        assert rp.canonical_uri_value == "!180"

        rp = RotationParameter("!180.10")
        assert rp.canonical_uri_value == "!180.1"
