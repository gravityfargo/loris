import contextlib
import json
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from bottle import Bottle, LocalResponse, abort, auth_basic, parse_auth, redirect, request, response, run
from bottle import debug as set_debug

# The IP authentication class just won't work without this
# but others will be fine
with contextlib.suppress(ImportError):
    from netaddr import IPAddress, IPNetwork

import base64
import datetime

import jwt
from cryptography.fernet import Fernet
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# For non JWT implementation, cryptography is MUCH faster than simplecrypt


class AuthApp:
    def __init__(  # noqa: PLR0917
        self,
        cookie_secret: str,
        token_secret: str,
        salt: str,
        name: str = "iiif_access_cookie",
        cookie_domain: str = "",
        cookie_path: str = "",
        is_https: bool = True,
    ) -> None:
        self.AUTH_URL_LOGIN = "login"
        self.AUTH_URL_COOKIE = "cookie"
        self.AUTH_URL_TOKEN = "token"
        self.AUTH_URL_LOGOUT = "logout"

        # login:
        # self.handler = BasicAuthHandler(...)
        # self.handler = OAuthHandler(...)
        # self.handler = IPRangeHandler(...)
        self.handler = BasicAuthHandler(
            self, cookie_secret, token_secret, salt, name, cookie_domain, cookie_path, is_https
        )

    def send(self, data: str, status: int = 200, ct: str = "text/plain") -> str:
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET,OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Origin, Accept, Authorization"
        response["content_type"] = ct
        response.status = status
        return data

    def not_implemented(self) -> None:
        abort(501)

    def dispatch_views(self) -> None:
        # Handle getting user to log in
        self.app.route(f"/{self.AUTH_URL_LOGIN}", ["GET"], getattr(self.handler, "login", self.not_implemented))

        # Give back a cookie and close window
        # Also where user comes back to after OAuth
        self.app.route(f"/{self.AUTH_URL_COOKIE}", ["GET"], getattr(self.handler, "cookie", self.not_implemented))

        # PostMessage() or return a token
        self.app.route(f"/{self.AUTH_URL_TOKEN}", ["GET"], getattr(self.handler, "token", self.not_implemented))

        # Let the user logout
        if self.AUTH_URL_LOGOUT:
            self.app.route(f"/{self.AUTH_URL_LOGOUT}", ["GET"], getattr(self.handler, "logout", self.not_implemented))

    def get_bottle_app(self) -> Bottle:
        """Returns bottle instance"""
        self.app = Bottle()
        self.dispatch_views()
        return self.app


