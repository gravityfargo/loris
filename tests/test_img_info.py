import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

import pytest
from werkzeug.datastructures import Headers

from loris import exceptions, img_info
from loris.exceptions import ImageInfoError
from loris.img_info import ImageInfo, InfoCache, Profile
from tests import loris_t


class MockApp:
    transformers: dict[str, list[str]] = {}
    max_size_above_full = 200

    def __init__(self, formats: list[str] = ["jpg", "png", "gif", "webp"], msaf: int = 200) -> None:
        self.transformers = {"jp2": formats, "png": formats}
        self.max_size_above_full = msaf


class InfoUnit(loris_t.LorisTest):
    def test_color_jp2_info_from_image(self) -> None:
        fp = self.test_jp2_color_fp
        fmt = self.test_jp2_color_fmt

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "bitonal", "gray", "color"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                ],
            },
        ]

        # test that sizeAboveFull isn't in profile if max_size_above_full is > 0 and <= 100
        self.app.max_size_above_full = 80
        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        assert info.width == self.test_jp2_color_dims[0]
        assert info.height == self.test_jp2_color_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.tiles == self.test_jp2_color_tiles
        assert info.sizes == self.test_jp2_color_sizes

        self.app.max_size_above_full = 0
        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)
        assert "sizeAboveFull" in info.profile.description["supports"]
        self.app.max_size_above_full = 200

    def test_precinct_jp2_tiles_from_image(self) -> None:
        fp = self.test_jp2_with_precincts_fp
        fmt = self.test_jp2_with_precincts_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        assert info.tiles == self.test_jp2_with_precincts_tiles
        assert info.sizes == self.test_jp2_with_precincts_sizes

    def test_extract_icc_profile_from_jp2(self) -> None:
        fp = self.test_jp2_with_embedded_profile_fp
        fmt = self.test_jp2_with_embedded_profile_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        with Path(self.test_jp2_embedded_profile_copy_fp).open("rb") as fixture_bytes:
            assert info.color_profile_bytes == fixture_bytes.read()

    def test_no_embedded_profile_info_color_profile_bytes_is_none(self) -> None:
        fp = self.test_jp2_color_fp
        fmt = self.test_jp2_color_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)
        assert info.color_profile_bytes is None

    def test_gray_jp2_info_from_image(self) -> None:
        fp = self.test_jp2_gray_fp
        fmt = self.test_jp2_gray_fmt

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "bitonal", "gray"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                    "sizeAboveFull",
                ],
            },
        ]

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        assert info.width == self.test_jp2_gray_dims[0]
        assert info.height == self.test_jp2_gray_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.tiles == self.test_jp2_gray_tiles
        assert info.sizes == self.test_jp2_gray_sizes

    def test_info_from_jpg_marked_as_jp2(self) -> None:
        fp = str(Path(self.test_img_dir) / "01" / "03" / "0001.jpg")
        fmt = "jp2"
        with pytest.raises(exceptions.ImageInfoError) as cm:
            img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)
        assert str(cm.value) == "Invalid JP2 file"

    def test_info_from_invalid_src_format(self) -> None:
        fp = str(Path(self.test_img_dir) / "01" / "03" / "0001.jpg")
        fmt = "invalid_format"
        error_message = "Didn't get a source format, or at least one we recognize ('invalid_format')."
        with pytest.raises(exceptions.ImageInfoError) as cm:
            img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)
        assert str(cm.value) == error_message

    def test_jpeg_info_from_image(self) -> None:
        fp = self.test_jpeg_fp
        fmt = self.test_jpeg_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "color", "gray", "bitonal"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                    "sizeAboveFull",
                ],
            },
        ]

        assert info.width == self.test_jpeg_dims[0]
        assert info.height == self.test_jpeg_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.sizes == self.test_jpeg_sizes

    def test_png_info_from_image(self) -> None:
        fp = self.test_png_fp
        fmt = self.test_png_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "gray", "bitonal"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                    "sizeAboveFull",
                ],
            },
        ]

        assert info.width == self.test_png_dims[0]
        assert info.height == self.test_png_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.sizes == self.test_png_sizes

    def test_tiff_info_from_image(self) -> None:
        fp = self.test_tiff_fp
        fmt = self.test_tiff_fmt

        info = img_info.ImageInfo(app=self.app, src_img_fp=fp, src_format=fmt)

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "color", "gray", "bitonal"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                    "sizeAboveFull",
                ],
            },
        ]

        assert info.width == self.test_tiff_dims[0]
        assert info.height == self.test_tiff_dims[1]
        assert info.sizes == self.test_tiff_sizes
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]

    def test_info_from_json(self) -> None:
        json_fp = self.test_jp2_color_info_fp

        info = img_info.ImageInfo.from_json_fp(json_fp)

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp"],
                "qualities": ["default", "bitonal", "gray", "color"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "sizeAboveFull",
                    "regionSquare",
                ],
            },
        ]

        assert info.width == self.test_jp2_color_dims[0]
        assert info.height == self.test_jp2_color_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.tiles == self.test_jp2_color_tiles
        assert info.sizes == self.test_jp2_color_sizes

    def test_rights_licensing_properties_in_iiif_json(self) -> None:
        info = ImageInfo(
            src_img_fp=self.test_jpeg_fp,
            src_format=self.test_jpeg_fmt,
            license="CC-BY",
            logo="logo.png",
            attribution="Author unknown",
        )
        info.from_image_file()

        iiif_json = json.loads(info.to_iiif_json(base_uri="http://localhost/1234"))
        assert iiif_json["license"] == "CC-BY"
        assert iiif_json["logo"] == "logo.png"
        assert iiif_json["attribution"] == "Author unknown"


