import json
import os.path
import re
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.datastructures import Headers
from werkzeug.http import http_date
from werkzeug.test import Client, EnvironBuilder
from werkzeug.wrappers import Request

from loris import img_info, webapp
from loris.authorizer import NullAuthorizer
from loris.constants import PROTOCOL
from loris.exceptions import ConfigError
from loris.transforms import KakaduJP2Transformer, OPJ_JP2Transformer
from loris.webapp import Loris, get_debug_config
from tests import loris_t


def _get_werkzeug_request(path: str) -> Request:
    builder = EnvironBuilder(path=path)
    env = builder.get_environ()
    return Request(env)


def _image_params(loris_request: webapp.LorisRequest) -> dict[str, str]:
    params = loris_request.params
    assert isinstance(params, dict)
    return params


class TestDebugConfig:
    def test_debug_config_gives_kakadu_transformer(self) -> None:
        config = webapp.get_debug_config("kdu")
        app = webapp.Loris(config)
        assert isinstance(app.transformers["jp2"], KakaduJP2Transformer)

    def test_debug_config_gives_openjpeg_transformer(self) -> None:
        config = webapp.get_debug_config("opj")
        app = webapp.Loris(config)
        assert isinstance(app.transformers["jp2"], OPJ_JP2Transformer)

    def test_unrecognized_debug_config_is_configerror(self) -> None:
        with pytest.raises(ConfigError) as err:
            webapp.get_debug_config("no_such_jp2_transformer")
        assert "Unrecognized debug JP2 transformer" in str(err.value)


class TestLoris(loris_t.LorisTest):
    def test_can_be_configured_without_authorizer(self) -> None:
        config = webapp.get_debug_config("kdu")
        del config["authorizer"]
        app = webapp.Loris(config)
        assert app.authorizer is None

    def test_can_be_configured_without_authorizer_impl(self) -> None:
        config = webapp.get_debug_config("kdu")
        del config["authorizer"]["impl"]
        app = webapp.Loris(config)
        assert app.authorizer is None

    def test_can_be_configured_with_authorizer(self) -> None:
        config = webapp.get_debug_config("kdu")
        config["authorizer"] = {"impl": "loris.authorizer.NullAuthorizer"}
        app = webapp.Loris(config)
        assert isinstance(app.authorizer, NullAuthorizer)

    def test_cannot_get_info_when_auth_required(self) -> None:
        config = webapp.get_debug_config("kdu")
        config["authorizer"] = {"impl": "loris.authorizer.NooneAuthorizer"}
        webapp.Loris(config)

        client = Client(application=webapp.Loris(config))

        resp = client.get(f"/{self.test_jpeg_id}/info.json")
        assert resp.status_code == 401

    def test_can_get_info_when_auth_okay(self) -> None:
        config = webapp.get_debug_config("kdu")
        config["authorizer"] = {"impl": "loris.authorizer.NullAuthorizer"}
        webapp.Loris(config)

        client = Client(application=webapp.Loris(config))

        resp = client.get(f"/{self.test_jpeg_id}/info.json")
        assert resp.status_code == 200

    def test_cannot_get_image_when_auth_required(self) -> None:
        config = webapp.get_debug_config("kdu")
        config["authorizer"] = {"impl": "loris.authorizer.NooneAuthorizer"}
        webapp.Loris(config)

        client = Client(application=webapp.Loris(config))

        resp = client.get(f"/{self.test_jpeg_id}/full/full/0/default.jpg")
        assert resp.status_code == 401

    def test_can_get_image_when_auth_okay(self) -> None:
        config = webapp.get_debug_config("kdu")
        config["authorizer"] = {"impl": "loris.authorizer.NullAuthorizer"}
        webapp.Loris(config)

        client = Client(application=webapp.Loris(config))

        resp = client.get(f"/{self.test_jpeg_id}/full/full/0/default.jpg")
        assert resp.status_code == 200

    def test_sends_content_disposition_header_for_image(self) -> None:
        config = webapp.get_debug_config("kdu")
        webapp.Loris(config)

        client = Client(application=webapp.Loris(config))

        jpg_resp = client.get(f"/{self.test_jpeg_id}/full/full/0/default.jpg")

        expected_filename = os.path.relpath(self.test_jpeg_fp, self.test_img_dir)

        assert jpg_resp.headers["Content-Disposition"] == (f"filename*=utf-8''{expected_filename}")

        png_resp = client.get(f"/{self.test_jpeg_id}/full/full/0/default.png")

        assert png_resp.headers["Content-Disposition"] == (f"filename*=utf-8''{expected_filename}.png")


