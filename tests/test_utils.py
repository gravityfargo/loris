from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from py.path import local

from loris import utils


@pytest.fixture
def src(tmpdir: local) -> str:
    path = str(tmpdir.join("src.txt"))
    Path(path).write_bytes(b"hello world")
    return path


@pytest.fixture
def dst(tmpdir: local) -> str:
    return str(tmpdir.join("dst.txt"))


class TestSafeRename:
    """Tests for ``utils.safe_rename()``.

    Note: one key characteristic of ``safe_rename()`` is that copies are
    atomic.  That's not tested here, because I couldn't think of a way to
    easily test that file moves are atomic in Python.

    """

    def test_renames_file_correctly(self, src: str, dst: str) -> None:
        assert Path(src).exists()
        assert not Path(dst).exists()

        utils.safe_rename(src, dst)

        assert not Path(src).exists()
        assert Path(dst).exists()
        assert Path(dst).read_bytes() == b"hello world"

    def test_if_error_is_unexpected_then_is_raised(self, src: str, dst: str) -> None:
        """
        If the error from ``os.rename()`` isn't because we're trying to copy
        across a filesystem boundary, we get an error
        """
        message = "Exception thrown in utils_t.py for TestRename"
        m = mock.Mock(side_effect=OSError(-1, message))
        with mock.patch("loris.utils.os.rename", m), pytest.raises(OSError, match=message):
            utils.safe_rename(src, dst)


@pytest.fixture
def symlink_src(tmpdir: local) -> Iterator[str]:
    path = str(tmpdir.join("symlink_src"))
    Path(path).write_bytes(b"I am a symlink")
    yield path
    Path(path).unlink()


class TestSymlink:
    @staticmethod
    def _assert_is_symlink(src: str, dst: str) -> None:
        assert Path(dst).exists()
        assert Path(dst).is_symlink()
        assert os.path.realpath(dst) == src

    def test_creates_symlink(self, symlink_src: str, tmpdir: local) -> None:
        dst = str(tmpdir.join("foo"))
        utils.symlink(symlink_src, dst)
        self._assert_is_symlink(symlink_src, dst)

    def test_creates_intermediate_directories(self, symlink_src: str, tmpdir: local) -> None:
        dst = str(tmpdir.join("foo/bar/baz"))
        utils.symlink(symlink_src, dst)
        self._assert_is_symlink(symlink_src, dst)

    def test_circular_symlink_is_ignored(self, symlink_src: str) -> None:
        utils.symlink(symlink_src, symlink_src)
        assert Path(symlink_src).is_file()

    def test_old_symlink_is_replaced(self, symlink_src: str, tmpdir: local) -> None:
        # Create the dst, and write some text into it
        dst = str(tmpdir.join("foo"))
        Path(dst).write_bytes(b"I am the old file")

        # Now create a symlink to dst, and check it's become a symlink, and
        # the old contents are gone
        utils.symlink(symlink_src, dst)
        self._assert_is_symlink(symlink_src, dst)
        assert Path(dst).read_bytes() != b"I am the old file"
