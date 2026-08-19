from __future__ import annotations

from logging import getLogger

from loris.loris_exception import ResolverError
from loris.resolver.http import SimpleHTTPResolver

logger = getLogger(__name__)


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
