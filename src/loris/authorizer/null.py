from __future__ import annotations

from typing import TYPE_CHECKING

from loris.authorizer.abstract import _AbstractAuthorizer

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from loris.img_info import ImageInfo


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
