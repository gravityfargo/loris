from __future__ import annotations

import json
import os
from collections import OrderedDict
from datetime import datetime, timezone
from logging import getLogger
from math import ceil
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING
from urllib.parse import unquote

import attr
from PIL import Image

from loris.constants import COMPLIANCE, CONTEXT, OPTIONAL_FEATURES, PROTOCOL
from loris.exceptions import ImageInfoError, JP2ExtractionError
from loris.identifiers import CacheNamer
from loris.jp2_extractor import JP2Extractor

if TYPE_CHECKING:
    from loris.webapp import Loris

logger = getLogger(__name__)

PIL_MODES_TO_QUALITIES = {
    # Thanks to http://stackoverflow.com/a/1996609/714478
    "1": ["default", "bitonal"],
    "L": ["default", "gray", "bitonal"],
    "LA": ["default", "gray", "bitonal"],
    "P": ["default", "gray", "bitonal"],
    "RGB": ["default", "color", "gray", "bitonal"],
    "RGBA": ["default", "color", "gray", "bitonal"],
    "RGBX": ["default", "color", "gray", "bitonal"],
    "CMYK": ["default", "color", "gray", "bitonal"],
    "YCbCr": ["default", "color", "gray", "bitonal"],
    "I": ["default", "color", "gray", "bitonal"],
    "F": ["default", "color", "gray", "bitonal"],
}


@attr.s(slots=True)
class Profile:
    """
    Represents a profile, as descriped in § 5.3 of the IIIF Image API spec.
    """

    compliance_uri: str = attr.ib(default="")
    description: dict = attr.ib(default=attr.Factory(dict))


class EnhancedJSONEncoder(json.JSONEncoder):
    def default(self, obj: object) -> object:
        if isinstance(obj, Profile):
            # We only include the description in the JSON output if it's
            # non-empty.
            if obj.description:
                return [obj.compliance_uri, obj.description]
            return [obj.compliance_uri]
        return obj


