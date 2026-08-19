from __future__ import annotations

import tempfile
from logging import getLogger
from pathlib import Path
from typing import TYPE_CHECKING

from loris.loris_exception import TransformError
from loris.transforms.jp2 import _AbstractJP2Transformer

if TYPE_CHECKING:
    from loris.img import ImageRequest
    from loris.img_info import ImageInfo
    from loris.parameters import RegionParameter

logger = getLogger(__name__)


class OPJJP2Transformer(_AbstractJP2Transformer):
    def __init__(self, config: dict) -> None:
        self.opj_decompress = config["opj_decompress"]
        self.env = None
        super().__init__(config)

    def _region_to_opj_arg(self, region_param: RegionParameter) -> str | None:
        """
        Args:
            region_param (params.RegionParam)

        Returns (str): e.g. 'x0,y0,x1,y1'
        """
        arg = None
        if region_param.mode != "full":
            x0 = region_param.pixel_x
            y0 = region_param.pixel_y
            x1 = region_param.pixel_x + region_param.pixel_w
            y1 = region_param.pixel_y + region_param.pixel_h
            arg = ",".join(map(str, (x0, y0, x1, y1)))
        logger.debug("opj region parameter: %s", arg)
        return arg

    def transform(self, target_fp: str, image_request: ImageRequest, image_info: ImageInfo) -> None:
        # opj_decompress command
        region_arg = self._region_to_opj_arg(image_request.region_param(image_info))
        reg = f"-d {region_arg}" if region_arg else ""
        reduce_arg = self._scales_to_reduce_arg(image_request, image_info)
        red = f"-r {reduce_arg}" if reduce_arg else ""
        i = f"-i {image_info.src_img_fp}"
        with tempfile.TemporaryDirectory(dir=self.tmp_dp) as tmp:
            tmp_img_fp = str(Path(tmp) / "image.bmp")
            o = f"-o {tmp_img_fp}"
            opj_cmd = " ".join((self.opj_decompress, i, reg, red, o))
            try:
                self._process(opj_cmd, target_fp, image_request, image_info, tmp_img_fp)
            except Exception as e:
                raise TransformError(f"openjpeg transform error: {e}")
