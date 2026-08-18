class LorisError(Exception):
    """Base exception class for all errors raised by Loris."""


class IIIFSyntaxError(LorisError):
    """Raised when a request URI violates the IIIF Image API syntax."""


class RequestError(LorisError):
    pass


class ImageInfoError(LorisError):
    pass


class ResolverError(LorisError):
    pass


class TransformError(LorisError):
    pass


class AuthorizerError(LorisError):
    pass


class ConfigError(LorisError):
    """Raised for errors in the user config."""


LorisException = LorisError
SyntaxException = IIIFSyntaxError
RequestException = RequestError
ImageInfoException = ImageInfoError
ResolverException = ResolverError
TransformException = TransformError
AuthorizerException = AuthorizerError
