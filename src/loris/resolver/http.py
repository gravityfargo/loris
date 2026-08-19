from __future__ import annotations

import tempfile
from contextlib import closing
from logging import getLogger
from os.path import split
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn
from urllib.parse import unquote

import requests

from loris import constants
from loris.exceptions import ConfigError, ResolverError
from loris.identifiers import CacheNamer, IdentRegexChecker
from loris.img_info import ImageInfo
from loris.resolver.abstract import _AbstractResolver
from loris.utils import safe_rename

if TYPE_CHECKING:
    from loris.webapp import Loris

logger = getLogger(__name__)


class SimpleHTTPResolver(_AbstractResolver):
    """
    Example resolver that one might use if image files were coming from
    an http image store (like Fedora Commons). The first call to `resolve()`
    copies the source image into a local cache; subsequent calls use local
    copy from the cache.

    The config dictionary MUST contain
     * `cache_root`, which is the absolute path to the directory where source images
        should be cached.

    The config dictionary MAY contain
     * `source_prefix`, the url up to the identifier.
     * `source_suffix`, the url after the identifier (if applicable).
     * `default_format`, the format of images (will use content-type of response if not specified).
     * `head_resolvable` with value True, whether to make HEAD requests to verify object existence (don't set if using
        Fedora Commons prior to 3.8).
     * `uri_resolvable` with value True, allows one to use full uri's to resolve to an image.
     * `user`, the username to make the HTTP request as.
     * `pw`, the password to make the HTTP request as.
     * `ssl_check`, whether to check the validity of the origin server's HTTPS
     certificate. Set to False if you are using an origin server with a
     self-signed certificate.
     * `cert`, path to an SSL client certificate to use for authentication. If `cert` and `key`
        are both present, they take precedence over `user` and `pw` for authentication.
     * `key`, path to an SSL client key to use for authentication.
    """

    def __init__(self, config: dict) -> None:
        super().__init__(config)

        self.source_prefix = self.config.get("source_prefix", "")

        self.source_suffix = self.config.get("source_suffix", "")

        self.default_format = self.config.get("default_format", None)

        self.head_resolvable = self.config.get("head_resolvable", False)

        self.uri_resolvable = self.config.get("uri_resolvable", False)

        self.user = self.config.get("user", None)

        self.pw = self.config.get("pw", None)

        self.cert = self.config.get("cert", None)

        self.key = self.config.get("key", None)

        self.ssl_check = self.config.get("ssl_check", True)

        self._ident_regex_checker = IdentRegexChecker(ident_regex=self.config.get("ident_regex"))

        if "cache_root" in self.config:
            self.cache_root = self.config["cache_root"]
        else:
            message = "Configuration incomplete and cannot resolve. Missing setting for cache_root."
            raise ConfigError(message)

        if not self.uri_resolvable and self.source_prefix == "":
            message = (
                "Configuration incomplete and cannot resolve. Must either set uri_resolvable or source_prefix settings."
            )
            raise ConfigError(message)

    def request_options(self) -> dict:
        # parameters to pass to all head and get requests;
        options = {}
        if self.cert is not None and self.key is not None:
            options["cert"] = (self.cert, self.key)
        if self.user is not None and self.pw is not None:
            options["auth"] = (self.user, self.pw)
        options["verify"] = self.ssl_check
        return options

    def is_resolvable(self, ident: str) -> bool:
        ident = unquote(ident)

        if not self._ident_regex_checker.is_allowed(ident):
            return False

        fp = self.cache_dir_path(ident=ident)
        if Path(fp).exists():
            return True
        try:
            (url, options) = self._web_request_url(ident)
        except ResolverError:
            return False

        try:
            if self.head_resolvable:
                response = requests.head(url, **options)
                return response.ok
            with closing(requests.get(url, stream=True, **options)) as response:
                return response.ok
        except requests.ConnectionError:
            return False

    def get_format(self, ident: str, potential_format: str | None) -> str:
        if self.default_format is not None:
            return self.default_format
        if potential_format is not None:
            return potential_format
        return self.format_from_ident(ident)

    def _web_request_url(self, ident: str) -> tuple[str, dict]:
        if ident.startswith(("http://", "https://")) and self.uri_resolvable:
            url = ident
        else:
            url = self.source_prefix + ident + self.source_suffix
        if not url.startswith(("http://", "https://")):
            logger.warning("Bad URL request at %s for identifier: %s.", url, ident)
            raise ResolverError(f"Bad URL request made for identifier: {ident!r}.")
        return (url, self.request_options())

    def cache_dir_path(self, ident: str) -> str:
        ident = unquote(ident)
        return str(Path(self.cache_root) / CacheNamer.cache_directory_name(ident=ident) / ident)

    def raise_404_for_ident(self, ident: str) -> NoReturn:
        raise ResolverError(f"Image not found for identifier: {ident!r}.")

    def cached_file_for_ident(self, ident: str) -> str | None:
        cache_dir = self.cache_dir_path(ident)
        if Path(cache_dir).exists():
            files = [str(path) for path in Path(cache_dir).glob("loris_cache.*")]
            if files:
                return files[0]
        return None

    def cache_file_extension(self, ident: str, response: requests.Response) -> str:
        if "content-type" in response.headers:
            try:
                extension = self.get_format(ident, constants.FORMATS_BY_MEDIA_TYPE[response.headers["content-type"]])
            except KeyError:
                logger.warning(
                    "Your server may be responding with incorrect content-types. Reported %s for ident %s.",
                    response.headers["content-type"],
                    ident,
                )
                # Attempt without the content-type
                extension = self.get_format(ident, None)
        else:
            extension = self.get_format(ident, None)
        return extension

    def copy_to_cache(self, ident: str) -> str:
        ident = unquote(ident)

        # get source image and write to temporary file
        (source_url, options) = self._web_request_url(ident)
        assert source_url is not None

        cache_dir = self.cache_dir_path(ident)
        Path(cache_dir).mkdir(parents=True, exist_ok=True)

        with closing(requests.get(source_url, stream=True, **options)) as response:
            if not response.ok:
                logger.warning(
                    "Source image not found at %s for identifier: %s. Status code returned: %s.",
                    source_url,
                    ident,
                    response.status_code,
                )
                raise ResolverError(
                    f"Source image not found for identifier: {ident}. Status code returned: {response.status_code}."
                )

            extension = self.cache_file_extension(ident, response)
            local_fp = str(Path(cache_dir) / ("loris_cache." + extension))

            with tempfile.NamedTemporaryFile(dir=cache_dir, delete=False) as tmp_file:
                for chunk in response.iter_content(2048):
                    tmp_file.write(chunk)

        # Now rename the temp file to the desired file name if it still
        # doesn't exist (another process could have created it).
        #
        # Note: This is purely an optimisation; if the file springs into
        # existence between the existence check and the copy, it will be
        # overridden.
        if Path(local_fp).exists():
            logger.info("Another process downloaded src image %s", local_fp)
            Path(tmp_file.name).unlink()
        else:
            safe_rename(tmp_file.name, local_fp)
            logger.info("Copied %s to %s", source_url, local_fp)

        # Check for rules file associated with image file
        # These files are < 2k in size, so fetch in one go.
        # Assumes that the rules will be next to the image
        # cache_dir is image specific, so this is easy
        if self.use_auth_rules:
            bits = split(source_url)
            fn = bits[1].rsplit(".", 1)[0] + "." + self.auth_rules_ext
            rules_url = bits[0] + "/" + fn
            try:
                resp = requests.get(rules_url)
                if resp.status_code == 200:
                    local_rules_fp = Path(cache_dir) / ("loris_cache." + self.auth_rules_ext)
                    if not local_rules_fp.exists():
                        with local_rules_fp.open("w") as fh:
                            fh.write(resp.text)
            except requests.exceptions.RequestException:
                pass

        return local_fp

    def resolve(self, app: Loris, ident: str, base_uri: str) -> ImageInfo:
        cached_file_path = self.cached_file_for_ident(ident)
        if not cached_file_path:
            cached_file_path = self.copy_to_cache(ident)
        format_ = self.get_format(cached_file_path, None)
        auth_rules = self.get_auth_rules(ident, cached_file_path)
        return ImageInfo(app=app, src_img_fp=cached_file_path, src_format=format_, auth_rules=auth_rules)
