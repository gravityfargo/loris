from __future__ import annotations

import platform
import tempfile
from logging import getLogger
from pathlib import Path
from typing import TYPE_CHECKING

from loris.exceptions import TransformError
from loris.transforms.jp2 import _AbstractJP2Transformer

if TYPE_CHECKING:
    from loris.img import ImageRequest
    from loris.img_info import ImageInfo
    from loris.parameters import RegionParameter

logger = getLogger(__name__)


class KakaduJP2Transformer(_AbstractJP2Transformer):
    def __init__(self, config: dict) -> None:
        self.kdu_expand = str(config["kdu_expand"])
        self.num_threads = config["num_threads"]
        self.env = {"LD_LIBRARY_PATH": str(config["kdu_libs"]), "PATH": self.kdu_expand}
        super().__init__(config)

    @staticmethod
    def local_kdu_expand_path() -> str:
        """Only used in dev and tests."""
        return f"bin/{platform.system()}/{platform.machine()}/kdu_expand"

    @staticmethod
    def local_libkdu_dir() -> str:
        """Only used in dev and tests."""
        return f"lib/{platform.system()}/{platform.machine()}"

    def _region_to_kdu_arg(self, region_param: RegionParameter) -> str | None:
        r"""
        Args:
            region_param (params.RegionParam)

        Returns (str): e.g. '\{0.5,0.5\},\{0.5,0.5\}'
        """
        arg = None
        if region_param.mode != "full":
            top = region_param.decimal_y
            left = region_param.decimal_x
            height = region_param.decimal_h
            width = region_param.decimal_w

            arg = f"{{{top},{left}}},{{{height},{width}}}"
        logger.debug("kdu region parameter: %s", arg)
        return arg

    def transform(self, target_fp: str, image_request: ImageRequest, image_info: ImageInfo) -> None:
        # kdu command
        reduce_arg = self._scales_to_reduce_arg(image_request, image_info)
        red = f"-reduce {reduce_arg}" if reduce_arg else ""
        region_arg = self._region_to_kdu_arg(image_request.region_param(image_info))
        reg = f"-region {region_arg}" if region_arg else ""
        q = "-quiet"
        t = f"-num_threads {self.num_threads}"
        i = f"-i {image_info.src_img_fp}"
        with tempfile.TemporaryDirectory(dir=self.tmp_dp) as tmp:
            tmp_img_fp = str(Path(tmp) / "image.bmp")
            o = f"-o {tmp_img_fp}"
            kdu_cmd = " ".join((self.kdu_expand, q, i, t, reg, red, o))
            try:
                self._process(kdu_cmd, target_fp, image_request, image_info, tmp_img_fp)
            except Exception as e:
                raise TransformError(f"kakadu transform error: {e}")
