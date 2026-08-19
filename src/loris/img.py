from __future__ import annotations

import errno
from datetime import datetime, timezone
from logging import getLogger
from os import path
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote_plus, unquote

import attr

from loris.identifiers import CacheNamer
from loris.parameters import RegionParameter, RotationParameter, SizeParameter
from loris.utils import safe_rename, symlink

if TYPE_CHECKING:
    from loris.img_info import ImageInfo

logger = getLogger(__name__)


@attr.s(slots=True, frozen=True)
class ImageRequest:
    """Stores information about a user's request for an image.

    Specifically, it holds a slightly more convenient representation of the
    request encoded in a IIIF URL:

        /{identifier}/{region}/{size}/{rotation}/{quality}.{format}

    """

    ident: str = attr.ib(converter=unquote)
    region_value: str = attr.ib(converter=unquote)
    size_value: str = attr.ib(converter=unquote)
    rotation_value: str = attr.ib()
    quality: str = attr.ib()
    format: str = attr.ib()

    @property
    def cache_path(self) -> str:
        path = str(Path(self.ident) / self.region_value / self.size_value / self.rotation_value / self.quality)
        return f"{path}.{self.format}"

    def canonical_cache_path(self, image_info: ImageInfo) -> str:
        path = str(
            Path(self.ident)
            / self.region_param(image_info).canonical_uri_value
            / self.size_param(image_info).canonical_uri_value
            / self.rotation_param().canonical_uri_value
            / self.quality
        )
        return f"{path}.{self.format}"

    def is_canonical(self, image_info: ImageInfo) -> bool:
        return self.cache_path == self.canonical_cache_path(image_info)

    @property
    def request_path(self) -> str:
        path = str(
            Path(quote_plus(self.ident)) / self.region_value / self.size_value / self.rotation_value / self.quality
        )
        return f"{path}.{self.format}"

    def canonical_request_path(self, image_info: ImageInfo) -> str:
        path = str(
            Path(quote_plus(self.ident))
            / self.region_param(image_info).canonical_uri_value
            / self.size_param(image_info).canonical_uri_value
            / self.rotation_param().canonical_uri_value
            / self.quality
        )
        return f"{path}.{self.format}"

    def region_param(self, image_info: ImageInfo) -> RegionParameter:
        return RegionParameter(uri_value=self.region_value, image_info=image_info)

    def size_param(self, image_info: ImageInfo) -> SizeParameter:
        return SizeParameter(uri_value=self.size_value, region_parameter=self.region_param(image_info))

    def rotation_param(self) -> RotationParameter:
        return RotationParameter(uri_value=self.rotation_value)

    def request_resolution_too_large(self, max_size_above_full: int, image_info: ImageInfo) -> bool:
        if max_size_above_full == 0:
            return False

        region_param = self.region_param(image_info=image_info)
        size_param = self.size_param(image_info=image_info)

        max_width = region_param.pixel_w * max_size_above_full / 100
        max_height = region_param.pixel_h * max_size_above_full / 100

        return (size_param.w > max_width) or (size_param.h > max_height)


class ImageCache:
    def __init__(self, cache_root: str) -> None:
        self.cache_root = cache_root

    def __contains__(self, image_request: ImageRequest) -> bool:
        return Path(self.get_request_cache_path(image_request)).exists()

    def __getitem__(self, image_request: ImageRequest) -> tuple[str, datetime]:
        try:
            cache_fp = self.get_request_cache_path(image_request)
            last_mod = datetime.fromtimestamp(Path(cache_fp).stat().st_mtime, tz=timezone.utc)
            return (cache_fp, last_mod)
        except OSError as err:
            if err.errno == errno.ENOENT:
                raise KeyError(image_request)
            raise

    def _store(self, image_request: ImageRequest, image_info: ImageInfo, canonical_fp: str) -> None:
        # Because we're working with files, it's more practical to put derived
        # images where the cache expects them when they are created (i.e. by
        # Loris#_make_image()), so __setitem__, as defined by the dict API
        # doesn't really work. Instead, the logic related to where an image
        # should be put is encapulated in the ImageCache#get_request_cache_path
        # and ImageCache#get_canonical_cache_path methods.
        #
        # Instead, we simply make a symlink in the cache from the
        # requested syntax to the canonical syntax to enable faster lookups of
        # the same non-canonical request the next time.
        #
        # So: when Loris#_make_image is called, it gets a path from
        # ImageCache#get_canonical_cache_path and passes that to the
        # transformer.
        if not image_request.is_canonical(image_info):
            try:
                requested_fp = self.get_request_cache_path(image_request)
                symlink(src=canonical_fp, dst=requested_fp)
            except Exception as e:
                logger.warning(f"error creating image cache symlink: {e}\ncanonical_fp: {canonical_fp}")

    def __delitem__(self, image_request: ImageRequest) -> None:
        # if we ever decide to start cleaning our own cache...
        pass

    def get(self, image_request: ImageRequest) -> tuple[str, datetime] | None:
        """Returns (str, ):
        The path to the file or None if the file does not exist.
        """
        try:
            return self[image_request]
        except KeyError:
            return None

    def get_request_cache_path(self, image_request: ImageRequest) -> str:
        request_fp = image_request.cache_path
        cache_dir = CacheNamer.cache_directory_name(image_request.ident)
        return path.realpath(Path(self.cache_root) / cache_dir / unquote(request_fp))

    def get_canonical_cache_path(self, image_request: ImageRequest, image_info: ImageInfo) -> str:
        canonical_fp = image_request.canonical_cache_path(image_info=image_info)
        cache_dir = CacheNamer.cache_directory_name(image_request.ident)
        return path.realpath(Path(self.cache_root) / cache_dir / unquote(canonical_fp))

    def create_dir_and_return_file_path(self, image_request: ImageRequest, image_info: ImageInfo) -> str:
        target_fp = self.get_canonical_cache_path(image_request, image_info)
        target_dp = Path(target_fp).parent
        target_dp.mkdir(parents=True, exist_ok=True)
        return target_fp

    def upsert(self, image_request: ImageRequest, temp_fp: str, image_info: ImageInfo) -> str:
        target_fp = self.create_dir_and_return_file_path(image_request=image_request, image_info=image_info)
        safe_rename(temp_fp, target_fp)
        self._store(image_request=image_request, image_info=image_info, canonical_fp=target_fp)
        return target_fp
