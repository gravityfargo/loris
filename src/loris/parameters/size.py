from __future__ import annotations

import re
from dataclasses import InitVar, dataclass, field
from decimal import Decimal
from logging import getLogger
from typing import TYPE_CHECKING

from loris.loris_exception import IIIFSyntaxError, RequestError
from loris.parameters.constants import DECIMAL_ONE, FULL_MODE, PCT_MODE, PIXEL_MODE

if TYPE_CHECKING:
    from loris.parameters.region import RegionParameter

logger = getLogger(__name__)


@dataclass(slots=True, eq=False)
class SizeParameter:
    """Internal representation of the size slice of an IIIF image URI.

    Slots:
        uri_value (str):
            The region slice of the URI.
        mode (str):
            One of 'full', 'pct', or 'pixel'
        canonical_uri_value (str):
            The uri_value after it has been normalized to the 'w,' form.
        force_aspect (bool):
            True if the aspect ratio of the image should not be preserved.
        w (int):
            The width.
        h (int):
            The height.
    """

    PCT_MODE_REGEX = re.compile(r"^pct:(?P<percentage>[0-9]+(\.[0-9]+)?)$")
    PIXEL_MODE_REGEX = re.compile(r"^(?P<best_fit>!?)(?P<width>[0-9]*),(?P<height>[0-9]*)$")

    uri_value: str
    region_parameter: InitVar[RegionParameter]
    canonical_uri_value: str = field(init=False)
    mode: str = field(init=False)
    force_aspect: bool = field(init=False)
    w: int = field(init=False)
    h: int = field(init=False)

    def __post_init__(self, region_parameter: RegionParameter) -> None:
        """Parse the URI slice into an object.

        Args:
            uri_value (str):
                The size slice of an IIIF image URI.
            region_parameter (RegionParameter):
                The region parameter of the request.

        Raises:
            IIIFSyntaxError
            RequestError
        """
        self.mode = SizeParameter.__mode_from_size_segment(self.uri_value)
        logger.debug('Size mode is "%s" (from "%s")', self.mode, self.uri_value)

        if self.mode == FULL_MODE:
            self.force_aspect = False
            self.w = region_parameter.pixel_w
            self.h = region_parameter.pixel_h
            self.canonical_uri_value = FULL_MODE
        else:
            if self.mode == PCT_MODE:
                self._populate_slots_from_pct(region_parameter)
            elif self.mode == PIXEL_MODE:
                self._populate_slots_from_pixels(region_parameter)
            else:  # pragma: no cover
                raise AssertionError(f"Unrecognised mode: {self.mode!r}")

            if self.force_aspect:
                self.canonical_uri_value = f"{self.w},{self.h}"
            else:
                self.canonical_uri_value = f"{self.w},"

            logger.debug("canonical uri_value for size: %s", self.canonical_uri_value)
            logger.debug("w %s", self.w)
            logger.debug("h %s", self.h)
            if any((dim <= 0 and dim is not None) for dim in (self.w, self.h)):
                raise RequestError("Width and height must both be positive numbers.")

    def _populate_slots_from_pct(self, region_parameter: RegionParameter) -> None:
        m = SizeParameter.PCT_MODE_REGEX.match(self.uri_value)
        assert m is not None

        self.force_aspect = False
        pct_decimal = Decimal(m.group("percentage")) * Decimal("0.01")
        logger.debug(pct_decimal <= Decimal(0))
        logger.debug("pct_decimal: %s", pct_decimal)

        if pct_decimal <= Decimal("0"):
            raise RequestError(f"Percentage supplied is less than 0 ({self.uri_value!r}).")

        w_decimal = region_parameter.pixel_w * pct_decimal
        h_decimal = region_parameter.pixel_h * pct_decimal
        logger.debug("w_decimal %s", w_decimal)
        logger.debug("h_decimal %s", h_decimal)
        # handle teeny, tiny requests.
        if 0 < w_decimal < 1:
            self.w = 1
        else:
            self.w = int(w_decimal)
        if 0 < h_decimal < 1:
            self.h = 1
        else:
            self.h = int(h_decimal)

    def _populate_slots_from_pixels(self, region_parameter: RegionParameter) -> None:
        m = SizeParameter.PIXEL_MODE_REGEX.match(self.uri_value)
        assert m is not None

        best_fit = bool(m.group("best_fit"))
        request_w = m.group("width")
        request_h = m.group("height")

        if (not best_fit) and request_w and (not request_h):
            self.force_aspect = False
            w = Decimal(request_w)
            reduce_by = Decimal(request_w) / region_parameter.pixel_w
            h = region_parameter.pixel_h * reduce_by

        elif (not best_fit) and (not request_w) and request_h:
            self.force_aspect = False
            h = Decimal(request_h)
            reduce_by = Decimal(request_h) / region_parameter.pixel_h
            w = region_parameter.pixel_w * reduce_by

        elif best_fit and request_w and request_h:
            self.force_aspect = False

            ratio_w = Decimal(request_w) / region_parameter.pixel_w
            ratio_h = Decimal(request_h) / region_parameter.pixel_h
            ratio = min(ratio_w, ratio_h)
            w = region_parameter.pixel_w * ratio
            h = region_parameter.pixel_h * ratio

        elif request_w and request_h:
            self.force_aspect = True
            w = Decimal(request_w)
            h = Decimal(request_h)

        else:  # pragma: no cover
            raise AssertionError(f"Incomplete size data in URI: {self.uri_value!r}")

        self.h = 1 if 0 < h < DECIMAL_ONE else int(h)
        self.w = 1 if 0 < w < DECIMAL_ONE else int(w)

    @staticmethod
    def __mode_from_size_segment(size_segment: str) -> str:
        """
        Get the mode of the request from the size segment.

        Args:
            size_segment (str)
        Returns:
            PCT_MODE, FULL_MODE, or PIXEL_MODE
        Raises:
            IIIFSyntaxError if this can't be determined.
        """
        if size_segment == "full":
            return FULL_MODE

        if SizeParameter.PCT_MODE_REGEX.match(size_segment):
            return PCT_MODE

        m = SizeParameter.PIXEL_MODE_REGEX.match(size_segment)
        # In best fit mode, we need both width and height to be specified.
        # Otherwise, we need at least one of width or height.
        if m is not None and (
            (m.group("best_fit") and m.group("width") and m.group("height"))
            or (not m.group("best_fit") and (m.group("width") or m.group("height")))
        ):
            return PIXEL_MODE

        raise IIIFSyntaxError(f"Size syntax {size_segment!r} is not valid.")

    def __str__(self) -> str:
        return self.uri_value
