"""
IIIF Image API parameters as objects.

The attributes of this class should make it possible to work with most imaging
libraries without any further need to process the IIIF syntax.
"""

from loris.parameters.constants import DECIMAL_ONE, FULL_MODE, PCT_MODE, PIXEL_MODE, SQUARE_MODE
from loris.parameters.region import RegionParameter
from loris.parameters.rotation import RotationParameter
from loris.parameters.size import SizeParameter

__all__ = [
    "DECIMAL_ONE",
    "FULL_MODE",
    "PCT_MODE",
    "PIXEL_MODE",
    "SQUARE_MODE",
    "RegionParameter",
    "RotationParameter",
    "SizeParameter",
]