class TestLorisRequest(TestCase):
    def setUp(self) -> None:
        self.test_jp2_color_id = "01%2F02%2F0001.jp2"

    def test_get_base_uri(self) -> None:
        path = f"/{self.test_jp2_color_id}/"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, True, None)
        assert loris_request.base_uri == "http://localhost/01/02/0001.jp2"

    def test_get_base_uri_proxy_path(self) -> None:
        path = f"/{self.test_jp2_color_id}/"
        req = _get_werkzeug_request(path)
        proxy_path = "http://example.org/"
        loris_request = webapp.LorisRequest(req, True, proxy_path)
        assert loris_request.base_uri == "http://example.org/01/02/0001.jp2"

    def test_root_path(self) -> None:
        path = "/"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == ""
        assert loris_request.params == ""
        assert loris_request.request_type == "index"

    def test_favicon(self) -> None:
        path = "/favicon.ico"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == ""
        assert loris_request.params == ""
        assert loris_request.request_type == "favicon"

    def test_unescaped_ident_request(self) -> None:
        path = "/01/02/0001.jp2/"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, True, None)
        assert loris_request.ident == "01/02/0001.jp2"
        assert loris_request.params == ""
        assert loris_request.request_type == "redirect_info"

    def test_ident_request(self) -> None:
        path = "/01%2F02%2F0001.jp2/"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, True, None)
        assert loris_request.ident == "01/02/0001.jp2"
        assert loris_request.params == ""
        assert loris_request.request_type == "redirect_info"

    def test_ident_request_no_redirect(self) -> None:
        path = f"/{self.test_jp2_color_id}/"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == "01/02/0001.jp2/"
        assert loris_request.request_type == "redirect_info"

    def test_info_request(self) -> None:
        info_path = f"/{self.test_jp2_color_id}/info.json"
        req = _get_werkzeug_request(info_path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == "01/02/0001.jp2"
        assert loris_request.params == "info.json"
        assert loris_request.request_type == "info"

    def test_img_request(self) -> None:
        path = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == "01/02/0001.jp2"
        expected_params = {"region": "full", "size": "full", "rotation": "0", "quality": "default", "format": "jpg"}
        assert loris_request.params == expected_params
        assert loris_request.request_type == "image"

    def test_img_region(self) -> None:
        path = f"/{self.test_jp2_color_id}/square/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["region"] == "square"
        path = f"/{self.test_jp2_color_id}/0,0,500,500/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["region"] == "0,0,500,500"
        path = f"/{self.test_jp2_color_id}/pct:41.6,7.5,40,70/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["region"] == "pct:41.6,7.5,40,70"

    def test_img_size(self) -> None:
        path = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["size"] == "full"
        path = f"/{self.test_jp2_color_id}/full/max/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["size"] == "max"
        path = f"/{self.test_jp2_color_id}/full/150,/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["size"] == "150,"
        path = f"/{self.test_jp2_color_id}/full/pct:50/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["size"] == "pct:50"
        path = f"/{self.test_jp2_color_id}/full/!225,100/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["size"] == "!225,100"

    def test_img_rotation(self) -> None:
        path = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["rotation"] == "0"
        path = f"/{self.test_jp2_color_id}/full/full/22.5/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["rotation"] == "22.5"
        path = f"/{self.test_jp2_color_id}/full/full/!0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["rotation"] == "!0"

    def test_img_quality(self) -> None:
        path = f"/{self.test_jp2_color_id}/full/full/0/gray.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["quality"] == "gray"
        path = f"/{self.test_jp2_color_id}/full/full/0/native.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "bad_image_request"

    def test_img_format(self) -> None:
        path = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "image"
        assert _image_params(loris_request)["format"] == "jpg"

    def test_many_slash_img_request(self) -> None:
        identifier = "1/2/3/4/5/6/7/8/9/xyz"
        path = f"/{identifier}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == identifier
        expected_params = {"region": "full", "size": "full", "rotation": "0", "quality": "default", "format": "jpg"}
        assert loris_request.params == expected_params
        assert loris_request.request_type == "image"

    def test_https_uri_identifier(self) -> None:
        identifier = "https://sample.sample/0001"
        path = f"/{identifier}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == identifier
        expected_params = {"region": "full", "size": "full", "rotation": "0", "quality": "default", "format": "jpg"}
        assert loris_request.params == expected_params
        assert loris_request.request_type == "image"

        encoded_identifier = "https%3A%2F%2Fsample.sample%2F0001"
        path = f"/{encoded_identifier}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.ident == identifier

    def test_many_slash_info_request(self) -> None:
        identifier = "1/2/3/4/5/6/7/8/9/xyz"
        path = f"/{identifier}/info.json"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req, False, None)
        assert loris_request.request_type == "info"
        assert loris_request.ident == identifier

    def test_template_delimiter_request(self) -> None:
        identifier = "a:foo|bar"
        # image request
        path = f"/{identifier}/full/full/0/default.jpg"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req)
        assert loris_request.request_type == "image"
        assert loris_request.ident == identifier
        # info request
        path = f"/{identifier}/info.json"
        req = _get_werkzeug_request(path)
        loris_request = webapp.LorisRequest(req)
        assert loris_request.request_type == "info"
        assert loris_request.ident == identifier


