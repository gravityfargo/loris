from __future__ import annotations

from io import BytesIO
from logging import getLogger
from typing import TYPE_CHECKING

from PIL.Image import Dither, Image, Resampling
from PIL.ImageOps import mirror

# This import is only used for converting embedded color profiles to sRGB,
# which is a user-configurable setting.  If they don't have this enabled,
# the failure of this import isn't catastrophic.
try:
    from PIL.ImageCms import PyCMSError, profileToProfile

    has_imagecms = True
except ImportError:
    has_imagecms = False

from loris.loris_exception import ConfigError

if TYPE_CHECKING:
    from loris.img import ImageRequest
    from loris.img_info import ImageInfo

logger = getLogger(__name__)


def _validate_color_profile_conversion_config(config: dict) -> None:
    """
    Validate the config for setting up color profile conversion.
    """
    if not config.get("map_profile_to_srgb", False):
        return

    if config["map_profile_to_srgb"] and not config.get("srgb_profile_fp"):
        raise ConfigError(
            "When map_profile_to_srgb=True, you need to give the path to "
            "an sRGB color profile in the srgb_profile_fp setting."
        )

    if config["map_profile_to_srgb"] and not has_imagecms:
        raise ConfigError(
            "When map_profile_to_srgb=True, you need to install Pillow with "
            "LittleCMS support.  See http://www.littlecms.com/ for instructions."
        )


class _AbstractTransformer:
    def __init__(self, config: dict) -> None:
        _validate_color_profile_conversion_config(config)
        self.config = config
        self.target_formats = config["target_formats"]
        self.dither_bitonal_images = config["dither_bitonal_images"]

    def transform(self, target_fp: str, image_request: ImageRequest, image_info: ImageInfo) -> None:
        """
        Args:
            target_fp (str)
            image_request (ImageRequest)
            image_info (ImageInfo)
        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"transform() not implemented for {cn}")

    @property
    def map_profile_to_srgb(self) -> bool:
        return self.config.get("map_profile_to_srgb", False)

    @property
    def srgb_profile_fp(self) -> str | None:
        return self.config.get("srgb_profile_fp")

    def _map_im_profile_to_srgb(self, im: Image, input_profile: BytesIO) -> Image:
        assert self.srgb_profile_fp is not None
        converted = profileToProfile(im, input_profile, self.srgb_profile_fp)
        assert converted is not None
        return converted

    def _derive_with_pil(  # noqa: PLR0917
        self,
        im: Image,
        target_fp: str,
        image_request: ImageRequest,
        image_info: ImageInfo,
        rotate: bool = True,
        crop: bool = True,
    ) -> None:
        """
        Once you have a PIL.Image, this can be used to do the IIIF operations.

        Args:
            im (PIL.Image)
            target_fp (str)
            image_request (ImageRequest)
            image_info (ImageInfo)
            rotate (bool):
                True by default; can be set to False in case the rotation was
                done further upstream.
            crop (bool):
                True by default; can be set to False when the region was already
                extracted further upstream.
        Returns:
            void (puts an image at target_fp)

        """
        region_param = image_request.region_param(image_info=image_info)

        if crop and region_param.canonical_uri_value != "full":
            # For PIL: "The box is a 4-tuple defining the left, upper, right,
            # and lower pixel coordinate."
            box = (
                region_param.pixel_x,
                region_param.pixel_y,
                region_param.pixel_x + region_param.pixel_w,
                region_param.pixel_y + region_param.pixel_h,
            )
            logger.debug("cropping to: %r", box)
            im = im.crop(box)

        # resize
        size_param = image_request.size_param(image_info=image_info)

        if size_param.canonical_uri_value != "full":
            wh = [int(size_param.w), int(size_param.h)]
            logger.debug("Resizing to: %r", wh)
            im = im.resize(wh, resample=Resampling.LANCZOS)

        rotation_param = image_request.rotation_param()

        if rotation_param.mirror:
            im = mirror(im)

        try:
            if self.map_profile_to_srgb and "icc_profile" in im.info:
                embedded_profile = BytesIO(im.info["icc_profile"])
                im = self._map_im_profile_to_srgb(im, embedded_profile)
        except PyCMSError as err:
            logger.warning("Error converting %r (%r) to sRGB: %r", image_request.ident, image_info.src_img_fp, err)

        if rotation_param.rotation != "0" and rotate:
            r = 0 - float(rotation_param.rotation)

            # We need to convert pngs here and not below if we want a
            # transparent background (A == Alpha layer)
            if float(rotation_param.rotation) % 90 != 0.0 and image_request.format == "png":
                im = im.convert("LA") if image_request.quality in ("gray", "bitonal") else im.convert("RGBA")

            im = im.rotate(r, expand=True)

        # If the source format is a PNG image with transparency (mode RGBA)
        # and we're writing as a non-transparent format (e.g. RGB), we need
        # to remove the transparency here.
        if not im.mode.endswith("A") or (im.mode == "RGBA" and image_request.format != "png"):
            if im.mode != "RGB" and image_request.quality not in ("gray", "bitonal"):
                im = im.convert("RGB")

            elif image_request.quality == "gray":
                im = im.convert("L")

            elif image_request.quality == "bitonal":
                # not 1-bit w. JPG
                dither = Dither.FLOYDSTEINBERG if self.dither_bitonal_images else Dither.NONE
                im = im.convert("1", dither=dither)

        if image_request.format == "jpg":
            # see http://pillow.readthedocs.org/en/latest/handbook/image-file-formats.html#jpeg
            im.save(target_fp, quality=90)

        elif image_request.format == "png":
            # see http://pillow.readthedocs.org/en/latest/handbook/image-file-formats.html#png
            im.save(target_fp, optimize=True, bits=256)

        elif image_request.format == "gif":
            # see http://pillow.readthedocs.org/en/latest/handbook/image-file-formats.html#gif
            im.save(target_fp)

        elif image_request.format == "webp":
            # see http://pillow.readthedocs.org/en/latest/handbook/image-file-formats.html#webp
            im.save(target_fp, quality=90)

        elif image_request.format == "tif":
            # see http://pillow.readthedocs.io/en/latest/handbook/image-file-formats.html#tiff
            im.save(target_fp, compression="None")
