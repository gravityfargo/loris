from __future__ import annotations

import base64
from logging import getLogger
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import jwt

# See: https://cryptography.io/en/latest/fernet/#using-passwords-with-fernet
from cryptography.fernet import Fernet
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from loris.authorizer.abstract import _AbstractAuthorizer
from loris.loris_exception import AuthorizerError, ConfigError

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from loris.img_info import ImageInfo

logger = getLogger(__name__)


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
        hostname = urlparse(origin).hostname or ""
        domain = hostname.split(".")

        if len(domain) >= 3 and domain[-2] in ccslds:
            # foo.x.cctld
            secret = ".".join(domain[-3:])
        elif domain[-1].isdigit():
            # 10.0.0.1
            secret = hostname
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
        if isinstance(value, dict):
            # JWT
            roles = value.get(self.roles_key, [])
            if not roles:
                return self._get_roles_for_identity(value.get(self.id_key, ""))
            return roles
        # assume that our value is an identity not a role
        return self._get_roles_for_identity(value)

    def _roles_from_request(self, request: Request) -> list:

        ### Use request to determine type of request

        header_origin = request.headers.get("origin", "")
        if not header_origin:
            header_origin = request.headers.get("referer", "*")
        origin = self.basic_origin(header_origin).encode("utf8")

        logger.debug("Got basic origin: %s", origin)

        if request.path.endswith("info.json"):
            auth_header = request.headers.get("Authorization", "") or ""
            if isinstance(auth_header, bytes):
                token = auth_header
            else:
                logger.warning("encoding Authorization header as utf8")
                token = auth_header.encode("utf8")
            cval = token.replace(b"Bearer", b"").strip()
            if not cval:
                return []
            secret = b"-".join([self.token_secret, origin])
        else:
            cookie = request.cookies.get(self.cookie_name)
            if not cookie:
                return []
            cval = cookie if isinstance(cookie, bytes) else cookie.encode("utf8")
            secret = b"-".join([self.cookie_secret, origin])

        if self.use_jwt:
            try:
                payload = jwt.decode(cval, secret, algorithms=["HS256"])
            except jwt.ExpiredSignatureError as err:
                payload = jwt.decode(
                    cval,
                    secret,
                    algorithms=["HS256"],
                    options={"verify_signature": False},
                )
                logger.debug(payload)
                raise AuthorizerError(f"Credentials have expired: {err!r}")
            return self._roles_from_value(payload)

        key = base64.urlsafe_b64encode(self.kdf().derive(secret))
        fern = Fernet(key)
        decrypted = fern.decrypt(cval)
        if not decrypted.startswith(origin):
            # Cookie/Token theft
            return []
        identity = decrypted[len(origin) + 1 :].decode("utf8")
        return self._roles_from_value(identity)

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
