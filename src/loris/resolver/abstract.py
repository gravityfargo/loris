from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from loris import constants
from loris.loris_exception import ResolverError

if TYPE_CHECKING:
    from loris.img_info import ImageInfo
    from loris.webapp import Loris


class _AbstractResolver:
    def __init__(self, config: dict) -> None:
        self.config = config
        if config:
            self.auth_rules_ext = self.config.get("auth_rules_ext", "rules.json")
            self.use_auth_rules = self.config.get("use_auth_rules", False)

    def is_resolvable(self, ident: str) -> bool:
        """
        The idea here is that in some scenarios it may be cheaper to check
        that an id is resolvable than to actually resolve it. For example, for
        an HTTP resolver, this could be a HEAD instead of a GET.

        Args:
            ident (str):
                The identifier for the image.
        Returns:
            bool
        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"is_resolvable() not implemented for {cn}")

    def resolve(self, app: Loris, ident: str, base_uri: str) -> ImageInfo:
        """
        Given the identifier of an image, get the path (fp) and format (one of.
        'jpg', 'tif', or 'jp2'). This will likely need to be reimplemented for
        environments and can be as smart or dumb as you want.

        Args:
            ident (str):
                The identifier for the image.
        Returns:
            ImageInfo: Partially constructed ImageInfo object
        Raises:
            ResolverError when something goes wrong...
        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"resolve() not implemented for {cn}")

    def get_auth_rules(self, ident: str, source_fp: str) -> dict:
        """
        Given the identifier and any resolved source file (ie. on the filesystem), grab the associated
        authentication rules from the filesystem (if they exist).

        Args:
            ident (str):
                The identifier for the image
            source_fp (str):
                The source image filepath, if there is one
        Returns:
            dict: The dict of information to embed in info.json
        """
        if not self.use_auth_rules:
            return {}
        xjsfp = source_fp.rsplit(".", 1)[0] + "." + self.auth_rules_ext
        if Path(xjsfp).exists():
            with Path(xjsfp).open() as fh:
                return json.load(fh)
        else:
            return {}

    def format_from_ident(self, ident: str) -> str:
        if ident.rfind(".") != -1:
            extension = ident.rsplit(".", maxsplit=1)[-1]
            if len(extension) < 5:
                extension = extension.lower()
                return constants.EXTENSION_MAP.get(extension, extension)
        raise ResolverError(f"Format could not be determined for {ident!r}.")