class StaticRoutes(loris_t.LorisTest):
    """Tests for static routes like /, /favicon.ico, ..."""

    def test_index(self) -> None:
        resp = self.client.get("/")
        assert resp.status_code == 200
        assert resp.data.decode("utf8").startswith("This is Loris, ")

    def test_favicon(self) -> None:
        resp = self.client.get("/favicon.ico")
        assert resp.status_code == 200


class BareIdentifierRequests(loris_t.LorisTest):
    def test_bare_identifier_request_303(self) -> None:
        resp = self.client.get(f"/{self.test_jp2_color_id}")
        assert resp.status_code == 303
        assert resp.headers["Location"] == "http://localhost/01/02/0001.jp2/info.json"

    def test_bare_identifier_request_with_trailing_slash_303(self) -> None:
        resp = self.client.get(f"/{self.test_jp2_color_id}/")
        assert resp.status_code == 303
        assert resp.headers["Location"] == "http://localhost/01/02/0001.jp2/info.json"

    def test_bare_identifier_with_trailing_slash_404s_with_redir_off(self) -> None:
        self.app.redirect_id_slash_to_info = False
        resp = self.client.get(f"/{self.test_jp2_color_id}/")
        assert resp.status_code == 404

    def test_access_control_allow_origin_on_bare_identifier(self) -> None:
        resp = self.client.get(f"/{self.test_jp2_color_id}", follow_redirects=False)
        assert resp.headers["access-control-allow-origin"] == "*"

    def test_bare_broken_identifier_request_404(self) -> None:
        resp = self.client.get("/foo%2Fbar")
        assert resp.status_code == 404
        assert resp.headers["content-type"] == "text/plain"

    def test_bare_identifier_request_303_gets_info(self) -> None:
        # Follow the redirect. After that this is nearly a copy of
        # img_info_t.C_InfoFunctionalTests#test_jp2_info_dot_json_request
        to_get = f"/{self.test_jp2_color_id}"
        resp = self.client.get(to_get, follow_redirects=True)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json"

        tmp_fp = str(Path(self.app.tmp_dp) / "loris_test_info.json")
        with Path(tmp_fp).open("wb") as f:
            f.write(resp.data)

        info = img_info.ImageInfo.from_json_fp(tmp_fp)
        assert info.width == self.test_jp2_color_dims[0]