class TestImageInfo:
    @pytest.mark.parametrize("src_format", ["", None, "imgX"])
    def test_invalid_src_format_is_error(self, src_format: str | None) -> None:
        info = ImageInfo(src_format=src_format)
        with pytest.raises(ImageInfoError):
            info.from_image_file()

    def test_profile_from_json_no_profile(self) -> None:
        existing_info: dict[str, object] = {}
        info = ImageInfo.from_json(json.dumps(existing_info))

        assert info.profile.compliance_uri == ""
        assert info.profile.description == {}

    def test_profile_from_json_one_arg_profile(self) -> None:
        compliance_uri = "http://iiif.io/api/image/2/level2.json"
        existing_info = {"profile": [compliance_uri]}
        info = ImageInfo.from_json(json.dumps(existing_info))

        assert info.profile.compliance_uri == compliance_uri
        assert info.profile.description == {}

    def test_profile_from_json_two_arg_profile(self) -> None:
        compliance_uri = "http://iiif.io/api/image/2/level2.json"
        description = {
            "formats": ["jpg", "png", "gif", "webp", "tif"],
            "qualities": ["default", "bitonal", "gray", "color"],
            "supports": [
                "canonicalLinkHeader",
                "profileLinkHeader",
                "mirroring",
                "rotationArbitrary",
                "sizeAboveFull",
                "regionSquare",
            ],
        }
        existing_info = {"profile": [compliance_uri, description]}
        info = ImageInfo.from_json(json.dumps(existing_info))

        assert info.profile.compliance_uri == compliance_uri
        assert info.profile.description == description


