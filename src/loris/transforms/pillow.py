from __future__ import annotations

from typing import TYPE_CHECKING

from PIL.Image import open as open_image

from loris.transforms.abstract import _AbstractTransformer

if TYPE_CHECKING:
    from loris.img import ImageRequest
    from loris.img_info import ImageInfo


class _PillowTransformer(_AbstractTransformer):
    def transform(self, target_fp: str, image_request: ImageRequest, image_info: ImageInfo) -> None:
        im = open_image(image_info.src_img_fp)
        self._derive_with_pil(im=im, target_fp=target_fp, image_request=image_request, image_info=image_info)
