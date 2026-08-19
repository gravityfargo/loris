import shutil
import unittest
from pathlib import Path

from loris import resolver
from tests.abstract_resolver import AbstractResolverTest


class SourceImageCachingResolverTest(AbstractResolverTest, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        tests_dir = Path(__file__).resolve().parent
        self.cache_dir = str(tests_dir / "cache")
        config = {"source_root": str(tests_dir / "img"), "cache_root": self.cache_dir}

        self.identifier = "01/02/0001.jp2"
        self.expected_filepath = str(Path(self.cache_dir) / self.identifier)
        self.not_identifier = "DOES_NOT_EXIST.jp2"
        self.expected_format = "jp2"

        self.resolver = resolver.SourceImageCachingResolver(config)

    def test_resolve(self) -> None:
        super().test_resolve()

        # Make sure the file exists in the cache
        assert Path(self.expected_filepath).is_file()

    def tearDown(self) -> None:
        # Clean Up the cache directory
        if Path(self.cache_dir).exists():
            shutil.rmtree(self.cache_dir)
