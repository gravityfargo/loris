from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NoReturn
from urllib.parse import unquote

from loris.exceptions import ResolverError
from loris.img_info import ImageInfo
from loris.resolver.abstract import _AbstractResolver

if TYPE_CHECKING:
    from loris.webapp import Loris


class SimpleFSResolver(_AbstractResolver):
    """
    For this dumb version a constant path is prepended to the identfier
    supplied to get the path It assumes this 'identifier' ends with a file
    extension from which the format is then derived.
    """

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        if "src_img_roots" in self.config:
            self.source_roots = self.config["src_img_roots"]
        else:
            self.source_roots = [self.config["src_img_root"]]

    def raise_404_for_ident(self, ident: str) -> NoReturn:
        message = f"Source image not found for identifier: {ident}."
        raise ResolverError(message)

    def source_file_path(self, ident: str) -> str | None:
        ident = unquote(ident)
        for directory in self.source_roots:
            fp = Path(directory) / ident
            if fp.is_dir() if ident.endswith("/") else fp.exists():
                return str(fp)
        return None

    def is_resolvable(self, ident: str) -> bool:
        return self.source_file_path(ident) is not None

    def resolve(self, app: Loris, ident: str, base_uri: str) -> ImageInfo:
        source_fp = self.source_file_path(ident)
        if source_fp is None:
            self.raise_404_for_ident(ident)

        format_ = self.format_from_ident(ident)
        auth_rules = self.get_auth_rules(ident, source_fp)
        return ImageInfo(app=app, src_img_fp=source_fp, src_format=format_, auth_rules=auth_rules)
