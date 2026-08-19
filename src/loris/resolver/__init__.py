"""
`resolver` -- Resolve Identifiers to Image Paths
================================================
"""

from loris.resolver.abstract import _AbstractResolver
from loris.resolver.caching import SourceImageCachingResolver
from loris.resolver.extension_normalizing_fs import ExtensionNormalizingFSResolver
from loris.resolver.fs import SimpleFSResolver
from loris.resolver.http import SimpleHTTPResolver
from loris.resolver.template import TemplateHTTPResolver

__all__ = [
    "ExtensionNormalizingFSResolver",
    "SimpleFSResolver",
    "SimpleHTTPResolver",
    "SourceImageCachingResolver",
    "TemplateHTTPResolver",
    "_AbstractResolver",
]
