from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from logging import getLogger
from math import floor
from typing import TYPE_CHECKING

from loris.loris_exception import IIIFSyntaxError, RequestError
from loris.parameters.constants import DECIMAL_ONE, FULL_MODE, PCT_MODE, PIXEL_MODE, SQUARE_MODE

if TYPE_CHECKING:
    from collections.abc import Sequence

    from loris.img_info import ImageInfo

logger = getLogger(__name__)


@dataclass(slots=True, eq=False)
class RegionParameter:
    """Internal representation of the region slice of an IIIF image URI.

    Slots:
        uri_value (str):
            The region slice of the URI.
        canonical_uri_value (str):
            The normalized (pixel-based, in-bounds) region slice of the URI.
        mode (str):
            One of 'full', 'square', 'pct', or 'pixel'
        image_info (ImageInfo)
        pixel_x (int)
        decimal_x (Decimal)
        pixel_y (int)
        decimal_y (Decimal)
        pixel_w (int)
        decimal_w (Decimal)
        pixel_h (int)
        decimal_h (Decimal)
    """

    uri_value: str
    image_info: ImageInfo
    canonical_uri_value: str = field(init=False)
    pixel_x: int = field(init=False)
    decimal_x: Decimal = field(init=False)
    pixel_y: int = field(init=False)
    decimal_y: Decimal = field(init=False)
    pixel_w: int = field(init=False)
    decimal_w: Decimal = field(init=False)
    pixel_h: int = field(init=False)
    decimal_h: Decimal = field(init=False)
    mode: str = field(init=False)

    def __str__(self) -> str:
        return self.uri_value

    def __post_init__(self) -> None:
        """Parse the uri_value into the object.

        Raises:
            IIIFSyntaxError
            RequestError
        """
        self.mode = RegionParameter._mode_from_region_segment(self.uri_value, self.image_info)

        logger.debug('Region mode is "%s" (from "%s")', self.mode, self.uri_value)

        if self.mode == FULL_MODE:
            self._populate_slots_for_full()
        elif self.mode == PIXEL_MODE:
            dimensions = self._pixel_dims_to_ints()
            self._populate_slots_from_pixels(dimensions)
        elif self.mode == SQUARE_MODE:
            self._populate_slots_for_square()
        else:  # self.mode == PCT_MODE:
            self._populate_slots_from_pct()

        logger.debug("decimal_x: %s", self.decimal_x)
        logger.debug("pixel_x: %d", self.pixel_x)
        logger.debug("decimal_y: %s", self.decimal_y)
        logger.debug("pixel_y: %d", self.pixel_y)
        logger.debug("decimal_w: %s", self.decimal_w)
        logger.debug("pixel_w: %d", self.pixel_w)
        logger.debug("decimal_h: %s", self.decimal_h)
        logger.debug("pixel_h: %d", self.pixel_h)

        self._canonicalize()

    def _canonicalize(self) -> None:
        self._check_for_oob_errors()
        self._adjust_to_in_bounds()
        # set canonical_uri_value to the equivalent pixel-based syntax after
        # all adjustments have been made.
        if self.mode != FULL_MODE:
            px = (self.pixel_x, self.pixel_y, self.pixel_w, self.pixel_h)
            self.canonical_uri_value = ",".join([str(p) for p in px])
        else:
            self.canonical_uri_value = FULL_MODE
        logger.debug("canonical uri_value for region %s", self.canonical_uri_value)

    def _adjust_to_in_bounds(self) -> None:
        if (self.decimal_x + self.decimal_w) > DECIMAL_ONE:
            self.decimal_w = DECIMAL_ONE - self.decimal_x
            self.pixel_w = self.image_info.width - self.pixel_x
            logger.info("decimal_w adjusted to: %s", self.decimal_w)
            logger.info("pixel_w adjusted to: %d", self.pixel_w)
        if (self.decimal_y + self.decimal_h) > DECIMAL_ONE:
            self.decimal_h = DECIMAL_ONE - self.decimal_y
            self.pixel_h = self.image_info.height - self.pixel_y
            logger.info("decimal_h adjusted to: %s", self.decimal_h)
            logger.debug("pixel_h adjusted to: %s", self.pixel_h)

    def _check_for_oob_errors(self) -> None:
        if any(axis < 0 for axis in (self.pixel_x, self.pixel_y)):
            raise RequestError(f"x and y region parameters must be 0 or greater ({self.uri_value}).")
        if self.decimal_x >= DECIMAL_ONE:
            raise RequestError(
                f"Region x parameter is greater than the width of the image. Image width is {self.image_info.width}"
            )
        if self.decimal_y >= DECIMAL_ONE:
            raise RequestError(
                f"Region y parameter is greater than the height of the image. Image height is {self.image_info.height}"
            )

    def _populate_slots_for_full(self) -> None:
        self.canonical_uri_value = FULL_MODE
        self.pixel_x = 0
        self.decimal_x = Decimal(0)
        self.pixel_y = 0
        self.decimal_y = Decimal(0)
        self.pixel_w = self.image_info.width
        self.decimal_w = DECIMAL_ONE
        self.pixel_h = self.image_info.height
        self.decimal_h = DECIMAL_ONE

    def _populate_slots_from_pct(self) -> None:
        """
        Raises:
            IIIFSyntaxError
            RequestError
        """
        # we convert these to pixels and update uri_value
        dimensions = [float(x) for x in self.uri_value.split(":")[1].split(",")]

        if len(dimensions) != 4:
            raise IIIFSyntaxError("Exactly (4) coordinates must be supplied.")
        if any(n > 100.0 for n in dimensions):
            raise RequestError("Region percentages must be less than or equal to 100.")
        if any((n <= 0) for n in dimensions[2:]):
            raise RequestError("Width and Height Percentages must be greater than 0.")

        # decimals
        self.decimal_x, self.decimal_y, self.decimal_w, self.decimal_h = [
            RegionParameter._pct_to_decimal(d) for d in dimensions
        ]

        # pixels
        self.pixel_x = int(floor(self.decimal_x * self.image_info.width))
        self.pixel_y = int(floor(self.decimal_y * self.image_info.height))
        self.pixel_w = int(floor(self.decimal_w * self.image_info.width))
        self.pixel_h = int(floor(self.decimal_h * self.image_info.height))

    def _populate_slots_for_square(self) -> None:
        """
        Raises:
            RequestError
            IIIFSyntaxError
        """
        # dimensions must be ints, for passing to _populate_slots_from_pixels
        if self.image_info.width > self.image_info.height:
            offset = (self.image_info.width - self.image_info.height) // 2
            dimensions = (offset, 0, self.image_info.height, self.image_info.height)
        else:
            offset = (self.image_info.height - self.image_info.width) // 2
            dimensions = (0, offset, self.image_info.width, self.image_info.width)
        return self._populate_slots_from_pixels(dimensions)

    def _pixel_dims_to_ints(self) -> list[int]:
        dimensions = [int(d) for d in self.uri_value.split(",")]
        if any(n <= 0 for n in dimensions[2:]):
            raise RequestError("Width and height must be greater than 0.")
        if len(dimensions) != 4:
            raise IIIFSyntaxError("Exactly (4) coordinates must be supplied.")
        return dimensions

    def _populate_slots_from_pixels(self, dimensions: Sequence[int]) -> None:
        # pixels
        self.pixel_x, self.pixel_y, self.pixel_w, self.pixel_h = dimensions
        # decimals
        self.decimal_x = Decimal(self.pixel_x) / Decimal(str(self.image_info.width))
        self.decimal_y = Decimal(self.pixel_y) / Decimal(str(self.image_info.height))
        self.decimal_w = Decimal(self.pixel_w) / Decimal(str(self.image_info.width))
        self.decimal_h = Decimal(self.pixel_h) / Decimal(str(self.image_info.height))

    @staticmethod
    def _mode_from_region_segment(region_segment: str, image_info: ImageInfo) -> str:
        """
        Get the mode of the request from the region segment.

        Args:
            region_segment (str)
        Returns:
            PCT_MODE, FULL_MODE, SQUARE_MODE or PIXEL_MODE
        Raises:
            IIIFSyntaxError if this can't be determined.
        """

        if region_segment == FULL_MODE:
            return FULL_MODE
        if region_segment == SQUARE_MODE:
            return SQUARE_MODE
        comma_segments = region_segment.split(",")
        if len(comma_segments) == 4 and all(
            [
                comma_segments[0] == "0",
                comma_segments[1] == "0",
                comma_segments[2] == str(image_info.width),
                comma_segments[3] == str(image_info.height),
            ]
        ):
            return FULL_MODE
        if all(n.isdigit() for n in comma_segments):
            return PIXEL_MODE
        if region_segment.split(":", maxsplit=1)[0] == "pct":
            return PCT_MODE
        raise IIIFSyntaxError(f"Region syntax {region_segment!r} is not valid.")

    @staticmethod
    def _pct_to_decimal(n: float) -> Decimal:
        return Decimal(str(n)) / Decimal("100.0")
