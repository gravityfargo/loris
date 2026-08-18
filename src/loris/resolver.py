"""
`resolver` -- Resolve Identifiers to Image Paths
================================================
"""

from __future__ import annotations

import json
import tempfile
import warnings
from contextlib import closing
from logging import getLogger
from os.path import split
from pathlib import Path
from shutil import copy
from typing import TYPE_CHECKING, Never
from urllib.parse import unquote

import requests

from loris import constants
from loris.identifiers import CacheNamer, IdentRegexChecker
from loris.img_info import ImageInfo
from loris.loris_exception import ConfigError, ResolverError
from loris.utils import safe_rename

if TYPE_CHECKING:
    from loris.webapp import Loris

logger = getLogger(__name__)


class _AbstractResolver:
    def __init__(self, config: dict) -> None:
        self.config = config
        if config:
            # check for previous settings
            if "use_extra_info" in self.config and "use_auth_rules" in self.config:
                raise ConfigError(
                    "You cannot set both use_extra_info and use_auth_rules. "
                    "Please remove use_extra_info from your config."
                )

            if "use_extra_info" in self.config:
                warnings.warn(
                    "The use_extra_info field has been renamed to use_auth_rules and will be "
                    "removed in a future version. Please update your config.",
                    DeprecationWarning,
                )
                self.config["use_auth_rules"] = self.config["use_extra_info"]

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

    def raise_404_for_ident(self, ident: str) -> Never:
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
        if not self.is_resolvable(ident):
            self.raise_404_for_ident(ident)

        source_fp = self.source_file_path(ident)
        format_ = self.format_from_ident(ident)
        auth_rules = self.get_auth_rules(ident, source_fp)
        return ImageInfo(app=app, src_img_fp=source_fp, src_format=format_, auth_rules=auth_rules)


class ExtensionNormalizingFSResolver(SimpleFSResolver):
    """This Resolver is deprecated - when resolving the identifier to an image
    format, all resolvers now automatically normalize (lower-case) file
    extensions and map 4-letter .tiff & .jpeg extensions to the 3-letter tif
    & jpg image formats Loris uses.
    """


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

    def raise_404_for_ident(self, ident: str) -> Never:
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


class TemplateHTTPResolver(SimpleHTTPResolver):
    """
    An HTTP resolver that supports multiple configurable patterns for
    supported URLs.  It is based on SimpleHTTPResolver.  Identifiers in URLs
    should be specified as ``template_name:id``.

    It has the same mandatory config as SimpleHTTPResolver (must specify
    ``cache_root``, one of ``source_prefix`` or ``uri_resolvable=True``).

    The configuration should contain:

    *   ``templates``, a comma-separated list of template names.  For example:

            templates = 'site1,site2'

    *   A named subsection for each template.  This subsection MUST contain
        a ``url``, with a URL pattern for each template.  For example:

            [[site1]]
            url = 'http://example.edu/images/%'

            [[site2]]
            url = 'https://example.edu/images/%s/master'

        Each subsection MAY also contain other keys from the SimpleHTTPResolver
        configuration to provide a per-template override of each of these
        options -- ``user``, ``pw``, ``ssl_check``, ``cert`` and ``key``.

    If a template is listed but has no pattern configured, the resolver
    will warn but not error.

    If a template has multiple fill-in sections, you can pass a ``delimiter``
    option to the global config.  When an identifier is received, it will
    be split on this delimiter to get the different parts.  For example:

        templates = 'site'
        delimiter = '|'

        [[site]]
        url = 'http://example.edu/images/%/dir/%s'

    Making a request for identifier ``site:red|yellow`` would resolve to the
    URL ``http://example.edu/images/red/dir/yellow``.

    The configuration may also include the following settings, as used
    by SimpleHTTPResolver:

    *   ``default_format``, the format of images (will use the Content-Type
        of the response if unspecified)
    *   ``head_resolvable`` with value True, whether to make HEAD requests
        to validate object existence (don't set if using Fedora Commons
        prior to 3.8.)  [Currently must be the same for all templates.]

    """

    def __init__(self, config: dict) -> None:
        # required for simplehttpresolver
        # all templates are assumed to be uri resolvable
        config["uri_resolvable"] = True
        super().__init__(config)
        templates = self.config.get("templates", "")
        # technically it's not an error to have no templates configured,
        # but nothing will resolve; is that useful? or should this
        # cause an exception?
        if not templates:
            logger.warning("No templates specified in configuration")
        self.templates = {}
        for name in templates.split(","):
            name = name.strip()
            cfg = self.config.get(name, None)
            if cfg is None:
                logger.warning("No configuration specified for resolver template %s", name)
            else:
                self.templates[name] = cfg
        logger.debug("TemplateHTTPResolver templates: %s", self.templates)

    def _web_request_url(self, ident: str) -> tuple[str, dict]:
        # only split identifiers that look like template ids;
        # ignore other requests (e.g. favicon)
        if ":" not in ident:
            raise ResolverError(f"Bad URL request made for identifier: {ident!r}.")

        prefix, ident_parts = ident.split(":", 1)

        try:
            url_template = self.templates[prefix]["url"]
        except KeyError:
            logger.warning("No template found for identifier: %r.", ident)
            raise ResolverError(f"Bad URL request made for identifier: {ident!r}.")

        try:
            url = url_template % tuple(ident_parts.split(self.config["delimiter"]))
        except KeyError:
            url = url_template % ident_parts
        except TypeError as e:
            # Raised if there are more parts in the ident than spaces in
            # the template, e.g. '%s' % (1, 2).
            logger.warning("TypeError raised when processing identifier: %r (%r).", ident, e)
            raise ResolverError(f"Bad URL request made for identifier: {ident!r}.")

        # Get the generic options
        options = self.request_options()
        # Then add any template-specific ones
        conf = self.templates[prefix]
        if "cert" in conf and "key" in conf:
            options["cert"] = (conf["cert"], conf["key"])
        if "user" in conf and "pw" in conf:
            options["auth"] = (conf["user"], conf["pw"])
        if "ssl_check" in conf:
            options["verify"] = conf["ssl_check"]
        return (url, options)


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

    def raise_404_for_ident(self, ident: str) -> Never:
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