class TestProfile:
    compliance_uri = "http://iiif.io/api/image/2/level2.json"
    description = {
        "formats": ["gif", "pdf"],
        "qualities": ["color", "gray"],
        "maxWidth": 2000,
        "supports": ["canonicalLinkHeader", "rotationArbitrary"],
    }

    def test_construct_no_args(self) -> None:
        p = Profile()
        assert p.compliance_uri == ""
        assert p.description == {}

    def test_construct_one_args(self) -> None:
        p = Profile(self.compliance_uri)
        assert p.compliance_uri == self.compliance_uri
        assert p.description == {}

    def test_construct_two_args(self) -> None:
        p = Profile(self.compliance_uri, self.description)
        assert p.compliance_uri == self.compliance_uri
        assert p.description == self.description

    def test_json_encoding_with_no_description(self) -> None:
        p = Profile(self.compliance_uri)
        json_string = json.dumps({"profile": p}, cls=img_info.EnhancedJSONEncoder)
        assert json.loads(json_string)["profile"] == [self.compliance_uri]

    def test_json_encoding_with_description(self) -> None:
        p = Profile(self.compliance_uri, self.description)
        json_string = json.dumps({"profile": p}, cls=img_info.EnhancedJSONEncoder)
        assert json.loads(json_string)["profile"] == [self.compliance_uri, self.description]


class InfoFunctional(loris_t.LorisTest):
    "Simulate working with the API over HTTP."

    def test_jp2_info_dot_json_request(self) -> None:
        resp = self.client.get("/{}/{}".format(self.test_jp2_color_id, "info.json"))
        assert resp.status_code == 200

        tmp_fp = str(Path(self.app.app_configs["loris.Loris"]["tmp_dp"]) / "loris_test_info.json")
        with Path(tmp_fp).open("wb") as f:
            f.write(resp.data)

        profile = [
            "http://iiif.io/api/image/2/level2.json",
            {
                "formats": ["jpg", "png", "gif", "webp", "tif"],
                "qualities": ["default", "bitonal", "gray", "color"],
                "supports": [
                    "canonicalLinkHeader",
                    "profileLinkHeader",
                    "mirroring",
                    "rotationArbitrary",
                    "regionSquare",
                    "sizeAboveFull",
                ],
            },
        ]

        info = img_info.ImageInfo.from_json_fp(tmp_fp)
        assert info.width == self.test_jp2_color_dims[0]
        assert info.height == self.test_jp2_color_dims[1]
        assert info.profile.compliance_uri == profile[0]
        assert info.profile.description == profile[1]
        assert info.tiles == self.test_jp2_color_tiles

    def test_json_ld_headers(self) -> None:
        "We should get jsonld if we ask for it"
        request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
        headers = Headers([("accept", "application/ld+json")])
        resp = self.client.get(request_uri, headers=headers)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/ld+json"

    def test_json_by_default(self) -> None:
        "We should get json by default"
        request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
        resp = self.client.get(request_uri)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json"

    def test_json_includes_a_link_to_the_context(self) -> None:
        "The Link header should include a link to the context"
        request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
        resp = self.client.get(request_uri)
        assert resp.status_code == 200
        link_header = resp.headers["link"]
        lh = """
        <http://iiif.io/api/image/2/context.json>;
            rel="http://www.w3.org/ns/json-ld#context";
            type="application/ld+json"
        """
        assert "".join(lh.split()) in link_header