class ImageInfo(JP2Extractor):
    """Info about the image.
    See: <http://iiif.io/api/image/>, <https://iiif.io/api/image/2.1/#complete-response>

    Slots:
        width (int)
        height (int)
        scaleFactors [(int)]
        sizes [(str)]: the optimal sizes of the image to request
        tiles: [{}]
        profile (Profile): Features supported by the server/available for
            this image
        service [{}]: optional - services associated with the image
        attribution [{}]: optional - text that must be shown when content obtained from the Image API service is
            displayed or used
        license []: optional - link to an external resource that describes the license or rights statement under which
            content obtained from the Image API service may be used
        logo {}: optional - small image that represents an individual or organization associated with the content

        src_img_fp (str): the absolute path on the file system [non IIIF]
        src_format (str): the format of the source image file [non IIIF]
        color_profile_bytes []: the embedded color profile, if any [non IIIF]
        auth_rules (dict): extra information about authorization [non IIIF]

    """

    __slots__ = (
        "scaleFactors",
        "profile",
        "service",
        "attribution",
        "license",
        "logo",
        "src_img_fp",
        "src_format",
        "auth_rules",
    )

    def __init__(  # noqa: PLR0917
        self,
        app: Loris | None = None,
        service: dict | None = None,
        attribution: str | None = None,
        license: str | None = None,
        logo: str | dict | None = None,
        src_img_fp: str = "",
        src_format: str | None = "",
        auth_rules: dict | None = None,
    ) -> None:
        self.src_img_fp = src_img_fp
        self.src_format = src_format
        self.attribution = attribution
        self.logo = logo
        self.license = license
        self.service = service or {}
        self.auth_rules = auth_rules or {}

        # If constructed from JSON, the pixel info will already be processed
        if app:
            if src_format is None or src_format not in app.transformers:
                raise ImageInfoError(f"Didn't get a source format, or at least one we recognize ({src_format!r}).")
            formats = app.transformers[src_format].target_formats
            # Finish setting up the info from the image file
            self.from_image_file(formats, app.max_size_above_full)

    @classmethod
    def from_json_fp(cls, path: str) -> ImageInfo:
        """Contruct an instance from an existing file.

        Args:
            path (str): the path to a JSON file.

        Raises:
            Exception
        """
        with Path(path).open() as f:
            return cls.from_json(f.read())

    @staticmethod
    def from_json(json_string: str) -> ImageInfo:
        """Construct an instance from a JSON string.

        Args:
            j (str): A valid JSON string.

        """
        new_inst = ImageInfo()
        j = json.loads(json_string)

        new_inst.width = j.get("width")
        new_inst.height = j.get("height")
        # TODO: make sure these are resulting in error or Nones when
        # we load from the filesystem
        new_inst.tiles = j.get("tiles")
        new_inst.sizes = j.get("sizes")

        profile_args = tuple(j.get("profile", []))
        new_inst.profile = Profile(*profile_args)

        new_inst.service = j.get("service", {})

        # Also add src_img_fp if available
        new_inst.src_img_fp = j.get("_src_img_fp", "")
        new_inst.src_format = j.get("_src_format", "")
        new_inst.auth_rules = j.get("_auth_rules", {})

        return new_inst

    def from_image_file(self, formats: list[str] = [], max_size_above_full: int = 200) -> ImageInfo:
        """
        Args:
            ident (str): The URI for the image.
            formats ([str]): The derivative formats the application can produce.
        """
        # Assumes that the image exists and the format is supported. Exceptions
        # should be raised by the resolver if that's not the case.
        self.tiles = []
        self.sizes = []
        self.scaleFactors = None

        profile_description = {
            "formats": formats,
            "supports": OPTIONAL_FEATURES[:],
        }
        if (max_size_above_full == 0) or (max_size_above_full > 100):
            profile_description["supports"].append("sizeAboveFull")

        self.profile = Profile(compliance_uri=COMPLIANCE, description=profile_description)

        if self.src_format == "jp2":
            self._from_jp2(self.src_img_fp)
        elif self.src_format in ("jpg", "tif", "png"):
            self._extract_with_pillow(self.src_img_fp)
        else:
            raise ImageInfoError(f"Didn't get a source format, or at least one we recognize ({self.src_format!r}).")
        # in case of ii = ImageInfo().from_image_file()
        return self

    def _extract_with_pillow(self, fp: str) -> None:
        logger.debug("Extracting info from file with Pillow.")
        im = Image.open(fp)
        self.width, self.height = im.size
        self.tiles = []
        self.color_profile_bytes = None
        self.profile.description["qualities"] = PIL_MODES_TO_QUALITIES[im.mode]
        self.sizes = []

    def _from_jp2(self, fp: str) -> None:
        """Get info about a JP2."""
        logger.debug(f"Extracting info from JP2 file: {fp}")
        self.profile.description["qualities"] = ["default", "bitonal"]

        with Path(fp).open("rb") as jp2:
            try:
                self.extract_jp2(jp2)
            except JP2ExtractionError as err:
                logger.warning("Error extracting JP2 %s: %r", fp, str(err))
                raise ImageInfoError("Invalid JP2 file")

    def sizes_for_scales(self, scales: list[int]) -> list[tuple[int, int]]:
        fn = ImageInfo.scale_dim
        return [(fn(self.width, sf), fn(self.height, sf)) for sf in scales]

    @staticmethod
    def scale_dim(dim_len: int, scale: int) -> int:
        return int(ceil(dim_len * 1.0 / scale))

    def _get_iiif_info(self) -> dict:
        d: dict = {}
        d["@context"] = CONTEXT
        d["profile"] = self.profile
        d["width"] = self.width
        d["height"] = self.height
        if self.tiles:
            d["tiles"] = self.tiles
        d["sizes"] = self.sizes
        if self.service:
            d["service"] = self.service
        if self.attribution:
            d["attribution"] = self.attribution
        if self.logo:
            d["logo"] = self.logo
        if self.license:
            d["license"] = self.license
        return d

    def to_iiif_json(self, base_uri: str) -> str:
        """returns only IIIF info (not Loris-specific info like src_format)"""
        d = self._get_iiif_info()
        d["@id"] = base_uri
        d["protocol"] = PROTOCOL
        return json.dumps(d, cls=EnhancedJSONEncoder)

    def to_full_info_json(self) -> str:
        """creates the info JSON that gets cached in the InfoCache"""
        d = self._get_iiif_info()
        d["_src_img_fp"] = self.src_img_fp
        d["_src_format"] = self.src_format
        d["_auth_rules"] = self.auth_rules
        return json.dumps(d, cls=EnhancedJSONEncoder)


