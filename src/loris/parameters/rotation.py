from __future__ import annotations

import re
from dataclasses import InitVar, dataclass, field
from logging import getLogger

from loris.loris_exception import IIIFSyntaxError

logger = getLogger(__name__)


@dataclass(slots=True, eq=False)
class RotationParameter:
    """Internal representation of the rotation slice of an IIIF image URI.

    See http://iiif.io/api/image/2.0/#rotation:

       The rotation parameter specifies mirroring and rotation. A leading
       exclamation mark ("!") indicates that the image should be mirrored by
       reflection on the vertical axis before any rotation is applied.
       The numerical value represents the number of degrees of clockwise
       rotation, and may be any floating point number from 0 to 360.

    Slots:
        canonical_uri_value (str)
        mirror (bool)
        rotation (str)
    """

    ROTATION_REGEX = re.compile(r"^(?P<mirror>!?)(?P<rotation>[\d.]+)$")

    uri_value: InitVar[str]
    canonical_uri_value: str = field(init=False)
    mirror: bool = field(init=False)
    rotation: str = field(init=False)

    def __post_init__(self, uri_value: str) -> None:
        """Take the uri value, and parse out mirror and rotation values.
        Args:
            uri_value (str): the rotation slice of the request URI.
        Raises:
            IIIFSyntaxError:
                If the argument is not a valid rotation slice.
        """

        match = RotationParameter.ROTATION_REGEX.match(uri_value)

        if not match:
            raise IIIFSyntaxError(f"Rotation parameter {uri_value!r} is not a number")

        self.mirror = bool(match.group("mirror"))
        self.rotation = match.group("rotation")

        try:
            self.canonical_uri_value = f"{float(self.rotation):g}"
        except ValueError:
            raise IIIFSyntaxError(f"Rotation parameter {uri_value!r} is not a floating point number.")

        if self.mirror:
            self.canonical_uri_value = f"!{self.canonical_uri_value}"

        if not 0.0 <= float(self.rotation) <= 360.0:
            raise IIIFSyntaxError(f"Rotation parameter {uri_value!r} is not between 0 and 360.")

        logger.debug("Canonical rotation parameter is %s", self.canonical_uri_value)