class AuthNHandler:
    def __init__(  # noqa: PLR0917
        self,
        app: AuthApp,
        cookie_secret: str,
        token_secret: str,
        salt: str,
        name: str = "iiif_access_cookie",
        cookie_domain: str = "",
        cookie_path: str = "/",
        is_https: bool = True,
    ) -> None:
        self.application = app
        self.cookie_name = name
        self.cookie_domain = cookie_domain
        self.cookie_path = cookie_path
        self.is_https = is_https
        self.cookie_secret = cookie_secret
        self.token_secret = token_secret
        self.salt = salt
        self.use_jwt = True
        self.token_expiresIn = 300
        self.cookie_expiresIn = 3600
        self.token_iss = ""
        self.token_aud = ""

    def kdf(self) -> PBKDF2HMAC:
        return PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=self.salt.encode("utf-8"),
            iterations=100000,
            backend=default_backend(),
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

    def set_cookie(self, value: dict, origin: str, response: LocalResponse) -> None:
        # Reduce to public suffix
        origin = self.basic_origin(origin)
        # Append to our internal secret
        secret = f"{self.cookie_secret}-{origin}"

        if self.use_jwt:
            value["exp"] = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
                seconds=self.cookie_expiresIn
            )
            print(f"Issuing cookie to origin {origin}, expires at {value['exp']}")
            cookie_value = jwt.encode(value, secret, algorithm="HS256")
        else:
            key = base64.urlsafe_b64encode(self.kdf().derive(secret.encode("utf-8")))
            fern = Fernet(key)
            cookie_value = fern.encrypt(f"{origin}|{json.dumps(value)}".encode()).decode("utf-8")

        if self.cookie_domain:
            response.set_cookie(
                self.cookie_name,
                cookie_value,
                max_age=self.cookie_expiresIn,
                httponly=True,
                domain=self.cookie_domain,
                path=self.cookie_path,
            )
        else:
            response.set_cookie(self.cookie_name, cookie_value, max_age=self.cookie_expiresIn, httponly=True)

    def token_extra(self) -> dict:
        return {}

    def cookie_to_token(self, cookie: dict | str) -> dict | str:
        # this is okay, so long as the encryption keys are different
        return cookie

    def token(self) -> str:
        # This is the second step -- client requests a token to send to info.json
        # We're going to just copy it from our cookie.
        # postMessage request to get the token to send to info.json in Auth'z header
        msg_id = request.query.get("messageId", "")
        origin = request.query.get("origin", "*")
        borigin = self.basic_origin(origin)

        cookie_value = request.get_cookie(self.cookie_name, "")
        data: dict = {}
        info: dict | str
        try:
            secret = f"{self.cookie_secret}-{borigin}"
            if self.use_jwt:
                info = jwt.decode(cookie_value, secret, algorithms=["HS256"])
            else:
                key = base64.urlsafe_b64encode(self.kdf().derive(secret.encode("utf-8")))
                fern = Fernet(key)
                info = fern.decrypt(cookie_value.encode("utf-8")).decode("utf-8")
                if not info.startswith(borigin):
                    # Hmmm... hack attempt?
                    data = {"error": "invalidCredentials", "description": "Login details invalid"}

        except Exception:
            info = ""

        if not info:
            data = {"error": "missingCredentials", "description": "No login details received"}
        elif not data:
            # currently noop
            token = self.cookie_to_token(info)
            secret = f"{self.token_secret}-{borigin}"

            if self.use_jwt and isinstance(token, dict):
                token["exp"] = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
                    seconds=self.token_expiresIn
                )
                print(f"Issuing token to origin {origin}, expires at {token['exp']}")
                if self.token_iss:
                    token["iss"] = self.token_iss
                if self.token_aud:
                    token["aud"] = self.token_aud
                extra = self.token_extra()
                if extra:
                    token.update(extra)
                value = jwt.encode(token, secret, algorithm="HS256")
            else:
                key = base64.urlsafe_b64encode(self.kdf().derive(secret.encode("utf-8")))
                fern = Fernet(key)
                value = fern.encrypt(str(token).encode("utf-8")).decode("utf-8")
            data = {"accessToken": value, "expiresIn": self.token_expiresIn}

        if msg_id:
            data["messageId"] = msg_id
            data_str = json.dumps(data)
            html = f"""<html><body><script>
window.parent.postMessage({data_str}, '{origin}');
</script></body></html>"""
            return self.application.send(html, ct="text/html")
        data_str = json.dumps(data)
        return self.application.send(data_str, ct="application/json")

    def logout(self) -> str:
        response.delete_cookie(self.cookie_name, domain=self.cookie_domain, path=self.cookie_path)
        response["Access-Control-Allow-Origin"] = "*"
        return self.application.send("<html><script>window.close();</script></html>", status=401, ct="text/html")


class BasicAuthHandler(AuthNHandler):
    def check_basic_auth(self, password: str) -> bool:
        # Re-implement me to do actual user/password checking
        return self == password

    @auth_basic(check_basic_auth)
    def login(self) -> None:
        origin = request.query.get("origin", "*")
        redirect(f"cookie?origin={origin}")

    def cookie(self) -> str:
        auth = request.headers.get("Authorization")
        if not auth:
            return self.application.send(
                "<html><script>window.close();</script></html>",
                ct="text/html",
            )
        who, p = parse_auth(auth)
        origin = request.query.get("origin", "*")
        # who is an identity (the username)
        value = {"sub": who}
        self.set_cookie(value, origin, response)
        return self.application.send(
            "<html><script>window.close();</script></html>",
            ct="text/html",
        )


