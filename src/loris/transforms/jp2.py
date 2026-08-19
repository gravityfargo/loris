from __future__ import annotations

import contextlib
import subprocess
from io import BytesIO
from logging import getLogger
from math import ceil, log
from pathlib import Path
from typing import TYPE_CHECKING

from PIL.Image import open as open_image

# This import is only used for converting embedded color profiles to sRGB,
# which is a user-configurable setting.  If they don't have this enabled,
# the failure of this import isn't catastrophic.
with contextlib.suppress(ImportError):
    from PIL.ImageCms import PyCMSError

from loris.parameters import FULL_MODE
from loris.transforms.abstract import _AbstractTransformer
from loris.utils import decode_bytes

if TYPE_CHECKING:
    from PIL.Image import Image

    from loris.img import ImageRequest
    from loris.img_info import ImageInfo

logger = getLogger(__name__)


class _AbstractJP2Transformer(_AbstractTransformer):
    """
    Shared methods and configuration for the Kakadu and OpenJPEG transformers.
    """

    env: dict[str, str] | None

    def __init__(self, config: dict) -> None:
        self.tmp_dp = config["tmp_dp"]
        # if there's an error making the dirs, just let it propagate up
        Path(self.tmp_dp).mkdir(parents=True, exist_ok=True)
        super().__init__(config)
        self.transform_timeout = config.get("timeout", 120)

    def _scale_dim(self, dim: int, scale: int) -> int:
        return int(ceil(dim / float(scale)))

    def _get_closest_scale(self, req_w: int, req_h: int, full_w: int, full_h: int, scales: list[int]) -> int:
        if req_w > full_w or req_h > full_h:
            return 1
        return max([s for s in scales if self._scale_dim(full_w, s) >= req_w and self._scale_dim(full_h, s) >= req_h])

    def _scales_to_reduce_arg(self, image_request: ImageRequest, image_info: ImageInfo) -> str | None:
        # Scales from JP2 levels, so even though these are from the tiles
        # info.json, it's easier than using the sizes from info.json
        scales = [s for t in image_info.tiles for s in t["scaleFactors"]]
        is_full_region = image_request.region_param(image_info).mode == FULL_MODE
        arg = None
        if scales and is_full_region:
            full_w = image_info.width
            full_h = image_info.height
            req_w = image_request.size_param(image_info).w
            req_h = image_request.size_param(image_info).h
            closest_scale = self._get_closest_scale(req_w, req_h, full_w, full_h, scales)
            reduce_arg = int(log(closest_scale, 2))
            arg = str(reduce_arg)
        return arg

    def _process(
        self,
        transform_cmd: str,
        target_fp: str,
        image_request: ImageRequest,
        image_info: ImageInfo,
        tmp_img_fp: str,
    ) -> None:
        # generate tmp img with opj_decompress or kdu_expand
        try:
            subprocess.run(transform_cmd.split(), check=True, capture_output=True, env=self.env)
        except subprocess.CalledProcessError as e:
            msg = str(e)
            if e.stderr:
                msg = f"{msg}; stderr: {decode_bytes(e.stderr)}"
            if e.stdout:
                msg = f"{msg}; stdout: {decode_bytes(e.stdout)}"
            raise RuntimeError(msg)
        # now open that image with Pillow
        im: Image = open_image(tmp_img_fp)
        try:
            if self.map_profile_to_srgb and image_info.color_profile_bytes:
                emb_profile = BytesIO(image_info.color_profile_bytes)
                im = self._map_im_profile_to_srgb(im, emb_profile)
        except PyCMSError as err:
            logger.warning("Error converting %r to sRGB: %r", im, err)

        # now do any required transformations on the image
        self._derive_with_pil(
            im=im, target_fp=target_fp, image_request=image_request, image_info=image_info, crop=False
        )
