"""
`authorizer` -- Handle authorization of access to content
=========================================================
"""

from __future__ import annotations

import base64
import contextlib
from logging import getLogger
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import jwt
import requests

# See: https://cryptography.io/en/latest/fernet/#using-passwords-with-fernet
from cryptography.fernet import Fernet
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from .loris_exception import AuthorizerError, ConfigError

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from .img_info import ImageInfo

logger = getLogger(__name__)


class _AbstractAuthorizer:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.cookie_name = config.get("cookie_name", "iiif_access_cookie")
        self.service_template = {
            "@context": "http://iiif.io/api/auth/1/context.json",
            "@id": "",
            "profile": "",
            "label": "",
            "header": "",
            "description": "",
            "confirmLabel": "",
            "failureHeader": "",
            "failureDescription": "",
            "service": [],
        }

        self.context = "http://iiif.io/api/auth/1/context.json"
        self.login_profile = "http://iiif.io/api/auth/1/login"
        self.clickthrough_profile = "http://iiif.io/api/auth/1/clickthrough"
        self.kiosk_profile = "http://iiif.io/api/auth/1/kiosk"
        self.external_profile = "http://iiif.io/api/auth/1/external"
        self.token_profile = "http://iiif.io/api/auth/1/token"

    def _strip_empty_fields(self, svc: dict) -> None:
        # dicts are modified in place
        for k, v in list(svc.items()):
            if not v:
                del svc[k]

    def is_protected(self, info: ImageInfo) -> bool:
        """

        Args:
            info (ImageInfo):
                The ImageInfo description of the image
        Returns:
            bool
        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"is_protected() not implemented for {cn}")

    def get_services_info(self, info: ImageInfo) -> dict:
        """

        Args:
            info (ImageInfo):
                The ImageInfo description of the image
        Returns:
            {"services": {...}}
        Raises:
            ResolverError when something goes wrong...
        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"get_services_info() not implemented for {cn}")

    def is_authorized(self, info: ImageInfo, request: Request) -> dict:
        """

        Args:
            info (ImageInfo):
                The ImageInfo description of the image
            request (Request):
                The wsgi request object
        Returns:
            {"status": "ok / deny / redirect", "location": "uri-to-redirect-to"}

        """
        cn = self.__class__.__name__
        raise NotImplementedError(f"is_authorized() not implemented for {cn}")


class NullAuthorizer(_AbstractAuthorizer):
    """
    Everything is permissible
    """

    def is_protected(self, info: ImageInfo) -> bool:
        return False

    def is_authorized(self, info: ImageInfo, request: Request) -> dict:
        # Should never be called
        return {"status": "ok"}

    def get_services_info(self, info: ImageInfo) -> dict:
        # No services needed, return empty dict
        return {}


class NooneAuthorizer(_AbstractAuthorizer):
    """
    Everything is forbidden
    """

    def is_protected(self, info: ImageInfo) -> bool:
        return True

    def is_authorized(self, info: ImageInfo, request: Request) -> dict:
        return {"status": "deny"}

    def get_services_info(self, info: ImageInfo) -> dict:
        tmpl = self.service_template.copy()
        tmpl["@id"] = "http://.../denied"
        tmpl["label"] = "Please Go Away"
        tmpl["profile"] = self.login_profile
        self._strip_empty_fields(tmpl)
        token = self.service_template.copy()
        token["@id"] = "http://.../error_token"
        token["label"] = "No really, please go away"
        token["profile"] = self.token_profile
        self._strip_empty_fields(token)
        tmpl["service"] = [token]
        return {"service": tmpl}


