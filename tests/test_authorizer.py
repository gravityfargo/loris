from __future__ import annotations

import base64
import collections
import datetime
import unittest
from typing import TYPE_CHECKING, cast

import jwt
import pytest
from cryptography.fernet import Fernet

from loris.authorizer import (
    NooneAuthorizer,
    NullAuthorizer,
    RulesAuthorizer,
    SingleDegradingAuthorizer,
    _AbstractAuthorizer,
)
from loris.img_info import ImageInfo
from loris.loris_exception import AuthorizerError, ConfigError

if TYPE_CHECKING:
    from werkzeug.wrappers import Request


class MockRequest:
    def __init__(self, headers: dict | None = None, cookies: dict | None = None) -> None:
        self.headers = headers or {}
        self.cookies = cookies or {}
        self.path = "bla/info.json"


class TestAbstractAuthorizer(unittest.TestCase):
    def test_strip_empty_fields(self) -> None:
        aa = _AbstractAuthorizer({})
        d = {"a": "", "b": 0, "c": False}
        aa._strip_empty_fields(d)
        assert d == {}

    def test_is_protected_is_notimplementederror(self) -> None:
        aa = _AbstractAuthorizer({})
        with pytest.raises(NotImplementedError):
            aa.is_protected(info=cast("ImageInfo", {}))

    def test_get_services_info_is_notimplementederror(self) -> None:
        aa = _AbstractAuthorizer({})
        with pytest.raises(NotImplementedError):
            aa.get_services_info(info=cast("ImageInfo", {}))

    def test_is_authorized_is_notimplementederror(self) -> None:
        aa = _AbstractAuthorizer({})
        with pytest.raises(NotImplementedError):
            aa.is_authorized(info=cast("ImageInfo", {}), request=cast("Request", None))


class TestNullAuthorizer(unittest.TestCase):
    def setUp(self) -> None:
        fp = "img/test.png"
        fmt = "png"
        self.authorizer = NullAuthorizer({})
        self.info = ImageInfo(app=None, src_img_fp=fp, src_format=fmt)
        self.request = cast("Request", MockRequest())

    def test_is_protected(self) -> None:
        assert not self.authorizer.is_protected(self.info)

    def test_is_authorized(self) -> None:
        authd = self.authorizer.is_authorized(self.info, self.request)
        assert authd == {"status": "ok"}

    def test_get_services_info(self) -> None:
        svcs = self.authorizer.get_services_info(self.info)
        assert svcs == {}


class TestNooneAuthorizer(unittest.TestCase):
    def setUp(self) -> None:
        fp = "img/test.png"
        fmt = "png"
        self.authorizer = NooneAuthorizer({})
        self.info = ImageInfo(app=None, src_img_fp=fp, src_format=fmt)
        self.request = cast("Request", MockRequest())

    def test_is_protected(self) -> None:
        assert self.authorizer.is_protected(self.info)

    def test_is_authorized(self) -> None:
        authd = self.authorizer.is_authorized(self.info, self.request)
        assert authd == {"status": "deny"}

    def test_get_services_info(self) -> None:
        svcs = self.authorizer.get_services_info(self.info)
        assert svcs["service"]["profile"] == "http://iiif.io/api/auth/1/login"


class TestSingleDegradingAuthorizer(unittest.TestCase):
    def setUp(self) -> None:
        fp = "img/test.png"
        fmt = "png"
        self.authorizer = SingleDegradingAuthorizer({})
        self.badInfo = ImageInfo(app=None, src_img_fp=fp, src_format=fmt)
        self.okayIdent = "67352ccc-d1b0-11e1-89ae-279075081939.jp2"
        self.okayInfo = ImageInfo(app=None, src_img_fp=f"img/{self.okayIdent}", src_format="jp2")
        self.request = cast("Request", MockRequest())

    def test_is_protected(self) -> None:
        assert self.authorizer.is_protected(self.badInfo)
        assert not self.authorizer.is_protected(self.okayInfo)

    def test_is_authorized(self) -> None:
        authd = self.authorizer.is_authorized(self.badInfo, self.request)
        assert authd["status"] == "redirect"

    def test_get_services_info(self) -> None:
        svcs = self.authorizer.get_services_info(self.badInfo)
        assert svcs["service"]["profile"] == "http://iiif.io/api/auth/1/login"
        svcs = self.authorizer.get_services_info(self.okayInfo)
        assert svcs["service"]["profile"] == "http://iiif.io/api/auth/1/login"


