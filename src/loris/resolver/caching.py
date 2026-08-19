from __future__ import annotations

from logging import getLogger
from pathlib import Path
from shutil import copy
from typing import TYPE_CHECKING, NoReturn
from urllib.parse import unquote

from loris.exceptions import ResolverError
from loris.img_info import ImageInfo
from loris.resolver.abstract import _AbstractResolver

if TYPE_CHECKING:
    from loris.webapp import Loris

logger = getLogger(__name__)


class SourceImageCachingResolver(_AbstractResolver):
    """
    Example resolver that one might use if image files were coming from
    mounted network storage. The first call to `resolve()` copies the source
    image into a local cache; subsequent calls use local copy from the cache.

    The config dictionary MUST contain
     * `cache_root`, which is the absolute path to the directory where images
        should be cached.
     * `source_root`, the root directory for source images.
    """

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.cache_root = self.config["cache_root"]
        self.source_root = self.config["source_root"]

    def is_resolvable(self, ident: str) -> bool:
        source_fp = self.source_file_path(ident)
        return Path(source_fp).exists()

    def source_file_path(self, ident: str) -> str:
        ident = unquote(ident)
        return str(Path(self.source_root) / ident)

    def cache_file_path(self, ident: str) -> str:
        ident = unquote(ident)
        return str(Path(self.cache_root) / ident)

    def in_cache(self, ident: str) -> bool:
        return Path(self.cache_file_path(ident)).exists()

    def copy_to_cache(self, ident: str) -> None:
        source_fp = self.source_file_path(ident)
        cache_fp = self.cache_file_path(ident)

        Path(cache_fp).parent.mkdir(parents=True, exist_ok=True)
        copy(source_fp, cache_fp)
        logger.info("Copied %s to %s", source_fp, cache_fp)

        # TODO: This should also check for and cache rules file

    def raise_404_for_ident(self, ident: str) -> NoReturn:
        source_fp = self.source_file_path(ident)
        logger.warning("Source image not found at %s for identifier: %s.", source_fp, ident)
        raise ResolverError(f"Source image not found for identifier: {ident}.")

    def resolve(self, app: Loris, ident: str, base_uri: str) -> ImageInfo:
        if not self.is_resolvable(ident):
            self.raise_404_for_ident(ident)
        if not self.in_cache(ident):
            self.copy_to_cache(ident)

        cache_fp = self.cache_file_path(ident)
        format_ = self.format_from_ident(ident)
        auth_rules = self.get_auth_rules(ident, cache_fp)
        return ImageInfo(app=app, src_img_fp=cache_fp, src_format=format_, auth_rules=auth_rules)