class InfoRequests(loris_t.LorisTest):
    def test_valid_info_request(self) -> None:
        uri = f"/{self.test_jp2_color_id}/info.json"
        resp = self.client.get(uri)
        info = json.loads(resp.data.decode("utf8"))
        assert (
            info["@id"] == "http://localhost/01/02/0001.jp2"
        )  # base URI of the image including scheme, server, prefix and identifier without a trailing slash
        assert info["protocol"] == PROTOCOL

    def test_access_control_allow_origin_on_info_requests(self) -> None:
        uri = f"/{self.test_jp2_color_id}/info.json"
        resp = self.client.get(uri)
        assert resp.headers["access-control-allow-origin"] == "*"

    def test_info_not_found_request(self) -> None:
        resp = self.client.get("/foobar/info.json")
        assert resp.status_code == 404
        assert resp.headers["content-type"] == "text/plain"

    def test_info_without_dot_json_404(self) -> None:
        # Note that this isn't what we really want...should be 400, but this
        # gets through as an ID. Technically OK, I think.
        to_get = f"/{self.test_jp2_color_id}/info"
        resp = self.client.get(to_get)
        assert resp.status_code == 404

    def test_info_fake_jp2(self) -> None:
        to_get = "/01%2F03%2Ffake.jp2/info.json"
        resp = self.client.get(to_get)
        assert resp.status_code == 500
        assert resp.data.decode("utf8") == "Server Side Error: Invalid JP2 file (500)"

    def test_info_sends_304(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/info.json"

        # get an image
        resp = self.client.get(to_get)
        assert resp.status_code == 200
        lmod = resp.headers["Last-Modified"]

        sleep(1)  # just make sure.
        headers = Headers([("if-modified-since", lmod)])
        resp = self.client.get(to_get, headers=headers)
        assert resp.status_code == 304

        sleep(1)
        dt = http_date(datetime.now(timezone.utc))  # ~2 seconds later
        headers = Headers([("if-modified-since", dt)])
        resp = self.client.get(to_get, headers=headers)
        assert resp.status_code == 304

    def test_info_with_callback_is_wrapped_correctly(self) -> None:
        to_get = f"/{self.test_jpeg_id}/info.json?callback=mycallback"
        resp = self.client.get(to_get)
        assert resp.status_code == 200

        assert re.match(r"^mycallback\(.*\);$", resp.data.decode("utf8"))

    def test_info_as_options(self) -> None:
        to_opt = f"/{self.test_jpeg_id}/info.json?callback=mycallback"
        resp = self.client.options(to_opt)
        assert resp.status_code == 200
        assert resp.headers.get("Access-Control-Allow-Methods") == "GET, OPTIONS"


class ImageRequests(loris_t.LorisTest):
    def test_access_control_allow_origin_on_img_request(self) -> None:
        uri = f"/{self.test_jp2_color_id}/full/100,/0/default.jpg"
        resp = self.client.get(uri)
        assert resp.headers["access-control-allow-origin"] == "*"

    def test_cors_regex_match(self) -> None:
        self.app.cors_regex = re.compile("calhos")
        to_get = f"/{self.test_jp2_color_id}/full/110,/0/default.jpg"
        resp = self.client.get(to_get)
        assert resp.headers["Access-Control-Allow-Origin"] == "http://localhost/"

    def test_cors_regex_no_match(self) -> None:
        self.app.cors_regex = re.compile("fooxyz")
        to_get = f"/{self.test_jp2_color_id}/full/120,/0/default.jpg"
        resp = self.client.get(to_get)
        assert "Access-Control-Allow-Origin" not in resp.headers

    def test_image_not_found_request(self) -> None:
        resp = self.client.get("/foobar/full/full/0/default.jpg")
        assert resp.status_code == 404
        assert resp.headers["content-type"] == "text/plain"

    def test_image_without_format_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_image_redirect_to_canonical(self) -> None:
        self.app.redirect_canonical_image_request = True
        to_get = f"/{self.test_jp2_color_id}/0,0,500,600/!550,600/0/default.jpg"
        resp = self.client.get(to_get, follow_redirects=False)
        assert resp.status_code == 301

    def test_image_no_redirect_to_canonical(self) -> None:
        self.app.redirect_canonical_image_request = False
        to_get = f"/{self.test_jp2_color_id}/0,0,500,600/!550,600/0/default.jpg"
        resp = self.client.get(to_get, follow_redirects=False)
        assert resp.status_code == 200

    def test_image_proxy_path_canonical_link(self) -> None:
        self.app.proxy_path = "https://proxy_example.org/image/"
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        resp = self.client.get(to_get, follow_redirects=False)
        assert resp.status_code == 200
        link = '<http://iiif.io/api/image/2/level2.json>;rel="profile",<https://proxy_example.org/image/01%2F02%2F0001.jp2/full/full/0/default.jpg>;rel="canonical"'
        assert resp.headers["Link"] == link

    def test_image_canonical_link(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        resp = self.client.get(to_get, follow_redirects=False)
        assert resp.status_code == 200
        link = '<http://iiif.io/api/image/2/level2.json>;rel="profile",<http://localhost/01%2F02%2F0001.jp2/full/full/0/default.jpg>;rel="canonical"'
        assert resp.headers["Link"] == link

    def test_img_sends_304(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"

        # get an image
        resp = self.client.get(to_get)
        assert resp.status_code == 200
        lmod = resp.headers["Last-Modified"]

        sleep(1)  # just make sure.
        headers = Headers([("If-Modified-Since", lmod)])
        resp = self.client.get(to_get, headers=headers)
        assert resp.status_code == 304

        sleep(1)
        dt = http_date(datetime.now(timezone.utc))  # ~2 seconds later
        headers = Headers([("If-Modified-Since", dt)])
        resp = self.client.get(to_get, headers=headers)
        assert resp.status_code == 304

    def test_img_reduce(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/300,/0/default.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 200

    def test_no_ims_header_ok(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        # get an image
        resp = self.client.get(to_get, headers=Headers())
        assert resp.status_code == 200

    def test_bad_format_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.hey"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_bad_quality_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/0/native.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_bad_quality_for_gray_image_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_gray_id}/full/full/0/color.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_bad_rotation_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/full/x/default.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_bad_size_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/xyz/0/default.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_bad_region_returns_400(self) -> None:
        to_get = f"/{self.test_jp2_color_id}/foo_/full/0/default.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 400

    def test_cleans_up_when_caching(self) -> None:
        self.app.enable_caching = True
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        # We use the response as a context manager to ensure it gets
        # closed before the test ends.
        with self.client.get(to_get):
            pass
        self._assert_tmp_has_no_files()

    def test_cleans_up_when_not_caching(self) -> None:
        self.app.enable_caching = False
        to_get = f"/{self.test_jp2_color_id}/full/full/0/default.jpg"
        # We use the response as a context manager to ensure it gets
        # closed before the test ends.
        with self.client.get(to_get):
            pass
        self._assert_tmp_has_no_files()

    def test_can_use_tmp_dir_for_transforms(self) -> None:
        config = get_debug_config("kdu")
        config["loris.Loris"]["tmp_dp"] = "/tmp/doesnotexist"
        self.build_client_from_config(config)

        assert self.app.tmp_dp == "/tmp/doesnotexist"

        self.client.get(f"/{self.test_jpeg_id}/full/full/0/default.jpg")

    def test_invalid_tmp_dir_is_configerror(self) -> None:
        config = get_debug_config("kdu")
        config["loris.Loris"]["tmp_dp"] = "/dev/null/tmp"
        with pytest.raises(ConfigError, match="Error creating tmp_dp /dev/null/tmp:"):
            Loris(config)

    def _assert_tmp_has_no_files(self) -> None:
        # callback should delete the image before the test ends, so the tmp dir
        # should not contain any files (there may be dirs)
        tmp = self.app.tmp_dp
        any_files = any(p.is_file() for p in Path(tmp).iterdir())
        assert not any_files, f"There are too many files in {tmp}: {any_files}"

    @patch("loris.transforms.KakaduJP2Transformer.transform")
    def test_empty_image_file_error(self, mock_transform: MagicMock) -> None:
        to_get = f"/{self.test_jp2_color_id}/full/300,/0/default.jpg"
        resp = self.client.get(to_get)
        assert resp.status_code == 500


class SizeRestriction(loris_t.LorisTest):
    """Tests for restriction of size parameter."""

    def setUp(self) -> None:
        """Set max_size_above_full to 100 for tests."""
        super().setUp()
        self.app.max_size_above_full = 100

    def test_json_no_size_above_full(self) -> None:
        """Is 'sizeAboveFull' removed from json?"""
        request_path = f"/{self.test_jpeg_id}/info.json"
        resp = self.client.get(request_path)
        assert resp.status_code == 200
        assert "sizeAboveFull" not in resp.data.decode("utf8")

    def _test_json_has_size_above_full(self) -> None:
        """Does sizeAboveFull remain in info.json if size > 100?"""
        self.app.max_size_above_full = 200
        request_path = f"/{self.test_jpeg_id}/info.json"
        resp = self.client.get(request_path)
        assert resp.status_code == 200
        assert "sizeAboveFull" in resp.data.decode("utf8")

    def test_full_full(self) -> None:
        """full/full has no size restrictions."""
        request_path = f"/{self.test_jpeg_id}/full/full/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200

    def test_percent_ok(self) -> None:
        """pct:100 is allowed."""
        request_path = f"/{self.test_jpeg_id}/full/pct:100/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200

    def test_percent_ok_200(self) -> None:
        """pct:200 is allowed is max_size_above_full is 200."""
        self.app.max_size_above_full = 200
        request_path = f"/{self.test_jpeg_id}/full/pct:200/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200

    def test_percent_exceeds_100(self) -> None:
        """Restrict interpolation. So pct:101 must be rejected."""
        request_path = f"/{self.test_jpeg_id}/full/pct:101/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 404

    def test_percent_exceeds_200(self) -> None:
        """Restrict interpolation to 200. So pct:201 must be rejected."""
        self.app.max_size_above_full = 200
        request_path = f"/{self.test_jpeg_id}/full/pct:201/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 404

    def test_size_width_ok(self) -> None:
        """Explicit width in size parameter is not larger than image size."""
        request_path = f"/{self.test_jpeg_id}/full/3600,/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200

    def test_size_width_too_big(self) -> None:
        """Explicit width in size parameter is larger than image size."""
        request_path = f"/{self.test_jpeg_id}/full/3601,/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 404

    def test_size_height_ok(self) -> None:
        """Explicit height in size parameter is not larger than image height."""
        request_path = f"/{self.test_jpeg_id}/full/,2987/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200

    def test_size_height_to_big(self) -> None:
        """Explicit height in size parameter is larger than image height."""
        request_path = f"/{self.test_jpeg_id}/full/,2988/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 404

    def test_region_too_big(self) -> None:
        """It's not allowed to make a region larger than 100% of original
        region size."""
        request_path = f"/{self.test_jpeg_id}/100,100,100,100/120,/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 404

    def test_no_restriction(self) -> None:
        """If max_size_above_full ist set to 0, users can request
        any image size."""
        self.app.max_size_above_full = 0
        request_path = f"/{self.test_jpeg_id}/full/pct:120/0/default.jpg"
        resp = self.client.get(request_path)
        assert resp.status_code == 200
