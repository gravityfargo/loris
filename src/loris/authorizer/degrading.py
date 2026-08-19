from __future__ import annotations

from typing import TYPE_CHECKING

from loris.authorizer.abstract import _AbstractAuthorizer

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from loris.img_info import ImageInfo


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