class TestRulesAuthorizer(unittest.TestCase):
    def setUp(self) -> None:
        fp = "img/test.png"
        fmt = "png"

        self.authorizer = RulesAuthorizer(
            {
                "cookie_secret": b"4rakTQJDyhaYgoew802q78pNnsXR7ClvbYtAF1YC87o=",
                "token_secret": b"hyQijpEEe9z1OB9NOkHvmSA4lC1B4lu1n80bKNx0Uz0=",
                "salt": b"4rakTQJD4lC1B4lu",
            }
        )
        self.badInfo = ImageInfo(app=None, src_img_fp=fp, src_format=fmt)
        self.okayIdent = "67352ccc-d1b0-11e1-89ae-279075081939.jp2"
        self.okayInfo = ImageInfo(app=None, src_img_fp=f"img/{self.okayIdent}", src_format="jp2")

        self.origin = "localhost"
        # role to get access is "test"
        # en/decryption defaults to return the plain text
        self.emptyRequest = cast("Request", MockRequest())

        secret = b"-".join([self.authorizer.token_secret, self.origin.encode("utf8")])
        key = base64.urlsafe_b64encode(self.authorizer.kdf().derive(secret))
        self.token_fernet = Fernet(key)
        tv = self.token_fernet.encrypt(b"localhost|test")
        jwt_tv = jwt.encode({"sub": "test"}, secret, algorithm="HS256")
        jwt.encode({"roles": ["test"]}, secret, algorithm="HS256")

        secret = b"-".join([self.authorizer.cookie_secret, self.origin.encode("utf8")])
        key = base64.urlsafe_b64encode(self.authorizer.kdf().derive(secret))
        self.cookie_fernet = Fernet(key)
        cv = self.cookie_fernet.encrypt(b"localhost|test")
        jwt_cv = jwt.encode({"sub": "test"}, secret, algorithm="HS256")
        jwt.encode({"roles": ["test"]}, secret, algorithm="HS256")

        self.tokenRequest = cast(
            "Request", MockRequest(headers={"Authorization": b"Bearer " + tv, "origin": self.origin})
        )
        cookie_request = MockRequest(headers={"origin": self.origin}, cookies={"iiif_access_cookie": cv})
        cookie_request.path = ".../default.jpg"
        self.cookieRequest = cast("Request", cookie_request)

        self.jwtTokenRequest = cast(
            "Request", MockRequest(headers={"Authorization": "Bearer " + jwt_tv, "origin": self.origin})
        )
        jwt_cookie_request = MockRequest(headers={"origin": self.origin}, cookies={"iiif_access_cookie": jwt_cv})
        jwt_cookie_request.path = ".../default.jpg"
        self.jwtCookieRequest = cast("Request", jwt_cookie_request)

    def test_basic_origin(self) -> None:

        tests = {
            "http://www.foobar.com/": "foobar.com",
            "https://www.foobar.com": "foobar.com",
            "http://foobar.com/": "foobar.com",
            "http://foobar.com/baz": "foobar.com",
            "http://foobar.co.uk/": "foobar.co.uk",
            "http://www.foobar.co.uk": "foobar.co.uk",
            "http://www.foobar.co.uk/baz": "foobar.co.uk",
            "http://foobar.com:80/": "foobar.com",
            "http://localhost:5004/": "localhost",
            "http://10.0.0.1/": "10.0.0.1",
            "https://x.y.z.foo.com": "foo.com",
            "http://x.y.z.foo.co.uk": "foo.co.uk",
            "www.foobar.com": "foobar.com",
            "localhost.localdomain": "localhost.localdomain",
            "x.y.z.foo.co.uk": "foo.co.uk",
        }

        for test, expect in tests.items():
            assert self.authorizer.basic_origin(test) == expect

    def test_is_authorized(self) -> None:

        # Set use_jwt to False
        self.authorizer.use_jwt = False

        # No auth rules should pass for all
        authd = self.authorizer.is_authorized(self.okayInfo, self.emptyRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.okayInfo, self.tokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.okayInfo, self.cookieRequest)
        assert authd["status"] == "ok"

        # Set allowed role of "test"
        # Should fail for empty, pass for cookie/token
        self.badInfo.auth_rules = {"allowed": ["test"]}
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.tokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.badInfo, self.cookieRequest)
        assert authd["status"] == "ok"

        # Set allowed role of "!test"
        # Should fail for all, as test != !test
        self.badInfo.auth_rules = {"allowed": ["!test"]}
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.tokenRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.cookieRequest)
        assert authd["status"] == "deny"

        # Set a degraded tier
        # Should redirect for empty, pass for cookie/token
        self.badInfo.auth_rules = {
            "allowed": ["test"],
            "tiers": [{"identifier": "http://localhost:5004/" + self.okayIdent}],
        }
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "redirect"
        authd = self.authorizer.is_authorized(self.badInfo, self.tokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.badInfo, self.cookieRequest)
        assert authd["status"] == "ok"

    def test_is_authorized_jwt(self) -> None:

        # Set use_jwt to True
        self.authorizer.use_jwt = True

        # No auth rules should still pass for all
        authd = self.authorizer.is_authorized(self.okayInfo, self.emptyRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.okayInfo, self.jwtTokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.okayInfo, self.jwtCookieRequest)
        assert authd["status"] == "ok"

        # Set allowed role of "test"
        # Should fail for empty, pass for cookie/token
        self.badInfo.auth_rules = {"allowed": ["test"]}
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtTokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtCookieRequest)
        assert authd["status"] == "ok"

        # Set allowed role of "!test"
        # Should fail for all, as test != !test
        self.badInfo.auth_rules = {"allowed": ["!test"]}
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtTokenRequest)
        assert authd["status"] == "deny"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtCookieRequest)
        assert authd["status"] == "deny"

        # Set a degraded tier
        # Should redirect for empty, pass for cookie/token
        self.badInfo.auth_rules = {
            "allowed": ["test"],
            "tiers": [{"identifier": "http://localhost:5004/" + self.okayIdent}],
        }
        authd = self.authorizer.is_authorized(self.badInfo, self.emptyRequest)
        assert authd["status"] == "redirect"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtTokenRequest)
        assert authd["status"] == "ok"
        authd = self.authorizer.is_authorized(self.badInfo, self.jwtCookieRequest)
        assert authd["status"] == "ok"