class TestInfoCache(loris_t.LorisTest):
    def _cache_with_ident(self) -> tuple[InfoCache, str]:
        """
        Returns a tuple: an ``InfoCache`` with a single entry, and the key.
        """
        cache = img_info.InfoCache(root=self.SRC_IMAGE_CACHE)

        info = img_info.ImageInfo(app=self.app, src_img_fp=self.test_jp2_color_fp, src_format=self.test_jp2_color_fmt)

        cache[self.test_jp2_color_id] = info
        return (cache, self.test_jp2_color_id)

    def test_info_goes_to_expected_path(self) -> None:
        expected_path_for_id = "d7/b86/a99/44c/b2d/31d/80a/25e/38b/a3e/9f7"
        request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
        self.client.get(request_uri)
        expected_path = Path(self.app.info_cache.root) / expected_path_for_id / "01/02/0001.jp2" / "info.json"
        assert expected_path.exists()

    def test_just_ram_cache_update(self) -> None:
        # Cache size of one, so it's easy to manipulate
        with tempfile.TemporaryDirectory() as cache_root:
            cache = img_info.InfoCache(root=cache_root, size=1)
            self.app.info_cache = cache
            expected_path_for_id = "d7/b86/a99/44c/b2d/31d/80a/25e/38b/a3e/9f7"
            # First request
            request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
            self.client.get(request_uri)
            expected_path = (
                Path(self.app.info_cache.root) / expected_path_for_id / unquote(self.test_jp2_color_id) / "info.json"
            )
            fs_first_time = datetime.fromtimestamp(expected_path.stat().st_mtime, tz=timezone.utc)
            # Push this entry out of the RAM cache with another
            push_request_uri = "/{}/{}".format(self.test_jp2_gray_id, "info.json")
            self.client.get(push_request_uri)
            # Request the first file again
            # It should now exist on disk, but not in RAM, so it shouldn't
            # have been rewritten by the second get.
            self.client.get(request_uri)
            fs_second_time = datetime.fromtimestamp(expected_path.stat().st_mtime, tz=timezone.utc)
            assert fs_first_time == fs_second_time

    def test_can_delete_items_from_infocache(self) -> None:
        cache, ident = self._cache_with_ident()
        del cache[ident]

    def test_empty_cache_has_zero_size(self) -> None:
        cache = img_info.InfoCache(root=self.SRC_IMAGE_CACHE)
        assert len(cache) == 0

    def test_cache_limit(self) -> None:
        cache = img_info.InfoCache(root=self.SRC_IMAGE_CACHE, size=2)
        self.app.info_cache = cache
        request_uris = [
            "/{}/{}".format(self.test_jp2_color_id, "info.json"),
            "/{}/{}".format(self.test_jpeg_id, "info.json"),
            "/{}/{}".format(self.test_png_id, "info.json"),
            "/{}/{}".format(self.test_jp2_gray_id, "info.json"),
        ]
        for x in request_uris:
            self.client.get(x)

        # Check we only cache two
        assert len(self.app.info_cache) == 2

    def test_no_cache(self) -> None:
        cache = img_info.InfoCache(root=self.SRC_IMAGE_CACHE, size=0)
        self.app.info_cache = cache
        request_uri = "/{}/{}".format(self.test_jp2_color_id, "info.json")
        self.client.get(request_uri)

        assert len(self.app.info_cache) == 0

    def test_deleting_cache_item_removes_color_profile_fp(self) -> None:
        # First assemble the cache
        cache, ident = self._cache_with_ident()

        # Then create a file where the cached color profile would be
        color_profile_fp = cache._get_color_profile_fp(ident)
        with Path(color_profile_fp).open("w"):
            pass
        assert Path(color_profile_fp).exists()

        # Finally, delete the cache entry, and check the color profile fp
        # was deleted.
        del cache[ident]
        assert not Path(color_profile_fp).exists()

    def test_looking_up_missing_item_is_keyerror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = img_info.InfoCache(root=tmp)
            with pytest.raises(KeyError):
                cache[self.test_jp2_color_id]

    def test_creates_cache_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = str(Path(tmp) / "doesnotexist")
            assert not Path(root).exists()
            cache = img_info.InfoCache(root=root)

            info = img_info.ImageInfo(app=self.app, src_img_fp=self.test_jpeg_fp, src_format=self.test_jpeg_fmt)

            cache[self.test_jpeg_id] = info
            assert cache[self.test_jpeg_id][0] == info

    def test_missing_src_file_causes_cache_miss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = img_info.InfoCache(root=tmp)
            jpeg_fp = str(Path(tmp) / "will_be_removed.jpeg")
            shutil.copyfile(self.test_jpeg_fp, jpeg_fp)
            info = img_info.ImageInfo(app=self.app, src_img_fp=jpeg_fp, src_format=self.test_jpeg_fmt)
            cache[self.test_jpeg_id] = info
            Path(jpeg_fp).unlink()
            with pytest.raises(KeyError):
                cache[self.test_jpeg_id]
