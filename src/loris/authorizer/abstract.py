from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from werkzeug.wrappers import Request

    from loris.img_info import ImageInfo


class _AbstractAuthorizer:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.cookie_name = config.get("cookie_name", "iiif_access_cookie")
        self.service_template: dict = {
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
