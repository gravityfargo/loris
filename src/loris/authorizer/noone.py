from __future__ import annotations

from typing import TYPE_CHECKING

from loris.authorizer.abstract import _AbstractAuthorizer

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from loris.img_info import ImageInfo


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
