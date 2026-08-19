"""
`authorizer` -- Handle authorization of access to content
=========================================================
"""

from loris.authorizer.abstract import _AbstractAuthorizer
from loris.authorizer.degrading import SingleDegradingAuthorizer
from loris.authorizer.noone import NooneAuthorizer
from loris.authorizer.null import NullAuthorizer
from loris.authorizer.rules import RulesAuthorizer

__all__ = [
    "NooneAuthorizer",
    "NullAuthorizer",
    "RulesAuthorizer",
    "SingleDegradingAuthorizer",
    "_AbstractAuthorizer",
]
