from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from loris import loris_exception

if TYPE_CHECKING:
    from loris.resolver import _AbstractResolver
    from loris.webapp import Loris


class AbstractResolverTest:
    if TYPE_CHECKING:
        # Provided by the host test classes that mix this in.
        resolver: _AbstractResolver
        identifier: str
        not_identifier: str
        expected_format: str
        expected_filepath: str

    def test_is_resolvable(self) -> None:
        assert self.resolver.is_resolvable(self.identifier)

    def test_is_not_resolvable(self) -> None:
        assert not self.resolver.is_resolvable(self.not_identifier)

    def test_format(self) -> None:
        assert self.resolver.format_from_ident(self.identifier) == self.expected_format

    def test_resolve(self) -> None:
        expected_resolved = self.expected_filepath
        ii = self.resolver.resolve(cast("Loris", None), self.identifier, "")
        assert ii.src_img_fp == expected_resolved

    def test_resolve_exception(self) -> None:
        with pytest.raises(loris_exception.ResolverError):
            self.resolver.resolve(cast("Loris", None), self.not_identifier, "")