class SingleDegradingAuthorizer(_AbstractAuthorizer):
    """
    Everything degrades to the configured image, except the configured image
    """

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.redirect_fp = config.get("redirect_target", "67352ccc-d1b0-11e1-89ae-279075081939.jp2")

    def is_protected(self, info: ImageInfo) -> bool:
        return not info.src_img_fp.endswith(self.redirect_fp)

    def is_authorized(self, info: ImageInfo, request: Request) -> dict:
        # Won't be called for the redirect img, as it's not protected
        return {"status": "redirect", "location": f"{self.redirect_fp}/info.json"}

    def get_services_info(self, info: ImageInfo) -> dict:
        tmpl = self.service_template.copy()
        tmpl["@id"] = "http://.../degraded"
        tmpl["label"] = "Please go over there"
        tmpl["profile"] = self.login_profile
        self._strip_empty_fields(tmpl)
        token = self.service_template.copy()
        token["@id"] = "http://.../error_token"
        token["label"] = "No really, please go over there"
        token["profile"] = self.token_profile
        self._strip_empty_fields(token)
        tmpl["service"] = [token]
        return {"service": tmpl}


class RulesAuthorizer(_AbstractAuthorizer):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._validate_config(config)

        self.cookie_service = config.get("cookie_service", "")
        self.token_service = config.get("token_service", "")
        self.cookie_secret = config["cookie_secret"]
        self.token_secret = config["token_secret"]

        self.use_jwt = config.get("use_jwt", True)
        self.salt = config.get("salt", b"")
        self.roles_key = config.get("roles_key", "roles")
        self.id_key = config.get("id_key", "sub")

    def _validate_config(self, config: dict) -> None:
        mandatory_keys = ["cookie_secret", "token_secret"]
        missing_keys = [key for key in mandatory_keys if key not in config]

        if missing_keys:
            raise ConfigError(
                "Missing mandatory parameters for {}: {}".format(type(self).__name__, ",".join(missing_keys))
            )

        if not config.get("use_jwt", True) and ("salt" not in config):
            raise ConfigError('If use_jwt={!r}, you must supply the "salt" config parameter'.format(config["use_jwt"]))

        for param in ("cookie_secret", "token_secret", "salt"):
            try:
                value = config[param]
            except KeyError:
                continue

            if not isinstance(value, bytes):
                raise ConfigError(f'"{param}" config parameter must be bytes; got {value!r} ({type(value)})')

    def kdf(self) -> PBKDF2HMAC:
        return PBKDF2HMAC(
            algorithm=hashes.SHA256(), length=32, salt=self.salt, iterations=100000, backend=default_backend()
        )

    @staticmethod
    def basic_origin(origin: str) -> str:
        ccslds = ["co", "org", "com", "net", "ac", "edu", "gov", "mil", "or", "gen", "govt", "school", "sch"]
        if not origin.startswith("http"):
            origin = "http://" + origin
        u = urlparse(origin)
        domain = u.hostname.split(".")

        if len(domain) >= 3 and domain[-2] in ccslds:
            # foo.x.cctld
            secret = ".".join(domain[-3:])
        elif domain[-1].isdigit():
            # 10.0.0.1
            secret = u.hostname
        elif len(domain) >= 2:
            # foo.gtld
            secret = ".".join(domain[-2:])
        else:
            # localhost or * ... hopefully not *!
            secret = domain[0]
        return secret

    def _get_roles_for_identity(self, value: str) -> list[str]:
        return [value]

    def _roles_from_value(self, value: dict | str) -> list:
        if type(value) is dict:
            # JWT
            roles = value.get(self.roles_key, [])
            if not roles:
                return self._get_roles_for_identity(value.get(self.id_key, ""))
            return roles
        # assume that our value is an identity not a role
        return self._get_roles_for_identity(value)

    def _roles_from_request(self, request: Request) -> list:

        ### Use request to determine type of request

        origin = request.headers.get("origin", "")
        if not origin:
            origin = request.headers.get("referer", "*")
        origin = self.basic_origin(origin).encode("utf8")

        logger.debug("Got basic origin: %s", origin)

        if request.path.endswith("info.json"):
            token = request.headers.get("Authorization", "")
            if not isinstance(token, bytes):
                logger.warning("encoding Authorization header as utf8")
                token = token.encode("utf8")
            token = token.replace(b"Bearer", b"")
            cval = token.strip()
            if not cval:
                return []
            secret = b"-".join([self.token_secret, origin])
        else:
            cval = request.cookies.get(self.cookie_name)
            if not cval:
                return []
            secret = b"-".join([self.cookie_secret, origin])

        if not isinstance(cval, bytes):
            cval = cval.encode("utf8")

        if self.use_jwt:
            try:
                value = jwt.decode(cval, secret, algorithms=["HS256"])
            except jwt.ExpiredSignatureError as err:
                value = jwt.decode(
                    cval,
                    secret,
                    algorithms=["HS256"],
                    options={"verify_signature": False},
                )
                logger.debug(value)
                raise AuthorizerError(f"Credentials have expired: {err!r}")
        else:
            key = base64.urlsafe_b64encode(self.kdf().derive(secret))
            fern = Fernet(key)
            value = fern.decrypt(cval)
            if not value.startswith(origin):
                # Cookie/Token theft
                return []
            value = value[len(origin) + 1 :]

        with contextlib.suppress(AttributeError):
            value = value.decode("utf8")
        return self._roles_from_value(value)

    def find_best_tier(self, tiers: list[dict], userroles: set[str]) -> str:
        for t in tiers:
            roles = t.get("allowed", [])
            if not roles:
                # public tier
                return t["identifier"]
            okay = set(roles).intersection(userroles)
            if okay:
                # user is allowed to see this tier
                return t["identifier"]
        # No tier is possible with current roles, deny
        return ""

    def is_protected(self, info: ImageInfo) -> bool:
        # Now we can check info.auth_rules
        # Protected if there's an 'allowed' key, with a non-false value
        logger.debug("Called is_protected with %r", info.auth_rules)
        return bool(info.auth_rules.get("allowed"))

    def is_authorized(self, info: ImageInfo, request: Request) -> dict:
        try:
            roles = info.auth_rules["allowed"]
        except KeyError:
            # We shouldn't be here, but just check in case
            return {"status": "ok"}

        try:
            userroles = set(self._roles_from_request(request))
        except Exception as err:
            logger.debug("Got authorization exception: %r", err)
            return {"status": "deny"}

        okay = set(roles).intersection(userroles)
        logger.debug(f"roles: {roles!r}  // user: {userroles!r} // intersection: {okay!r}")

        if okay:
            return {"status": "ok"}
        loc = self.find_best_tier(info.auth_rules.get("tiers", []), userroles)
        if loc:
            return {"status": "redirect", "location": f"{loc}/info.json"}
        return {"status": "deny"}

    def get_services_info(self, info: ImageInfo) -> dict:
        extra_info = info.auth_rules.get("extraInfo", {})

        try:
            return {"service": extra_info["service"]}
        except KeyError:
            pass

        # If there's no service in the extraInfo field, look in config
        # for URIs instead.

        if not self.cookie_service:
            raise AuthorizerError("No cookie service for authentication")

        if not self.token_service:
            raise AuthorizerError("No token service for authentication")

        token_service = {
            "@context": self.context,
            "@id": self.token_service,
            "label": "Access Token Service",
            "profile": self.token_profile,
        }

        service = {
            "@context": self.context,
            "@id": self.cookie_service,
            "label": "Please Login",
            "profile": self.login_profile,
            "service": token_service,
        }

        return {"service": service}


class ExternalAuthorizer(_AbstractAuthorizer):
    """
    Pass info through to remote backend system for auth'z business logic
    """

    # Should pass in options/info from resolver!

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.authorized_url = config.get("authorized_url", "")
        self.protected_url = config.get("protected_url", "")
        self.services_url = config.get("services_url", "")

    def is_protected(self, info: ImageInfo) -> None:
        # http://somewhere.org/path/to/service
        # using POST to ensure data doesn't end up in logs
        data = {
            "id": info.ident,
            "fp": info.src_img_fp,
        }
        requests.post(self.protected_url, data=data)

    def is_authorized(self, info: ImageInfo, cookie: str = "", token: str = "") -> None:
        data = {
            "id": info.ident,
            "fp": info.src_img_fp,
            "cookie": cookie,
            "token": token,
        }
        requests.post(self.authorized_url, data=data)

    def get_services_info(self, info: ImageInfo) -> None:
        data = {
            "id": info.ident,
            "fp": info.src_img_fp,
        }
        requests.post(self.services_url, data=data)