class IPRangeHandler(AuthNHandler):
    def __init__(  # noqa: PLR0917
        self,
        app: AuthApp,
        cookie_secret: str,
        token_secret: str,
        salt: str,
        name: str = "iiif_access_cookie",
        cookie_domain: str = "",
        cookie_path: str = "",
        is_https: bool = True,
    ) -> None:
        super().__init__(app, cookie_secret, token_secret, salt, name, cookie_domain, cookie_path, is_https)

        self.network = IPNetwork("10.0.0.0/16")
        self.exclude = [IPAddress("10.0.0.1")]

    def login(self) -> str:
        # Check if IP of browser is acceptable
        reqip = IPAddress(request.environ.get("REMOTE_ADDR"))
        if reqip in self.network and reqip not in self.exclude:
            origin = request.query.get("origin", "*")
            value = {"roles": ["onsite"]}
            self.set_cookie(value, origin, response)
            return self.application.send(
                f"<html><script>window.close();</script><body>{reqip}</body></html>", ct="text/html"
            )
        return self.application.send(
            "<html><body>Message for requiring on-site access here</body></html>", status=403, ct="text/html"
        )


class OAuthHandler(AuthNHandler):
    def __init__(  # noqa: PLR0917
        self,
        app: AuthApp,
        cookie_secret: str,
        token_secret: str,
        salt: str,
        name: str = "iiif_access_cookie",
        cookie_domain: str = "",
        cookie_path: str = "",
        is_https: bool = True,
    ) -> None:
        super().__init__(app, cookie_secret, token_secret, salt, name, cookie_domain, cookie_path, is_https)

        self.GOOGLE_API_CLIENT_ID = ""
        self.GOOGLE_API_CLIENT_SECRET = ""
        self.GOOGLE_REDIRECT_URI = ""
        self.GOOGLE_OAUTH2_URL = "https://accounts.google.com/o/oauth2/"
        self.GOOGLE_API_SCOPE = "https://www.googleapis.com/auth/userinfo.email"
        self.GOOGLE_API_URL = "https://www.googleapis.com/oauth2/v1/"

    def _get_token(self) -> dict:
        params = {
            "code": request.query.get("code"),
            "client_id": self.GOOGLE_API_CLIENT_ID,
            "client_secret": self.GOOGLE_API_CLIENT_SECRET,
            "redirect_uri": self.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        }
        payload = urlencode(params)
        url = self.GOOGLE_OAUTH2_URL + "token"
        req = Request(url, payload.encode("utf-8"))
        return json.loads(urlopen(req).read())

    def _get_data(self, response: dict) -> dict:
        params = {
            "access_token": response["access_token"],
        }
        payload = urlencode(params)
        url = self.GOOGLE_API_URL + "userinfo?" + payload
        req = Request(url)  # must be GET
        return json.loads(urlopen(req).read())

    def login(self) -> None:
        # OAuth starts here. This will redirect User to Google to authenticate
        request.query.get("origin", "*")
        params = {
            "response_type": "code",
            "client_id": self.GOOGLE_API_CLIENT_ID,
            "redirect_uri": self.GOOGLE_REDIRECT_URI,
            "scope": self.GOOGLE_API_SCOPE,
            "state": request.query.get("origin"),
        }
        url = self.GOOGLE_OAUTH2_URL + "auth?" + urlencode(params)
        response["Access-Control-Allow-Origin"] = "*"
        redirect(url)

    def cookie(self) -> str:
        # OAuth ends up back here from Google. This sets a cookie and closes window
        # to trigger next step
        origin = request.query.get("state", "")
        resp = self._get_token()
        data = self._get_data(resp)

        # Other info in data are: given_name, family_name, name, picture, ...
        email = data.get("email", "noone@nowhere")
        value = {"sub": email}
        self.set_cookie(value, origin, response)
        return self.application.send("<html><script>window.close();</script></html>", ct="text/html")


def main() -> None:
    host = "localhost"
    port = 8000
    # These are the test keys, replace with real ones!
    k1 = "4rakTQJDyhaYgoew802q78pNnsXR7ClvbYtAF1YC87o="
    k2 = "hyQijpEEe9z1OB9NOkHvmSA4lC1B4lu1n80bKNx0Uz0="
    salt = "4rakTQJD4lC1B4lu"
    authapp = AuthApp(k1, k2, salt, is_https=False)
    app = authapp.get_bottle_app()

    set_debug(True)
    run(host=host, port=port, app=app)


if __name__ == "__main__":
    main()
