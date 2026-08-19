from __future__ import annotations

from loris.resolver.fs import SimpleFSResolver


class ExtensionNormalizingFSResolver(SimpleFSResolver):
    """This Resolver is deprecated - when resolving the identifier to an image
    format, all resolvers now automatically normalize (lower-case) file
    extensions and map 4-letter .tiff & .jpeg extensions to the 3-letter tif
    & jpg image formats Loris uses.
    """
