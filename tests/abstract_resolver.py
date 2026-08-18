import pytest

from loris import loris_exception


class AbstractResolverTest:
    def test_is_resolvable(self) -> None:
        assert self.resolver.is_resolvable(self.identifier)

    def test_is_not_resolvable(self) -> None:
        assert not self.resolver.is_resolvable(self.not_identifier)

    def test_format(self) -> None:
        assert self.resolver.format_from_ident(self.identifier) == self.expected_format

    def test_resolve(self) -> None:
        expected_resolved = self.expected_filepath
        ii = self.resolver.resolve(None, self.identifier, "")
        assert ii.src_img_fp == expected_resolved

    def test_resolve_exception(self) -> None:
        with pytest.raises(loris_exception.ResolverError):
            self.resolver.resolve(None, self.not_identifier, "")