InfoStub = collections.namedtuple("InfoStub", ["auth_rules"])


class TestRulesAuthorizerPytest:
    @staticmethod
    def create_authorizer(**extra_config: str | bytes | bool) -> RulesAuthorizer:
        config: dict = {
            "cookie_secret": b"123",
            "token_secret": b"123",
        }
        config.update(extra_config)

        return RulesAuthorizer(config=config)

    @pytest.mark.parametrize(
        ("config", "expected_error"),
        [
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "token_secret": b"t0k3ns3kr1t",
                },
                "Missing mandatory parameters for RulesAuthorizer: cookie_secret",
            ),
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "cookie_secret": b"c00ki3sekr1t",
                },
                "Missing mandatory parameters for RulesAuthorizer: token_secret",
            ),
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "cookie_secret": b"c00ki3sekr1t",
                    "token_secret": b"t0k3ns3kr1t",
                    "use_jwt": False,
                },
                'If use_jwt=False, you must supply the "salt" config parameter',
            ),
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "cookie_secret": b"c00ki3sekr1t",
                    "token_secret": "t0k3ns3kr1t",
                    "use_jwt": False,
                    "salt": b"salt",
                },
                '"token_secret" config parameter must be bytes;',
            ),
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "cookie_secret": "c00ki3sekr1t",
                    "token_secret": b"t0k3ns3kr1t",
                    "use_jwt": False,
                    "salt": b"salt",
                },
                '"cookie_secret" config parameter must be bytes;',
            ),
            (
                {
                    "cookie_service": "cookie.example.com",
                    "token_service": "token.example.com",
                    "cookie_secret": b"c00ki3sekr1t",
                    "token_secret": b"t0k3ns3kr1t",
                    "use_jwt": False,
                    "salt": "salt",
                },
                '"salt" config parameter must be bytes;',
            ),
        ],
    )
    def test_invalid_config_is_configerror(self, config: dict, expected_error: str) -> None:
        with pytest.raises(ConfigError, match=expected_error):
            RulesAuthorizer(config)

    @pytest.mark.parametrize(
        ("auth_rules", "expected_is_protected"),
        [
            ({}, False),
            ({"allowed": []}, False),
            ({"allowed": ["yes"]}, True),
        ],
    )
    def test_is_protected(self, auth_rules: dict, expected_is_protected: bool) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules=auth_rules))
        authorizer = self.create_authorizer()
        assert authorizer.is_protected(info=info) == expected_is_protected

    def test_no_allowed_in_auth_rules_is_always_authorized(self) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules={}))
        authorizer = self.create_authorizer()
        assert authorizer.is_authorized(info=info, request=cast("Request", None)) == {"status": "ok"}

    @pytest.mark.parametrize(
        "bad_token",
        [
            jwt.encode({}, b"different_token_secret-localhost", algorithm="HS256"),
            jwt.encode({}, b"token_secret-different_origin", algorithm="HS256"),
            jwt.encode({"exp": datetime.datetime(2001, 1, 1)}, b"token_secret-localhost", algorithm="HS256"),
        ],
    )
    def test_failed_jwt_verification_is_deny(self, bad_token: str) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules={"allowed": ["any"]}))
        authorizer = self.create_authorizer(token_secret=b"token_secret", use_jwt=True)

        headers = {
            "Authorization": "Bearer " + bad_token,
            "Origin": "localhost",
        }

        request = cast("Request", MockRequest(headers=headers))

        assert authorizer.is_authorized(info=info, request=request) == {"status": "deny"}

    def test_uses_service_for_services_info(self) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules={"extraInfo": {"service": "MagicAuth"}}))
        authorizer = self.create_authorizer()

        assert authorizer.get_services_info(info=info) == {"service": "MagicAuth"}

    def test_gets_correct_services_info(self) -> None:
        cookie_service = "http://example.org/cookie_service"
        token_service = "http://example.org/token_service"

        authorizer = self.create_authorizer(
            cookie_service=cookie_service,
            token_service=token_service,
        )

        info = cast("ImageInfo", InfoStub(auth_rules={}))

        resp = authorizer.get_services_info(info=info)

        assert resp == {
            "service": {
                "@context": "http://iiif.io/api/auth/1/context.json",
                "@id": cookie_service,
                "label": "Please Login",
                "profile": "http://iiif.io/api/auth/1/login",
                "service": {
                    "@context": "http://iiif.io/api/auth/1/context.json",
                    "@id": token_service,
                    "label": "Access Token Service",
                    "profile": "http://iiif.io/api/auth/1/token",
                },
            }
        }

    def test_no_cookie_service_with_services_info_is_error(self) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules={}))
        authorizer = self.create_authorizer(cookie_service=False, token_service=True)

        with pytest.raises(AuthorizerError, match="No cookie service for authentication"):
            authorizer.get_services_info(info=info)

    def test_no_token_service_with_services_info_is_error(self) -> None:
        info = cast("ImageInfo", InfoStub(auth_rules={}))
        authorizer = self.create_authorizer(cookie_service=True, token_service=False)

        with pytest.raises(AuthorizerError, match="No token service for authentication"):
            authorizer.get_services_info(info=info)