class InfoCache:
    """A dict-like cache for ImageInfo objects. The n most recently used are
    also kept in memory; all entries are on the file system.

    One twist: you put in an ImageInfo object, but get back a two-tuple, the
    first member is the ImageInfo, the second member is the UTC date and time
    for when the info was last modified.

    Note that not all dictionary methods are implemented; just basic getters,
    put (`instance[indent] = info`), membership, and length. There are no
    iterators, views, default, update, comparators, etc.

    Slots:
        root (str): See below
        size (int): See below.
        _dict (OrderedDict): The map.
        _lock (Lock): The lock.
    """

    __slots__ = ("root", "size", "_dict", "_lock")

    def __init__(self, root: str, size: int = 500) -> None:
        """
        Args:
            root (str):
                Path directory on the file system to be used for the cache.
            size (int):
                Max entries before the we start popping (LRU).
        """
        self.root = root
        self.size = size
        self._dict: OrderedDict[str, tuple[ImageInfo, datetime]] = OrderedDict()  # keyed by URL, so we don't need
        # to separate HTTP and HTTPS
        self._lock = Lock()

    def _get_ident_dir_path(self, ident: str) -> str:
        ident = unquote(ident)
        return str(Path(self.root) / CacheNamer.cache_directory_name(ident=ident) / ident)

    def _get_info_fp(self, ident: str) -> str:
        return str(Path(self._get_ident_dir_path(ident)) / "info.json")

    def _get_color_profile_fp(self, ident: str) -> str:
        return str(Path(self._get_ident_dir_path(ident)) / "profile.icc")

    def get(self, ident: str) -> tuple[ImageInfo, datetime] | None:
        """
        Returns:
            ImageInfo if it is in the cache, else None
        """
        info_and_lastmod = None
        with self._lock:
            info_and_lastmod = self._dict.get(ident)
        if info_and_lastmod is None:
            info_fp = self._get_info_fp(ident)
            if Path(info_fp).exists():
                # from fs
                info = ImageInfo.from_json_fp(info_fp)

                icc_fp = self._get_color_profile_fp(ident)
                if Path(icc_fp).exists():
                    with Path(icc_fp).open("rb") as f:
                        info.color_profile_bytes = f.read()
                else:
                    info.color_profile_bytes = None

                lastmod = datetime.fromtimestamp(Path(info_fp).stat().st_mtime, tz=timezone.utc)
                info_and_lastmod = (info, lastmod)
                # into mem:
                self._set(ident, info, to_fs=False)

        # If a source image is referred to in a cached info.json, check that it exists on disk.
        if info_and_lastmod:
            info = info_and_lastmod[0]
            if info.src_img_fp and not Path(info.src_img_fp).exists():
                logger.warning(f"{ident} cached info references src image which doesn't exist: {info.src_img_fp}")
                return None

        return info_and_lastmod

    def has_key(self, ident: str) -> bool:
        return Path(self._get_info_fp(ident)).exists()

    def __contains__(self, ident: str) -> bool:
        return self.has_key(ident)

    def __getitem__(self, ident: str) -> tuple[ImageInfo, datetime]:
        info_lastmod = self.get(ident)
        if info_lastmod is None:
            raise KeyError
        return info_lastmod

    def __setitem__(self, ident: str, info: ImageInfo) -> None:
        self._set(ident, info, to_fs=True)

    def _set(self, ident: str, info: ImageInfo, to_fs: bool) -> None:
        info_fp = self._get_info_fp(ident)
        if to_fs:
            # to fs
            logger.debug("ident passed to __setitem__: %s", ident)
            dp = str(Path(info_fp).parent)
            Path(dp).mkdir(parents=True, exist_ok=True)
            logger.debug("Created %s", dp)

            with Path(info_fp).open("w") as f:
                f.write(info.to_full_info_json())
            logger.debug("Created %s", info_fp)

            if info.color_profile_bytes:
                icc_fp = self._get_color_profile_fp(ident)
                with Path(icc_fp).open("wb") as f:
                    f.write(info.color_profile_bytes)
                logger.debug("Created %s", icc_fp)

        # into mem
        # The info file cache on disk must already exist before
        # this is called - it's where the mtime gets drawn from.
        # aka, nothing outside of this class should be using
        # to_fs=False
        if self.size > 0:
            lastmod = datetime.fromtimestamp(Path(info_fp).stat().st_mtime, tz=timezone.utc)
            with self._lock:
                self._dict[ident] = (info, lastmod)
                while len(self._dict) > self.size:
                    self._dict.popitem(last=False)

    def __delitem__(self, ident: str) -> None:
        with self._lock:
            del self._dict[ident]

        info_fp = self._get_info_fp(ident)
        Path(info_fp).unlink()

        icc_fp = self._get_color_profile_fp(ident)
        if Path(icc_fp).exists():
            Path(icc_fp).unlink()

        os.removedirs(Path(info_fp).parent)

    def __len__(self) -> int:
        return len(self._dict)
